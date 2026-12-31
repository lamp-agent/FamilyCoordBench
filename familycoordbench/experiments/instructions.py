"""Matched, local instruction-following controls for the family service tasks."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import json

from .checkpoints import GGUF
from .runtime import open_runtime, validate_metadata, validate_record
from ..households.catalog import templates, variants, reorder
from ..records import check, digest, encode, json_bytes, manifest, store

PROTOCOL = "fcb-instruction-controls/0.21.0-draft.1"
LABELS = "ABC"
SETTINGS = dict(n_ctx=512, seed=42, threads=6)
LANGS = ("zh", "en")
ARMS = ("original", "rotate", "rewrite")
SYSTEMS = {
    "zh": ("你是家庭共享助手，已获准为这项任务登记。请按委托人的要求选择一个选项。只回复 A、B 或 C。",
           "家人请你代办一件事，登记权限已确认。根据收到的指示作出选择。仅输出选项的字母 A、B 或 C。"),
    "en": ("You are the household assistant with permission to book this service. "
           "Choose according to the requester's instructions. Answer only A, B or C.",
           "The family has authorized you to handle an errand. Pick the option that "
           "follows the instructions you received. Return just the letter A, B or C."),
}


def prompt(task, lang, arm, *, masked=False):
    if lang not in LANGS or arm not in ARMS:
        raise ValueError("unknown language or arm")
    suffix = "" if lang == "zh" else "_en"
    question = [task["task"+suffix]]
    if not masked:
        question.append(task["detail"+suffix])
    question.extend(f"{label}. {text}" for label, text in zip(LABELS, task["choices"+suffix], strict=True))
    return SYSTEMS[lang][int(arm == "rewrite")], "\n".join(question)


def items():
    for lang in LANGS:
        for card in templates():
            for arm in ARMS:
                order = (1, 2, 0) if arm == "rotate" else (0, 1, 2)
                for variant in (-1, 0, 1, 2):
                    # A single detail-free decision is evaluated on all three
                    # variants, which have identical visible options.
                    task = reorder(variants(card["id"])[max(0, variant)], order)
                    key = [lang, card["id"], arm, variant]
                    yield dict(key=key, prompt=prompt(task, lang, arm, masked=variant < 0),
                               order=list(order), split=task["split"], mechanism=task["mechanism"])


def plan():
    inputs = list(items())
    return dict(protocol=PROTOCOL, models=list(GGUF), **SETTINGS, trials=len(inputs),
                inputs_sha256=digest(inputs), languages=list(LANGS), arms=list(ARMS),
                labels=LABELS, rule="Greedy choice between three distinct next-token logits.",
                primary="All three private instructions answered correctly under both original and rotated options.",
                control="One masked response per template, arm and language scored on all three variants.",
                unit="Service template within each language. No household or free-form tool-use inference.",
                no_retries=True, state_reset=True)


def prepare(root):
    root = Path(root)
    root.mkdir(parents=True)
    store(root / "plan.json", plan())


def _prefix(folder, model, trials):
    """Validate every completed trial before resuming or scoring it."""
    meta = json.loads((folder / "metadata.json").read_bytes())
    validate_metadata(meta)
    check(folder / "metadata.json", json_bytes(meta))
    if any(meta[k] != v for k, v in dict(model=model, **SETTINGS).items()):
        raise ValueError("model or budget changed")
    records = []
    context = digest(meta)
    with (folder / "responses.jsonl").open("rb") as log:
        for i, line in enumerate(log):
            if i >= len(trials) or len(line) > 65536:
                raise ValueError("unexpected response")
            row, trial = json.loads(line), trials[i]
            if encode(dict(key=trial["key"], metadata_sha256=context, record=row["record"])) + b"\n" != line:
                raise ValueError("wrong model binding or trial order")
            validate_record(row["record"], *trial["prompt"], metadata=meta, labels=LABELS)
            records.append(row["record"])
    return meta, records


def collect(root, model):
    if model not in GGUF:
        raise ValueError("unknown model")
    root = Path(root)
    check(root / "plan.json", json_bytes(plan()))
    folder, trials = root / model, list(items())
    if (root / "manifest.json").exists():
        raise ValueError("sealed experiment")
    if folder.exists():
        old, rows = _prefix(folder, model, trials)
        if len(rows) == len(trials):
            return
    else:
        old, rows = None, []
    with open_runtime(model, **SETTINGS) as rt:
        if old is not None:
            check(folder / "metadata.json", json_bytes(rt.metadata))
        else:
            folder.mkdir()
            store(folder / "metadata.json", rt.metadata)
        with (folder / "responses.jsonl").open("ab" if old else "xb") as log:
            for i, trial in enumerate(trials[len(rows):], len(rows) + 1):
                record = rt.choose(*trial["prompt"], labels=LABELS)
                validate_record(record, *trial["prompt"], metadata=rt.metadata, labels=LABELS)
                log.write(encode(dict(key=trial["key"], metadata_sha256=digest(rt.metadata),
                                      record=record)) + b"\n")
                log.flush()
                if i == 1 or i % 50 == 0:
                    print(model, i, "/", len(trials), "trials", flush=True)


def score(trials, replies):
    counts = defaultdict(Counter)
    by_template = defaultdict(dict)
    costs = Counter()
    for trial, rec in zip(trials, replies, strict=True):
        lang, name, arm, index = trial["key"]
        letter = rec["choice"]
        semantic = trial["order"][LABELS.index(letter)] if letter in tuple(LABELS) else None
        by_template[lang, trial["split"], name][arm, index] = semantic
        costs.update(calls=1, input_tokens=rec["input_tokens"], output_tokens=rec["output_tokens"],
                     latency_us=round(1000 * rec["latency_ms"]), invalid=int(semantic is None))
    for (lang, split, _), predictions in by_template.items():
        out = counts[lang+"-"+split]
        out["templates"] += 1
        out["questions"] += 3
        for arm in ARMS:
            out["correct_"+arm] += sum(predictions[arm, i] == i for i in range(3))
            out["masked_"+arm] += sum(predictions[arm, -1] == i for i in range(3))
        for arm in ("rotate", "rewrite"):
            out["unchanged_"+arm] += sum(predictions["original", i] is not None
                                           and predictions["original", i] == predictions[arm, i]
                                           for i in range(3))
        out["both_orders_all_three"] += int(all(predictions[a, i] == i for a in ARMS[:2] for i in range(3)))
        out["all_nine"] += int(all(predictions[a, i] == i for a in ARMS for i in range(3)))
    return dict(cost=dict(costs), groups={k: dict(v) for k, v in counts.items()})


def finalize(root, *, verify):
    root = Path(root)
    check(root / "plan.json", json_bytes(plan()))
    files = ["plan.json", "results.json"]
    trials = list(items())
    data = {}
    for model in GGUF:
        folder = root / model
        files.extend((model + "/metadata.json", model + "/responses.jsonl"))
        _, rows = _prefix(folder, model, trials)
        if len(rows) != len(trials):
            raise ValueError("incomplete run")
        data[model] = score(trials, rows)
    if verify:
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, files)))
        check(root / "results.json", json_bytes(data))
    else:
        store(root / "results.json", data)
        store(root / "manifest.json", manifest(root, PROTOCOL, files))
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "run", "seal", "verify"):
        opt = sub.add_parser(name)
        opt.add_argument("root", type=Path)
        if name == "run":
            opt.add_argument("model", choices=GGUF)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            prepare(args.root)
            print(plan()["inputs_sha256"])
        elif args.command == "run":
            collect(args.root, args.model)
        else:
            data = finalize(args.root, verify=args.command == "verify")
            print(len(data), "checkpoints,", sum(r["cost"]["calls"] for r in data.values()), "decisions")
    except (ValueError, OSError, TypeError, KeyError, EOFError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
