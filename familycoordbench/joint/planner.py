"""Exact contact policies for three competing household requests."""
from __future__ import annotations

from fractions import Fraction
from itertools import combinations, product
from typing import NamedTuple


POLICIES = ("adaptive", "fixed", "greedy", "roster", "available")


class _Plan(NamedTuple):
    points: int
    fee: int
    indices: tuple[int, ...]
    mask: int


def _rows(card, key, count=None):
    rows = card.get(key)
    if (not isinstance(rows, list) or (count is not None and len(rows) != count)
            or any(not isinstance(r, dict) or not isinstance(r.get("id"), str)
                   or not r["id"].strip() for r in rows)
            or len({r["id"] for r in rows}) != len(rows)):
        raise ValueError(f"invalid {key}")
    return rows


def _integer(n, minimum=0):
    if type(n) is not int or n < minimum:
        raise ValueError("invalid time, weight, fee or budget")
    return n


def _conflict(a, b):
    overlap = max(a["start"], b["start"]) < min(a["end"], b["end"])
    shared = a["resource"] != "none" and a["resource"] == b["resource"]
    return overlap and (a["who"] == b["who"] or shared)


def _plans(jobs, offers, budget, names):
    """Include skipping each job. There are at most 7**3 assignments."""
    groups = {key: [None] for key in jobs}
    for job in jobs.values():
        if job.get("owner") not in names:
            raise ValueError("unknown owner")
        _integer(job.get("weight"))
    for i, offer in enumerate(offers):
        job, who = offer.get("job"), offer.get("who")
        if (not isinstance(job, str) or job not in jobs or who not in names
                or len(groups[job]) >= 7
                or not isinstance(offer.get("resource"), str) or not offer["resource"]):
            raise ValueError("invalid offer")
        _integer(offer.get("fee"))
        _integer(offer.get("end"), _integer(offer.get("start")) + 1)
        groups[job].append(i)

    plans = []
    for assignment in product(*groups.values()):
        indices = tuple(sorted(i for i in assignment if i is not None))
        items = [offers[i] for i in indices]
        fee = sum(o["fee"] for o in items)
        if fee > budget or any(o["who"] == jobs[o["job"]]["owner"] for o in items):
            continue
        if any(_conflict(a, b) for a, b in combinations(items, 2)):
            continue
        points = sum(jobs[o["job"]]["weight"] for o in items)
        plans.append(_Plan(points, fee, indices, sum(1 << i for i in indices)))
    return sorted(plans, key=lambda p: (-p.points, p.fee, p.indices))


def _mask(answer, allowed):
    if not isinstance(answer, (list, tuple)):
        raise ValueError("expected a list of accepted offers")
    mask = 0
    for key in answer:
        if not isinstance(key, str) or key not in allowed or mask & allowed[key]:
            raise ValueError("unknown, misattributed or repeated offer")
        mask |= allowed[key]
    return mask


def _add(a, b):
    return a[0] + b[0], a[1] + b[1], a[2] + b[2]


class Planner:
    """A public card plus observed replies suffice for every decision.

    The two masks in a state encode *who replied* and *what they accepted*.
    Even an empty answer consumes a contact. No hidden branch is an input.
    """
    def __init__(self, card):
        if (not isinstance(card, dict) or type(card.get("limit")) is not int
                or card["limit"] not in (2, 3)):
            raise ValueError("expected a two- or three-contact card")
        self._limit = card["limit"]
        members = _rows(card, "members", 4)
        self._names = tuple(m["id"] for m in members)
        self._roster = tuple(range(len(members)))
        jobs = {j["id"]: j for j in _rows(card, "jobs", 3)}
        offers = _rows(card, "offers")
        self._ids = tuple(o["id"] for o in offers)
        self._plans = _plans(jobs, offers, _integer(card.get("budget")), self._names)
        self._allowed, self._options = [], []
        for member in members:
            allowed = {o["id"]: 1 << i for i, o in enumerate(offers) if o["who"] == member["id"]}
            options = member.get("possibilities")
            if not isinstance(options, (list, tuple)) or len(options) != 2:
                raise ValueError("expected two equally likely possibilities")
            self._allowed.append(allowed)
            self._options.append(tuple(_mask(answer, allowed) for answer in options))
        self._available = sorted(self._roster, key=lambda i: -sum(map(bool, self._options[i])))
        # Keep caches local to the card. One instance can play every branch in any order.
        self._by_mask, self._decisions = {}, {}
        self._fixed = None

    def _state(self, replies):
        if not isinstance(replies, dict):
            raise ValueError("expected a mapping of observed replies")
        asked = accepted = 0
        for who, answer in replies.items():
            if who not in self._names:
                raise ValueError("unknown respondent")
            i = self._names.index(who)
            mask = _mask(answer, self._allowed[i])
            if mask not in self._options[i]:
                raise ValueError("reply differs from both possible answers")
            asked |= 1 << i
            accepted |= mask
        return asked, accepted

    def _best(self, accepted):
        if accepted not in self._by_mask:
            self._by_mask[accepted] = next(p for p in self._plans if p.mask & accepted == p.mask)
        return self._by_mask[accepted]

    def _ids_for(self, plan):
        return [self._ids[i] for i in plan.indices]

    def best(self, replies):
        """Return the best authorized assignment, ignoring the contact cap."""
        _, accepted = self._state(replies)
        plan = self._best(accepted)
        return plan.points, self._ids_for(plan)

    def _finish(self, asked, accepted):
        # Utilities are sums over all equiprobable completions of this state.
        # The multiplier also accounts for unobserved answers after an early stop.
        plan = self._best(accepted)
        n = asked.bit_count()
        scale = 1 << (len(self._names) - n)
        return plan.points * scale, -n * scale, -plan.fee * scale

    def _fixed_order(self):
        """Optimize one set before seeing any answers, including the empty set."""
        if self._fixed is None:
            best, order = self._finish(0, 0), ()
            for size in range(1, self._limit + 1):
                for group in combinations(self._roster, size):
                    asked = sum(1 << i for i in group)
                    value = (0, 0, 0)
                    for masks in product(*(self._options[i] for i in group)):
                        # Offer masks belonging to distinct people are disjoint.
                        value = _add(value, self._finish(asked, sum(masks)))
                    if value > best:
                        best, order = value, group
            self._fixed = order
        return self._fixed

    def _ask(self, policy, asked, accepted, i):
        def child(mask):
            state = asked | (1 << i), accepted | mask
            return self._finish(*state) if policy is None else self._decision(policy, *state)[0]
        a, b = self._options[i]
        return _add(child(a), child(b))

    def _decision(self, policy, asked, accepted):
        key = policy, asked, accepted
        if key not in self._decisions:
            self._decisions[key] = self._choose(policy, asked, accepted)
        return self._decisions[key]

    def _choose(self, policy, asked, accepted):
        stop = self._finish(asked, accepted)
        if asked.bit_count() >= self._limit:
            return stop, None
        if policy in ("adaptive", "greedy"):
            search = policy if policy == "adaptive" else None
            value, chosen = stop, None
            for i in self._roster:
                if asked & (1 << i):
                    continue
                proposal = self._ask(search, asked, accepted, i)
                if proposal > value:
                    value, chosen = proposal, i
            if policy == "greedy" and chosen is not None:
                # Selection looks one question ahead. Scoring follows the actual policy.
                value = self._ask(policy, asked, accepted, chosen)
            return value, chosen

        order = self._fixed_order() if policy == "fixed" else (
            self._available if policy == "available" else self._roster)
        chosen = next((i for i in order if not asked & (1 << i)), None)
        if chosen is None:
            return stop, None
        value = self._ask(policy, asked, accepted, chosen)
        if policy != "fixed" and value <= stop:
            return stop, None
        return value, chosen

    def act(self, replies, policy="adaptive"):
        """Ask one uncontacted person or finish with a fresh list of accepted IDs."""
        if policy not in POLICIES:
            raise ValueError("unknown policy")
        asked, accepted = self._state(replies)
        if asked.bit_count() > self._limit:
            raise ValueError("contact limit exceeded")
        _, chosen = self._decision(policy, asked, accepted)
        if chosen is None:
            return dict(op="finish", offers=self._ids_for(self._best(accepted)))
        return dict(op="ask", who=self._names[chosen])

    def expected(self, policy="adaptive"):
        """Exact ex ante expected total weight of the policy from an empty history."""
        if policy not in POLICIES:
            raise ValueError("unknown policy")
        value, _ = self._decision(policy, 0, 0)
        return Fraction(value[0], 1 << len(self._names))
