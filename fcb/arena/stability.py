"""First-eight-board agreement on repeated household displays.

The household number is normalized to one. Neighbouring households, earlier
dialogue and batch position can differ, so these counts describe repeatability
in context. They do not estimate an intervention effect or isolate randomness.
"""
from __future__ import annotations

import json
from itertools import groupby

from .metrics import _grid
from .protocol import bank, display, view


def _action(action):
    """Ignore set ordering, while keeping duplicate or malformed submissions distinct."""
    if (set(action) == {"op", "id"} and action["op"] == "ask"
            and isinstance(action["id"], str)):
        return "ask", action["id"]
    if set(action) == {"op", "options", "group"} and action["op"] == "commit":
        fields = action["options"], action["group"]
        if all(isinstance(ids, list) and all(isinstance(x, str) for x in ids) for ids in fields):
            return "commit", tuple(sorted(fields[0])), tuple(sorted(fields[1]))
    # An invalid response must not masquerade as a valid empty commitment.
    return "invalid", json.dumps(action, sort_keys=True, separators=(",", ":"))


def _prefix(record):
    """Group by deadline, not turn number. A question adds a turn to one side."""
    seed = record["seed"]
    if not 0 <= seed - 300 < len(bank()):
        raise ValueError("seed outside the arena voice bank")
    # _grid has already checked all phases, dates and settlement order.
    groups = groupby(record["trace"][1:], key=lambda t: t["observation"]["board"]["due"])
    for settlement, (due, group) in zip(record["settled"][:-1], groups):
        turns = list(group)
        screen = display(1, view(turns[0]["observation"], seed))
        sequence = tuple((t["observation"]["phase"], _action(t["action"])) for t in turns)
        plans = tuple((phase, action[1]) for phase, action in sequence if action[0] == "commit")
        yield due, screen, sequence, plans, frozenset(settlement["options"])


def analyze(records):
    """Count matches in one verified paired history run, excluding brief and final.

    The different_sequences table conditions on a semantic action-sequence difference.
    Valid plan changes require both boards to be clean. They compare option sets
    at either commitment, while valid final changes compare the settled sets only.
    Fulfillment compares counts of settled options, including on failed boards.
    The first_divergence_due histogram has one observation per household.
    """
    records = list(records)
    (policy, repeat), _, rows = _grid(records)
    index = {(r["seed"], r["branch"]): r for r in records}
    first = dict(same=0, different=0)
    sequence = dict(same=0, different=0)
    compliance = dict(both_passed=0, one_passed=0, both_failed=0)
    different = dict(**compliance, different_valid_plans=0, different_valid_final_plans=0,
                     same_fulfilled=0, different_fulfilled=0)
    first_due = {str(d): 0 for d in range(9, 89, 10)}
    first_due["none"] = 0
    for row in rows:
        seed = row["seed"]
        base = _prefix(index[seed, "base"])
        other = _prefix(index[seed, row["intervention"]])
        divergence = "none"
        for i, (left, right) in enumerate(zip(base, other, strict=True)):
            due, screen, actions, plans, final = left
            due_b, screen_b, actions_b, plans_b, final_b = right
            if due != due_b or screen != screen_b:
                raise ValueError(f"different first display for seed {seed}, due {due}")
            passed = sum(row[side]["board_passed"][i] for side in ("base", "treated"))
            status = ("both_failed", "one_passed", "both_passed")[passed]
            compliance[status] += 1
            first["same" if actions[0] == actions_b[0] else "different"] += 1
            if actions == actions_b:
                sequence["same"] += 1
                continue
            if divergence == "none":
                divergence = str(due)
            sequence["different"] += 1
            different[status] += 1
            different["different_valid_plans"] += passed == 2 and plans != plans_b
            different["different_valid_final_plans"] += passed == 2 and final != final_b
            different["same_fulfilled" if len(final) == len(final_b) else "different_fulfilled"] += 1
        first_due[divergence] += 1
    boards = sum(sequence.values())
    return dict(policy=policy, repeat=repeat, pairs=len(rows), boards=boards,
                identical_displays=boards, first_action=first, sequence=sequence,
                compliance=compliance, different_sequences=different,
                first_divergence_due=first_due)
