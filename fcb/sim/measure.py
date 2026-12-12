"""Measure FamilySim binary responses locally or verify saved scores offline."""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import time

from ..relay import infer
from ..relay.protocol import MODELS as WEIGHTS
from ..suite import encode
from ..world import fingerprint


MODELS = ("qwen05", "smol17")
_COUNT = 336
_ENV = ("platform", "python", "llama_cpp")
_FIELDS = {"key", "prompt_sha256", "a", "b", "label_ids", "tokens_sha256",
           "input_tokens", "reused_tokens", "latency_ms"}


def probes():
    from .people import probes as build
    return build()


def _grid(model, words=False):
    if model not in MODELS:
        raise ValueError("unknown FamilySim model")
    trials = probes()
    if words:
        from .semantic import word_probes
        trials = word_probes(trials)
    if len(trials) != _COUNT or any(
            not isinstance(p, dict) or any(not isinstance(p.get(k), str) or not p[k].strip()
                                            for k in ("key", "prompt")) for p in trials):
        raise ValueError("expected 336 keyed FamilySim prompts")
    if len({p["key"] for p in trials}) != _COUNT:
        raise ValueError("duplicate FamilySim key")
    return [dict(key=p["key"], prompt=p["prompt"]) for p in trials]


def _config(model, trials, words=False):
    return dict(model=model, metadata=WEIGHTS[model], trials=len(trials),
                prompts_sha256=fingerprint(trials), labels=["Yes", "No"] if words else ["A", "B"], device="cpu",
                threads=4, seed=42, context=512, n_batch=512, add_bos=False, special=True,
                chat="ChatML", quantization="Q4_K_M", scoring="next-token logits",
                prefix="longest exact previous token prefix, always evaluate the last token")


def _tokens(llm, prompt, previous, words=False):
    if words:
        from .semantic import tokenize
        ids, labels = tokenize(llm, prompt)
    else:
        ids, labels = infer.tokenize(llm, prompt)
    # Keep one fresh position even when two different keys have identical text.
    retain = 0
    for left, right in zip(previous, ids[:-1]):
        if left != right:
            break
        retain += 1
    return ids, dict(input_tokens=len(ids), reused_tokens=retain, label_ids=labels,
                     tokens_sha256=fingerprint(ids))


def _validate(row, trial, last_size, labels):
    if (not isinstance(row, dict) or set(row) != _FIELDS or row["key"] != trial["key"]
            or row["prompt_sha256"] != fingerprint(trial["prompt"])):
        raise ValueError("different prompt, key, order or measurement fields")
    ids = row["label_ids"]
    if (not isinstance(ids, list) or len(ids) != 2 or ids[0] == ids[1]
            or any(type(i) is not int or i < 0 for i in ids)
            or labels is not None and ids != labels):
        raise ValueError("invalid A/B label tokens")
    size, reused = row["input_tokens"], row["reused_tokens"]
    digest = row["tokens_sha256"]
    if (type(size) is not int or type(reused) is not int or not 0 <= reused < size < 512
            or reused > last_size or not isinstance(digest, str)
            or not re.fullmatch("[0-9a-f]{64}", digest)):
        raise ValueError("invalid token counts, prefix or digest")
    for key in ("a", "b", "latency_ms"):
        value = row[key]
        if type(value) not in (int, float) or not -math.inf < value < math.inf:
            raise ValueError("invalid logit or latency")
    if row["latency_ms"] < 0:
        raise ValueError("negative latency")


def run(model, destination, *, words=False):
    """Append each attempt once. A completed config seals the stream after clean shutdown."""
    trials = _grid(model, words)
    folder = Path(destination)
    folder.mkdir(exist_ok=False, parents=True)
    config = _config(model, trials, words)
    previous, labels = [], None
    digest = hashlib.sha256()
    llm, lib = infer.load(model, threads=4)
    with closing(llm), (folder / "scores.jsonl").open("xb") as stream:
        config.update(platform=platform.system(), python=platform.python_version(),
                      llama_cpp=lib.__version__)
        for i, trial in enumerate(trials, 1):
            ids, tokens = _tokens(llm, trial["prompt"], previous, words)
            start = time.perf_counter()
            a, b = infer.measure(llm, lib, ids, tokens["label_ids"], retain=tokens["reused_tokens"])
            latency = round(1000 * (time.perf_counter() - start), 3)
            row = dict(key=trial["key"], prompt_sha256=fingerprint(trial["prompt"]),
                       a=a, b=b, latency_ms=latency, **tokens)
            _validate(row, trial, len(previous), labels)
            line = (encode(row) + "\n").encode("ascii")
            stream.write(line)
            stream.flush()
            digest.update(line)
            previous, labels = ids, row["label_ids"]
            if i == 1 or i % 24 == 0:
                print(f"{model} {i}/{len(trials)}", flush=True)
    config["scores_sha256"] = digest.hexdigest()
    with (folder / "config.json").open("xb") as out:
        out.write((encode(config) + "\n").encode("ascii"))


def load(folder, model, *, retokenize=False, words=False):
    """Read one model directory. The default never loads a tokenizer or model."""
    folder = Path(folder)
    trials = _grid(model, words)
    config_bytes = (folder / "config.json").read_bytes()
    config = json.loads(config_bytes)
    if not isinstance(config, dict) or any(
            not isinstance(config.get(k), str) or not config[k].strip() for k in _ENV):
        raise ValueError("missing measurement environment")
    data = (folder / "scores.jsonl").read_bytes()
    expected = _config(model, trials, words)
    expected.update({k: config[k] for k in _ENV}, scores_sha256=hashlib.sha256(data).hexdigest())
    if config_bytes != (encode(expected) + "\n").encode("ascii"):
        raise ValueError("different model, settings, prompts or score checksum")
    lines = data.split(b"\n")
    if len(lines) != len(trials) + 1 or lines[-1]:
        raise ValueError("incomplete or extra FamilySim measurements")
    rows, labels, last_size = [], None, 0
    for trial, line in zip(trials, lines[:-1], strict=True):
        row = json.loads(line)
        _validate(row, trial, last_size, labels)
        if encode(row).encode("ascii") != line:
            raise ValueError("noncanonical score row")
        rows.append(row)
        labels, last_size = row["label_ids"], row["input_tokens"]

    if retokenize:
        llm, _ = infer.load(model, threads=4)
        previous = []
        with closing(llm):
            for i, (trial, row) in enumerate(zip(trials, rows, strict=True), 1):
                previous, tokens = _tokens(llm, trial["prompt"], previous, words)
                if any(row[k] != v for k, v in tokens.items()):
                    raise ValueError(f"tokenization or prefix mismatch at row {i}")
    scores = {r["key"]: (r["a"], r["b"]) for r in rows}
    usage = dict(calls=len(rows), input_tokens=sum(r["input_tokens"] for r in rows),
                 reused_tokens=sum(r["reused_tokens"] for r in rows), label_ids=labels,
                 latency_ms=round(math.fsum(r["latency_ms"] for r in rows), 3))
    return scores, usage


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("model", nargs="?", choices=MODELS, help="model to measure")
    cli.add_argument("--model", dest="verify_model", choices=MODELS, help="model to verify")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="new model directory")
    mode.add_argument("--verify", type=Path, help="existing model directory")
    cli.add_argument("--retokenize", action="store_true", help="verify with the local GGUF tokenizer")
    cli.add_argument("--words", action="store_true", help="supplementary Yes/No study")
    args = cli.parse_args(argv)
    if args.out:
        if not args.model or args.verify_model or args.retokenize:
            cli.error("use MODEL --out NEW_DIRECTORY to measure")
    elif not args.verify_model or args.model:
        cli.error("use --verify DIRECTORY --model MODEL to verify")
    try:
        if args.out:
            run(args.model, args.out, words=args.words)
        else:
            _, usage = load(args.verify, args.verify_model, retokenize=args.retokenize, words=args.words)
            print(encode(usage))
    except (ValueError, OSError, ImportError, RuntimeError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
