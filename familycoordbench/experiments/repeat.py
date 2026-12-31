"""Check the early CPU logs and compare them with the metadata-bound repeat."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

from ..records import check, encode, json_bytes, manifest, store
from .instructions import LABELS, SETTINGS, _prefix, items, plan
from .runtime import validate_metadata, validate_record

MODELS = ("smol360", "qwen2_05", "qwen05")
PROTOCOL = "fcb-cpu-repeat/0.21.0-draft.1"


def binding(parent):
    return dict(
        protocol=PROTOCOL,
        trials_sha256=plan()["inputs_sha256"],
        design="Earlier unbound logs compared to repeat calls with model metadata on every row",
        pilots=manifest(
            parent,
            PROTOCOL,
            [f"{m}/{name}" for m in MODELS for name in ("metadata.json", "responses.jsonl")],
        )["sha256"],
    )


def _read_pilot(before, model, trials):
    folder = before / model
    path = folder / "metadata.json"
    meta = json.loads(path.read_bytes())
    validate_metadata(meta)
    check(path, json_bytes(meta))
    if any(meta[k] != v for k, v in dict(model=model, **SETTINGS).items()):
        raise ValueError("wrong pilot model or budget")
    rows = []
    with (folder / "responses.jsonl").open("rb") as data:
        for trial, line in zip(trials, data, strict=True):
            pilot = json.loads(line)["record"]
            if encode(dict(key=trial["key"], record=pilot)) + b"\n" != line:
                raise ValueError("pilot key mismatch")
            validate_record(pilot, *trial["prompt"], metadata=meta, labels=LABELS)
            rows.append(pilot)
    return meta, rows


def verify_pilot(before):
    """The pilot has file-level identity only, so keep it separate from the main study."""
    before = Path(before)
    check(before / "binding.json", json_bytes(binding(before)))
    trials = list(items())
    return {m: len(_read_pilot(before, m, trials)[1]) for m in MODELS}


def process(before, after, *, verify):
    before, after = Path(before), Path(after)
    original = binding(before)
    check(before / "binding.json", json_bytes(original))
    check(after / "plan.json", json_bytes(plan()))
    trials = list(items())
    out = {}
    for model in MODELS:
        new_meta, responses = _prefix(after / model, model, trials)
        meta, pilots = _read_pilot(before, model, trials)
        if encode(meta) != encode(new_meta):
            raise ValueError("pilot and repeat settings differ")
        counts = Counter()
        gap = 0
        for pilot, repeat in zip(pilots, responses, strict=True):
            counts.update(
                trials=1,
                identical_tokenization=int(
                    pilot["tokens_sha256"] == repeat["tokens_sha256"]
                    and pilot["label_ids"] == repeat["label_ids"]
                    and pilot["input_tokens"] == repeat["input_tokens"]
                ),
                same_choice=int(pilot["choice"] == repeat["choice"]),
                same_logits=int(pilot["logits"] == repeat["logits"]),
                pilot_input=pilot["input_tokens"],
                pilot_latency_us=round(1000 * pilot["latency_ms"]),
            )
            gap = max(gap, *(abs(pilot["logits"][k] - repeat["logits"][k]) for k in LABELS))
        out[model] = dict(counts, max_abs_logit_change=gap)
    files = ["binding.json", "results.json", *original["pilots"]]
    if verify:
        check(before / "manifest.json", json_bytes(manifest(before, PROTOCOL, files)))
        check(before / "results.json", json_bytes(out))
    else:
        store(before / "results.json", out)
        store(before / "manifest.json", manifest(before, PROTOCOL, files))
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=("pilot", "seal", "verify"))
    p.add_argument("pilot", type=Path)
    p.add_argument("repeat", type=Path, nargs="?")
    args = p.parse_args(argv)
    try:
        if args.command == "pilot":
            if args.repeat is not None:
                p.error("pilot takes one directory")
            print(verify_pilot(args.pilot))
        elif args.repeat is None:
            p.error("seal and verify need both the pilot and repeat directories")
        else:
            print(process(args.pilot, args.repeat, verify=args.command == "verify"))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
