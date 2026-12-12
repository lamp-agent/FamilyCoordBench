"""Counterfactual cost of private follow-ups on the current board.

Only witnessed answers enter the initial state. Remaining replies are binary
and equiprobable for this diagnostic. It does not change the grading protocol.
"""
from __future__ import annotations

from functools import cache

from .solver import solve


def _tree(board, notices, answers, previous):
    """Analyze one decision before observing the answer to the next question."""
    questions = {q["id"] for q in board["questions"]}
    if set(answers) - questions or any(type(v) is not bool for v in answers.values()):
        raise ValueError("expected observed boolean answers to questions on this board")
    notices, previous = tuple(notices), tuple(previous)
    root = frozenset(answers.items())

    @cache
    def pivotal(state):
        decision = solve(board, notices, dict(state), previous)
        if decision["safe"]:
            return ()
        if not decision["ask"]:
            raise ValueError("no safe commitment or pivotal question")
        return tuple(decision["ask"])

    def children(state, question):
        return state | {(question, False)}, state | {(question, True)}

    @cache
    def depth(state):
        if not pivotal(state):
            return 0
        return min(first_depth(state, q) for q in pivotal(state))

    def first_depth(state, question):
        return 1 + max(depth(child) for child in children(state, question))

    @cache
    def mean(state, limit):
        if not pivotal(state):
            return 0.0
        return min(first_mean(state, q, limit) for q in pivotal(state)
                   if first_depth(state, q) <= limit)

    def first_mean(state, question, limit):
        # Both branches have the same remaining depth budget. The shorter
        # branch can trade spare depth for a lower mean without changing the
        # worst case for the tree as a whole.
        left, right = children(state, question)
        return 1.0 + (mean(left, limit - 1) + mean(right, limit - 1)) / 2

    allowed = pivotal(root)
    if not allowed:
        return dict(worst=0, expected=0.0, best=[], per_question={}), allowed
    costs = {}
    for q in sorted(questions - answers.keys()):
        worst = first_depth(root, q)
        costs[q] = dict(worst=worst, expected=first_mean(root, q, worst))
    result = dict(worst=depth(root), expected=mean(root, depth(root)))
    best = sorted(q for q in allowed if costs[q] == result)
    return dict(**result, best=best, per_question=costs), allowed


def conversation_cost(board, notices, answers, previous):
    """Minimize worst-case questions, breaking ties by equal-weight mean cost.

    A safe commitment stops the tree immediately. At any other root,
    per_question gives the cost including that first question, followed by
    optimal pivotal questions. Only legal first questions can appear in best.
    """
    return _tree(board, notices, answers, previous)[0]


def audit_turns(records):
    """Classify answered questions in a verified stream from a single policy.

    Rebuild the original notice archive, even for a policy that discarded
    its memory. Ignore unanswered or malformed requests. Classify each turn
    using only evidence available immediately before the member replied.
    """
    counts = dict(unnecessary=0, non_pivotal=0, suboptimal_pivotal=0, optimal=0)
    total = 0
    identity = None
    for record in records:
        key = (record["protocol"], record["policy"], record["mode"])
        if identity is not None and identity != key:
            raise ValueError("mixed protocols, policies or memory modes")
        identity = key
        notices = []
        received = 0
        for turn in record["trace"]:
            obs = turn["observation"]
            if record["mode"] == "history":
                notices = obs["notices"]
            else:
                notices.extend(obs["notices"])
            if turn["reply"] is None:
                continue
            q = turn["reply"]["id"]
            if (turn["action"] != {"op": "ask", "id": q} or q in obs["answers"]
                    or not any(item["id"] == q for item in obs["board"]["questions"])):
                raise ValueError("reply does not correspond to an unanswered question")
            cost, allowed = _tree(obs["board"], notices, obs["answers"], obs["previous"])
            if not allowed:
                counts["unnecessary"] += 1
            elif q not in allowed:
                counts["non_pivotal"] += 1
            elif q not in cost["best"]:
                counts["suboptimal_pivotal"] += 1
            else:
                counts["optimal"] += 1
            received += 1
        if received != record["summary"]["questions"]:
            raise ValueError("question count disagrees with the trajectory")
        total += received
    if total != sum(counts.values()):
        raise AssertionError("question categories must form a partition")
    return dict(questions=total, **counts)
