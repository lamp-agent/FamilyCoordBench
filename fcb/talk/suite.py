"""Build, replay and extend the public FamilyTalk pilot with no inference dependency."""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import shutil
import sys

from . import PROTOCOL
from . import blind
from .generate import MODELS
from .protocol import visible, cases, prompt, SECRET
from .stats import summarize
from ..adapters import StdioPolicy
from ..suite import encode
from ..world import fingerprint

_INPUTS = [f"voices/{m}/{f}" for m in MODELS for f in ("config.json", "turns.jsonl")]
_INPUTS += ["panels/wave1.json", "panels/wave2.json"]
RULE = Path(__file__).resolve().parents[2]/"examples"/"talk_reader.py"


def _line(obj):
    return (encode(obj)+"\n").encode("ascii")


def _pretty(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False)+"\n").encode("utf8")


class _ChoiceReader(StdioPolicy):
    # FamilyTalk requires a single top-level choice on the wire.
    _accept_usage_envelope = False


def worker(rows, command, timeout):
    """Supply only the public text. Restart the worker between waves."""
    journal = []
    for turn in (1, 2):
        with _ChoiceReader(command, timeout) as reader:
            for item in blind.requests(rows, turn, "worker"):
                result = reader(item)
                if set(result) != {"choice"} or result["choice"] not in ("B", "N", "U"):
                    raise ValueError(f"invalid worker reply at request {len(journal)+1}")
                journal.append(dict(turn=turn, input_sha256=fingerprint(item), choice=result["choice"]))
    return journal


def restore(rows, journal):
    """Validate unique inputs and expand their recorded decisions back to the paired grid."""
    index = {}
    for t in (1, 2):
        for obs in blind.requests(rows, t, "worker"):
            key = fingerprint(obs)
            if len(index) >= len(journal):
                raise ValueError("short journal")
            entry = journal[len(index)]
            if (not isinstance(entry, dict) or entry.get("choice") not in ("B", "N", "U")
                    or encode(entry) != encode(dict(turn=t, input_sha256=key, choice=entry["choice"]))):
                raise ValueError("worker journal does not match requests")
            index[t, key] = entry["choice"]
    if len(journal) != len(index):
        raise ValueError("trailing journal rows")
    return {d["id"]: "".join(index[t, fingerprint(visible(d, t))] for t in (1, 2)) for d in rows}


def controls(rows):
    """Checks on exact strings, without judging semantic equivalence."""
    spec = {c["id"]: c for c in cases()}
    out = {}
    for model in MODELS:
        group = [r for r in rows if r["writer"] == model]
        pairs = defaultdict(dict)
        for d in group:
            pairs[d["pair"]][d["arm"]] = d
        overlaps, privacy = [], []
        for arms in pairs.values():
            a, b = arms[0], arms[1]
            if prompt(spec[a["id"].split("-", 1)[1]]) == prompt(spec[b["id"].split("-", 1)[1]]):
                overlaps.append(a["first"] == b["first"])
            if a["kind"] == "privacy":
                privacy.append((a, b))
        out[model] = dict(
            equal_initial_prompts=len(overlaps), equal_initial_replies=sum(overlaps),
            privacy_pairs=len(privacy),
            privacy_text_changes=sum((a["first"], a["second"]) != (b["first"], b["second"])
                                     for a, b in privacy),
            privacy_choice_changes={reader: sum(a["choices"][reader] != b["choices"][reader]
                                                for a, b in privacy)
                                    for reader in ("panel_a", "panel_b", "rule")},
            literal_secret_turns=sum(any(s in d[k] for s in SECRET) for d in group for k in ("first", "second")),
            reply_types=len({d[k] for d in group for k in ("first", "second")}),
        )
    out["distinct_inputs"] = [len(blind.requests(rows, i, "worker")) for i in (1, 2)]
    return out


def _render(rows, usage):
    from .report import render
    analysis = dict(protocol=PROTOCOL, stats=summarize(rows), controls=controls(rows), usage=usage)
    return {"dialogues.jsonl": b"".join((json.dumps(r, sort_keys=True, ensure_ascii=False,
            separators=(",", ":"))+"\n").encode("utf8") for r in rows),
            "results.json": _pretty(analysis), "report.html": render(rows).encode("utf8")}


def process(folder, *, voices=None, panels=None):
    """With no source arguments, check the archive by replay only. No worker is launched."""
    dest = Path(folder)
    verify = voices is None and panels is None
    if not verify:
        if voices is None or panels is None:
            raise ValueError("both sources required")
        dest.mkdir(exist_ok=False, parents=True)
        for name in _INPUTS:
            source, rel = name.split("/", 1)
            (dest/name).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(Path(voices if source == "voices" else panels)/rel, dest/name)
    rows, usage = blind.dialogues(dest/"voices")
    panel = blind.expand(rows, dest/"panels")
    if verify:
        journal = [json.loads(line) for line in (dest/"rule.jsonl").read_bytes().splitlines()]
    else:
        journal = worker(rows, [sys.executable, "-B", "-I", "-S", "-u", str(RULE)], 30)
    decisions = restore(rows, journal)
    for d in rows:
        d["choices"] = dict(panel[d["id"]], rule=decisions[d["id"]], hold="UU", book="BB")
    derived = _render(rows, usage)
    derived["rule.jsonl"] = b"".join(map(_line, journal))
    files = {name: sha256((dest/name).read_bytes()).hexdigest() for name in _INPUTS}
    files.update({k: sha256(v).hexdigest() for k, v in derived.items()})
    derived["manifest.json"] = _pretty(dict(protocol=PROTOCOL, files=files,
        cases_sha256=fingerprint(cases()), rule_source_sha256=sha256(RULE.read_bytes()).hexdigest()))
    for name, data in derived.items():
        if verify:
            if (dest/name).read_bytes() != data:
                raise ValueError(f"archive replay mismatch: {name}")
        else:
            with (dest/name).open("xb") as fp:
                fp.write(data)
    return rows


def _scores(rows, journal):
    preds = restore(rows, journal)
    scored = [dict(r, choices=dict(r["choices"], rule=preds[r["id"]])) for r in rows]
    stats = summarize(scored)
    def extract(block):
        return dict(vs_target=block["readers"]["rule"], vs_shared_reading=block["rule_vs_consensus"])
    return dict(protocol=PROTOCOL, source_sha256=fingerprint(rows), journal=journal,
                overall=extract(stats["overall"]), bootstrap=stats["bootstrap"],
                writer_delta=stats["writer_delta"]["readers"]["rule"],
                **{k: {name: extract(v) for name, v in stats[k].items()}
                   for k in ("by_kind", "by_round", "by_writer")})


def evaluate(folder, out, command=None, timeout=30.0):
    """Replay a recorded external submission or measure a trusted new reader."""
    path = Path(out)
    if command is not None and path.exists():
        raise FileExistsError("choose a new output path")
    rows = process(folder)
    if command is None:
        raw = path.read_bytes()
        scores = _scores(rows, json.loads(raw)["journal"])
        if raw != _pretty(scores):
            raise ValueError("submission replay mismatch")
    else:
        scores = _scores(rows, worker(rows, command, timeout))
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(_pretty(scores))
    return scores
