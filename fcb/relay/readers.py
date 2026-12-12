"""Validate immutable prompt grids and derive the readers used by the simulator."""
from __future__ import annotations
from collections import defaultdict
from itertools import combinations
import json
import math
from pathlib import Path
import re

from . import KINDS, ORDERS
from .agent import keyword
from .metrics import balanced_prediction, language, paired_language, predict
from .protocol import MODELS, probes, specification, voices
from ..suite import encode
from ..world import fingerprint


# Post-run checksums of tokenizer *inputs only*, excluding scores and timings.
# tokencheck can independently regenerate the fields from the pinned weights.
QWEN_INPUT = "4da4f735c3de28d293a4ae734e06a96bdc0a13a284d859100bff432e1d7eab08"
TOKEN_GRIDS = {
    "qwen05": QWEN_INPUT,
    "qwen3b": QWEN_INPUT,
    "smol17": "f79e72ec7ddc8934f8b4f3c7512b716318780832904bc2a029fb67730454cb62",
}


def require_grid(name, rows):
    fields = ("key", "tokens_sha256", "label_ids", "input_tokens", "reused_tokens")
    if fingerprint([[r[k] for k in fields] for r in rows]) != TOKEN_GRIDS[name]:
        raise ValueError("different token grid, label IDs or prefix reuse")


def load_scores(root, name):
    folder = Path(root)/name
    config = json.loads((folder/"config.json").read_bytes())
    if config.get("model") != name or config.get("metadata") != MODELS[name]:
        raise ValueError(f"unexpected model metadata for {name}")
    if encode(config.get("spec")) != encode(specification()):
        raise ValueError("different language grid")
    if (config.get("threads") != 4 or config.get("device") != "cpu" or config.get("seed") != 42
            or config.get("add_bos") is not False):
        raise ValueError("different run settings")
    trials = probes()
    raw = (folder/"scores.jsonl").read_bytes().splitlines()
    if len(raw) != len(trials):
        raise ValueError(f"incomplete or extra inference records in {name}")
    rows, labels, counts = [], None, []
    hashes = set()
    for q, line in zip(trials, raw):
        row = json.loads(line)
        if (set(row) != {"key", "a", "b", "label_ids", "input_tokens", "reused_tokens",
                        "latency_ms", "tokens_sha256"} or row["key"] != q["key"]):
            raise ValueError("wrong prompt, order or score fields")
        if encode(row).encode("ascii") != line:
            raise ValueError("expected canonical JSONL")
        digest = row["tokens_sha256"]
        if not re.fullmatch("[0-9a-f]{64}", digest) or digest in hashes:
            raise ValueError("duplicate or malformed token digest")
        hashes.add(digest)
        ids = row["label_ids"]
        if (not isinstance(ids, list) or len(ids) != 2 or ids[0] == ids[1]
                or any(type(i) is not int or i < 0 for i in ids) or (labels is not None and labels != ids)):
            raise ValueError("inconsistent label tokens")
        labels = ids
        size, reused = row["input_tokens"], row["reused_tokens"]
        ms = row["latency_ms"]
        if not (type(size) is type(reused) is int and 0 <= reused < size < 512
                and type(ms) in (int, float) and math.isfinite(ms) and ms >= 0):
            raise ValueError("invalid token or time measurement")
        if not rows or (q["kind"], q["order"]) != (rows[-1]["kind"], rows[-1]["order"]):
            if reused:
                raise ValueError("prefix cannot span prompt blocks")
        predict(row["a"], row["b"], q["order"])
        rows.append(dict(q, **row))
        counts.append(ms)
    require_grid(name, rows)
    usage = dict(trials=len(rows), input_tokens=sum(r["input_tokens"] for r in rows),
                 reused_tokens=sum(r["reused_tokens"] for r in rows),
                 decisions=len(rows), latency_ms=math.fsum(counts), label_ids=labels)
    return rows, usage


def decisions(rows):
    pairs = defaultdict(dict)
    for row in rows:
        pair = pairs[(row["kind"], row["text"])]
        if row["order"] in pair:
            raise ValueError("duplicate mapping")
        pair[row["order"]] = row["a"], row["b"]
    results = {}
    for key, values in pairs.items():
        if set(values) != set(ORDERS):
            raise ValueError("missing label mapping")
        results[key] = {o: predict(*values[o], o) for o in ORDERS}
        results[key]["balanced"] = balanced_prediction(*values["AB"], *values["BA"])
    return results


def voice_keys(voice):
    return [(kind, voice[kind][p]) for kind in KINDS for p in ("yes", "no")]


def experiment(root):
    rows, by_model, models = {}, {}, []
    for name, info in MODELS.items():
        rows[name], usage = load_scores(root, name)
        by_model[name] = decisions(rows[name])
        models.append(dict(id=name, name=info["name"], language=language(rows[name]), usage=usage))
    comparisons = [{"a": a, "b": b, **paired_language(rows[a], rows[b])}
                   for a, b in combinations(MODELS, 2)]
    examples, gold = [], {}
    for v in voices():
        for kind, text in voice_keys(v):
            key = kind, text
            gold[key] = text == v[kind]["yes"]
            examples.append(dict(kind=kind, voice=v["id"], text=text, gold=gold[key],
                                 predictions={name: table[key] for name, table in by_model.items()}))
    readers = {"oracle": gold, "decline": dict.fromkeys(gold, False),
               "keyword": {key: keyword(*key) for key in gold}}
    for name, table in by_model.items():
        for method in ("balanced", *ORDERS):
            readers[name+"."+method] = {k: table[k][method] for k in gold}
        for kind in KINDS:
            readers[name+".fix_"+kind] = {k: gold[k] if k[0] == kind else table[k]["balanced"]
                                          for k in gold}
    return readers, models, comparisons, examples
