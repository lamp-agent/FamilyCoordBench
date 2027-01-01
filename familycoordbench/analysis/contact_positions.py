"""Post hoc comparison to every pair of fixed menu positions.

The first question has four options and each follow-up has three. Use the
actual second menu after the first answer, with the original solver and budget.
"""

from __future__ import annotations

from collections import Counter
from functools import lru_cache
from itertools import product

from ..experiments import contacts
from ..records import digest

FIRST, NEXT = "ABCD", "ABC"
PAIRS = tuple(a + b for a, b in product(FIRST, NEXT))


def _require(condition, message):
    if not condition:
        raise ValueError(message)


class FixedPositions:
    def __init__(self, pair):
        _require(pair in PAIRS, "unknown contact positions")
        self.first, self.second = pair

    def choose(self, _prompt, labels):
        _require(labels in (FIRST, NEXT), "unexpected contact menu")
        return self.first if labels == FIRST else self.second


def _fingerprint(row):
    # Compare the exact actions, receipts and settlement in all sixteen calendars.
    return digest({key: value for key, value in row.items() if key != "policy"})


@lru_cache(maxsize=1)
def _controls():
    results = {}
    for pair in PAIRS:
        reader = FixedPositions(pair)
        cards, counts = {}, {split: Counter() for split in ("all", "dev", "transfer")}
        for spec in contacts.specs():
            row = contacts.play(spec, pair, reader)
            _require(row["spec"] == list(spec) and spec not in cards, "wrong contact card")
            _require(len(row["paths"]) == 1 and row["asks"] == 32, "position control changed with an answer")
            cards[spec] = _fingerprint(row)
            for key in ("all", row["split"]):
                counts[key].update(cards=1, calendars=len(row["rows"]), points=row["points"],
                                   ceiling=row["ceiling"], regret=row["regret"], optimal=row["optimal"])
        for split, c in counts.items():
            _require(c["cards"] == (80 if split == "all" else 40)
                     and c["calendars"] == 16 * c["cards"]
                     and c["regret"] == c["ceiling"] - c["points"], "invalid contact grid")
        results[pair] = cards, counts
    return results


def compare(rows, published):
    """Compare the recorded menu decisions with text-blind choices on the same cards."""
    controls = _controls()
    selected = {"first_two", *contacts.MODELS}
    paths = {model: {} for model in selected}
    for row in rows:
        model, spec = row["policy"], tuple(row["spec"])
        if model in contacts.CONTROLS[:3]:
            continue
        _require(model in paths and spec not in paths[model], "unknown or repeated contact policy")
        paths[model][spec] = _fingerprint(row)
    baseline, counts = controls["AA"]
    _require(paths["first_two"] == baseline, "AA differs from the published first-position control")
    for split, totals in counts.items():
        _require(all(published["first_two"][split][k] == v for k, v in totals.items()),
                 "AA costs or scores changed")
    for panel in paths.values():
        _require(panel.keys() == baseline.keys(), "missing contact configuration")
    summary, matches = {}, {m: {} for m in contacts.MODELS}
    for pair, (cards, counts) in controls.items():
        summary[pair] = {k: dict(c) for k, c in counts.items()}
        for model, table in matches.items():
            identical = sum(paths[model][k] == v for k, v in cards.items())
            table[pair] = identical
            if identical == len(cards):
                for split, totals in counts.items():
                    _require(all(published[model][split][k] == v for k, v in totals.items()),
                             "identical contact paths have different scores")
    for model, counts in matches.items():
        adaptive = published[model]["all"]["changes_after_answer"]
        _require(sum(counts.values()) == 80 - adaptive, "position matches disagree with adaptive contacts")
    return {
        "design": "Post hoc. One fixed letter per question, regardless of the household, priority or answer.",
        "positions": summary,
        "identical_cards": matches,
    }
