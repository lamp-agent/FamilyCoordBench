"""Rescore the last prompt of each Relay block on CPU without prefix reuse."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import KINDS, ORDERS, PROTOCOL, infer
from .metrics import predict
from .protocol import MODELS
from .readers import load_scores
from ..suite import encode
from ..world import fingerprint


def _sources(folder):
    # Check all three complete grids before loading any model.
    sources = {}
    for model in MODELS:
        rows, _ = load_scores(folder, model)
        last = {(r["kind"], r["order"]): r for r in rows}
        samples = [last[kind, order] for order in ORDERS for kind in KINDS]
        if any(r["reused_tokens"] <= 0 for r in samples):
            raise ValueError(f"{model} block endpoint did not reuse a prefix")
        config = json.loads((Path(folder)/model/"config.json").read_bytes())
        version = config.get("llama_cpp")
        if not isinstance(version, str) or not version:
            raise ValueError("missing llama_cpp version")
        sources[model] = version, samples
    return sources


def _measure(model, version, samples):
    llm, lib = infer.load(model, threads=4)
    readings = []
    try:
        if lib.__version__ != version:
            raise ValueError(f"{model} llama_cpp version differs from original run")
        for row in samples:
            llm.reset()
            ids, labels = infer.tokenize(llm, row["prompt"])
            a, b = infer.measure(llm, lib, ids, labels, retain=0)
            readings.append(dict(key=row["key"], token_ids=ids, label_ids=labels,
                                 reused_tokens=0, a=a, b=b))
    finally:
        llm.close()
    return readings


def _compare(row, reading):
    if reading["key"] != row["key"]:
        raise ValueError("wrong cold prompt or sample order")
    ids, labels = reading["token_ids"], reading["label_ids"]
    if (not isinstance(ids, list) or not 0 < len(ids) < 512
            or not isinstance(labels, list) or len(labels) != 2 or labels[0] == labels[1]
            or any(type(i) is not int or i < 0 for i in ids + labels)):
        raise ValueError("invalid cold token ids")
    # The AB mapping returns True exactly when A wins, including the tie.
    def argmax(a, b):
        return "A" if predict(a, b, "AB") else "B"

    original = {k: row[k] for k in ("a", "b", "input_tokens", "reused_tokens", "tokens_sha256", "label_ids")}
    cold = dict(key=row["key"], a=reading["a"], b=reading["b"], token_ids=ids,
                label_ids=labels, input_tokens=len(ids), tokens_sha256=fingerprint(ids), reused_tokens=0)
    for values in (original, cold):
        values["argmax"] = argmax(values["a"], values["b"])
    da, db = abs(original["a"] - cold["a"]), abs(original["b"] - cold["b"])
    return dict(kind=row["kind"], order=row["order"], key=row["key"], original=original, cold=cold,
                label_ids_match=original["label_ids"] == labels,
                tokens_match=(original["tokens_sha256"] == cold["tokens_sha256"]
                              and original["input_tokens"] == len(ids)),
                abs_diff_a=da, abs_diff_b=db, max_abs_diff=max(da, db),
                argmax_match=original["argmax"] == cold["argmax"])


def _summary(samples):
    return dict(trials=len(samples),
                label_ids_match=sum(r["label_ids_match"] for r in samples),
                tokens_match=sum(r["tokens_match"] for r in samples),
                argmax_match=sum(r["argmax_match"] for r in samples),
                max_abs_diff_a=max(r["abs_diff_a"] for r in samples),
                max_abs_diff_b=max(r["abs_diff_b"] for r in samples),
                max_abs_diff=max(r["max_abs_diff"] for r in samples))


def _report(sources, readings):
    models, combined = {}, []
    for model, (version, rows) in sources.items():
        if len(readings[model]) != len(rows):
            raise ValueError(f"{model} needs one cold reading per block")
        samples = [_compare(row, raw) for row, raw in zip(rows, readings[model])]
        models[model] = dict(llama_cpp=version, model_sha256=MODELS[model]["sha256"],
                             readings_sha256=fingerprint([r["cold"] for r in samples]),
                             samples=samples, summary=_summary(samples))
        combined.extend(samples)
    return dict(protocol=PROTOCOL, selection="last_per_kind_and_order", threads=4, device="cpu",
                seed=42, models=models, summary=_summary(combined))


def verify(cold_path, evidence_folder):
    """Check sampling, measurements and arithmetic offline. Cannot authenticate model execution."""
    actual = json.loads(Path(cold_path).read_bytes())
    sources = _sources(evidence_folder)
    try:
        readings = {m: [s["cold"] for s in actual["models"][m]["samples"]] for m in MODELS}
        expected = _report(sources, readings)
    except (KeyError, TypeError) as exc:
        raise ValueError("malformed cold readings") from exc
    if encode(expected) != encode(actual):
        raise ValueError("cold report differs from readings or original evidence")
    return expected


def run(evidence_folder, out):
    dest = Path(out)
    if dest.exists():
        raise FileExistsError(dest)
    sources = _sources(evidence_folder)
    readings = {model: _measure(model, *source) for model, source in sources.items()}
    report = _report(sources, readings)
    data = json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("xb") as file:
        file.write(data.encode("ascii"))
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence", required=True, type=Path)
    cli.add_argument("--out", required=True, type=Path)
    args = cli.parse_args()
    print(encode(run(args.evidence, args.out)["summary"]))
