"""Measure all 192 reviews, with an append-only evidence record for each decision."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .engine import Review
from .gguf import open_model, validate, verify_metadata
from .protocol import MODELS, RULES, grid, plan, screen
from ..suite import encode, save
from ..world import fingerprint


def inputs(obs):
    return RULES + "\n\n" + screen(obs)


def measure(model, destination):
    folder = Path(destination)
    folder.mkdir(exist_ok=False, parents=True)
    trials = grid()
    with open_model(model) as llm:
        save(folder/"config.json", dict(plan_sha256=fingerprint(plan()), config=llm.metadata))
        with (folder/"measurements.jsonl").open("xb") as out:
            for i, cell in enumerate(trials, 1):
                game = Review(cell, model)
                while not game.done:
                    prompt = inputs(game.obs)
                    row = llm.infer(prompt)
                    entry = dict(cell=cell, step=len(game.trace), prompt_sha256=fingerprint(prompt), row=row)
                    out.write((encode(entry)+"\n").encode("ascii"))
                    out.flush()
                    game.apply(row["choice"])
                if i in (1, 2) or i % 8 == 0:
                    print(f"{model} {i}/{len(trials)}", flush=True)


def load(model, folder, retokenize=None):
    folder = Path(folder)
    config = json.loads((folder/"config.json").read_bytes())
    if set(config) != {"config", "plan_sha256"} or config["plan_sha256"] != fingerprint(plan()):
        raise ValueError("different review plan")
    verify_metadata(config["config"], model)
    lines = iter((folder/"measurements.jsonl").read_bytes().splitlines())
    prefix, calls, records = set(), [], []
    for cell in grid():
        game = Review(cell, model)
        while not game.done:
            expected = inputs(game.obs)
            line = next(lines, None)
            if not line:
                raise ValueError("missing model measurement")
            obj = json.loads(line)
            row = validate(obj["row"])
            wanted = dict(cell=cell, step=len(game.trace), prompt_sha256=fingerprint(expected), row=row)
            if line != encode(wanted).encode("ascii"):
                raise ValueError("different model request, step or fields")
            if row["reused_tokens"]:
                prefix.add(row["reused_tokens"])
                if not calls or len(prefix) != 1:
                    raise ValueError("unexpected prefix reuse")
            if retokenize:
                retokenize(expected, row)
            calls.append(row)
            game.apply(row["choice"])
        records.append(game.record())
    if next(lines, None) is not None:
        raise ValueError("extra model measurement")
    usage = {k: sum(r[k] for r in calls) for k in ("input_tokens","output_tokens","reused_tokens")}
    usage.update(calls=len(calls), latency_ms=round(sum(r["latency_ms"] for r in calls), 3),
                 truncated=sum(r["finish_reason"]=="length" for r in calls),
                 invalid=sum(r["choice"]=="invalid" for r in calls))
    return records, usage


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("model", choices=MODELS)
    cli.add_argument("--out", required=True, type=Path)
    args = cli.parse_args()
    measure(args.model, args.out)
