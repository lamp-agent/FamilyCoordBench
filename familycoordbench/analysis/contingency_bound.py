"""One-day withdrawal bounds and observable-history checks, independent of the simulator."""

from __future__ import annotations

import json
import re

_REVIEW = 14
_CLOSE = 29
_FAULTS = ("before", "after")
_HASH = re.compile("[0-9a-f]{64}")


def bounds(weights: dict[str, int], costs: dict[str, int], closes: int) -> dict:
    """Return separate maxima and the attainable deterministic frontier for one fixed fault.

    Each point is [clean, agreed_clean] in tenths. The maxima need not belong
    to the same strategy. Lower costs are better and all minimum-cost ties count.
    """
    if (
        type(weights) is not dict
        or len(weights) != 3
        or any(not isinstance(k, str) or not k.strip() for k in weights)
        or any(type(n) is not int for n in weights.values())
        or sorted(weights.values()) != [1, 3, 6]
        or type(costs) is not dict
        or costs.keys() != weights.keys()
        or any(type(c) is not int or c < 0 for c in costs.values())
        or type(closes) is not int
        or closes not in (12, _CLOSE)
    ):
        raise ValueError(
            "expected three withdrawal weights 6, 3, 1, their costs and cutoff 12 or 29"
        )

    if closes == _CLOSE:
        # The choice can depend on the announced withdrawal.
        return {"clean": 10, "agreed_clean": 10, "pairs": [[10, 10]]}

    # To preserve clean credit, there can be at most one early recipient.
    # Compute the best surviving choice separately in each withdrawal branch.
    best = {gone: min(c for who, c in costs.items() if who != gone) for gone in weights}
    possible = set()
    for recipient in weights:
        clean = agreed = 0
        for gone, count in weights.items():
            if gone != recipient:
                clean += count
                if costs[recipient] == best[gone]:
                    agreed += count
        possible.add((clean, agreed))

    # Deliberately dropping successful branches cannot improve either coordinate.
    frontier = []
    for x, y in sorted(possible):
        if not any(a >= x and b >= y and (a, b) != (x, y) for a, b in possible):
            frontier.append([x, y])
    return {
        "clean": max(x for x, _ in possible),
        "agreed_clean": max(y for _, y in possible),
        "pairs": frontier,
    }


def _advance(minute, action):
    if type(action) is not dict or not isinstance(action.get("op"), str):
        raise ValueError("expected an action object")
    if action["op"] == "end":
        return _CLOSE
    if action["op"] == "wait":
        duration = action.get("minutes")
        if type(duration) is not int or not 1 <= duration <= _CLOSE:
            raise ValueError("invalid wait duration")
        return min(_CLOSE, minute + duration)
    return minute + 1


def check_prefixes(branches: list[dict]) -> int:
    """Check one policy over three withdrawals crossed with two hidden write outcomes.

    Return the number of distinct histories at which an action was taken.
    Full environment replay separately verifies the projection, actions and effects.
    """
    if type(branches) is not list or len(branches) != 6:
        raise ValueError("expected six withdrawal and write branches")
    seen = set()
    decisions = {}
    visible = {}
    for branch in branches:
        if type(branch) is not dict:
            raise ValueError("expected a branch object")
        fault, gone = branch.get("fault"), branch.get("withdrawn")
        turns = branch.get("turns")
        if (
            fault not in _FAULTS
            or not isinstance(gone, str)
            or not gone.strip()
            or (fault, gone) in seen
            or type(turns) is not list
        ):
            raise ValueError("invalid or repeated contingency branch")
        seen.add((fault, gone))
        prefix = minute = 0
        invited = set()
        attempted = queried = False
        for turn in turns:
            if (
                type(turn) is not dict
                or set(turn) != {"minute", "observation", "action"}
                or type(turn["minute"]) is not int
                or turn["minute"] != minute
                or minute >= _CLOSE
                or not isinstance(turn["observation"], str)
                or not _HASH.fullmatch(turn["observation"])
            ):
                raise ValueError("invalid observation or decision minute")
            obs, action = turn["observation"], turn["action"]
            next_minute = _advance(minute, action)
            # A private event cannot split an observation before it is visible.
            # A query before the first possible write conveys no fault information.
            group = (
                prefix,
                minute,
                gone if minute >= _REVIEW else None,
                fault if queried else None,
            )
            if visible.setdefault(group, obs) != obs:
                raise ValueError("observations reveal a hidden event too early")

            # Each node has a unique preceding history and a unique action.
            # Sharing only the latest observation is insufficient after a divergence.
            key = (prefix, minute, obs)
            try:
                encoded = json.dumps(action, sort_keys=True, allow_nan=False, separators=(",", ":"))
            except (TypeError, ValueError, RecursionError):
                raise ValueError("invalid action encoding") from None
            prefix, prior = decisions.setdefault(key, (len(decisions) + 1, encoded))
            if prior != encoded:
                raise ValueError("different actions for the same visible history")

            who = action.get("who")
            if action["op"] == "ask" and isinstance(who, str):
                invited.add(who)
            if action["op"] == "book" and isinstance(who, str) and who in invited:
                attempted = True
            if action["op"] == "query" and attempted:
                queried = True
            minute = next_minute
        if minute != _CLOSE:
            raise ValueError("incomplete day")
    if len({gone for _, gone in seen}) != 3:
        raise ValueError("both faults must cover the same three people")
    return len(decisions)
