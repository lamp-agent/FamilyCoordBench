"""Evaluate crossed changes in duration and consent by person and by household."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from itertools import product

from ..experiments.boundary_cards import PHASES
from ..records import digest
from .contact_patterns import shortcut
from .paired import contrast
from .second_contact import LABELS, ORDERS, REPLIES, SPLITS, winner

CONTROLS = (
    "first_letter",
    "most_available",
    "owner_rank",
    "start_gap",
    "without_minute",
    "without_reply",
    "endpoint_matches",
    "conditional",
)


def _require(ok, message):
    if not ok:
        raise ValueError(message)


_WINDOW = re.compile(r"([0-9]{2}:[0-9]{2})–([0-9]{2}:[0-9]{2})")


def projection(message, hidden):
    """Keep all visible text except exactly what the ablation forbids."""
    if hidden == "reply":
        lines = message.splitlines()
        lines[4] = lines[4].partition("：")[0]
        return "\n".join(lines)
    windows = _WINDOW.findall(message)
    _require(
        len(windows) == 6 and hidden in ("phase", "endpoint_matches"),
        "wrong projection",
    )
    masked = _WINDOW.sub(r"\1–?", message)
    if hidden == "phase":
        return masked
    pairs = tuple(
        (i, j)
        for i, (_, end) in enumerate(windows)
        for j, (start, _) in enumerate(windows)
        if i // 2 != j // 2 and end == start
    )
    return masked, pairs


def best_hits(menus, hidden):
    """Retrospective maximum correct answers per indistinguishable input, with all labels available."""
    cells = defaultdict(Counter)
    for row in menus:
        cells[projection(row["prompt"][1], hidden)][winner(row)] += 1
    return {
        key: min(votes, key=lambda k: (-votes[k], k)) for key, votes in cells.items()
    }


def accuracy_bounds(menus):
    """Certify a contradictory pair within each table, even allowing a separate rule per table."""
    result = {}
    for hidden in ("phase", "reply", "endpoint_matches"):
        answer = best_hits(menus, hidden)
        cells = defaultdict(lambda: defaultdict(Counter))
        correct = 0
        for row in menus:
            key = projection(row["prompt"][1], hidden)
            cells[row["home"], row["order"]][key][winner(row)] += 1
            correct += answer[key] == winner(row)
        maxima = [
            sum(max(counts.values()) for counts in table.values())
            for table in cells.values()
        ]
        _require(maxima and max(maxima) < 6, "a masked table remains solvable")
        result[hidden] = {
            "distinct_inputs": len(answer),
            "correct": correct,
            "best_per_table": max(maxima),
            "tables_with_conflicting_labels": len(cells),
        }
    # Without the gap, even an equality-only encoding can memorize every displayed case.
    quartet = [r for r in menus if r["phase"] != "gap"]
    answer = best_hits(quartet, "endpoint_matches")
    result["without_gap"] = {
        "distinct_inputs": len(answer),
        "correct": sum(
            winner(r) == answer[projection(r["prompt"][1], "endpoint_matches")]
            for r in quartet
        ),
        "decisions": len(quartet),
    }
    return result


def ceilings(menus, hidden):
    """Maximize expected points when the policy cannot see one of the two changes."""
    _require(hidden in ("reply", "phase"), "wrong hidden factor")
    visible = "reply" if hidden == "phase" else "phase"
    totals = defaultdict(Counter)
    for r in menus:
        key = r["home"], r[visible]
        totals[key].update(
            {r["people"][k]: score for k, score in r["utilities"].items()}
        )
    # Each of the six orders has the same people and scores. Tie-break by person.
    return {
        key: min(scores, key=lambda p: (-scores[p], p))
        for key, scores in totals.items()
    }


def control_choices(menus, policy):
    _require(policy in CONTROLS, "unknown policy")
    if policy == "without_minute":
        targets, field = ceilings(menus, "phase"), "reply"
    elif policy == "without_reply":
        targets, field = ceilings(menus, "reply"), "phase"
    elif policy == "endpoint_matches":
        answers = best_hits(menus, "endpoint_matches")
    for r in menus:
        if policy == "first_letter":
            yield "A"
        elif policy == "most_available":
            counts = {"都没空": 0, "只早场": 1, "只晚场": 1, "两场均可": 2}
            lines = r["prompt"][1].splitlines()[-3:]
            amounts = [
                sum(counts[v] for v in line.partition("：")[2].split(" / "))
                for line in lines
            ]
            yield LABELS[amounts.index(max(amounts))]
        elif policy == "conditional":
            yield winner(r)
        elif policy == "endpoint_matches":
            yield answers[projection(r["prompt"][1], "endpoint_matches")]
        elif policy in ("owner_rank", "start_gap"):
            yield shortcut(r["prompt"][1], use_gap=policy == "start_gap")
        else:
            target = targets[r["home"], r[field]]
            yield next(k for k, person in r["people"].items() if person == target)


def _table(grid):
    """A correct switch needs both endpoints right. Track changes without credit separately."""
    _require(
        grid.keys() == set(product(PHASES, REPLIES, ORDERS)), "incomplete household"
    )
    out = Counter(homes=1)
    for phase, reply in product(PHASES, REPLIES):
        versions = [grid[phase, reply, order] for order in ORDERS]
        _require(len({r["target"] for r in versions}) == 1, "winner changed with order")
        out.update(
            conditions=1,
            stable=int(len({r["who"] for r in versions}) == 1),
            all_orders_correct=int(all(r["correct"] for r in versions)),
        )
    for order in ORDERS:
        original = [
            grid[p, r, order] for p, r in product(("touch", "overlap"), REPLIES)
        ]
        _require(
            sorted(Counter(r["target"] for r in original).values()) == [1, 3]
            and all(
                grid["gap", r, order]["target"] == grid["touch", r, order]["target"]
                for r in REPLIES
            ),
            "wrong crossing",
        )
        complete = all(
            grid[p, r, order]["correct"] for p, r in product(PHASES, REPLIES)
        )
        out.update(
            tables=1,
            tables_correct=int(complete),
            four_correct=int(all(r["correct"] for r in original)),
        )
        for factor, pairs in (
            ("gap", [[grid[p, r, order] for p in ("gap", "touch")] for r in REPLIES]),
            (
                "minute",
                [[grid[p, r, order] for p in ("touch", "overlap")] for r in REPLIES],
            ),
            ("answer", [[grid[p, r, order] for r in REPLIES] for p in PHASES]),
        ):
            for a, b in pairs:
                mode = "switch" if a["target"] != b["target"] else "stay"
                key = f"{factor}_{mode}"
                out[key + "_pairs"] += 1
                out[key + "_changed"] += int(a["who"] != b["who"])
                out[key + "_correct"] += int(a["correct"] and b["correct"])
    for row in grid.values():
        out.update(
            decisions=1,
            correct=int(row["correct"]),
            calendars=8,
            points=row["points"],
            ceiling=row["ceiling"],
        )
        group = "repeated" if row["in_source"] else "additional"
        out[group + "_decisions"] += 1
        out[group + "_correct"] += int(row["correct"])
        out["letter_" + row["letter"]] += 1
    out.update(
        regret=out["ceiling"] - out["points"],
        perfect_homes=int(out["tables_correct"] == 6),
    )
    return out


def summarize(menus, choices):
    menus = list(menus)
    splits, groups = {}, defaultdict(dict)
    for row, chosen in zip(menus, choices, strict=True):
        _require(chosen in tuple(LABELS), "invalid choice")
        home = row["home"]
        split = splits.setdefault(home, row["split"])
        _require(split in SPLITS and split == row["split"], "inconsistent split")
        grid = groups[home]
        key = row["phase"], row["reply"], row["order"]
        _require(key not in grid, "repeated decision")
        target = winner(row)
        grid[key] = {
            "letter": chosen,
            "who": row["people"][chosen],
            "target": row["people"][target],
            "correct": target == chosen,
            "in_source": row["in_source"],
            "points": 4 * row["utilities"][chosen],
            "ceiling": 4 * row["utilities"][target],
        }
    _require(groups, "empty schedule")
    matched = set(patterns(menus)["repeated_transfer_homes"])
    totals = {
        name: Counter()
        for name in ("all", *SPLITS, "no_repeated_prompt", "transfer_distinct")
    }
    households = []
    for home, grid in sorted(groups.items()):
        stats = _table(grid)
        if not stats["repeated_decisions"]:
            totals["no_repeated_prompt"].update(stats)
        if splits[home] == "transfer" and home not in matched:
            totals["transfer_distinct"].update(stats)
        households.append(dict(home=home, split=splits[home], **stats))
        totals[splits[home]].update(stats)
        totals["all"].update(stats)
    # Emit explicit zeros so small subsets never lose a denominator.
    keys = sorted(
        totals["all"].keys()
        | {f"letter_{k}" for k in LABELS}
        | {
            f"{group}_{metric}"
            for group in ("additional", "repeated")
            for metric in ("decisions", "correct")
        }
    )
    return {
        "households": households,
        "totals": {s: {k: row[k] for k in keys} for s, row in totals.items()},
    }


def patterns(menus):
    """Group full payoff tables by owner role, preserving the original split."""
    grouped, splits = defaultdict(list), {}
    for row in menus:
        if row["order"] != "ABC":
            continue
        h = row["home"]
        results = sorted(
            (value, row["utilities"][k]) for k, value in row["owns"].items()
        )
        grouped[h].append((row["phase"], row["reply"], results))
        splits[h] = row["split"]
    ids = {str(h): digest(sorted(rows)) for h, rows in sorted(grouped.items())}
    by_split = {s: {ids[str(h)] for h in splits if splits[h] == s} for s in SPLITS}
    return {
        "by_home": ids,
        "distinct": len(set(ids.values())),
        "by_split": {s: len(v) for s, v in by_split.items()},
        "repeated_transfer_homes": sorted(
            h
            for h in splits
            if splits[h] == "transfer" and ids[str(h)] in by_split["dev"]
        ),
    }


def comparisons(policies, models):
    """Resample households within the published split, keeping every permutation together."""
    rows = [
        {
            "home": h["home"],
            "split": h["split"],
            "case": "all",
            "arm": policy,
            "points": h["points"] / h["calendars"],
            "tables": h["tables_correct"] / h["tables"],
        }
        for policy, report in policies.items()
        for h in report["households"]
    ]
    results = []
    for model, split, metric in product(models, SPLITS, ("points", "tables")):
        entry = contrast(
            rows, model, "without_minute", metric, split=split, reps=2000, seed=73
        )
        del entry["sign_p"]
        results.append(entry)
    return results
