"""Recount the second-contact study population from the original public cards.

Only the public job descriptions, people and offers enter this calculation.
No model, reference planner, experiment generator or saved trajectory is used.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from itertools import combinations, product
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from familycoordbench.households.catalog import seeds
from familycoordbench.joint.cards import card

# A reply is a bit mask (1 early, 2 late). The order of the two replies in
# the original card carries no information, since both are equally likely.
REPLIES = tuple(combinations(range(4), 2))
CONFIGURATIONS = tuple(product(range(len(REPLIES)), repeat=4))
DELAYS = (5, 10, 15, 20, 25)


def _profiles(public):
    """Recover the reply codes by matching entire lists of accepted offers."""
    periods = {}
    for job in public["jobs"]:
        offers = [o for o in public["offers"] if o["job"] == job["id"]]
        starts = sorted({o["start"] for o in offers})
        if len(starts) != 2 or any(o["who"] == job["owner"] for o in offers):
            raise ValueError("unexpected owner or time windows")
        for o in offers:
            periods[o["id"]] = 1 << starts.index(o["start"])

    by_person, original = [], []
    for person in public["members"]:
        offers = [o for o in public["offers"] if o["who"] == person["id"]]
        replies = [[o for o in offers if m & periods[o["id"]]] for m in range(4)]
        masks = {
            frozenset(o["id"] for o in items): mask
            for mask, items in enumerate(replies)
        }
        if len(masks) != 4:
            raise ValueError("indistinguishable replies")
        pair = sorted(masks[frozenset(ids)] for ids in person["possibilities"])
        original.append(REPLIES.index(tuple(pair)))
        by_person.append(replies)
    return by_person, tuple(original)


def _incompatible(a, b):
    if a["end"] <= b["start"] or b["end"] <= a["start"]:
        return False
    return a["who"] == b["who"] or (a["resource"] == b["resource"] != "none")


def _best(offers, budget, weights):
    """Enumerate all affordable, compatible bookings, including the empty one."""
    result = 0
    for size in range(1, len(weights) + 1):
        for batch in combinations(offers, size):
            jobs = {o["job"] for o in batch}
            if len(jobs) != size or sum(o["fee"] for o in batch) > budget:
                continue
            if any(_incompatible(a, b) for a, b in combinations(batch, 2)):
                continue
            result = max(result, sum(weights[j] for j in jobs))
    return result


def _scores(public, profiles):
    """Index twice the conditional mean by first person, answer, candidate, code."""
    weights = {job["id"]: job["weight"] for job in public["jobs"]}
    result = [[{} for _ in range(4)] for _ in profiles]
    for i, j in combinations(range(len(profiles)), 2):
        # The final allocation can use the actual answers of both people.
        # Choosing j may use i's answer but must average over j's two answers.
        grid = [
            [_best(p + q, public["budget"], weights) for q in profiles[j]]
            for p in profiles[i]
        ]
        for a in range(4):
            result[i][a][j] = tuple(grid[a][x] + grid[a][y] for x, y in REPLIES)
            result[j][a][i] = tuple(grid[x][a] + grid[y][a] for x, y in REPLIES)
    return result


def _winners(scores, config):
    values = {j: row[config[j]] for j, row in scores.items()}
    maximum = max(values.values())
    return {j for j, value in values.items() if value == maximum}


def _classify(scores, first, config):
    a, b = REPLIES[config[first]]
    left = _winners(scores[first][a], config)
    right = _winners(scores[first][b], config)
    label = "stay" if left & right else "switch"
    return label if len(left) == len(right) == 1 else label + "_tie"


def _paired(low, high, first):
    """Visit each low-switch to high-switch pair at Hamming distance one once."""
    for x in low:
        for j, code in enumerate(x):
            if j == first:
                continue
            for replacement in range(len(REPLIES)):
                if replacement != code:
                    y = x[:j] + (replacement,) + x[j + 1 :]
                    if y in high:
                        yield x, y


def _rank(original, first, x, y):
    dx = sum(a != b for a, b in zip(x, original, strict=True))
    dy = sum(a != b for a, b in zip(y, original, strict=True))
    return dx + dy, max(dx, dy), first, x, y


def _one_reply(x, y):
    """Exactly one person's pair must differ in exactly one possible reply."""
    changes = [(a, b) for a, b in zip(x, y, strict=True) if a != b]
    if len(changes) != 1:
        return False
    a, b = changes[0]
    return len(set(REPLIES[a]) & set(REPLIES[b])) == 1


def _postpone(public, job, minutes):
    """Move every volunteer's late offer for just this task, preserving duration."""
    late = max(o["start"] for o in public["offers"] if o["job"] == job)
    offers = [
        dict(o, start=o["start"] + minutes, end=o["end"] + minutes)
        if o["job"] == job and o["start"] == late
        else o
        for o in public["offers"]
    ]
    return dict(public, offers=offers)


def _delayed_scores(cards):
    """Build the time variants once per household, not once per match."""
    public = cards[1]
    result = {}
    cache = {}
    for minutes in DELAYS:
        result[minutes] = {}
        for job in public["jobs"]:
            name = job["id"]
            shifted = _postpone(public, name, minutes)
            # Delaying the late slot cannot change which offers each answer
            # accepts. Timing affects allocations only through pair conflicts.
            conflicts = tuple(
                _incompatible(a, b) for a, b in combinations(shifted["offers"], 2)
            )
            if conflicts not in cache:
                profiles, _ = _profiles(shifted)
                cache[conflicts] = {v: _scores(c, profiles) for v, c in cards.items()}
            result[minutes][name] = cache[conflicts]
    return result


def _delay(seed, first, x, y, scores, delayed):
    """Find a changed winner and an unchanged winner at the same delay.

    Prefer a first person who is able to help, even if this requires a
    longer delay. A tie under the other answer does not rule out a match.
    """
    options = []
    for minutes, jobs in delayed.items():
        for panel, config in (("low", x), ("high", y)):
            for value, score in scores.items():
                for reply in REPLIES[config[first]]:
                    target = _winners(score[first][reply], config)
                    if len(target) != 1:
                        raise ValueError("expected a unique original winner")
                    changed, unchanged = [], []
                    for job, variants in jobs.items():
                        new = _winners(variants[value][first][reply], config)
                        if len(new) == 1:
                            (unchanged if new == target else changed).append(job)
                    for change, same in product(changed, unchanged):
                        scenario = panel, value, reply, change, same
                        key = ["window", seed, *scenario]
                        digest = hashlib.sha256(
                            json.dumps(key, separators=(",", ":")).encode()
                        ).digest()
                        options.append((reply == 0, minutes, digest, scenario))
    if not options:
        return None
    _, minutes, _, (panel, value, reply, change, same) = min(options)
    return {
        "panel": panel,
        "value": value,
        "reply": reply,
        "minutes": minutes,
        "change": change,
        "same": same,
    }


def _home(seed, counts):
    low, high = (card(seed, 2, value) for value in (1, 4))
    if any(low[k] != high[k] for k in ("members", "budget", "offers")):
        raise ValueError("priority changes the contact problem")
    profiles, original = _profiles(low)
    cards = {1: low, 4: high}
    scores = {v: _scores(public, profiles) for v, public in cards.items()}
    pairs = single = timed = 0
    best = chosen = delayed = None
    for first in range(4):
        counts.update(_classify(s, first, original) for s in scores.values())
        switch_low, switch_high = [], set()
        for config in CONFIGURATIONS:
            a = _classify(scores[1], first, config)
            if a not in ("switch", "stay"):
                continue
            b = _classify(scores[4], first, config)
            if (a, b) == ("switch", "stay"):
                switch_low.append(config)
            if (a, b) == ("stay", "switch"):
                switch_high.add(config)
        for x, y in _paired(switch_low, switch_high, first):
            pairs += 1
            if not _one_reply(x, y):
                continue
            single += 1
            if delayed is None:
                delayed = _delayed_scores(cards)
            delay = _delay(seed, first, x, y, scores, delayed)
            if delay is None:
                continue
            timed += 1
            # _delay already resolved minutes and digest for this unique pair.
            rank = delay["reply"] == 0, _rank(original, first, x, y)
            if best is None or rank < best:
                best, chosen = rank, delay
    if best is None:
        return None
    _, (_, _, first, x, y) = best
    return {
        "first": low["members"][first]["id"],
        "low": list(x),
        "high": list(y),
        "pairs": pairs,
        "single": single,
        "timed": timed,
        "delay": chosen,
    }


def recount():
    """Compute the full support, including original cards with tied optima."""
    counts, eligible = Counter(), {}
    for seed in seeds():
        row = _home(seed, counts)
        if row is not None:
            eligible[str(seed)] = row
    return {"eligible": eligible, "original": dict(counts)}


def _unique(items):
    values = dict(items)
    if len(values) != len(items):
        raise ValueError("duplicate JSON field")
    return values


def _verify(plan, expected):
    data = json.loads(plan.read_bytes(), object_pairs_hook=_unique)
    if not isinstance(data, dict) or "support" not in data:
        raise ValueError("missing plan support")
    # Python treats true and 1 as equal. Require the same JSON types as well.
    if json.dumps(data["support"], sort_keys=True, allow_nan=False) != json.dumps(
        expected, sort_keys=True
    ):
        raise ValueError("second-contact support differs from the independent count")


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--verify", type=Path, help="compare only the support object in this plan"
    )
    args = cli.parse_args(argv)
    try:
        data = recount()
        if args.verify is not None:
            _verify(args.verify, data)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        cli.error(str(exc))
    homes = data["eligible"]
    summary = {
        "homes": len(homes),
        "splits": {
            s: sum(str(h) in homes for h in seeds(s)) for s in ("dev", "transfer")
        },
        "pairs": sum(r["pairs"] for r in homes.values()),
        "single": sum(r["single"] for r in homes.values()),
        "timed": sum(r["timed"] for r in homes.values()),
        "original": data["original"],
        "verified": args.verify is not None,
    }
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
