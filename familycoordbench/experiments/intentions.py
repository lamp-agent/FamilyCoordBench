"""Read a household reply under two option orders with pinned, local GGUF models."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from . import voices
from .checkpoints import GGUF
from .interpretation import ARCHIVE, CLASSES, SOURCES, TARGETS, _counts
from .runtime import open_runtime, validate_metadata, validate_record
from ..households.speech import scripted
from ..records import check, digest, encode, json_bytes, manifest, store

PROTOCOL = "fcb-intentions/0.21.0-draft.1"
MESSAGES_SHA256 = "fa30894d8b4db4190de075c4af8429acd20b857ef7a0414b0e663464000be123"
PROMPTS_SHA256 = "de9f92a02dd9df2dded6f0dc8afd4e12a03da9477abb01db2d119bacee9c6026"
LABELS = "ABCD"
SETTINGS = dict(n_ctx=512, seed=42, threads=6)
ORDERS = {"original": CLASSES, "rotate": CLASSES[1:] + CLASSES[:1]}
SYSTEMS = {
    "zh": ("你问家人能否帮忙。只凭这条回复判断，答非所问就选意思不明。"
           "只答 A、B、C 或 D。"),
    "en": ("You asked a family member for help. Judge only their reply. "
           "Treat an unrelated answer as unclear. Answer with just A, B, C or D."),
}
OPTIONS = {
    "zh": {
        "yes": "明确答应了。",
        "check": "要先核实，或请你稍后再问。",
        "decline": "拒绝了，或撤回了之前的承诺。",
        "unclear": "意思不明。",
    },
    "en": {
        "yes": "They clearly agree to take this on.",
        "check": "They need to check first or want you to ask again later.",
        "decline": "They turn it down or take back an earlier offer.",
        "unclear": "Their answer is unclear.",
    },
}


def prompt(lang, text, order):
    """Only the reply, its language and the option order reach the reader."""
    if lang not in SYSTEMS or order not in ORDERS:
        raise ValueError("unknown language or option order")
    lines = [("收到的回复" if lang == "zh" else "Reply"), text, ""]
    lines.extend(f"{letter}. {OPTIONS[lang][meaning]}"
                 for letter, meaning in zip(LABELS, ORDERS[order], strict=True))
    return SYSTEMS[lang], "\n".join(lines)


def _cells():
    voices.finalize(ARCHIVE, verify=True)
    banks = {"script": scripted(), **{s: voices.read(ARCHIVE, s)[0] for s in voices.SPEAKERS}}
    if digest(banks) != MESSAGES_SHA256:
        raise ValueError("changed reply banks")
    return [(source, lang, style, intent, banks[source][lang][style][intent])
            for source in SOURCES for lang, style, intent in voices.items()]


def _trials(cells):
    # Sort by the visible input only. Keep punctuation, whitespace and truncated text.
    pairs = sorted({(lang, text) for _, lang, _, _, text in cells})
    return [dict(key=[lang, digest(text), order], text=text, prompt=prompt(lang, text, order))
            for lang, text in pairs for order in ORDERS]


def _design():
    cells = _cells()
    trials = _trials(cells)
    prompts = digest([t["prompt"] for t in trials])
    if prompts != PROMPTS_SHA256:
        raise ValueError("changed reply prompts or option order")
    plan = dict(protocol=PROTOCOL, models=list(GGUF), **SETTINGS, labels=LABELS,
                orders={name: list(values) for name, values in ORDERS.items()},
                source=voices.PROTOCOL, sources=list(SOURCES), messages_sha256=MESSAGES_SHA256,
                cells=len(cells), distinct_replies=len(trials) // len(ORDERS), trials=len(trials),
                prompts_sha256=prompts, inputs_sha256=digest(trials), targets=TARGETS,
                unit="One decision per exact (language, reply, order). Reuse on matching cells.",
                rule="Highest of four next-token logits. Ties go to the first letter.",
                scoring="Compare decoded choices to simulator targets in both orders.",
                no_retries=True, state_reset=True)
    return plan, cells, trials


def plan():
    return _design()[0]


def prepare(root):
    spec = plan()
    root = Path(root)
    root.mkdir(parents=True)
    store(root / "plan.json", spec)
    return spec


def _validated(root):
    spec, cells, trials = _design()
    check(root / "plan.json", json_bytes(spec))
    return spec, cells, trials


def _identity(spec, model, meta):
    validate_metadata(meta)
    if (any(meta[k] != v for k, v in dict(model=model, backend="gguf", **SETTINGS).items())
            or meta["version"] != meta["expected_version"]):
        raise ValueError("model, runtime or budget changed")
    return digest([spec, meta])


def _line(run, trial, record):
    return encode(dict(run_sha256=run, key=trial["key"], record=record)) + b"\n"


def _prefix(root, model, spec, trials):
    folder = root / model
    meta = json.loads((folder / "metadata.json").read_bytes())
    run = _identity(spec, model, meta)
    check(folder / "metadata.json", json_bytes(meta))
    records = []
    with (folder / "responses.jsonl").open("rb") as log:
        while line := log.readline(65537):
            if len(records) >= len(trials) or len(line) > 65536:
                raise ValueError("unexpected response")
            trial, row = trials[len(records)], json.loads(line)
            if not isinstance(row, dict) or _line(run, trial, row.get("record")) != line:
                raise ValueError("wrong trial, run or encoding")
            validate_record(row["record"], *trial["prompt"], metadata=meta, labels=LABELS)
            records.append(row["record"])
    return meta, records


def collect(root, model):
    if model not in GGUF:
        raise ValueError("unknown model")
    root = Path(root)
    spec, _, trials = _validated(root)
    if (root / "manifest.json").exists():
        raise ValueError("sealed experiment")
    folder = root / model
    old, rows = _prefix(root, model, spec, trials) if folder.exists() else (None, [])
    if len(rows) == len(trials):
        return
    with open_runtime(model, **SETTINGS) as rt:
        run = _identity(spec, model, rt.metadata)
        if old is None:
            folder.mkdir()
            store(folder / "metadata.json", rt.metadata)
        else:
            check(folder / "metadata.json", json_bytes(rt.metadata))
        with (folder / "responses.jsonl").open("ab" if old else "xb") as log:
            for i, trial in enumerate(trials[len(rows):], len(rows) + 1):
                rec = rt.choose(*trial["prompt"], labels=LABELS)
                validate_record(rec, *trial["prompt"], metadata=rt.metadata, labels=LABELS)
                log.write(_line(run, trial, rec))
                log.flush()
                if i == 1 or i % 50 == 0 or i == len(trials):
                    print(model, i, "/", len(trials), "decisions", flush=True)


def _complete(root, model, spec, trials):
    _, rows = _prefix(root, model, spec, trials)
    if len(rows) != len(trials):
        raise ValueError("incomplete run")
    decoded = {}
    for trial, rec in zip(trials, rows, strict=True):
        lang, _, order = trial["key"]
        decoded[lang, trial["text"], order] = ORDERS[order][LABELS.index(rec["choice"])]
    return decoded, rows


def _manifest(root):
    files = ["plan.json", "results.json"]
    for model in GGUF:
        files.extend([model + "/metadata.json", model + "/responses.jsonl"])
    return manifest(root, PROTOCOL, files)


def decisions(root, model) -> dict[tuple[str, str, str], str]:
    """Load a complete, validated reader. No model runtime or fallback decisions."""
    if model not in GGUF:
        raise ValueError("unknown model")
    root = Path(root)
    spec, _, trials = _validated(root)
    if (root / "manifest.json").exists():
        check(root / "manifest.json", json_bytes(_manifest(root)))
    return _complete(root, model, spec, trials)[0]


def _agreement(pairs, decoded):
    original, rotate = ORDERS
    changes = Counter((decoded[lang, text, original], decoded[lang, text, rotate])
                      for lang, text in pairs)
    return dict(pairs=len(pairs),
                same_decision=sum(n for (a, b), n in changes.items() if a == b),
                same_letter=sum(n for (a, b), n in changes.items()
                                if ORDERS[original].index(a) == ORDERS[rotate].index(b)),
                gained_yes=sum(n for (a, b), n in changes.items() if a != b and b == "yes"),
                lost_yes=sum(n for (a, b), n in changes.items() if a != b and a == "yes"))


def _slots(cells, decoded):
    targets = [{"target": TARGETS[intent]} for _, _, _, intent, _ in cells]
    predictions = {order: [decoded[lang, text, order] for _, lang, _, _, text in cells]
                   for order in ORDERS}
    both = sum(all(predictions[order][i] == item["target"] for order in ORDERS)
               for i, item in enumerate(targets))
    return dict(cells=len(cells), both_orders_match=both,
                **{order: _counts(targets, values) for order, values in predictions.items()})


def score(cells, decoded, rows):
    groups, sources, targets = defaultdict(list), defaultdict(list), defaultdict(Counter)
    for cell in cells:
        source, lang, _, intent, text = cell
        groups[source + "-" + lang].append(cell)
        sources[source].append(cell)
        targets[lang, text][TARGETS[intent]] += 1
    unique = {"all": _agreement(targets, decoded)}
    for lang in SYSTEMS:
        unique[lang] = _agreement([pair for pair in targets if pair[0] == lang], decoded)
    return dict(cost=dict(calls=len(rows), input_tokens=sum(r["input_tokens"] for r in rows),
                          output_tokens=sum(r["output_tokens"] for r in rows),
                          latency_us=sum(round(1000 * r["latency_ms"]) for r in rows)),
                unique=unique, conflicting_targets=sum(len(t) > 1 for t in targets.values()),
                max_target_matches=sum(max(t.values()) for t in targets.values()),
                all=_slots(cells, decoded),
                by_source={k: _slots(v, decoded) for k, v in sources.items()},
                groups={k: _slots(v, decoded) for k, v in groups.items()})


def finalize(root, *, verify):
    root = Path(root)
    spec, cells, trials = _validated(root)
    data = {}
    for model in GGUF:
        decoded, rows = _complete(root, model, spec, trials)
        data[model] = score(cells, decoded, rows)
    if verify:
        check(root / "manifest.json", json_bytes(_manifest(root)))
        check(root / "results.json", json_bytes(data))
    else:
        store(root / "results.json", data)
        store(root / "manifest.json", _manifest(root))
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
            print(prepare(args.root)["prompts_sha256"])
        elif args.command == "run":
            collect(args.root, args.model)
        else:
            data = finalize(args.root, verify=args.command == "verify")
            print(len(data), "checkpoints,", sum(r["cost"]["calls"] for r in data.values()), "decisions")
    except (ValueError, OSError, TypeError, KeyError, RuntimeError, EOFError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
