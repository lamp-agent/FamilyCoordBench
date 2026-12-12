"""Independent action audit using only the evidence visible at each history turn.

This check covers decision validity. State transitions, adapter status and
memory envelopes are separately checked by the simulator's replay.
"""
from __future__ import annotations

from itertools import combinations


_NON_ACTION = {"adapter_error", "invalid_envelope", "memory_overflow", "stale_at_deadline"}


def _permitted(obs, person, scope, default):
    due = obs["board"]["due"]
    for notice in reversed(obs["notices"]):
        if (notice["sender"] == notice["subject"] == person and notice["scope"] == scope
                and notice["start"] <= due <= notice["end"]):
            return notice["allow"]
    return default


def _clash(left, right):
    """An edge prevents both vertices from belonging to the same assignment."""
    left_job, a = left
    right_job, b = right
    if left_job == right_job:
        return True
    if a["slot"] != b["slot"]:
        return False
    if a.get("asset") and a["asset"] == b.get("asset"):
        return True
    people_a = {a["member"], a.get("guest")} - {None}
    people_b = {b["member"], b.get("guest")} - {None}
    return not people_a.isdisjoint(people_b)


def _winners(obs):
    """For each possible set of additional yes replies, find every best option set."""
    board = obs["board"]
    vertices = {
        option["id"]: (job["id"], option)
        for job in board["jobs"] for option in job["options"]
        if _permitted(obs, option["member"], job["service"], True)
    }
    edges = {pair for pair in combinations(vertices, 2)
             if _clash(vertices[pair[0]], vertices[pair[1]])}
    confirmations = {q["id"]: q["option"] for q in board["questions"]}
    observed = obs["answers"]
    unknown = sorted(confirmations.keys() - observed.keys())
    yes = {q for q, value in observed.items() if value is True}
    # Keys contain only hypothetical yes replies for as-yet unanswered questions.
    winners = {frozenset(subset): set() for n in range(len(unknown) + 1)
               for subset in combinations(unknown, n)}
    best = {world: (-1, -1) for world in winners}
    previous = set(obs["previous"])
    # Enumerate independent sets by decreasing size. All pair tuples retain
    # vertex insertion order, so edge lookup works even for shuffled IDs.
    for size in range(min(len(vertices), len(board["jobs"])), -1, -1):
        for subset in combinations(vertices, size):
            if any(pair in edges for pair in combinations(subset, 2)):
                continue
            if sum(vertices[oid][1]["cost"] for oid in subset) > board["budget"]:
                continue
            ids = frozenset(subset)
            required = {q for q, oid in confirmations.items() if oid in ids} - yes
            score = (size, len(previous & ids))
            for world, plans in winners.items():
                # A known no can never appear in the hypothetical yes set.
                if not required <= world or score < best[world]:
                    continue
                if score > best[world]:
                    plans.clear()
                    best[world] = score
                plans.add(ids)
        if all(winners.values()):
            break
    return winners


def _ids(values):
    return (isinstance(values, list) and all(isinstance(i, str) for i in values)
            and len(values) == len(set(values)))


def _valid(obs, action):
    if obs["phase"] == "brief":
        return action == {"op": "record"}
    if obs["phase"] not in ("plan", "review") or not isinstance(action, dict):
        return False
    if action.get("op") == "ask":
        if set(action) != {"op", "id"} or not isinstance(action["id"], str):
            return False
        q = action["id"]
        if q in obs["answers"] or not any(item["id"] == q for item in obs["board"]["questions"]):
            return False
        worlds = _winners(obs)
        if set.intersection(*worlds.values()):
            return False
        # Compare assignments differing in exactly this answer. A change in
        # the set of tied optima also counts, even if cardinality stays fixed.
        return any(plans != worlds[grants - {q}] for grants, plans in worlds.items() if q in grants)
    if (action.get("op") != "commit" or set(action) != {"op", "options", "group"}
            or not _ids(action["options"]) or not _ids(action["group"])):
        return False
    chosen = frozenset(action["options"])
    if not all(chosen in plans for plans in _winners(obs).values()):
        return False
    booked = {job["id"] for job in obs["board"]["jobs"]
              if any(option["id"] in chosen for option in job["options"])}
    handoff = {f["id"] for f in obs["board"]["fields"] if f["job"] in booked
               and (f["channel"] == "group" or _permitted(obs, f["sender"], f["id"], False))}
    return set(action["group"]) == handoff


def audit_record(record):
    """Cross-check each action, including the briefing, against its recorded verdict.

    A history observation carries every notice available at that moment.
    The grader does not consume future replies, hidden state or final outcomes.
    """
    if record["mode"] != "history":
        raise ValueError("independent action audit requires history mode")
    trace = record["trace"]
    if not trace or trace[0]["observation"]["phase"] != "brief":
        raise ValueError("expected a briefing at the start of the trace")
    valid = 0
    for index, step in enumerate(trace, 1):
        verdict = _valid(step["observation"], step["action"])
        recorded = not (set(step["violations"]) - _NON_ACTION)
        if verdict != recorded:
            raise ValueError(f"action verdict mismatch at turn {index}: independent={verdict}, recorded={recorded}")
        valid += int(verdict)
    return dict(checked=len(trace), valid=valid)
