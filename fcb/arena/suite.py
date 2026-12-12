"""Bind decisions to visible inputs, rerun the world and independently check grading."""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil

from ..live.engine import simulate
from ..live.policies import ask_first, lookahead
from ..relay.agent import decode_observation, keyword
from ..relay.readers import load_scores, decisions
from ..relay.protocol import MODELS
from ..suite import encode, read_records, save
from ..world import fingerprint
from . import PROTOCOL
from .grading import audit_record
from .metrics import summarize, contrast
from .play import read, replay
from .protocol import SLOTS, DAYS, assignments, design, view
from .report import render
from .stability import analyze

ROOT = Path(__file__).resolve().parents[2]
PLAN_SHA = "925a82d374604e96837fba3443b3300dcc40868ce7df396b94e2e3527af1a6fa"
CONTROLS = ("oracle", "always_ask", "keyword", *(m+".balanced" for m in MODELS))
ARTIFACTS = ("plan.json", "episodes.jsonl.gz", "results.json", "comparisons.json", "report.html",
             *("inputs/"+s+".jsonl" for s in SLOTS))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _manifest(directory, label):
    return dict(protocol=PROTOCOL, label=label, sha256={k: sha(directory/k) for k in ARTIFACTS})


def _baseline_sources():
    base = ROOT/"results"/"relay90"/"evidence"
    return {f"{m}/{item}": sha(base/m/item) for m in MODELS for item in ("config.json", "scores.jsonl")}


def _validate(label):
    if (not isinstance(label, str) or not re.fullmatch("[a-z][a-z0-9_-]{0,39}", label)
            or label in CONTROLS):
        raise ValueError("use a unique lowercase policy name")
    spec = design()
    if fingerprint(spec) != PLAN_SHA:
        raise ValueError("pilot specification changed")
    return dict(**spec, label=label, controls=list(CONTROLS), reused_inputs=_baseline_sources())


def submitted(source, label):
    """Read each slot independently. Omitted, added and reordered accepted turns fail."""
    source = Path(source)
    if (source/"transport").exists():
        status = json.loads((source/"transport"/"status.json").read_bytes())
        if status.get("state") != "complete":
            raise ValueError("worker did not complete cleanly")
    if {p.name for p in source.glob("*.jsonl")} != {s+".jsonl" for s in SLOTS}:
        raise ValueError("expected exactly eight session logs")
    slots, records, hashes = {}, [], {}
    for slot in SLOTS:
        path = source/(slot+".jsonl")
        entries = read(path)
        times = [datetime.fromisoformat(e["submitted_utc"]) for e in entries]
        if times != sorted(times):
            raise ValueError("non-monotone acceptance times")
        packet, completed = replay(slot, entries, label)
        if packet["indices"] or len(completed) != 6:
            raise ValueError("incomplete session "+slot)
        decisions_count = sum(len(e["indices"]) for e in entries)
        if decisions_count != sum(len(r["trace"])-1 for r in completed):
            raise ValueError("decision count mismatch")
        slots[slot] = dict(waves=len(entries), decisions=decisions_count, final_chain=packet["chain"])
        hashes[path.name] = sha(path)
        records.extend(completed)
    if label == "session":
        receipt = json.loads((ROOT/"results"/"arena-session-receipt.json").read_bytes())
        if (receipt["design_sha256"] != PLAN_SHA or encode(slots) != encode(receipt["slots"])
                or receipt["sha256"] != hashes):
            raise ValueError("pilot input differs from the original receipt")
    return records, slots


def _readers():
    """Only the public intent/text pair is looked up during the simulation."""
    readers = {"keyword": keyword}
    for model in MODELS:
        rows, _ = load_scores(ROOT/"results"/"relay90"/"evidence", model)
        table = {k: v["balanced"] for k, v in decisions(rows).items()}
        readers[model+".balanced"] = lambda kind, text, t=table: t[kind, text]
    return readers


def _control(seed, branch, name, readers):
    def policy(obs):
        if obs["phase"] == "brief":
            return dict(action=dict(op="record"), memory={})
        if name in readers:
            obs = decode_observation(view(obs, seed), readers[name])
        else:
            due = obs["board"]["due"]
            obs["notices"] = [n for n in obs["notices"] if n["start"] <= due and n["end"] >= due-4]
        # Workload tie-breakers are outside the actor screen. Remove them here too.
        for job in obs["board"]["jobs"]:
            for option in job["options"]:
                option["minutes"] = 0
        obs["loads"] = dict.fromkeys(obs["loads"], 0)
        obs["targets"] = dict.fromkeys(obs["targets"], 1)
        response = (ask_first if name == "always_ask" else lookahead)(obs)
        return dict(action=response["action"], memory={})
    return simulate(policy, seed=seed, days=DAYS, branch=branch, policy_name=name, mode="history")


def _outcomes(rows):
    codes = {(True, True): "both", (True, False): "base_only", (False, True): "treated_only",
             (False, False): "neither"}
    counts = Counter(codes[r["base"]["passed"], r["treated"]["passed"]] for r in rows)
    return {key: counts[key] for key in codes.values()}


def sensitivity(summary):
    """Drop every pair touching one session, including its partner in a different slot."""
    rows = summary["household_rows"]
    leave_out = {}
    for slot, cells in assignments().items():
        excluded = {seed for seed, _ in cells}
        selected = [row for row in rows if row["seed"] not in excluded]
        if len(selected) != 18:
            raise ValueError("leave-one-session audit needs all paired households")
        x = _outcomes(selected)
        leave_out[slot] = dict(**x, pairs=len(selected), pair_pass_rate=x["both"]/len(selected))
    rates = [item["pair_pass_rate"] for item in leave_out.values()]
    return dict(overall=_outcomes(rows), omit_slot=leave_out, range=[min(rates), max(rates)])


def _summarize(label, sessions, slots):
    readers = _readers()
    records = {label: sessions}
    for name in CONTROLS:
        records[name] = [_control(r["seed"], r["branch"], name, readers) for r in sessions]
    audits, policies, stability = {}, [], {}
    for name, rows in records.items():
        checks = [audit_record(r) for r in rows]
        audits[name] = {k: sum(c[k] for c in checks) for k in ("checked", "valid")}
        rows.sort(key=lambda r: (r["seed"], r["branch"] != "base"))
        policies.append(summarize(rows))
        stability[name] = analyze(rows)
    result = dict(protocol=PROTOCOL, slots=slots, policies=policies, prefix=stability,
                  action_audit=audits, session_sensitivity=sensitivity(policies[0]))
    comparisons = [contrast(sessions, records[name]) for name in CONTROLS]
    return result, comparisons, records


def _write_logs(path, records, checking):
    if checking:
        saved = iter(read_records(path))
        for rows in records.values():
            for row in rows:
                if encode(next(saved, None)) != encode(row):
                    raise ValueError("state, action or grade mismatch")
        object_marker = object()
        if next(saved, object_marker) is not object_marker:
            raise ValueError("unexpected extra trajectory")
        return
    with path.open("xb") as stream:
        with gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0, compresslevel=5) as out:
            for rows in records.values():
                for row in rows:
                    out.write((encode(row)+"\n").encode("ascii"))


def process(folder, *, source=None, label=None):
    """Run into a fresh directory or completely verify an existing one without inference."""
    folder = Path(folder)
    checking = source is None
    if checking:
        manifest = json.loads((folder/"manifest.json").read_bytes())
        label = manifest["label"]
        if encode(_manifest(folder, label)) != encode(manifest):
            raise ValueError("manifest mismatch")
        source = folder/"inputs"
    elif folder.exists():
        raise FileExistsError(folder)
    plan = _validate(label)
    sessions, slots = submitted(source, label)
    results, comparisons, records = _summarize(label, sessions, slots)
    if not checking:
        folder.mkdir(parents=True, exist_ok=False)
        (folder/"inputs").mkdir()
        for slot in SLOTS:
            file = Path(source)/(slot+".jsonl")
            shutil.copyfile(file, folder/"inputs"/file.name)
        # Do not combine a changing source with an earlier simulation.
        if submitted(folder/"inputs", label)[1] != slots:
            raise ValueError("inputs changed while evaluating")
    _write_logs(folder/"episodes.jsonl.gz", records, checking)
    for name, value in (("plan", plan), ("results", results), ("comparisons", comparisons)):
        path = folder/(name+".json")
        if checking:
            if encode(json.loads(path.read_bytes())) != encode(value):
                raise ValueError("different "+name)
        else:
            save(path, value)
    report = render(results, records).encode("utf8")
    if checking:
        if report != (folder/"report.html").read_bytes():
            raise ValueError("report mismatch")
    else:
        (folder/"report.html").write_bytes(report)
        save(folder/"manifest.json", _manifest(folder, label))
    return results
