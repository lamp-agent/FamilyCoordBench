"""Find paired availability settings where changing one priority reverses the need to switch.

We keep the original services, owners, prices, resources and all jobs. A
separate pair of timing probes delays just one late slot by the same amount
on two different jobs. Screening consults no model decisions.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations, product

from ..households.catalog import seeds
from ..joint.audit import Certifier
from ..joint.cards import VALUES, card
from ..joint.environment import prepare
from ..records import digest

# 0 unavailable, 1 early, 2 late, 3 both. A profile is an unordered pair of possible answers.
PROFILES = tuple(combinations(range(4), 2))
PANELS = ("low", "high")
MINUTES = (5, 10, 15, 20, 25)


def _patterns(public):
    starts = {}
    for offer in public["offers"]:
        starts.setdefault(offer["job"], set()).add(offer["start"])
    if any(len(v) != 2 for v in starts.values()):
        raise ValueError("expected two time windows per job")
    result = []
    for member in public["members"]:
        offers = [o for o in public["offers"] if o["who"] == member["id"]]
        early = [o["id"] for o in offers if o["start"] == min(starts[o["job"]])]
        late = [o["id"] for o in offers if o["start"] == max(starts[o["job"]])]
        result.append([[], early, late, [o["id"] for o in offers]])
    return result


def _original(public, patterns):
    return tuple(
        PROFILES.index(tuple(sorted(choices.index(v) for v in m["possibilities"])))
        for m, choices in zip(public["members"], patterns, strict=True)
    )


def _values(public, patterns):
    """Precompute twice the conditional score for every possible second person.

    The certifier enumerates physically feasible allocations including the
    empty one before filtering by availability. Replace that filter with the
    two answers under consideration, ignoring the original calendar draws.
    """
    plans = Certifier(public).allocations
    lookup = {}
    for i, j in combinations(range(4), 2):
        for x, y in product(range(4), repeat=2):
            confirmed = set(patterns[i][x] + patterns[j][y])
            best = max(plan.points for ids, plan in plans.items() if ids <= confirmed)
            lookup[i, x, j, y] = lookup[j, y, i, x] = best
    return {
        (i, x, j): tuple(lookup[i, x, j, a] + lookup[i, x, j, b] for a, b in PROFILES)
        for i, x, j in product(range(4), repeat=3)
        if i != j
    }


def _winners(values, first, others, profiles):
    result = []
    for answer in range(4):
        scores = {
            j: values[first, answer, j][p]
            for j, p in zip(others, profiles, strict=True)
        }
        top = max(scores.values())
        result.append({j for j, score in scores.items() if score == top})
    return result


def _screen(priority, original, census, first):
    """Index strict switch/stay cases by the first person's profile."""
    rest = [i for i in range(4) if i != first]
    groups = defaultdict(lambda: (set(), set()))
    for others in product(range(len(PROFILES)), repeat=3):
        winners = [_winners(v, first, rest, others) for v in priority]
        if others == tuple(original[j] for j in rest):
            x, y = PROFILES[original[first]]
            for best in winners:
                name = "stay" if best[x] & best[y] else "switch"
                tie = len(best[x]) != 1 or len(best[y]) != 1
                census[name + ("_tie" if tie else "")] += 1
        for index, (x, y) in enumerate(PROFILES):
            if any(len(best[k]) != 1 for best in winners for k in (x, y)):
                continue
            lo, hi = (best[x] != best[y] for best in winners)
            if lo == hi:
                continue
            vector = list(others)
            vector.insert(first, index)
            groups[index][0 if lo else 1].add(tuple(vector))
    for lows, highs in groups.values():
        for low in lows:
            for change in rest:
                for new in range(len(PROFILES)):
                    high = (*low[:change], new, *low[change + 1 :])
                    if high in highs:
                        yield first, low, high


def _distance(left, right):
    return sum(x != y for x, y in zip(left, right, strict=True))


def _delay(public, job, minutes):
    """Move every offer for the same late slot. Keep its duration unchanged."""
    if minutes not in MINUTES:
        raise ValueError("unexpected delay")
    late = max(o["start"] for o in public["offers"] if o["job"] == job)
    offers = []
    for row in public["offers"]:
        if row["job"] == job and row["start"] == late:
            row = dict(row, start=row["start"] + minutes, end=row["end"] + minutes)
        offers.append(row)
    return dict(public, offers=offers)


def _best(matrix, first, answer, config):
    scores = {
        j: matrix[first, answer, j][code] for j, code in enumerate(config) if j != first
    }
    best = max(scores.values())
    return (
        next(k for k, v in scores.items() if v == best)
        if list(scores.values()).count(best) == 1
        else None
    )


def _probes(home, pair, priority, shifts):
    first, low, high = pair
    for panel, config in zip(PANELS, (low, high), strict=True):
        for value, base in zip(VALUES, priority, strict=True):
            for reply in PROFILES[config[first]]:
                original = _best(base, first, reply, config)
                for minutes in MINUTES:
                    same, change = [], []
                    for job, matrix in shifts[value, minutes].items():
                        new = _best(matrix, first, reply, config)
                        if new is not None:
                            (same if new == original else change).append(job)
                    for a, b in product(change, same):
                        key = digest(["window", home, panel, value, reply, a, b])
                        yield (
                            (not reply, minutes, key),
                            {
                                "panel": panel,
                                "value": value,
                                "reply": reply,
                                "minutes": minutes,
                                "change": a,
                                "same": b,
                            },
                        )


def support():
    """Keep one deterministically selected pair per eligible household."""
    counts, selected = Counter(), {}
    for home in seeds():
        low, high = (card(home, 2, value) for value in VALUES)
        if any(low[k] != high[k] for k in low if k != "jobs"):
            raise ValueError("priority also changed the schedule")
        patterns = _patterns(low)
        original = _original(low, patterns)
        priority = [_values(c, patterns) for c in (low, high)]
        pairs = [
            row for i in range(4) for row in _screen(priority, original, counts, i)
        ]
        if not pairs:
            continue

        single = [
            (first, a, b)
            for first, a, b in pairs
            if all(
                set(PROFILES[i]) & set(PROFILES[j]) for i, j in zip(a, b, strict=True)
            )
        ]
        shifts = {
            (value, minutes): {
                job["id"]: _values(_delay(public, job["id"], minutes), patterns)
                for job in public["jobs"]
            }
            for value, public in zip(VALUES, (low, high), strict=True)
            for minutes in MINUTES
        }
        timed = {}
        for pair in single:
            best = min(
                _probes(home, pair, priority, shifts),
                key=lambda row: row[0],
                default=None,
            )
            if best:
                timed[pair] = best[1]
        if not timed:
            continue

        def rank(pair, original=original):
            first, a, b = pair
            changes = [_distance(v, original) for v in (a, b)]
            return sum(changes), max(changes), first, a, b

        # Prefer an observed offer of help when feasible, so moving a late
        # slot tests coordination between two potential volunteers.
        def choose(pair, timed=timed, rank=rank):
            return not timed[pair]["reply"], rank(pair)

        first, a, b = min(timed, key=choose)
        selected[str(home)] = {
            "first": low["members"][first]["id"],
            "low": list(a),
            "high": list(b),
            "pairs": len(pairs),
            "single": len(single),
            "timed": len(timed),
            "delay": timed[first, a, b],
        }
    return {"eligible": selected, "original": dict(counts)}


def material(home, panel, value, pair, timing="base"):
    """Create a fresh simulator card. Keep the order of unchanged answers matched."""
    if panel not in PANELS or value not in VALUES:
        raise ValueError("unknown contact condition")
    public, terms = prepare(home, 2, value, "zh")
    patterns = _patterns(public)
    for pos, member in enumerate(public["members"]):
        choices = patterns[pos]
        indices = list(PROFILES[pair[panel][pos]])
        left, right = (PROFILES[pair[k][pos]] for k in PANELS)
        if left != right:
            (common,) = set(left) & set(right)
            indices.sort(key=lambda k, shared=common: k != shared)
        if int(digest(["reply-slot", home, member["id"]]), 16) % 2:
            indices.reverse()
        member["possibilities"] = [choices[k] for k in indices]
    if timing != "base":
        probe = pair["delay"]
        if timing not in ("change", "same") or (panel, value) != (
            probe["panel"],
            probe["value"],
        ):
            raise ValueError("unknown delay condition")
        public = _delay(public, probe[timing], probe["minutes"])
    return public, terms
