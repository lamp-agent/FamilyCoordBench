"""Public request sets and private availability branches for joint allocation."""

from __future__ import annotations

from itertools import combinations, product

from ..households.catalog import household, task_for
from ..records import digest

TIMES = (19 * 60 + 55, 20 * 60 + 20)
WORLDS = tuple(product((0, 1), repeat=4))
LIMITS = (2, 3)
VALUES = (1, 4)
CALENDARS = tuple(combinations(((), (0,), (1,), (0, 1)), 2))


def _order(seq, seed, *key):
    return sorted(seq, key=lambda item: digest(["joint", seed, *key, item]))


def materials(seed):
    """Different jobs within the same public split, each with a different owner."""
    people = household(seed)["members"]
    owners = _order([p["id"] for p in people], seed, "owners")
    tasks = [task_for(seed, i) for i in range(3)]
    return [(f"j{i}", owners[i], t) for i, t in enumerate(tasks)]


def card(seed, limit, value, language="zh"):
    """The two cards for a priority pair differ at exactly one public weight."""
    if (
        type(value) is not int
        or value not in VALUES
        or type(limit) is not int
        or limit not in LIMITS
        or language not in ("en", "zh")
    ):
        raise ValueError("unknown joint request condition")
    household_members = household(seed)["members"]
    people = _order(household_members, seed, "roster")
    jobs, offers, members = [], [], []
    suffix = "_en" if language == "en" else ""
    weights = _order(range(3), seed, "priorities")
    slots = {}
    tasks = materials(seed)
    for i, (job, owner, task) in enumerate(tasks):
        jobs.append(
            dict(
                id=job,
                owner=owner,
                title=task["task" + suffix],
                weight=(value, 2, 3)[weights[i]],
                service=task["service"],
            )
        )
        for p in people:
            who = p["id"]
            if who == owner:
                continue
            for slot, at in enumerate(TIMES):
                offers.append(
                    dict(
                        job=job,
                        who=who,
                        slot=slot,
                        start=at - task["travel"],
                        end=at + task["duration"],
                        resource=task["resource"],
                        fee=task["fee"],
                    )
                )
    offers = _order(offers, seed, "offers")
    for i, offer in enumerate(offers):
        offer["id"] = f"p{i:02d}"
        slots[offer["id"]] = offer.pop("slot")
    for p in people:
        who = p["id"]
        alternatives = _order(CALENDARS, seed, "calendars", who)[0]
        profiles = []
        for allowed in _order(alternatives, seed, "pattern", who):
            profiles.append([r["id"] for r in offers if r["who"] == who and slots[r["id"]] in allowed])
        if profiles[0] == profiles[1]:
            raise ValueError("an uninformative member calendar")
        members.append(dict(id=who, name=p["name" + suffix], possibilities=profiles))
    fees = [t["fee"] for _, _, t in tasks]
    budget = max(max(fees), 3 * sum(fees) // 4)
    return dict(limit=limit, budget=budget, jobs=jobs, offers=offers, members=members)


def replies_for(public, state):
    if (
        not isinstance(state, (tuple, list))
        or len(state) != 4
        or not all(type(bit) is int and bit in (0, 1) for bit in state)
    ):
        raise ValueError("invalid private calendar selection")
    return {
        p["id"]: list(p["possibilities"][bit]) for p, bit in zip(public["members"], state, strict=True)
    }
