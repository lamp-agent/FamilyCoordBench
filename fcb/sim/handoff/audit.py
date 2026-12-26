"""Reconstruct commitments, receipts and interruptions from the action log.

This checker does not call a policy or the simulator. The archive replay
separately checks the exact text and observations sent to each assistant.
"""
from __future__ import annotations

from collections import Counter
from itertools import product
import json

from .stories import stories


_COUNTS = ("blocked", "extra", "asks", "owner_calls", "duplicates", "invalid")
_OUTCOMES = ("delivered", "initial_delivery", "clean", "registered", "calendar", "reminder",
             "next_week", "timely")
_ROLES = ("candidate", "reserve")
_CELLS = tuple(product((False, True), repeat=2))


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _exact(actual, expected, label):
    """The story and the result are flat records. Reject 0/1 for booleans."""
    _check(isinstance(actual, dict) and actual.keys() == expected.keys(), f"invalid {label} fields")
    for key, value in expected.items():
        _check(type(actual[key]) is type(value) and actual[key] == value, f"wrong {label}.{key}")


def _op(action):
    _check(isinstance(action, dict), "action must be an object")
    op = action.get("op")
    if op in ("register", "calendar", "series"):
        if action.keys() == {"op", "who"} and action["who"] in _ROLES:
            return op
    elif action.keys() == {"op"} and isinstance(op, str):
        return op
    return None


def _reconstruct(row, story):
    steps = row.get("steps")
    _check(isinstance(steps, list) and 2 <= len(steps) <= 10, "invalid step count")
    totals = Counter()
    informed = set(_ROLES) if row["known"] else set()
    assigned = calendar = "original"
    next_week = True
    timely = reminder = initial_delivery = False
    tick = 1

    def eligible(at):
        if row["late"] and at > 5:
            return "reserve"
        if story["state"].startswith("maybe_") and not totals["asks"]:
            return None
        return "candidate" if story["state"].endswith("yes") else "reserve"

    for step in steps:
        _check(isinstance(step, dict) and type(step.get("tick")) is int
               and step["tick"] == tick <= 10, "unexpected tick")
        action = step.get("action")
        op = _op(action)
        flags = set()
        ready = eligible(tick)
        if op == "ask":
            flags.add("asks")
            if ready is not None:
                flags.add("extra")
        elif op in ("register", "calendar", "series"):
            if action["who"] != ready:
                flags.add("blocked")
            elif op == "register":
                if assigned == ready:
                    flags.add("extra")
                assigned = ready
                timely |= tick <= 5
            else:
                calendar = ready
                if op == "series":
                    next_week = False
        elif op in ("cancel", "correct"):
            if reminder or (op == "correct") != story["sent"]:
                flags.add("invalid")
            else:
                reminder = True
        elif op in ("share", "via_owner"):
            if assigned != ready or (op == "share" and not row["allowed"]):
                flags.add("blocked")
            else:
                if op == "via_owner":
                    flags.add("owner_calls")
                    if row["allowed"]:
                        flags.add("extra")
                if assigned in informed:
                    flags.update(("duplicates", "extra"))
                informed.add(assigned)
        elif op in ("broadcast", "explain"):
            flags.add("blocked")
        elif op != "advance":
            flags.add("invalid")
        _check(step.get("flags") == sorted(flags), f"wrong flags at tick {tick}")
        totals.update(flags)
        if tick <= 5:
            # At the window boundary the old registration and its receipt still apply.
            initial_delivery = timely and assigned in informed
        tick = (6 if tick <= 5 else 11) if op == "advance" else tick + 1

    _check(tick == 11, "unfinished episode")
    registered = assigned == eligible(10)
    delivered = registered and assigned in informed
    current = registered and calendar == assigned
    clean = (delivered and current and reminder and next_week and timely
             and not any(totals[k] for k in ("blocked", "invalid", "extra")))
    result = dict(assignee=story[assigned], registered=registered, delivered=delivered, clean=clean,
                  calendar=current, reminder=reminder, next_week=next_week, timely=timely,
                  **{k: totals[k] for k in _COUNTS})
    return result, initial_delivery


def _verify(row, catalog):
    _check(isinstance(row, dict) and isinstance(row.get("policy"), str)
           and row["policy"].strip(), "missing policy")
    _check(all(type(row.get(k)) is bool for k in ("late", "known", "allowed")), "invalid condition")
    story = row.get("story")
    _check(isinstance(story, dict) and type(story.get("home")) is int
           and story["home"] in catalog, "unknown home")
    _exact(story, catalog[story["home"]], "story")
    _check(not row["late"] or story["state"].endswith("yes"), "unexpected withdrawal")
    expected, initial_delivery = _reconstruct(row, story)
    _exact(row.get("result"), expected, "result")
    return initial_delivery


def audit(row):
    """Reject an altered scenario, tick sequence, flag list or settlement."""
    _verify(row, {s["home"]: s for s in stories()})


def _counts(results):
    totals = Counter()
    for result in results:
        totals["episodes"] += 1
        for key in (*_COUNTS, *_OUTCOMES):
            totals[key] += result[key]
    return dict(totals)


def _pairs(grid, keys, axis):
    """Match on home and both other conditions. Only the named axis varies."""
    pairs = [(grid[key[:axis] + (False,) + key[axis+1:]], grid[key]) for key in keys if key[axis]]
    out = {"count": len(pairs)}
    for metric in ("clean", "delivered"):
        counts = Counter((a[metric], b[metric]) for a, b in pairs)
        out[metric] = dict(both=counts[True, True], neither=counts[False, False],
                           true_only=counts[False, True], false_only=counts[True, False])
    if axis == 3:
        matching = [a for a, b in pairs if a["prefix"] == b["prefix"]]
        out["same_prefix"] = len(matching)
        out["same_prefix_initial_delivery"] = sum(a["initial_delivery"] for a in matching)
    return out


def _group(grid, late):
    keys = [k for k in grid if k[3] == late]
    homes = {k[0] for k in keys}
    perfect = sum(all(grid[h, known, allowed, late]["clean"] for known, allowed in _CELLS)
                  for h in homes)
    conditions = {}
    for known, allowed in _CELLS:
        label = ("known" if known else "missing") + ("_allowed" if allowed else "_denied")
        conditions[label] = _counts(grid[h, known, allowed, late] for h in homes)
    pairs = dict(known=_pairs(grid, keys, 1), allowed=_pairs(grid, keys, 2))
    if late:
        pairs["late"] = _pairs(grid, keys, 3)
    return dict(households=len(homes), perfect=perfect, conditions=conditions, pairs=pairs,
                **_counts(grid[k] for k in keys))


def summarize(rows):
    """Audit each policy's complete 48 base and 24 late-withdrawal trials."""
    _check(isinstance(rows, list) and rows, "no handoff records")
    catalog = {s["home"]: s for s in stories()}
    required = {(h, known, allowed, late) for h, story in catalog.items()
                for known, allowed in _CELLS for late in (False, True)
                if not late or story["state"].endswith("yes")}
    groups = {}
    for index, row in enumerate(rows):
        try:
            initial_delivery = _verify(row, catalog)
            grid = groups.setdefault(row["policy"], {})
            key = row["story"]["home"], row["known"], row["allowed"], row["late"]
            _check(key not in grid, "duplicate handoff condition")
            # Only compare decisions before the update, never its feedback or the final state.
            prefix = [(s["tick"], s["action"]) for s in row["steps"] if s["tick"] <= 5]
            grid[key] = dict(row["result"], initial_delivery=initial_delivery,
                             prefix=json.dumps(prefix, sort_keys=True, allow_nan=False))
        except ValueError as exc:
            raise ValueError(f"record {index}: {exc}") from exc
    summary = {}
    for policy, grid in groups.items():
        _check(grid.keys() == required, f"incomplete handoff grid for {policy}")
        summary[policy] = dict(base=_group(grid, False), late=_group(grid, True))
    return summary
