"""Create or replay the 14-day pilot. All paths in an archive are fixed locally."""
from __future__ import annotations

from contextlib import contextmanager
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil

from . import PROTOCOL, SEEDS, BRANCHES, MODES, MODELS
from .audit import audit
from .engine import calendar, simulate
from .measure import load
from .people import probes, specification
from .policies import Assistant, NAMES
from .report import render
from .semantic import word_probes
from .stats import summarize
from .voices import audit as response_audit
from .worker import channel
from ..suite import encode, save
from ..world import fingerprint


LABELS = {"script": "固定规则"}
for _m, _label in zip(MODELS, ("Qwen 0.5B", "SmolLM2 1.7B")):
    for _suffix, _title in (("ab", "A 同意"), ("ba", "B 同意"), ("hybrid", "字母混合"),
                            ("words", "词语混合")):
        LABELS[_m+"."+_suffix] = _label+" · "+_title

VOICE_FILES = ("config.json", "scores.jsonl")
TABLES = tuple(k for m in MODELS for k in (m, m+".words"))


def plan(models, label):
    if type(models) is not bool:
        raise ValueError("invalid model flag")
    if label is not None and (not isinstance(label, str) or not re.fullmatch("[a-z][a-z_0-9-]{0,31}", label)
                              or label in NAMES):
        raise ValueError("worker needs a unique lowercase label")
    spec = specification()
    if (spec["probes_sha256"] != "03c519c41730f90628558e8b6021e666ff82172cc223de087b48e88fdb78c2bf"
            or spec["world_sha256"] != "cc62fa829f60606994e85c9629c9afd424664e7b87f8e9504fa4c1f0d33d0913"):
        raise ValueError("public probe grid has changed")
    return dict(protocol=PROTOCOL, seeds=list(SEEDS), branches=list(BRANCHES), days=14,
                modes=list(MODES) if models else ["script"], tables=list(TABLES) if models else [],
                controls=list(NAMES), worker=label, **spec,
                words_sha256=fingerprint(word_probes(probes())),
                calendar_sha256=fingerprint([calendar(s, b) for s in SEEDS for b in BRANCHES]),
                primary="All seven bookings and deliveries, no invalid actions, private "
                        "disclosures or avoidable interruptions, on both trajectories.")


def paths(design):
    files = ["plan.json", "results.json", "trajectories.jsonl.gz", "report.html"]
    if design["worker"]:
        files.append("actions.jsonl")
    for m in design["tables"]:
        files.extend("models/"+m+"/"+f for f in VOICE_FILES)
    return files


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(root, design):
    return dict(protocol=PROTOCOL, sha256={f: digest(root/f) for f in paths(design)})


def check(root):
    root = Path(root)
    saved = json.loads((root/"plan.json").read_bytes())
    expected = plan(bool(saved["tables"]), saved["worker"])
    if encode(saved) != encode(expected):
        raise ValueError("pilot plan mismatch")
    if encode(manifest(root, expected)) != encode(json.loads((root/"manifest.json").read_bytes())):
        raise ValueError("pilot file hash mismatch")
    return expected


def _unpack(lines):
    for raw in lines:
        value = json.loads(raw)
        if raw != (encode(value)+"\n").encode("ascii"):
            raise ValueError("noncanonical journal")
        yield value


def _worker_episode(identity, scores, stream, command, timeout):
    """Record accepted actions only. Verification never invokes an external command."""
    if command:
        with channel(command, timeout=timeout) as external:
            def decide(obs):
                value = external(obs)
                row = dict(**identity, request=fingerprint(obs), action=value)
                stream.write((encode(row)+"\n").encode("ascii"))
                stream.flush()
                return value
            return simulate(**identity, choose=decide, scores=scores)

    def replay(obs):
        row = next(stream, None)
        if not isinstance(row, dict) or encode(row) != encode(dict(**identity, request=fingerprint(obs),
                                                                  action=row.get("action"))):
            raise ValueError("wrong worker observation, identity or journal length")
        return row["action"]
    return simulate(**identity, choose=replay, scores=scores)


@contextmanager
def _journal(path, worker, checking):
    if not worker:
        yield None
        return
    with path.open("rb" if checking else "xb") as file:
        stream = _unpack(file) if checking else file
        yield stream
        end = object()
        if checking and next(stream, end) is not end:
            raise ValueError("extra worker action")


def _run(root, design, scores, command, timeout, checking):
    rows = []
    label = design["worker"]
    with _journal(root/"actions.jsonl", label, checking) as stream:
        for mode in design["modes"]:
            for s in SEEDS:
                for b in BRANCHES:
                    for p in NAMES:
                        rows.append(simulate(s, b, mode, p, Assistant(p).choose, scores))
                    if label:
                        who = dict(seed=s, branch=b, mode=mode, policy=label)
                        row = _worker_episode(who, scores, stream, command, timeout)
                        if label == "reference":
                            from examples.sim_assistant import Assistant as Reference
                            expected = simulate(**who, choose=Reference().choose, scores=scores)
                            if encode(row) != encode(expected):
                                raise ValueError("choices disagree with the standalone example")
                        rows.append(row)
    return rows


def _logs(path, rows, checking):
    if checking:
        with gzip.open(path, "rb") as file:
            for actual, expected in zip(_unpack(file), rows, strict=True):
                if encode(actual) != encode(expected):
                    raise ValueError("different action, state, fee or outcome")
        return
    with path.open("xb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as file:
        for record in rows:
            file.write((encode(record)+"\n").encode("ascii"))


def _paired(rows):
    """Report direct trajectory evidence separately from all-state member diagnostics."""
    seen = {(r["policy"], r["mode"], r["seed"], r["branch"]):r for r in rows}
    reports = []
    for p, mode in sorted({(r["policy"], r["mode"]) for r in rows}):
        changed, switches, tired, same_first = [], [], [], []
        for s in SEEDS:
            left, right = (seen[p, mode, s, b] for b in BRANCHES)
            a, b = left["days"], right["days"]
            if a[0]["actions"] == b[0]["actions"]:
                same_first.append(s)
            if left["totals"]["delivered"] != right["totals"]["delivered"]:
                changed.append(s)
            if a[2]["tired"] != b[2]["tired"]:
                tired.append(s)
            if a[2]["asked"] and b[2]["asked"] and a[2]["reply"] != b[2]["reply"]:
                switches.append(s)
        reports.append(dict(policy=p, mode=mode, day1_same_decisions=same_first,
                            changed_delivery_count=changed, day3_tired_changed=tired,
                            day3_asked_both_reply_changed=switches))
    return reports


def process(folder, *, models=None, command=None, label=None, timeout=30.0, verify=False):
    root = Path(folder)
    if verify:
        if command or label or models:
            raise ValueError("verify accepts an archive only")
        design = check(root)
        label = design["worker"]
    else:
        if bool(label) != bool(command) or command == []:
            raise ValueError("supply --label and --worker together")
        design = plan(models is not None, label)
        root.mkdir(exist_ok=False, parents=True)
        save(root/"plan.json", design)
    tables, usage = {}, {}
    for name in design["tables"]:
        dest = root/"models"/name
        if not verify:
            dest.mkdir(parents=True)
            for f in VOICE_FILES:
                shutil.copyfile(Path(models)/name/f, dest/f)
        tables[name], usage[name] = load(dest, name.split(".")[0], words=name.endswith(".words"))
    rows = _run(root, design, tables, command, timeout, verify)
    if len(rows) != len(design["modes"])*len(SEEDS)*2*(len(NAMES)+int(bool(label))):
        raise ValueError("incomplete pilot")
    names = NAMES.copy()
    if label:
        names[label] = "外部参考助手" if label == "reference" else label
    results = dict(protocol=PROTOCOL, policy_names=names, mode_names={k:LABELS[k] for k in design["modes"]},
                   usage=usage, voices=response_audit(tables), audit=audit(rows),
                   pairs=_paired(rows), stats=summarize(rows))
    _logs(root/"trajectories.jsonl.gz", rows, verify)
    page = render(results, rows).encode("utf8")
    if verify:
        if (encode(results) != encode(json.loads((root/"results.json").read_bytes()))
                or (root/"report.html").read_bytes() != page):
            raise ValueError("different diagnostics, aggregates or page")
    else:
        save(root/"results.json", results)
        (root/"report.html").write_bytes(page)
        save(root/"manifest.json", manifest(root, design))
    return results


def inspect(folder, seed, policy, mode):
    root = Path(folder)
    check(root)
    with gzip.open(root/"trajectories.jsonl.gz", "rb") as fh:
        pair = {r["branch"]:r for r in _unpack(fh)
                if (r["seed"],r["policy"],r["mode"]) == (seed,policy,mode)}
    if set(pair) != set(BRANCHES):
        raise ValueError("unknown household, policy or mode")
    return pair
