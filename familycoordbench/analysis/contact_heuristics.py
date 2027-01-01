"""Compare five text-only contact rules on the frozen six-cell study.

These diagnostics were designed after inspecting the public tasks. The coarse
branches use the new development tables. Three parameter grids were selected
on the same development homes. The analyst had seen the earlier four-cell
tables, including the transfer homes. The legacy rule explicitly used their
full answer key. Transfer counts describe these public panels only.
"""

from __future__ import annotations

import argparse
import json
import re
import zlib
from collections import Counter, defaultdict
from itertools import combinations, product
from pathlib import Path

from ..experiments import boundary_cards as cards
from ..experiments import contact_boundary as trial
from ..experiments import second_contact
from ..records import check, digest, json_bytes, read_log, store
from .second_contact import LABELS, ORDERS, REPLIES, winner

PROTOCOL = "fcb-contact-heuristics/1"
SOURCE = "ff0683dc190d16505100aaea3c258a6ad6f08678372697e8210be13f8c1cb672"
SLOT = {"都没空": 0, "只早场": 1, "只晚场": 2, "两场均可": 3}


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _parse(message):
    """Use the displayed question alone. Names only bind a job to an option.

    A unique job weight doubles as its owner's role. Role 0 has no job.
    Each availability mask covers the early slot (bit 0) and/or late slot (bit 1).
    """
    _require(isinstance(message, str), "expected a Chinese question")
    lines = message.splitlines()
    _require(len(lines) == 8, "unexpected prompt")
    names, jobs, pair, letter = {}, {}, {}, {}
    for line in lines[1:4]:
        match = re.search(r"([1234]) 分，", line)
        _require(match, "missing task weight")
        weight = int(match[1])
        names[line.split("：")[0]] = weight
        t = [int(h) * 60 + int(m) for h, m in re.findall(r"(\d\d):(\d\d)", line)]
        resource = line.split("，")[-2]
        _require(
            len(t) == 4 and t[0] < t[1] and t[0] < t[2] < t[3] < 1440,
            "invalid slots",
        )
        jobs[weight] = (
            ((t[0], t[1]), (t[2], t[3])),
            None if resource == "无需物品" else resource,
        )
    first_name, _, reply = lines[4].partition("的实际答复：")
    answer = SLOT[reply.partition("。")[0]]
    seen = {first_name}
    for line in lines[5:]:
        person, replies = line[3:].split("：")
        _require(person not in seen and line[1:3] == ". ", "invalid candidate")
        seen.add(person)
        w = names.get(person, 0)
        pair[w] = tuple(sorted(SLOT[s] for s in replies.split(" / ")))
        letter[w] = line[0]
    first = names.get(first_name, 0)
    _require(names.keys() <= seen, "unknown task owner")
    _require(
        set(jobs) in ({1, 2, 3}, {2, 3, 4}) and len(names) == len(pair) == 3,
        "expected distinct job roles",
    )
    _require(
        set(pair) | {first} == set(jobs) | {0} and set(letter.values()) == set("ABC"),
        "invalid role mapping",
    )
    _require(
        all(len(set(p)) == len(p) == 2 for p in pair.values()), "missing availability"
    )
    return (jobs, first, answer, pair), letter


def _overlap(t, u):
    # Endpoints touching exactly are compatible.
    return t[0] < u[1] and u[0] < t[1]


def _coarse(x):
    """Development-designed branches. No assignment, pricing or resource checks.

    v is the 1- or 4-point job. A flexible candidate has one single-slot answer
    and another answer covering both slots. The first reply contributes just
    one bit: absent or available. Test job pairs directly, ignoring which slot
    a single-slot candidate actually offered.
    """
    jobs, _, f, pair = x
    v = 4 if 4 in jobs else 1

    def flexible(w):
        return 3 in pair.get(w, ()) and 0 not in pair[w]

    def ok(a, b, i=1, j=1):
        return not _overlap(jobs[a][0][i], jobs[b][0][j])

    def some(a, b):
        return any(ok(a, b, i, j) for i, j in product((0, 1), repeat=2))

    if flexible(3):
        if not f:
            return min(v, 3)
        return v if ok(v, 2) else 3
    if v == 4:
        if f:
            return 4
        prefer_four = some(2, 3) if flexible(4) else ok(2, 3) or not some(3, 4)
        return 4 if prefer_four else min(pair)
    if 3 in pair:
        return 3 if f and not ok(2, 3, 0, 1) else 2
    return 1 if not f and ok(2, 3, 0, 1) else 2


def _ways(x, candidate, second):
    """Individually possible jobs. Each option is (person, interval, item)."""
    jobs, first, f, _ = x
    result = {}
    for weight, (times, resource) in jobs.items():
        offers = [
            (who, interval, resource)
            for who, slots in ((first, f), (candidate, second))
            if who != weight
            for i, interval in enumerate(times)
            if slots & (1 << i)
        ]
        if offers:
            result[weight] = offers
    return result


def _conflict(a, b, items):
    same_actor = a[0] == b[0]
    shared_item = items and a[2] is not None and a[2] == b[2]
    return (same_actor or shared_item) and _overlap(a[1], b[1])


def _value(x, candidate, second, config):
    """Score one possible reply by a local heuristic. Neither heuristic uses fees.

    Pair penalty starts with the sum of independently possible job weights.
    Mark a pair if every combination conflicts. In the selected configuration,
    deduct only the largest of those pairs' lower weights (or zero). Do not
    require the choices for different pairs to agree on an assignment.

    Greedy visits jobs in descending weight. For each job, prefer the specified
    person, then their preferred slot. Keep the first nonconflicting offer,
    never reconsidering any earlier assignment. The selected configuration
    prefers the second person and the early slot, ignoring items.
    """
    kind, items, pick, method = config
    jobs, first, _, _ = x
    possible = _ways(x, candidate, second)
    if kind == "greedy":
        accepted = []
        total = 0
        preferred = first if pick == "first" else candidate

        def sort_key(offer):
            start = offer[1][0]
            return offer[0] != preferred, start if method == "early" else -start

        for w in sorted(possible, reverse=True):
            for option in sorted(possible[w], key=sort_key):
                if not any(_conflict(option, old, items) for old in accepted):
                    accepted.append(option)
                    total += w
                    break
        return total

    pairs = list(combinations(sorted(jobs), 2))
    if pick in (0, 1, 2):
        pairs = [pairs[pick]]
    elif pick in ("clock", "wclock"):
        # Supplementary single-pair controls only. "clock" favors lower combined
        # weight on an exact tie in proximity, "wclock" favors higher weight.
        def proximity(key):
            a, b = key
            gap = min(
                abs(t[0] - u[1])
                for i, j in ((a, b), (b, a))
                for t in jobs[i][0]
                for u in jobs[j][0]
            )
            return gap, -sum(key) if pick == "wclock" else sum(key)

        pairs = [min(pairs, key=proximity)]

    losses = [
        a
        for a, b in pairs
        if a in possible
        and b in possible
        and all(_conflict(t, u, items) for t in possible[a] for u in possible[b])
    ]
    if method == "max":
        deduction = max(losses, default=0)
    elif method == "unique":
        deduction = sum(set(losses))
    else:
        deduction = sum(losses)
    return sum(possible) - deduction


def _policy(config):
    def choose(x):
        # Two possible answers have equal probability. A tie goes to the
        # smallest owned weight, with role 0 preceding every actual owner.
        pair = x[3]
        return max(
            sorted(pair), key=lambda w: sum(_value(x, w, m, config) for m in pair[w])
        )

    return choose


GRIDS = {
    "pair_penalty": [
        ("pair", items, "all", method)
        for items in (False, True)
        for method in ("sum", "max", "unique")
    ],
    "greedy": [
        ("greedy", items, whom, slot)
        for items in (False, True)
        for whom in ("first", "second")
        for slot in ("early", "late")
    ],
    "single_pair_control": [
        ("pair", items, pick, "sum")
        for items in (False, True)
        for pick in (0, 1, 2, "clock", "wclock")
    ],
}


def _legacy(x):
    """Retrospective control using the earlier 4-cell design's labels.

    The old comparison tested exact equality. It now accepts a 0- or 1-minute
    gap in either direction. It also uses task presentation order, so its
    apparent success on the transfer split is not independent evidence.
    """
    jobs, _, f, opts = x
    v = 4 if 4 in jobs else 1
    p = {w: "".join(sorted("nxxb"[i] for i in answer)) for w, answer in opts.items()}

    def link(i, j):
        return any(
            u[0] - t[1] in (0, 1)
            for a, b in ((i, j), (j, i))
            for t in jobs[a][0]
            for u in jobs[b][0]
        )

    ab, x2, x3 = link(2, 3), link(v, 2), link(v, 3)
    top, middle, _ = jobs
    n, u, w = not f, top == v, middle == 2
    if 0 in p:
        if p[0] == "xx":
            return v if not n and (x3 if v == 4 else not ab) else 0
        if p[0] == "nx":
            return 1 if n and ab else 2
        return 0 if (not n and x3) or (n and not ab and (p[v] == "xx" or u)) else 4
    if v == 4:
        if p[3] == "bx":
            return 4 if not n and x2 else 3
        if not n:
            return 2 if w and x3 else 4
        return 4 if ab and not (u and w and p[3] == "nx") and not (u and x3) else 2
    if p[2] == "bx":
        return 2 if n or ab else (3 if "x" in p[v] else 1)
    if p[v] == "nx":
        return 3 if n or ab else 2
    return 1 if n or x2 or (p[3] == "xx" and ab) else 3


def select(menus):
    """Rank configurations on the 90 development questions in ABC order.

    Maximize complete homes, then correct cells. Exact ties go to the first
    configuration listed in GRIDS. The six orderings are the same decision.
    """
    dev = {}
    for row in menus:
        if row["split"] != "dev" or row["order"] != "ABC":
            continue
        key = row["home"], row["phase"], row["reply"]
        _require(key not in dev, "duplicate development cell")
        x, letters = _parse(row["prompt"][1])
        _require(
            letters == {v: k for k, v in row["owns"].items()}, "wrong candidate roles"
        )
        dev[key] = x, row["owns"][winner(row)]
    homes = {h for h, _, _ in dev}
    _require(
        len(homes) == 15 and dev.keys() == set(product(homes, cards.PHASES, REPLIES)),
        "expected the complete development panel",
    )
    configs, grid = {}, {}
    for name, candidates in GRIDS.items():
        ranking = []
        for cfg in candidates:
            choose = _policy(cfg)
            hits = Counter()
            for (home, _, _), (x, correct) in dev.items():
                hits[home] += choose(x) == correct
            ranking.append(
                {
                    "config": list(cfg),
                    "perfect": sum(v == 6 for v in hits.values()),
                    "correct": sum(hits.values()),
                }
            )
        grid[name] = ranking
        best = max(ranking, key=lambda r: (r["perfect"], r["correct"]))
        configs[name] = best["config"]
    return configs, grid


def _as_text(choose):
    def predict(message):
        try:
            x, letters = _parse(message)
            return letters[choose(x)]
        except (KeyError, IndexError) as error:
            raise ValueError("unsupported contact question") from error

    return predict


def rules(configs):
    """Bind configurations once. Each returned callable receives only the Chinese user text."""
    _require(configs.keys() == GRIDS.keys(), "expected three contact configurations")
    result = {"coarse": _as_text(_coarse)}
    for name, candidates in GRIDS.items():
        cfg = tuple(configs[name])
        _require(
            cfg in candidates and type(cfg[1]) is bool and type(cfg[2]) in (int, str),
            "unexpected contact rule",
        )
        result[name] = _as_text(_policy(cfg))
    result["legacy_posthoc"] = _as_text(_legacy)
    return result


def _evaluate(menus, paths, answers):
    # Verify the chosen bookings against all the compatible hidden calendars.
    scored = trial._score(menus, paths, answers)
    total = scored["totals"]["all"]
    _require(
        total["stable"] == total["conditions"] == 192, "order changed the chosen person"
    )
    fields = ("home", "split", "correct", "tables_correct", "points", "regret")
    return {
        "choices_sha256": digest(answers),
        "totals": scored["totals"],
        "households": [{k: row[k] for k in fields} for row in scored["households"]],
    }


def _load(root):
    """Accept exactly the frozen plan and its canonical menus and calendar records."""
    root = Path(root)
    plan = json.loads((root / "plan.json").read_bytes())
    check(root / "plan.json", json_bytes(plan))
    _require(
        digest(plan) == SOURCE and plan["protocol"] == cards.PROTOCOL,
        "expected the frozen six-cell plan",
    )
    menus = list(read_log(root / "menus.jsonl.gz"))
    paths = list(read_log(root / "paths.jsonl.gz"))
    _require(digest(menus) == plan["menus_sha256"], "changed contact questions")
    _require(digest(paths) == plan["paths_sha256"], "changed contact paths")
    return plan, menus, paths


def _fees(card):
    result = []
    for job in card["jobs"]:
        values = [o["fee"] for o in card["offers"] if o["job"] == job["id"]]
        _require(len(values) == 6 and len(set(values)) == 1, "inconsistent fees")
        result.append(values[0])
    return result


def _raise_fee(card, job):
    """Edit one displayed service consistently for every actor and both slots."""
    name = card["jobs"][job - 1]["id"]
    return dict(
        card, offers=[dict(o, fee=1) if o["job"] == name else o for o in card["offers"]]
    )


def _fee_edit(group, index, job):
    """One edit across three durations and two first replies, in the same home."""
    cells = []
    for phase in cards.PHASES:
        record = group[phase]
        changed = _raise_fee(record["card"], job)
        first = record["first"]
        new_scores = cards._utilities(changed, first)
        for reply in REPLIES:
            row = index[record["home"], phase, reply, "ABC"]
            before = {row["people"][k]: row["utilities"][k] for k in LABELS}
            after = new_scores[reply]
            _require(
                before.keys() == after.keys()
                and all(after[k] <= v for k, v in before.items()),
                "inconsistent fee effect",
            )
            cells.append(
                {
                    "phase": phase,
                    "reply": reply,
                    "before": before,
                    "after": after,
                    "original": cards._top(before),
                    "edited": cards._top(after),
                }
            )
    return cells


def _verify_edited(group, job, cells, index, predictions, policies, pairs):
    """Check that all six orders show just the new fee and all rules ignore it."""
    for cell in cells:
        phase, reply = cell["phase"], cell["reply"]
        record = group[phase]
        first = record["first"]
        changed = _raise_fee(record["card"], job)
        accepted = cards._answers(changed, first)[reply]
        for order in ORDERS:
            row = index[record["home"], phase, reply, order]
            prompt, people = second_contact._visible(changed, first, accepted, order)
            system, message = row["prompt"]
            original = message.splitlines()
            original[job] = original[job].replace("花费 0，", "花费 1，")
            _require(
                prompt == [system, "\n".join(original)] and people == row["people"],
                "fee intervention changed another field",
            )
            for name, choose in policies.items():
                earlier = predictions[row["id"]][name]
                later = choose(prompt[1])
                _require(later == earlier, "expected a fee-invariant rule")
                if cell["original"] != cell["edited"]:
                    a = people[earlier] == cell["original"]
                    b = people[later] == cell["edited"]
                    pairs[name].update(
                        pairs=1, before=int(a), after=int(b), both=int(a and b)
                    )


def fee_probe(menus, paths, predictions, policies):
    """Enumerate every single zero-to-one fee edit at the original positive budget.

    Select on exact optimal choices only. The five heuristic predictions play
    no part in deciding which edits qualify for the paired comparison.
    """
    index = {(r["home"], r["phase"], r["reply"], r["order"]): r for r in menus}
    homes = defaultdict(dict)
    for row in paths:
        homes[row["home"]][row["phase"]] = row
    counts = Counter()
    pairs = {name: Counter() for name in policies}
    skipped, screen, selected = [], [], []
    for home, group in sorted(homes.items()):
        ref = group["touch"]
        budget = ref["card"]["budget"]
        fees = _fees(ref["card"])
        _require(
            all(
                (r["card"]["budget"], _fees(r["card"])) == (budget, fees)
                for r in group.values()
            ),
            "fees differ between durations",
        )
        if not budget:
            skipped.append(home)
            continue
        _require(sorted(fees) == [0, 0, budget], "expected two free jobs")
        for job, fee in enumerate(fees, 1):
            if fee:
                continue
            cells = _fee_edit(group, index, job)
            ties = sum(c["edited"] is None for c in cells)
            switches = [
                c
                for c in cells
                if c["edited"] is not None and c["original"] != c["edited"]
            ]
            status = ("unchanged", "single", "multiple")[min(2, len(switches))]
            if ties:
                status = "tied"
            counts[status] += 1
            screen.append(
                {
                    "home": home,
                    "job": job,
                    "ties": ties,
                    "switches": len(switches),
                    "status": status,
                }
            )
            if status != "single":
                continue
            _verify_edited(group, job, cells, index, predictions, policies, pairs)
            switch = switches[0]
            selected.append(
                {
                    "home": home,
                    "split": ref["split"],
                    "budget": budget,
                    "job": job,
                    "fees": fees,
                    "fees_after": _fees(_raise_fee(ref["card"], job)),
                    "phase": switch["phase"],
                    "reply": switch["reply"],
                    "cells": cells,
                }
            )
    _require(
        len(homes) == 32 and len(skipped) == 4 and len(screen) == 56, "wrong fee panel"
    )
    return {
        "edit": "Raise one free job to 1 at fixed positive budget. Jobs start at 1 in display order.",
        "criterion": "Six unique winners after the edit. Exactly one must differ from the original.",
        "utilities": "Sum over two equally likely replies per person. Divide by two for expected points.",
        "positive_budget_homes": len(homes) - len(skipped),
        "zero_budget_homes": skipped,
        "trials": len(screen),
        "dispositions": dict(counts),
        "screen": screen,
        "selected": selected,
        "switched_pairs": len(selected) * len(ORDERS),
        "correct_on_switched_pairs": pairs,
        "limit": "A fee-invariant decision cannot answer both versions of a switched cell correctly.",
    }


def report(root):
    plan, menus, paths = _load(root)
    configs, grid = select(menus)
    policies = rules(configs)
    predictions = {
        row["id"]: {name: choose(row["prompt"][1]) for name, choose in policies.items()}
        for row in menus
    }
    results = {
        name: _evaluate(menus, paths, [predictions[r["id"]][name] for r in menus])
        for name in policies
    }
    return {
        "protocol": PROTOCOL,
        "source_protocol": plan["protocol"],
        "source_plan_sha256": SOURCE,
        "source_menus_sha256": plan["menus_sha256"],
        "source_paths_sha256": plan["paths_sha256"],
        "status": "Exploratory analysis after inspecting the earlier public four-cell panel.",
        "coarse": "Hand-written from the six-cell development examples.",
        "selection": "Maximize complete development homes, then correct ABC cells, then grid priority.",
        "legacy_posthoc": "Fitted to the full earlier panel including transfer households. "
        "The gap rule was adapted afterward. No independent holdout.",
        "chosen_configurations": configs,
        "dev_grid": grid,
        "results": results,
        "fee_probe": fee_probe(menus, paths, predictions, policies),
    }


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    output = cli.add_mutually_exclusive_group(required=True)
    output.add_argument("--out", type=Path)
    output.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    try:
        data = report(args.source)
        if args.verify:
            check(args.verify, json_bytes(data))
        else:
            store(args.out, data)
    except (
        OSError,
        ValueError,
        KeyError,
        IndexError,
        TypeError,
        EOFError,
        zlib.error,
    ) as error:
        cli.error(str(error))
    print(
        len(data["results"]),
        "rules,",
        len(data["fee_probe"]["selected"]),
        "fee contrasts",
    )


if __name__ == "__main__":
    main()
