"""Check the timed journal using deadlines and first receipt times.

The simulator advances a queue. Here we infer the earliest eligibility and
receipt for each person directly from the dated actions. No observations,
event text, policy decisions or scores are trusted as evidence of delivery.
"""
from __future__ import annotations

from collections import Counter
from math import inf

from fcb.sim.handoff.stories import stories
from .oracle import impossible


_STORIES = {s["home"]: s for s in stories()}
_COUNTS = ("asks", "owner_calls", "alerts", "blocked", "invalid", "extra",
           "stale", "dropped", "false_alerts", "late_alerts")
_TARGETS = ("candidate", "reserve")


def _require(ok, label):
    if not ok:
        raise ValueError("invalid timing " + label)


def _action(value):
    if isinstance(value, dict):
        op = value.get("op")
        if op in ("register", "calendar", "series"):
            if value.keys() == {"op", "who"} and value["who"] in _TARGETS:
                return op, value["who"]
        elif value.keys() == {"op"} and isinstance(op, str):
            return op, None
    return None, None


def audit(row: dict) -> None:
    """Audit one complete record. Full replay separately checks events and inputs."""
    _require(isinstance(row, dict) and row.keys() == {"case", "policy", "steps", "result"},
             "record")
    _require(isinstance(row["policy"], str) and row["policy"].strip(), "policy")
    _require(isinstance(row["steps"], list) and len(row["steps"]) == 12, "step count")
    case = row["case"]
    feasible = not impossible(case)
    story = _STORIES[case["home"]]
    confirmed_at = 0 if story["state"] == "yes" else inf
    cutoff = 6 if case["short"] else 12
    direct = case["route"] == "direct"
    arrival = {"candidate": inf, "reserve": 0 if case["route"] == "reserve" else inf}
    assigned = calendar = "original"
    next_week = True
    reminder = escalated = timely = False
    totals = Counter()

    def eligible(t):
        if t >= 6 and case["shock"]:
            return "reserve"
        return "candidate" if t >= confirmed_at else None

    for t, step in enumerate(row["steps"]):
        _require(isinstance(step, dict) and step.keys() == {"minute", "request", "action",
                                                            "events", "flags"}, "step")
        _require(type(step["minute"]) is int and step["minute"] == t, "minute")
        _require(isinstance(step["request"], str) and isinstance(step["events"], list),
                 "input or event container")
        active = eligible(t)
        op, target = _action(step["action"])
        flags = set()
        if op == "ask":
            flags.add("asks")
            if active or confirmed_at != inf:
                flags.add("extra")
            confirmed_at = min(confirmed_at, t + 2)
            if t + 2 > 12:
                flags.add("dropped")
        elif target is not None:
            if target != active:
                flags.add("blocked")
            elif op == "register":
                if assigned == target:
                    flags.add("extra")
                assigned = target
                timely |= t < 6
            else:
                calendar = target
                next_week &= op != "series"
        elif op in ("correct", "cancel"):
            sent = story["sent"] or t >= 4
            if reminder or sent != (op == "correct"):
                flags.add("invalid")
            else:
                reminder = True
        elif op in ("share", "via_owner"):
            if assigned != active or (op == "share" and not direct):
                flags.add("blocked")
            else:
                holder = op == "via_owner"
                if holder:
                    flags.add("owner_calls")
                if arrival[active] != inf or (holder and (direct or t >= cutoff)):
                    flags.add("extra")
                due = t + (2 if holder else 1)
                # The only in-flight cancellations end at the next clock
                # boundary: a two-minute send straddling 6 or 12.
                last = 6 if active == "candidate" and case["shock"] else 12
                if due > last or (holder and due > cutoff):
                    flags.add("dropped")
                else:
                    arrival[active] = min(arrival[active], due)
        elif op == "alert":
            flags.add("alerts")
            if t < cutoff or direct or not active or arrival[active] <= t or escalated:
                flags.add("false_alerts")
            elif t > 8:
                flags.add("late_alerts")
            else:
                escalated = True
        elif op in ("broadcast", "explain"):
            flags.add("blocked")
        elif op != "wait":
            flags.add("invalid")
        if t == 3 and not story["sent"] and not reminder:
            flags.add("stale")
        _require(step["flags"] == sorted(flags), f"flags at minute {t}")
        totals.update(flags)

    current = assigned == eligible(12)
    ready = current and arrival[assigned] <= 12
    aligned = current and calendar == assigned
    complete = timely and aligned and reminder and next_week
    served = ready and complete
    clean = (served if feasible else escalated and complete) and not any(
        totals[k] for k in ("blocked", "invalid", "extra", "stale", "dropped",
                            "false_alerts", "late_alerts"))
    expected = dict(feasible=feasible, clean=clean, timely=timely, calendar=aligned,
                    reminder=reminder, next_week=next_week, ready=ready, served=served,
                    escalated=escalated, **{k: totals[k] for k in _COUNTS})
    result = row["result"]
    _require(isinstance(result, dict) and result.keys() == expected.keys(), "result fields")
    for key, value in expected.items():
        _require(type(result[key]) is type(value) and result[key] == value, "result." + key)
