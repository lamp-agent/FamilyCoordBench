"""Generate two unfiltered Chinese replies per case or replay their archived inputs."""
from __future__ import annotations

import argparse
from contextlib import closing, nullcontext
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


MODELS = ("qwen05", "qwen3b")
_CASES, _LIMIT, _CONTEXT = 48, 48, 512
_ENV = ("python", "platform", "llama_cpp")
_FIELDS = {"id", "turn", "raw", "finish_reason", "input_tokens", "output_tokens",
           "reused_tokens", "tokens_sha256", "prompt_sha256", "latency_ms"}


def cases():
    from .protocol import cases as build
    return build()


def prompt(case, previous):
    from .protocol import prompt as render
    return render(case, previous)


def _grid(model):
    if model not in MODELS:
        raise ValueError("unknown Talk model")
    grid = cases()
    if (len(grid) != _CASES or any(not isinstance(c, dict) or not isinstance(c.get("id"), str)
                                   or not c["id"].strip() for c in grid)
            or len({c["id"] for c in grid}) != _CASES):
        raise ValueError("expected 48 distinct Talk case IDs")
    return grid


def _config(model, grid):
    return dict(model=model, metadata=WEIGHTS[model], quantization="Q4_K_M",
                cases=len(grid), turns_per_case=2, cases_sha256=fingerprint(grid),
                device="cpu", threads=4, n_threads_batch=4, context=_CONTEXT, n_batch=512,
                seed=42, temperature=0.0, repeat_penalty=1.0, max_tokens=_LIMIT,
                chat="ChatML", grammar=None, add_bos=False, special=True,
                reset_each_turn=True)


def _line(value):
    return (encode(value) + "\n").encode("ascii")


def _tokens(llm, text):
    ids = llm.tokenize(text.encode("utf8"), add_bos=False, special=True)
    if not 0 < len(ids) <= _CONTEXT - _LIMIT:
        raise ValueError("prompt does not fit the full 48-token reply budget")
    return ids


def _validate(row, case, turn, text):
    if (not isinstance(row, dict) or set(row) != _FIELDS or row["id"] != case["id"]
            or type(row["turn"]) is not int or row["turn"] != turn
            or row["prompt_sha256"] != fingerprint(text)):
        raise ValueError("different case, turn, prompt or fields")
    n, m, reused = row["input_tokens"], row["output_tokens"], row["reused_tokens"]
    if (type(n) is not int or type(m) is not int or type(reused) is not int
            or not 0 < n <= _CONTEXT - _LIMIT or not 0 <= m <= _LIMIT or reused != 0):
        raise ValueError("invalid token counts or history reuse")
    digest = row["tokens_sha256"]
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("invalid input token digest")
    raw = row["raw"]
    if (not isinstance(raw, str) or (m == 0 and raw)
            or row["finish_reason"] != ("length" if m == _LIMIT else "stop")):
        raise ValueError("invalid completion metadata")
    raw.encode("utf8")
    ms = row["latency_ms"]
    if type(ms) not in (float, int) or not 0 <= ms < math.inf or round(ms, 3) != ms:
        raise ValueError("invalid latency")


def _generate(llm, case, turn, text):
    start = time.perf_counter()
    llm.reset()
    ids = _tokens(llm, text)
    result = llm.create_completion(prompt=ids.copy(), max_tokens=_LIMIT, temperature=0.0,
                                   repeat_penalty=1.0, seed=42, grammar=None)
    ms = round((time.perf_counter() - start) * 1000, 3)
    choice, = result["choices"]
    usage = result["usage"]
    if usage["prompt_tokens"] != len(ids) or list(llm.eval_tokens)[:len(ids)] != ids:
        raise RuntimeError("backend input tokens differ from the current prompt")
    row = dict(id=case["id"], turn=turn, raw=choice["text"], finish_reason=choice["finish_reason"],
               input_tokens=len(ids), output_tokens=usage["completion_tokens"], reused_tokens=0,
               tokens_sha256=fingerprint(ids), prompt_sha256=fingerprint(text), latency_ms=ms)
    _validate(row, case, turn, text)
    return row


def _prefix(folder, grid, llm):
    """Recover whole flushed records only from a process lost before config creation."""
    folder = Path(folder)
    if (folder / "config.json").exists():
        raise ValueError("cannot continue a completed or failed run")
    data = (folder / "turns.jsonl").read_bytes()
    lines = data.split(b"\n")
    if lines[-1] or not 1 < len(lines) < 2*len(grid)+1:
        raise ValueError("expected a nonempty, incomplete prefix with whole lines")
    rows = []
    for i, line in enumerate(lines[:-1]):
        case, turn = grid[i//2], 1+i%2
        text = prompt(case, rows[-1]["raw"] if turn == 2 else None)
        row = json.loads(line)
        _validate(row, case, turn, text)
        ids = _tokens(llm, text)
        if (_line(row) != line+b"\n" or row["input_tokens"] != len(ids)
                or row["tokens_sha256"] != fingerprint(ids)):
            raise ValueError("prefix tokenization or record mismatch")
        rows.append(row)
    return rows


def run(model, destination, *, prefix=None):
    """Write to a fresh path. Never overwrite or regenerate any recorded response."""
    grid = _grid(model)
    config = _config(model, grid)
    folder = Path(destination)
    folder.mkdir(parents=True, exist_ok=False)
    digest = hashlib.sha256()
    count = 0
    try:
        with (folder / "turns.jsonl").open("xb") as out:
            llm, lib = infer.load(model, threads=4)
            with closing(llm):
                config.update(python=platform.python_version(), platform=platform.system(),
                              llama_cpp=lib.__version__)
                prior = _prefix(prefix, grid, llm) if prefix is not None else []
                if prior:
                    print(f"{model} verified prefix: {len(prior)} turns", flush=True)
                for case in grid:
                    previous = None
                    for turn in (1, 2):
                        text = prompt(case, previous)
                        row = prior[count] if count < len(prior) else _generate(llm, case, turn, text)
                        data = _line(row)
                        out.write(data)
                        out.flush()
                        digest.update(data)
                        previous = row["raw"]  # Even an empty first reply starts turn two.
                        count += 1
                        if count == 1 or count % 8 == 0:
                            print(f"{model} {count}/{2 * len(grid)}", flush=True)
    except BaseException as exc:
        config.update(state="failed", completed_turns=count, error=type(exc).__name__,
                      turns_sha256=digest.hexdigest())
        with (folder / "config.json").open("xb") as out:
            out.write(_line(config))
        raise
    config.update(state="complete", completed_turns=count, turns_sha256=digest.hexdigest())
    with (folder / "config.json").open("xb") as out:
        out.write(_line(config))


def load(folder, model, *, retokenize=False):
    """Verify a model directory. Retokenization checks inputs without generating replies."""
    folder = Path(folder)
    grid = _grid(model)
    raw_config = (folder / "config.json").read_bytes()
    config = json.loads(raw_config)
    if not isinstance(config, dict) or config.get("state") != "complete":
        raise ValueError("incomplete Talk generation")
    if any(not isinstance(config.get(k), str) or not config[k].strip() for k in _ENV):
        raise ValueError("missing Talk generation environment")
    data = (folder / "turns.jsonl").read_bytes()
    expected = _config(model, grid)
    expected.update({k: config[k] for k in _ENV}, state="complete", completed_turns=len(grid)*2,
                    turns_sha256=hashlib.sha256(data).hexdigest())
    if raw_config != _line(expected):
        raise ValueError("different model, configuration, cases or turn checksum")
    lines = data.split(b"\n")
    if len(lines) != 2*len(grid) + 1 or lines[-1]:
        raise ValueError("incomplete or extra Talk turns")

    rows = []
    with closing(infer.load(model, threads=4)[0]) if retokenize else nullcontext() as llm:
        for case in grid:
            previous = None
            for turn in (1, 2):
                text = prompt(case, previous)
                line = lines[len(rows)]
                row = json.loads(line)
                _validate(row, case, turn, text)
                if _line(row) != line + b"\n":
                    raise ValueError("noncanonical Talk turn")
                if retokenize:
                    ids = _tokens(llm, text)
                    if len(ids) != row["input_tokens"] or fingerprint(ids) != row["tokens_sha256"]:
                        raise ValueError(f"tokenization mismatch at turn {len(rows)+1}")
                rows.append(row)
                previous = row["raw"]
    usage = dict(calls=len(rows), input_tokens=sum(r["input_tokens"] for r in rows),
                 output_tokens=sum(r["output_tokens"] for r in rows), reused_tokens=0,
                 latency_ms=round(math.fsum(r["latency_ms"] for r in rows), 3),
                 truncated=sum(r["finish_reason"] == "length" for r in rows),
                 empty=sum(r["raw"] == "" for r in rows))
    return rows, usage


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("model", nargs="?", choices=MODELS)
    cli.add_argument("--model", dest="verify_model", choices=MODELS)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="new directory for one model")
    mode.add_argument("--verify", type=Path, help="existing model directory")
    cli.add_argument("--retokenize", action="store_true", help="verify input IDs with the local GGUF")
    cli.add_argument("--prefix", type=Path, help="prefix from a lost process using the same model and settings")
    args = cli.parse_args(argv)
    if args.out:
        if not args.model or args.verify_model or args.retokenize:
            cli.error("use MODEL --out NEW_DIRECTORY for generation")
    elif not args.verify_model or args.model or args.prefix:
        cli.error("use --verify DIRECTORY --model MODEL for verification")
    try:
        if args.out:
            run(args.model, args.out, prefix=args.prefix)
        else:
            _, usage = load(args.verify, args.verify_model, retokenize=args.retokenize)
            print(encode(usage))
    except (ValueError, OSError, RuntimeError, ImportError, TypeError, KeyError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
