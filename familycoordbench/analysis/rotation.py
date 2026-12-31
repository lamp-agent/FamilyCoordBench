"""Recount paired instruction choices by matching option text in both menu orders."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from itertools import product
from pathlib import Path

from ..experiments import instructions
from ..households.catalog import templates, variants

RESULTS = Path(__file__).resolve().parents[2] / "results" / "instructions"
ARMS = ("original", "rotate", "rewrite")
LANGUAGES = ("zh", "en")


def _read(path):
    answers = {}
    for line in path.read_bytes().splitlines():
        row = json.loads(line)
        key = tuple(row["key"])
        record = row["record"]
        choice = max("ABC", key=record["logits"].__getitem__)
        if choice != record["choice"] or key in answers:
            raise ValueError("inconsistent or repeated instruction decision")
        answers[key] = choice
    return answers


def _template(language, cases, decisions):
    """Use the displayed text directly. The first option moves to the end under rotation."""
    if language not in LANGUAGES or len(cases) != 3:
        raise ValueError("incomplete template")
    suffix = "" if language == "zh" else "_en"
    options = cases[0]["choices" + suffix]
    if (len(set(options)) != 3 or any(c["choices" + suffix] != options for c in cases)
            or {c["correct"] for c in cases} != {0, 1, 2}):
        raise ValueError("choices must span three distinct targets")
    menus = {"original": options, "rotate": options[1:] + options[:1], "rewrite": options}

    def letter(arm, index):
        return decisions[(language, cases[0]["id"], arm, index)]

    def text(arm, index):
        return menus[arm]["ABC".index(letter(arm, index))]

    counts = Counter(templates=1, questions=3)
    for index, case in enumerate(cases):
        target = options[case["correct"]]
        original, rotated, rewritten = (text(arm, index) for arm in ARMS)
        for arm in ARMS:
            counts["correct_" + arm] += text(arm, index) == target
            counts["masked_" + arm] += text(arm, -1) == target
        counts["unchanged_rotate"] += original == rotated
        counts["unchanged_rewrite"] += original == rewritten
        counts["same_letter"] += letter("original", index) == letter("rotate", index)
        counts["correct_both"] += original == rotated == target
        counts["lost"] += original == target and rotated != target
        counts["gained"] += original != target and rotated == target
        counts["wrong_both"] += original != target and rotated != target
    counts["both_orders_all_three"] = int(counts["correct_both"] == 3)
    counts["all_nine"] = int(counts["correct_both"] == counts["correct_rewrite"] == 3)
    return counts


def _totals(groups):
    totals = Counter()
    for row in groups:
        totals.update(row)
    return dict(totals)


def recount(folder=RESULTS):
    """Use official validation for the files, then compare a separate count with every score cell."""
    folder = Path(folder)
    archived = instructions.finalize(folder, verify=True)
    cards = [variants(t["id"]) for t in templates()]
    results = {}
    for model in instructions.GGUF:
        decisions = _read(folder / model / "responses.jsonl")
        if len(decisions) != 600:
            raise ValueError("expected all 600 decisions")
        groups = {}
        for lang, cases in product(LANGUAGES, cards):
            key = lang + "-" + cases[0]["split"]
            groups.setdefault(key, Counter()).update(_template(lang, cases, decisions))
        recorded = archived[model]["groups"]
        extra = {"correct_both", "lost", "gained", "wrong_both", "same_letter"}
        if recorded != {k: {m: n for m, n in v.items() if m not in extra} for k, v in groups.items()}:
            raise ValueError("instruction totals differ from option-text recount")
        summary = {"all": _totals(groups.values())}
        for lang in LANGUAGES:
            summary[lang] = _totals(v for k, v in groups.items() if k.startswith(lang + "-"))
        results[model] = summary
    return results


def table(data, *, language="all"):
    """An exact line for each checkpoint in the published plan order."""
    for model, slices in data.items():
        r = slices[language]
        values = [model] + [
            str(r[key]) for key in (
                "correct_original", "correct_rotate", "lost", "gained", "correct_both",
                "wrong_both", "same_letter", "unchanged_rotate", "both_orders_all_three", "all_nine",
            )
        ]
        yield "| " + " | ".join(values) + " |"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=RESULTS)
    parser.add_argument("--language", choices=("all", *LANGUAGES), default="all")
    args = parser.parse_args(argv)
    try:
        rows = list(table(recount(args.folder), language=args.language))
    except (ValueError, KeyError, TypeError, OSError, IndexError) as exc:
        parser.error(str(exc))
    print("| Checkpoint | Original | Rotated | Lost | Gained | Both right | Both wrong | Same letter | Same option | All six | All nine |")
    print("| --- |" + " ---: |" * 10)
    print(*rows, sep="\n")


if __name__ == "__main__":
    main()
