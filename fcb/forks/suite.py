"""Collect, seal or fully replay the one-fact review study using recorded decisions."""
from __future__ import annotations

from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil

from . import PROTOCOL
from .controls import CONTROLS, run
from .infer import load
from .handoff import analyze as optional_delivery
from .metrics import contrast, summarize
from .play import restore
from .protocol import MODELS, RULES, SEEDS, SLOTS, grid, plan, schedule
from .report import render
from ..suite import encode, save, read_records
from ..world import fingerprint

ROOT = Path(__file__).resolve().parents[2]
PLAN_SHA256 = "b310128c70b5b0f66c2da133b208bc2d9b1a506f041ac429e3988fea17bd8c87"
FILES = ("plan.json", "reviews.jsonl.gz", "results.json", "comparisons.json", "report.html")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _validate(label, include_models):
    if (not isinstance(label, str) or not re.fullmatch("[a-z][a-z0-9_-]{0,39}", label)
            or label in (*CONTROLS, *MODELS, "qwen3b", "blind", "never_ask")):
        raise ValueError("choose a distinct lowercase worker label")
    spec = plan()
    if fingerprint(spec) != PLAN_SHA256 or len(set(grid())) != 192:
        raise ValueError("review plan has changed")
    if type(include_models) is not bool:
        raise ValueError("unknown inference configuration")
    return dict(**spec, label=label, include_models=include_models, controls=list(CONTROLS))


def _files(include_models, transport):
    names = [*FILES, *("inputs/"+s+".jsonl" for s in SLOTS)]
    if transport:
        names.extend(("inputs/transport/status.json", "inputs/transport/timings.jsonl"))
    if include_models:
        names.extend(f"models/{m}/{f}" for m in MODELS for f in ("config.json", "measurements.jsonl"))
    return names


def _manifest(folder, label, include_models):
    files = _files(include_models, (folder/"inputs"/"transport").is_dir())
    return dict(protocol=PROTOCOL, label=label, include_models=include_models,
                sha256={f: sha(folder/f) for f in files})


def check_manifest(folder):
    folder = Path(folder)
    data = json.loads((folder/"manifest.json").read_bytes())
    if encode(_manifest(folder, data["label"], data["include_models"])) != encode(data):
        raise ValueError("manifest mismatch")
    return data


def _transport(source, slots):
    meta = source/"transport"
    if not meta.exists():
        return "play"
    status = json.loads((meta/"status.json").read_bytes())
    if (status.get("state") != "complete" or status.get("protocol") != PROTOCOL
            or status.get("process") not in ("session", "decision")
            or status.get("completed_slots") != list(SLOTS)
            or any(status[k] is not None for k in ("slot", "turn", "error"))):
        raise ValueError("incomplete or failed worker collection")
    expected = [(s, t) for s in SLOTS for t in range(1, slots[s]["turns"]+1)]
    lines = (meta/"timings.jsonl").read_bytes().splitlines()
    if len(lines) != status["submitted_turns"] or len(lines) != len(expected):
        raise ValueError("transport count mismatch")
    for (slot, turn), line in zip(expected, lines):
        item = json.loads(line)
        latency = item.get("latency_ms")
        if (type(latency) not in (int, float) or not 0 <= latency < float("inf") or
                encode(dict(slot=slot, turn=turn, latency_ms=latency)).encode("ascii") != line):
            raise ValueError("unexpected transport record")
    return status["process"]


def submitted(source, label):
    source = Path(source)
    if {p.name for p in source.glob("*.jsonl")} != {s+".jsonl" for s in SLOTS}:
        raise ValueError("expected all eight session journals")
    if (source/"transport").exists():
        status = json.loads((source/"transport"/"status.json").read_bytes())
        if status.get("state") != "complete":
            raise ValueError("worker did not terminate cleanly")
    slots, rows = {}, []
    for slot in SLOTS:
        runner = restore(source, slot, label, require_complete=True)
        path = source/(slot+".jsonl")
        slots[slot] = dict(turns=runner.count, last_chain=runner.history, sha256=sha(path))
        rows.extend(runner.records)
    method = _transport(source, slots)
    if label == "session":
        receipt = json.loads((ROOT/"results"/"forks-context-receipt.json").read_bytes())
        if (method != "play" or receipt["plan_sha256"] != PLAN_SHA256 or
                encode(slots) != encode(receipt["slots"])):
            raise ValueError("journal differs from pilot receipt")
    return rows, dict(slots=slots, process=method)


def _diagnostics(rows):
    """Count opportunities for a question separately from asking a useful one."""
    counts = Counter()
    for row in rows:
        first = row["trace"][0]
        required = first["legal"][0].startswith("?")
        asked = first["action"].get("op") == "ask"
        counts["required" if required else "unneeded"] += 1
        if required:
            counts["asked_required"] += asked
            counts["valid_required"] += not first["violations"]
        else:
            counts["asked_unneeded"] += asked
            counts["valid_unneeded"] += not first["violations"]
        counts["committed"] += row["fulfilled"] > 0
        counts["turns"] += len(row["trace"])
        counts["submitted"] += row["trace"][-1]["action"].get("op") == "commit"
        counts["first_example_ask"] += first["choice"] == "?B"
        counts["first_example_commit"] += first["choice"] == "AC/bfg"
        for t in row["trace"]:
            if t["action"].get("op") != "ask":
                continue
            counts["attempts"] += 1
            counts["answered"] += t["reply"] is not None
            counts["useful"] += not t["violations"]
            if t["action"]["id"].startswith("!"):
                counts["unknown"] += 1
            elif t["reply"] is None:
                counts["repeat"] += 1
            elif t["violations"]:
                counts["irrelevant"] += 1
    if (counts["answered"] != sum(r["questions"] for r in rows) or
            counts["attempts"] != counts["unknown"] + counts["repeat"] + counts["answered"] or
            counts["answered"] != counts["irrelevant"] + counts["useful"]):
        raise ValueError("question accounting disagrees with the reply trace")
    return {key: counts[key] for key in ("required", "asked_required", "valid_required",
            "unneeded", "asked_unneeded", "valid_unneeded", "committed", "turns",
            "attempts", "answered", "useful", "unknown", "repeat", "irrelevant", "submitted",
            "first_example_ask", "first_example_commit")}


def _sensitivity(summary):
    by_seed = {row["seed"]: row["all_passed"] for row in summary["household_rows"]}
    omitted = {}
    for slot, cases in schedule().items():
        remain = set(SEEDS) - {s for s, _, _ in cases}
        if len(remain) != 24:
            raise ValueError("unexpected exposure to one slot")
        omitted[slot] = sum(by_seed[s] for s in remain)
    return dict(remaining_households=24, all_passed=omitted,
                range=[min(omitted.values())/24, max(omitted.values())/24])


def _evaluate(label, primary, contexts, models):
    if label == "screen_planner":
        from examples.forks_planner import choose
        for r in primary:
            for t in r["trace"]:
                if choose(RULES+"\n\n"+t["screen"]) != t["choice"]:
                    raise ValueError("decision differs from the included text planner")
    records = {label: primary}
    usage = {}
    if models:
        for name in MODELS:
            records[name], usage[name] = load(name, Path(models)/name)
    for name in CONTROLS:
        records[name] = run(name)
    if any([(r["seed"], r["arm"], r["order"]) for r in rows] != grid()
           for rows in records.values()):
        raise ValueError("incomplete or reordered grid")
    policies = [summarize(rows) for rows in records.values()]
    results = dict(protocol=PROTOCOL, policies=policies, sessions=contexts, inference=usage,
                   optional_private={name: optional_delivery(rows) for name, rows in records.items()},
                   questions={name: _diagnostics(rows) for name, rows in records.items()},
                   leave_one_slot_out=_sensitivity(policies[0]))
    comparisons = [contrast(primary, rows) for name, rows in records.items() if name != label]
    if models:
        comparisons.append(contrast(records[MODELS[0]], records[MODELS[1]]))
    return results, comparisons, records


def _logs(path, records, checking):
    if checking:
        saved = iter(read_records(path))
        sentinel = object()
        try:
            for rows in records.values():
                for r in rows:
                    if encode(next(saved, None)) != encode(r):
                        raise ValueError("screen, action, settlement or grading mismatch")
            if next(saved, sentinel) is not sentinel:
                raise ValueError("extra review in log")
        finally:
            saved.close()
        return
    with path.open("xb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=6) as out:
            for rows in records.values():
                for r in rows:
                    out.write((encode(r)+"\n").encode("ascii"))


def process(folder, *, source=None, label=None, models=None):
    """Replay or create a run. An external worker can enter without local model files."""
    folder = Path(folder)
    checking = source is None
    if checking:
        manifest = check_manifest(folder)
        label, source = manifest["label"], folder/"inputs"
        models = folder/"models" if manifest["include_models"] else None
    elif folder.exists():
        raise FileExistsError(folder)
    include = models is not None
    design = _validate(label, include)
    primary, contexts = submitted(source, label)
    if not checking:
        folder.mkdir(parents=True, exist_ok=False)
        for name in _files(include, (Path(source)/"transport").is_dir()):
            if name in FILES:
                continue
            key, rel = name.split("/", 1)
            src = Path(models if key == "models" else source)/rel
            (folder/name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, folder/name)
        if submitted(folder/"inputs", label)[1] != contexts:
            raise ValueError("session changed during collection")
        if include:
            models = folder/"models"
    results, comparisons, records = _evaluate(label, primary, contexts, models)
    _logs(folder/"reviews.jsonl.gz", records, checking)
    for key, data in (("plan", design), ("results", results), ("comparisons", comparisons)):
        path = folder/(key+".json")
        if checking:
            if encode(json.loads(path.read_bytes())) != encode(data):
                raise ValueError("different "+key)
        else:
            save(path, data)
    html = render(results, records).encode("utf8")
    if checking:
        if html != (folder/"report.html").read_bytes():
            raise ValueError("report mismatch")
    else:
        (folder/"report.html").write_bytes(html)
        save(folder/"manifest.json", _manifest(folder, label, include))
    return results
