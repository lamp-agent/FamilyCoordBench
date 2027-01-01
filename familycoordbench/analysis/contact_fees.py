"""Compare the same surcharge on two tasks, keeping all six option orders intact."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from itertools import product
from statistics import mean

from .contact_boundary import control_choices as simple_choices
from .paired import contrast
from .second_contact import LABELS, ORDERS, REPLIES, SPLITS, winner

TIMINGS = ("original", "end", "start", "both", "shifted")
AXES = ("fee", "start", "end", "move")
MASKS = ("none", "starts", "ends", "lengths", "total", "gaps", "mod5", "mod10", "mod15")
PHASES = ("base", "change", "same")
CONTROLS = (
    "first_letter",
    "most_available",
    "start_gap",
    "price_role",
    "pilot_rule",
    "spacing_rule",
    "unpriced",
    "total_only",
    "masked_clocks",
    "starts_only",
    "ends_only",
    "lengths_only",
    "conditional",
)


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def price_role(message):
    """A rule found during screening. Read only job ownership, value and fees."""
    lines = message.splitlines()
    people = {line[3:].partition("：")[0]: line[0] for line in lines[-3:]}
    jobs = []
    for row in lines[1:4]:
        name = row.partition("：")[0]
        match = re.search(r"([1-4]) 分，花费 ([0-9]+)，", row)
        _require(match, "missing task price")
        jobs.append((int(match[1]), int(match[2]), people.get(name)))
    if sum(fee == 0 for _, fee, _ in jobs) == 2:
        return min((v, k) for v, fee, k in jobs if k and not fee)[-1]
    return min((v == 3, fee, k) for v, fee, k in jobs if k and fee)[-1]


def pilot_rule(message: str) -> str:
    """After seeing all 32 original triples, including the transfer answers."""
    lines = message.splitlines()
    if len(lines) != 8:
        raise ValueError("expected one eight-line Chinese question")
    candidates = {}
    for line in lines[5:]:
        name, _, replies = line[3:].partition("：")
        candidates[name] = (line[0], replies)
    # Classify a person by the score of their own task. Use 0 if they own none.
    roles = {}
    free = []
    original = surcharge = None
    for line in lines[1:4]:
        owner = line.partition("：")[0]
        score, fee = map(int, re.search(r"(\d+) 分，花费 (\d+)，", line).groups())
        if owner in candidates:
            roles[score] = candidates[owner]
            if fee == 0:
                free.append(score)
        if fee == 1:
            surcharge = score
        elif fee > 1:
            original = score
    absent = set(candidates.values()) - set(roles.values())
    if absent:
        (roles[0],) = absent

    if "都没空" not in lines[4]:
        # Only two source triples have a positive reply from the first person.
        target = original if surcharge is None or surcharge in roles else min(free)
    elif surcharge is None:
        target = min(free)
        if 0 not in roles and "两场均可" in roles[3][1]:
            target = 4
    elif surcharge not in roles:
        target = 0 if original == 3 else original
    elif surcharge == 3 and 0 not in roles:
        target = original
    else:
        target = surcharge
    return roles[target][0]


def spacing_rule(message, read_first=True):
    """Retrospective rule fitted to the 27 original and translated triples."""
    lines = message.splitlines()
    candidates = {x[3:].partition("：")[0]: x[0] for x in lines[5:]}
    gap, roles, extra = {}, {}, 0
    for line in lines[1:4]:
        value, fee = map(int, re.search(r"(\d) 分.*? (\d+)", line).groups())
        early, late = [
            60 * int(h) + int(m) for h, m in re.findall(r"(\d\d):(\d\d)–", line)
        ]
        gap[value] = late - early
        name = line.partition("：")[0]
        if name in candidates:
            roles[value] = candidates.pop(name)
        if fee > 1:
            original, cost = value, fee
        elif fee:
            extra = value
    if candidates:
        roles[0] = next(iter(candidates.values()))
    odd = any(g % 5 for g in gap.values())
    if original == 4:
        moved = odd or (cost == 15 and max(gap[2], gap[3]) == 40)
        low = 2 if 2 in roles else 3
        target = 4 if moved or extra == 5 - low else low
    elif original == 2:
        yes = "都没空" not in lines[4] if read_first else gap.get(4, 25) != 25
        target = 2 if yes ^ (odd or extra == 3) else (4 if 4 in gap else 1)
    elif 2 not in roles:
        target = 0 if extra == 2 or (odd and extra == 0) else 4
    elif extra:
        target = 4 if gap[3] == 21 else extra
    else:
        target = 4 if odd ^ (gap[2] >= 42 or 28 <= gap[3] <= 35) else 2
    return roles[target]


def masked_prompt(prompt, mask="none"):
    """Keep all non-clock text and, optionally, one summary of the timing information."""
    system, text = prompt
    times = [int(h) * 60 + int(m) for h, m in re.findall(r"(\d\d):(\d\d)", text)]
    _require(len(times) == 12 and mask in MASKS, "unexpected clock readings or mask")
    hidden = re.sub(r"\d{2}:\d{2}", "??:??", text)
    starts, ends = times[::2], times[1::2]
    lengths = tuple(e - s for s, e in zip(starts, ends, strict=True))
    if mask == "starts":
        features = tuple(starts)
    elif mask == "ends":
        features = tuple(ends)
    elif mask == "lengths":
        features = lengths
    elif mask == "total":
        features = (sum(lengths),)
    elif mask == "gaps":
        features = tuple(starts[i + 1] - starts[i] for i in (0, 2, 4))
    elif mask.startswith("mod"):
        features = tuple(v % int(mask[3:]) for v in times)
    else:
        features = ()
    return system, hidden, features


def clock_counts(menus, mask="none"):
    counts = defaultdict(Counter)
    for row in menus:
        counts[masked_prompt(row["prompt"], mask)][winner(row)] += 1
    return counts


def bounds(menus):
    """Count hits attainable with one letter per input and sets with internal contradictions."""
    results = {}
    for mask in MASKS:
        counts = clock_counts(menus, mask)
        tables = defaultdict(lambda: defaultdict(set))
        for row in menus:
            bracket = row["source_id"], row["order"]
            tables[bracket][masked_prompt(row["prompt"], mask)].add(winner(row))
        results[mask] = {
            "distinct_inputs": len(counts),
            "conflicts": sum(len(v) > 1 for v in counts.values()),
            "maximum_correct": sum(max(c.values()) for c in counts.values()),
            "tables_with_conflicting_labels": sum(
                any(len(a) > 1 for a in g.values()) for g in tables.values()
            ),
        }
    return results


def control_choices(menus, policy):
    """Total-only knows the two sets of scores but cannot see which surcharge applies."""
    _require(policy in CONTROLS, "unrecognized fee policy")
    if policy in ("price_role", "pilot_rule", "spacing_rule"):
        choose = {
            "price_role": price_role,
            "pilot_rule": pilot_rule,
            "spacing_rule": spacing_rule,
        }[policy]
        for row in menus:
            yield choose(row["prompt"][1])
    elif (
        policy == "masked_clocks" or policy.endswith("_only") and policy != "total_only"
    ):
        mask = policy.split("_")[0] if policy.endswith("_only") else "none"
        counts = clock_counts(menus, mask)
        for row in menus:
            values = counts[masked_prompt(row["prompt"], mask)]
            yield max(LABELS, key=lambda k: values[k])
    elif policy in ("unpriced", "total_only"):
        baseline = {}
        scores = defaultdict(Counter)
        for row in menus:
            key = row["source_id"], row["timing"]
            if row["phase"] == "base":
                baseline[key] = row["people"][winner(row)]
            else:
                scores[key].update(
                    {row["people"][k]: v for k, v in row["utilities"].items()}
                )
        common = {
            key: min(values, key=lambda j: (-values[j], j))
            for key, values in scores.items()
        }
        for row in menus:
            lookup = (
                baseline if policy == "unpriced" or row["phase"] == "base" else common
            )
            target = lookup[row["source_id"], row["timing"]]
            yield next(k for k, who in row["people"].items() if who == target)
    else:
        yield from simple_choices(menus, policy)


def _pairs(table):
    for base, charge, other in table.values():
        yield "fee", base, charge
        yield "fee", base, other
    for axis, left, right in (
        ("start", "original", "start"),
        ("start", "end", "both"),
        ("end", "original", "end"),
        ("end", "start", "both"),
        ("move", "original", "shifted"),
    ):
        for before, after in zip(table[left], table[right], strict=True):
            yield axis, before, after


def _table(rows):
    _require(
        rows.keys() == set(product(TIMINGS, PHASES, ORDERS)), "incomplete fee contrast"
    )
    out = Counter(sources=1)
    for timing, phase in product(TIMINGS, PHASES):
        values = [rows[timing, phase, k] for k in ORDERS]
        _require(len({r["target"] for r in values}) == 1, "winner changed with order")
        out.update(
            conditions=1,
            stable=int(len({r["person"] for r in values}) == 1),
            all_orders_correct=int(all(r["ok"] for r in values)),
        )
    for order in ORDERS:
        table = {t: [rows[t, p, order] for p in PHASES] for t in TIMINGS}
        base, end, start, both, moved = (
            tuple(c["target"] for c in row) for row in table.values()
        )
        a, b, c = base
        _require(
            a == c != b
            and both in ((b, b, a), (b, b, b))
            and moved in ((b, b, a), (b, b, b))
            and (end == start == base or end == start == both),
            "invalid fee interaction",
        )
        out.update(
            tables=1,
            tables_correct=int(all(r["ok"] for cells in table.values() for r in cells)),
            joint_change=int(end == base),
            both_flat=int(both[0] == both[2]),
            moved_flat=int(moved[0] == moved[2]),
        )
        for timing, triple in table.items():
            _, change, same = triple
            complete = int(all(r["ok"] for r in triple))
            out[timing + "_triples_correct"] += complete
            out.update(
                triples=1,
                triples_correct=complete,
                fees_correct=int(change["ok"] and same["ok"]),
                price_choices_differ=int(change["person"] != same["person"]),
            )
            for phase, cell in zip(PHASES, triple, strict=True):
                out[timing + "_" + phase + "_correct"] += int(cell["ok"])
                out["letter_" + cell["letter"]] += 1
                out.update(
                    decisions=1,
                    correct=int(cell["ok"]),
                    calendars=8,
                    points=cell["points"],
                    ceiling=cell["ceiling"],
                )
        for axis, left, right in _pairs(table):
            effect = "switch" if left["target"] != right["target"] else "stay"
            key = axis + "_" + effect
            out[key + "_pairs"] += 1
            out[key + "_correct"] += int(left["ok"] and right["ok"])
            out[key + "_changed"] += int(left["person"] != right["person"])
    out.update(
        regret=out["ceiling"] - out["points"],
        perfect_sources=int(out["tables_correct"] == len(ORDERS)),
    )
    return out


def balanced(household):
    """Weight each axis equally and balance switch and stay pairs within each home."""
    return mean(
        household[k + "_correct"] / household[k + "_pairs"]
        for axis in AXES
        for k in (axis + "_switch", axis + "_stay")
    )


def summarize(menus, choices):
    """Give every home equal weight, regardless of the number of source calendars."""
    rosters = {}
    families = defaultdict(lambda: defaultdict(dict))
    homes = {}
    for row, letter in zip(menus, choices, strict=True):
        home, source, split = row["home"], row["source_id"], row["split"]
        context = home, row["reply"], row["first"]
        _require(
            row["reply"] in REPLIES and rosters.setdefault(source, context) == context,
            "changed household or first reply",
        )
        _require(
            split in SPLITS and homes.setdefault(home, split) == split,
            "different household split",
        )
        _require(letter in tuple(LABELS), "invalid fee selection")
        cell = row["timing"], row["phase"], row["order"]
        grid = families[home][source]
        _require(cell not in grid, "repeated fee choice")
        target = winner(row)
        grid[cell] = {
            "letter": letter,
            "target": row["people"][target],
            "person": row["people"][letter],
            "ok": target == letter,
            "points": 4 * row["utilities"][letter],
            "ceiling": 4 * row["utilities"][target],
        }
    _require(families, "empty fee study")
    households = []
    totals = {s: Counter() for s in ("all", *SPLITS)}
    for home, sets in sorted(families.items()):
        counts = Counter(homes=1, letter_A=0, letter_B=0, letter_C=0)
        for grid in sets.values():
            counts.update(_table(grid))
        counts.update(perfect_homes=int(counts["perfect_sources"] == len(sets)))
        households.append(dict(home=home, split=homes[home], **counts))
        totals[homes[home]].update(counts)
        totals["all"].update(counts)
    means = {}
    for split in totals:
        chosen = [h for h in households if split == "all" or h["split"] == split]
        if chosen:
            means[split] = {
                "balanced": mean(balanced(h) for h in chosen),
                "complete": mean(h["tables_correct"] / h["tables"] for h in chosen),
                "both_prices": mean(h["fees_correct"] / h["triples"] for h in chosen),
                "points": mean(h["points"] / h["calendars"] for h in chosen),
            }
    return {
        "households": households,
        "totals": {s: dict(r) for s, r in totals.items()},
        "per_home": means,
    }


def comparisons(policies, models):
    rows = [
        {
            "home": h["home"],
            "split": h["split"],
            "arm": policy,
            "case": "all",
            "balanced": balanced(h),
            "complete": h["tables_correct"] / h["tables"],
            "points": h["points"] / h["calendars"],
        }
        for policy, report in policies.items()
        for h in report["households"]
    ]
    result = []
    for model, split, metric in product(
        models, SPLITS, ("balanced", "complete", "points")
    ):
        record = contrast(
            rows, model, "total_only", metric, split=split, reps=2000, seed=73
        )
        del record["sign_p"]
        result.append(record)
    return result
