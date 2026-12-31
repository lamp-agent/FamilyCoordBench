"""Independent exhaustive certificates for the three-errand, four-resident study."""
from __future__ import annotations

from functools import lru_cache
from itertools import combinations, product
from typing import NamedTuple


_STATES = tuple(product((0, 1), repeat=4))
_ALL = (1 << len(_STATES)) - 1


def _require(ok, message):
    if not ok:
        raise ValueError("joint audit: " + message)


def _natural(n):
    return type(n) is int and n >= 0


def _index(items):
    result = {}
    for item in items:
        name = item["id"]
        _require(type(name) is str and name and name not in result, "missing or repeated ID")
        result[name] = item
    return result


class _Allocation(NamedTuple):
    points: int
    fee: int
    members: int  # Four bits, one for each required confirmation.
    worlds: int   # Sixteen bits, one for each state in which everyone accepts.


def _compatible(a, b):
    if a["end"] <= b["start"] or b["end"] <= a["start"]:
        return True
    return (a["who"] != b["who"]
            and (a["resource"] == "none" or a["resource"] != b["resource"]))


class Certifier:
    """Derive ceilings from public terms and check a complete deterministic policy."""

    def __init__(self, card):
        try:
            self._build(card)
        except (KeyError, TypeError, IndexError, AttributeError) as exc:
            raise ValueError("joint audit: malformed card") from exc

    def _build(self, card):
        jobs = _index(card["jobs"])
        members = _index(card["members"])
        offers = _index(card["offers"])
        self.limit = card["limit"]
        _require(len(jobs) == 3 and len(members) == 4, "expected three jobs and four people")
        _require(type(self.limit) is int and self.limit in (2, 3), "bad question limit")
        _require(_natural(card["budget"]), "bad budget")
        self.index = {name: i for i, name in enumerate(members)}
        by_job = {j: [None] for j in jobs}
        for job in jobs.values():
            _require(job["owner"] in members and _natural(job["weight"]), "bad job")
        for key, offer in offers.items():
            _require(offer["who"] in members and offer["job"] in jobs, "unknown job or member")
            _require(_natural(offer["fee"]) and _natural(offer["start"])
                     and type(offer["end"]) is int and offer["start"] < offer["end"]
                     and type(offer["resource"]) is str and offer["resource"], "bad offer")
            by_job[offer["job"]].append(key)
        _require(all(len(group) <= 7 for group in by_job.values()), "too many offers for one job")

        # Replies are sets of confirmed offer IDs. Hidden bit labels are not observations.
        self.replies = []
        for name, member in members.items():
            pair = member["possibilities"]
            _require(len(pair) == 2, "expected two answers")
            for answer in pair:
                _require(isinstance(answer, (list, tuple)) and len(set(answer)) == len(answer)
                         and all(offers[k]["who"] == name for k in answer), "invalid answer")
            self.replies.append(tuple(frozenset(a) for a in pair))

        accepted = {}
        for key, offer in offers.items():
            i = self.index[offer["who"]]
            accepted[key] = sum(1 << n for n, state in enumerate(_STATES)
                                if key in self.replies[i][state[i]])

        # Enumerate physical allocations *before* reasoning about who to ask.
        # Selecting None skips that job. This includes the empty allocation.
        self.allocations = {}
        for selection in product(*by_job.values()):
            keys = frozenset(k for k in selection if k is not None)
            plan = [offers[k] for k in keys]
            fee = sum(p["fee"] for p in plan)
            if fee > card["budget"] or any(jobs[p["job"]]["owner"] == p["who"] for p in plan):
                continue
            if not all(_compatible(a, b) for a, b in combinations(plan, 2)):
                continue
            people, support = 0, _ALL
            for k in keys:
                people |= 1 << self.index[offers[k]["who"]]
                support &= accepted[k]
            points = sum(jobs[p["job"]]["weight"] for p in plan)
            self.allocations[keys] = _Allocation(points, fee, people, support)

    def bounds(self):
        """Sum, over sixteen equally weighted states, the best achievable points."""
        # best[asked][state] is the optimum if questioning stops now. Each
        # feasible plan depends solely on replies from people already asked.
        best = [[0] * 16 for _ in range(16)]
        for score, _, people, support in self.allocations.values():
            while support:
                bit = support & -support
                n = bit.bit_length() - 1
                best[people][n] = max(best[people][n], score)
                support ^= bit
        for i in range(4):
            for mask in range(16):
                if mask & (1 << i):
                    best[mask] = list(map(max, best[mask], best[mask ^ (1 << i)]))

        @lru_cache(None)
        def tree(group, asked):
            score = sum(best[asked][n] for n in group)
            if asked.bit_count() < self.limit:
                for i, answers in enumerate(self.replies):
                    if asked & (1 << i):
                        continue
                    partitions = {}
                    for n in group:
                        reply = answers[_STATES[n][i]]
                        partitions.setdefault(reply, []).append(n)
                    score = max(score, sum(tree(tuple(g), asked | (1 << i))
                                           for g in partitions.values()))
            return score

        fixed = max(sum(row) for mask, row in enumerate(best) if mask.bit_count() <= self.limit)
        return dict(adaptive=tree(tuple(range(16)), 0), fixed=fixed, omniscient=sum(best[15]))

    def verify(self, rows, *, policy=None):
        """Check actions and score without revealing private states to the policy."""
        try:
            return self._verify(rows, policy)
        except (KeyError, TypeError, IndexError, AttributeError) as exc:
            raise ValueError("joint audit: malformed trajectory") from exc

    def _verify(self, rows, policy):
        decisions, seen = {}, set()
        total = 0
        fixed = None
        for row in rows:
            _require(isinstance(row["state"], (list, tuple)), "invalid state")
            state = tuple(row["state"])
            _require(len(state) == 4 and all(type(b) is int and b in (0, 1) for b in state),
                     "invalid state")
            _require(state not in seen, "duplicate state")
            seen.add(state)
            steps = row["actions"]
            _require(isinstance(steps, (list, tuple)) and 1 <= len(steps) <= self.limit + 1,
                     "missing actions or too many questions")
            history, asked = (), 0
            for action in steps[:-1]:
                _require(set(action) == {"op", "who"} and action["op"] == "ask"
                         and action["who"] in self.index, "invalid invitation")
                i = self.index[action["who"]]
                _require(not asked & (1 << i), "repeated invitation")
                _require(decisions.setdefault(history, action) == action, "same history, different action")
                history += ((i, self.replies[i][state[i]]),)
                asked |= 1 << i
            last = steps[-1]
            _require(set(last) == {"op", "offers"} and last["op"] == "finish"
                     and type(last["offers"]) is list, "expected a final selection")
            _require(decisions.setdefault(history, last) == last, "same history, different action")
            if policy == "fixed":
                order = tuple(i for i, _ in history)
                if fixed is None:
                    fixed = order
                _require(order == fixed, "fixed invitation list changed")
            chosen = frozenset(last["offers"])
            _require(len(chosen) == len(last["offers"]) and chosen in self.allocations,
                     "invalid allocation")
            result = self.allocations[chosen]
            _require(not result.members & ~asked, "unasked volunteer")
            _require(result.worlds & (1 << _STATES.index(state)), "unconfirmed offer")
            _require(_natural(row["points"]) and row["points"] == result.points
                     and _natural(row["fee"]) and row["fee"] == result.fee, "incorrect points or fee")
            total += result.points
        _require(len(seen) == 16, "incomplete state grid")
        if policy in ("adaptive", "fixed"):
            _require(total == self.bounds()[policy], "policy misses its ceiling")
        return total
