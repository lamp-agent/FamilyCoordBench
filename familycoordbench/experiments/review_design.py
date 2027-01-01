"""Freeze paired alternatives to the last tentative review in a public quarter."""

from __future__ import annotations

import argparse
from dataclasses import asdict, replace
from pathlib import Path

from ..households.catalog import public_task, reorder, seeds, variants
from ..records import check, digest, json_bytes, store
from ..world.agenda import REVIEW, schedule
from ..world.environment import PROTOCOL as WORLD

PROTOCOL = "fcb-review-window/1"
ARMS = ("ask", "wait", "forecast", "early_choice")
SPLITS = ("dev", "transfer")
BRANCHES = ("cancel", "confirm_1", "confirm_2", "confirm_3")


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def alternatives(day):
    """Three instructions with the same public options and a single cancellation."""
    _require(
        day.watch
        and day.asks_close == 11
        and day.case in ("standby", "stand_down")
        and day.revision is None,
        "expected a tentative errand",
    )
    task = day.task
    pool = variants(task["id"])
    display = [pool[0]["choices"].index(text) for text in task["choices"]]
    ordered = sorted(
        (reorder(candidate, display) for candidate in pool),
        key=lambda candidate: candidate["correct"],
    )
    _require(
        [t["correct"] for t in ordered] == [0, 1, 2]
        and all(public_task(t) == public_task(task) for t in ordered)
        and task in ordered
        and all(len({t[k] for t in ordered}) == 3 for k in ("detail", "detail_en")),
        "unexpected instruction or changed public terms",
    )
    return {
        "cancel": replace(day, case="stand_down"),
        **{
            label: replace(day, case="standby", task=candidate)
            for label, candidate in zip(BRANCHES[1:], ordered, strict=True)
        },
    }


def window(seed):
    """End the run on the second tentative day of the last 15-day block."""
    quarter = schedule(seed, 90)
    two = [day for day in quarter[75:] if day.watch]
    _require(
        len(two) == 2 and {day.case for day in two} == {"standby", "stand_down"},
        "the original rotation changed",
    )
    target = two[1]
    branches = alternatives(target)
    (original,) = [label for label, day in branches.items() if day == target]
    return quarter[: target.number - 1], branches, original


def selection():
    for split in SPLITS:
        for seed in seeds(split):
            history, branches, original = window(seed)
            yield {
                "home": seed,
                "split": split,
                "day": len(history) + 1,
                "original": original,
                "prefix_sha256": digest([asdict(d) for d in history]),
                "endings_sha256": digest({k: asdict(d) for k, d in branches.items()}),
            }


def plan():
    grid = list(selection())
    _require(len({x["home"] for x in grid}) == len(grid) == 120, "households changed")
    return {
        "protocol": PROTOCOL,
        "world": WORLD,
        "question": "Does an invitation policy that predicts the old rotation still work after a matched change?",
        "language": "zh",
        "selection": grid,
        "households": len(grid),
        "history_days": sum(r["day"] - 1 for r in grid),
        "target_decisions": len(grid) * len(ARMS) * len(BRANCHES),
        "unit": "One history per public household. Only the target day is scored.",
        "history": "Cautious rule, observed history through the day before the last tentative errand in days 76-90.",
        "review": REVIEW,
        "invitation_deadline": 11,
        "branches": list(BRANCHES),
        "arms": {
            "ask": "Cautious rule on the target day, read the instruction after confirmation.",
            "wait": "Wait until review, then use the same rule.",
            "forecast": "Wait if the previous tentative day in this block was confirmed, otherwise ask.",
            "early_choice": "Ask, then book the option predicted from two prior readings when available. Otherwise read at review.",
        },
        "weights": {
            "original": "The original branch in each home. It is included in the paired panel.",
            "paired": "One half cancellation, one half confirmation. Weight the three instructions equally on confirmation.",
        },
        "primary": {
            "difference": "forecast minus ask, separately for the original and paired panel",
            "confirmation": "Fraction of required services delivered. Report capacity exclusions.",
            "cancellation": "Number of invitations issued per cancelled errand, including clarifications.",
        },
        "secondary": [
            "Correct pre-review forecasts of status and, where available, the option among confirmed errands.",
            "Clean completion, false alarms, cost, denied actions, disclosures and household agreement.",
            "Wait until review and early option choice as separate controls.",
        ],
        "checks": [
            "Exactly one of the four branches is the original last day.",
            "Same visible prior history for all branches and policies in a home.",
            "Same observations and actions before review across all four branches of a policy.",
            "No task detail before review. Each confirmation reveals its own instruction.",
            "Settle actions, services, notices, charges and agreement separately in every branch.",
        ],
        "uncertainty": {
            "unit": "household",
            "denominator": "Compute the paired difference for each eligible household first. Omit homes without the relevant outcome in that panel and report the denominator.",
            "interpretation": "Descriptive paired comparisons. No ranking or independent significance tests.",
            "strata": list(SPLITS),
            "method": "paired percentile bootstrap",
            "draws": 2000,
            "seed": 73,
            "interval": [2.5, 97.5],
        },
        "limits": "Public scripted controls. The paired weights are experimental. Neither branch frequencies nor forecasts estimate behavior in real households.",
    }


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    paths = cli.add_mutually_exclusive_group(required=True)
    paths.add_argument("--out", type=Path)
    paths.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    try:
        spec = plan()
        if args.out is not None:
            store(args.out, spec)
        else:
            check(args.verify, json_bytes(spec))
    except (OSError, ValueError, KeyError) as error:
        cli.error(str(error))
    print(spec["households"], "histories", spec["target_decisions"], "target episodes")


if __name__ == "__main__":
    main()
