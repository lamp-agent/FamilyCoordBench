"""Match second contacts by person, household, decision and menu permutation."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import permutations, product

from ..experiments.contact_profiles import PANELS
from ..joint.cards import VALUES
from .paired import contrast

LABELS = "ABC"
ORDERS = tuple("".join(order) for order in permutations(LABELS))
REPLIES = ("unavailable", "one_slot")
TIMINGS = ("base", "change", "same")
CONTROLS = (
    "first_letter",
    "most_available",
    "profile_rank",
    "owner_rank",
    "assume_unavailable",
    "fixed",
    "original_times",
    "conditional",
)
SPLITS = ("dev", "transfer")
FIELDS = ("home", "panel", "value", "reply", "timing", "order")
# Rules identified during design, before collecting model decisions. Each group
# is a pair of availability masks, abstracting from early vs late.
TYPES = {(1, 2): "a", (0, 3): "b", (1, 3): "c", (2, 3): "c", (0, 1): "d", (0, 2): "d"}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def key(row):
    return tuple(row[k] for k in FIELDS)


def winner(row):
    utilities = row["utilities"]
    best = max(utilities.values())
    options = [k for k, v in utilities.items() if v == best]
    _require(len(options) == 1, "expected one best volunteer")
    return options[0]


def bounds(menus):
    """Best possible accuracy when a decision rule cannot see a matched change.

    Hold other factors fixed. Select the modal correct person retrospectively.
    Only the clock comparison uses the two additional questions per home.
    """
    totals = {}
    for omitted in (
        ("reply",),
        ("value",),
        ("panel",),
        ("reply", "value"),
        ("timing",),
    ):
        counts = defaultdict(Counter)
        for row in menus:
            if row["order"] != ORDERS[0]:
                continue
            if "timing" not in omitted and row["timing"] != "base":
                continue
            group = tuple(row[k] for k in FIELDS if k not in omitted)
            counts[group][row["people"][winner(row)]] += 1
        wrong = {g[0] for g, histogram in counts.items() if len(histogram) > 1}
        totals["_".join(omitted)] = {
            "decisions": sum(sum(c.values()) for c in counts.values()),
            "correct": sum(max(c.values()) for c in counts.values()),
            "perfect_homes": len({g[0] for g in counts} - wrong),
        }
    return totals


def _rank(row, use_owner):
    # No task durations, costs, resources, or distinction between early and late.
    priority = "cabd"
    if row["reply"] == "unavailable":
        priority = "acbd" if row["value"] == 1 else "cbad"

    def rank(k):
        return priority.index(row["profile"][k]), row["owns"][k] if use_owner else 0

    return min(LABELS, key=rank)


def control_choices(menus, policy):
    """The fixed reference knows both possible first replies before either is observed."""
    _require(policy in CONTROLS, "unknown reference policy")
    indexed = {key(m): m for m in menus}
    for row in menus:
        if policy == "first_letter":
            yield LABELS[0]
        elif policy == "most_available":
            yield max(LABELS, key=row["periods"].__getitem__)
        elif policy in ("profile_rank", "owner_rank"):
            yield _rank(row, policy == "owner_rank")
        elif policy == "conditional":
            yield winner(row)
        elif policy == "original_times":
            original = indexed[(*key(row)[:4], "base", row["order"])]
            _require(
                original["people"] == row["people"],
                "changed menu at fixed time comparison",
            )
            yield winner(original)
        else:
            yield next(k for k, v in row["people"].items() if v == row[policy])


def _household(grid):
    report = Counter(homes=1)
    base = set(product(PANELS, VALUES, REPLIES))
    conditions = Counter(k[:4] for k in grid)
    extras = {k[:3] for k in conditions if k[3] != "base"}
    _require(len(extras) == 1 and extras <= base, "missing or mixed timing pair")
    (target,) = extras
    expected = {(*cell, "base") for cell in base} | {(*target, t) for t in TIMINGS}
    _require(
        set(grid) == {(*k, o) for k in expected for o in ORDERS},
        "missing or unexpected contact conditions",
    )
    for order in ORDERS:
        basic = 0
        for panel, value in product(PANELS, VALUES):
            pair = [grid[panel, value, reply, "base", order] for reply in REPLIES]
            actual = pair[0]["who"] != pair[1]["who"]
            required = pair[0]["target"] != pair[1]["target"]
            _require(
                required == (panel == PANELS[VALUES.index(value)]),
                "wrong switch condition",
            )
            name = "switch" if required else "stay"
            correct = sum(r["correct"] for r in pair)
            basic += correct
            report.update(
                {
                    f"{name}_pairs": 1,
                    f"{name}_changed": int(actual),
                    f"{name}_both_correct": int(correct == 2),
                }
            )
        original, move, retain = [grid[(*target, t, order)] for t in TIMINGS]
        _require(
            original["target"] == retain["target"] != move["target"],
            "wrong timing controls",
        )
        good = basic + move["correct"] + retain["correct"]
        report.update(
            timing_triples=1,
            timing_correct=int(
                original["correct"] and move["correct"] and retain["correct"]
            ),
            change_changed=int(move["who"] != original["who"]),
            same_changed=int(retain["who"] != original["who"]),
        )
        report.update(
            {f"{order}_correct": good, f"{order}_perfect_homes": int(good == 10)}
        )
    for cell in expected:
        versions = [grid[(*cell, order)] for order in ORDERS]
        _require(
            len({r["target"] for r in versions}) == 1,
            "different targets across display orders",
        )
        correct = int(all(r["correct"] for r in versions))
        report.update(
            conditions=1,
            stable=int(len({r["who"] for r in versions}) == 1),
            all_orders_correct=correct,
            basic_all_orders_correct=correct * int(cell[-1] == "base"),
        )
    for (_, _, reply, timing, _), entry in grid.items():
        report.update(
            decisions=1,
            correct=int(entry["correct"]),
            calendars=8,
            points=entry["points"],
            ceiling=entry["ceiling"],
        )
        if timing == "base":
            report.update(
                basic_points=entry["points"],
                basic_calendars=8,
                basic_decisions=1,
                basic_correct=int(entry["correct"]),
            )
            report.update({reply + "_correct": int(entry["correct"])})
    report.update(
        {
            f"letter_{letter}": sum(v["letter"] == letter for v in grid.values())
            for letter in LABELS
        }
    )
    report.update(
        regret=report["ceiling"] - report["points"],
        basic_perfect_homes=int(report["basic_all_orders_correct"] == 8),
        timing_perfect_homes=int(report["timing_correct"] == len(ORDERS)),
        perfect_homes=int(report["all_orders_correct"] == 10),
    )
    return dict(report)


def summarize(menus, choices):
    """Decode letters at each presentation before testing identity or switching."""
    groups, splits = defaultdict(dict), {}
    for row, choice in zip(menus, choices, strict=True):
        _require(
            isinstance(choice, str) and choice in tuple(LABELS),
            "expected one visible letter",
        )
        home, *condition = key(row)
        split = row["split"]
        _require(
            split in SPLITS and splits.setdefault(home, split) == split,
            "inconsistent split",
        )
        cell = tuple(condition)
        _require(cell not in groups[home], "repeated question")
        target = winner(row)
        # A two-answer sum occurs four times in the eight compatible states.
        groups[home][cell] = {
            "letter": choice,
            "who": row["people"][choice],
            "target": row["people"][target],
            "correct": choice == target,
            "points": 4 * row["utilities"][choice],
            "ceiling": 4 * row["utilities"][target],
        }
    totals = {name: Counter() for name in ("all", *SPLITS)}
    per_home = []
    _require(groups, "no menus")
    for home, grid in sorted(groups.items()):
        result = _household(grid)
        per_home.append(dict(home=home, split=splits[home], **result))
        for label in ("all", splits[home]):
            totals[label].update(result)
    return {"totals": totals, "households": per_home}


def comparisons(policies, models):
    """Compare complete two-reply pairs. The timed probes select only one of the two replies."""
    rows = [
        {
            "home": row["home"],
            "split": row["split"],
            "case": "mean",
            "arm": policy,
            "points": row["basic_points"] / row["basic_calendars"],
        }
        for policy, report in policies.items()
        for row in report["households"]
    ]
    result = []
    for model, split in product(models, SPLITS):
        entry = contrast(
            rows, model, "fixed", "points", split=split, reps=2000, seed=73
        )
        del entry["sign_p"]
        result.append(entry)
    return result
