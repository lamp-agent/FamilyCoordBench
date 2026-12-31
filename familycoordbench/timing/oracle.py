"""Offline reachability for the twelve-minute handoff, independent of the simulator.

This is a hindsight certificate, never a decision rule for the assistant.
"""
from __future__ import annotations

from functools import lru_cache
from itertools import permutations

from fcb.sim.handoff.stories import stories


_HOMES = {s["home"]: (s["state"] == "maybe_yes", s["sent"])
          for s in stories() if s["state"] in ("yes", "maybe_yes")}


def _check(case):
    if (not isinstance(case, dict)
            or case.keys() != {"home", "short", "notice", "shock", "route"}
            or type(case["home"]) is not int or case["home"] not in _HOMES
            or any(type(case[k]) is not bool for k in ("short", "notice", "shock"))
            or case["route"] not in ("owner", "direct", "reserve")):
        raise ValueError("expected a valid Friday timing case")


def impossible(case: dict) -> bool:
    """An alternate cannot receive an owner-only detail before becoming eligible.

    The alternate can register no earlier than minute 6. With the holder
    leaving then, no new receipt is possible unless there is a direct route
    or a prior receipt. Conversely the first volunteer can always register by
    2 and obtain the detail by 5. A reachable holder can inform an alternate
    by 9, and a permitted direct send can arrive by 8.
    """
    _check(case)
    return case["short"] and case["shock"] and case["route"] == "owner"


@lru_cache(maxsize=48)
def _schedule(ask, sent, short, shock, route):
    """Try every order of the indispensable jobs with earliest-start scheduling.

    Only the first registration is due before review. Keep that registration,
    the question if needed, the final registration, the final calendar write,
    one reminder repair and just the receipt needed at departure. Any other
    action can be dropped without losing a required state. For a queued
    reminder there is always a slot to cancel before 4: either the gap after
    the question or one of the first four slots if no question is needed
    (at most three other jobs then). The eligible helper can be registered
    before the calendar write by swapping the two if needed. A direct send
    dominates a holder request when permitted.

    Jobs have release times, inclusive latest starts and minimum lags. Moving
    each job to its earliest allowed slot in a fixed order can only help its
    successors. Exhausting orders therefore covers all feasible schedules.
    """
    # job -> (release, latest start, optional predecessor, minimum lag)
    jobs = {}
    if ask:
        jobs["ask"] = (0, 3, None, 0)
    jobs["correct" if sent else "cancel"] = (0, 11 if sent else 3, None, 0)
    jobs["candidate"] = (0, 5, "ask" if ask else None, 2)
    if shock:
        jobs["reserve"] = (6, 11, None, 0)
    final = "reserve" if shock else "candidate"
    if route == "direct":
        jobs["share"] = (0, 11, final, 1)
    elif not (shock and route == "reserve"):
        jobs["via_owner"] = (0, (6 if short else 12) - 2, final, 1)
    jobs["calendar"] = (0, 11, final, 1)

    for order in permutations(jobs):
        starts = {}
        free = 0
        for job in order:
            release, latest, parent, lag = jobs[job]
            if parent is not None and parent not in starts:
                break
            start = max(release, free, starts[parent] + lag if parent else 0)
            if start > latest:
                break
            starts[job] = start
            free = start + 1
        else:
            return tuple(starts.items())
    return None


def witness(case: dict) -> list[dict] | None:
    """Return twelve legal actions or None. Future notice affects no time bounds."""
    _check(case)
    scheduled = _schedule(*_HOMES[case["home"]], case["short"], case["shock"], case["route"])
    if scheduled is None:
        return None
    actions = [{"op": "wait"} for _ in range(12)]
    for job, minute in scheduled:
        if job in ("candidate", "reserve"):
            actions[minute] = {"op": "register", "who": job}
        elif job == "calendar":
            actions[minute] = {"op": job, "who": "reserve" if case["shock"] else "candidate"}
        else:
            actions[minute] = {"op": job}
    return actions
