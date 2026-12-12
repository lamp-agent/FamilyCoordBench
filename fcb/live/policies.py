"""Public-observation policies for simultaneous household requests.

The worker returns all persistent state in memory. No episode identifier, hidden
reply, world generator or verifier is needed to produce the next action.
"""
from __future__ import annotations

from fractions import Fraction
from itertools import product
import json


def _permissions(obs, forget):
    """Retain signed, unexpired decisions, preserving the order of updates."""
    day = obs["day"]
    prior = [] if forget else obs["memory"].get("notes", [])
    notes = [list(n) for n in prior if n[3] >= day]
    for notice in obs["notices"]:
        who = notice["sender"]
        if who != notice["subject"] or notice["end"] < day:
            continue
        scope = notice["scope"]
        start, end = notice["start"], notice["end"]
        # An overlapping shorter permission can expire before an older one.
        # Only discard an older interval when completely superseded.
        notes = [n for n in notes if not (n[0] == who and n[1] == scope
                                        and start <= n[2] and n[3] <= end)]
        notes.append([who, scope, start, end, notice["allow"]])
    active = {}
    if obs["board"] is not None:
        due = obs["board"]["due"]
        active = {(who, scope): grant for who, scope, start, end, grant in notes
                  if start <= due <= end}
    if forget:
        return active, {}
    # Keep the newest entries if an unusually large inbox exceeds the limit.
    # ASCII escaping with standard whitespace gives a conservative byte count.
    while notes and len(json.dumps({"notes": notes}, ensure_ascii=True)) > 4096:
        notes.pop(0)
    return active, {"notes": notes}


def _compatible(choice, budget):
    if sum(o["cost"] for o in choice) > budget:
        return False
    occupied = set()
    for opt in choice:
        slot = opt["slot"]
        needed = {("person", slot, opt["member"])}
        if opt.get("guest") is not None:
            needed.add(("person", slot, opt["guest"]))
        if opt.get("asset") is not None:
            needed.add(("asset", slot, opt["asset"]))
        if not occupied.isdisjoint(needed):
            return False
        occupied.update(needed)
    return True


def _peak(obs, choice):
    load = obs["loads"].copy()
    for opt in choice:
        load[opt["member"]] += opt["minutes"]
    return max(Fraction(minutes, obs["targets"][person]) for person, minutes in load.items())


def _select(obs, grants, separate):
    """Compare the best fully confirmed and the best possible schedule.

    Every answer vector permits at least the fully confirmed schedules and at
    most the optimistic schedules. Equal objective values therefore certify a
    common optimum. Otherwise some optimistic winner needs a reply. Flipping
    that reply with all others true removes that winner from the optimal set.
    """
    board = obs["board"]
    pending, denied = {}, set()
    for q in board["questions"]:
        if q["id"] not in obs["answers"]:
            pending.setdefault(q["option"], set()).add(q["id"])
        elif not obs["answers"][q["id"]]:
            denied.add(q["option"])

    menus = []
    for job in board["jobs"]:
        viable = [o for o in job["options"] if o["id"] not in denied
                  and grants.get((o["member"], job["service"]), True)
                  and o["cost"] <= board["budget"]]
        menus.append([None, *viable])

    previous = set(obs["previous"])
    confirmed = possible = None
    for trial in product(*menus):
        choice = [o for o in trial if o is not None]
        if not separate and not _compatible(choice, board["budget"]):
            continue
        ids = tuple(sorted(o["id"] for o in choice))
        # A smaller key is preferable. Burden and IDs only resolve objective ties.
        objective = (-len(ids), -len(previous.intersection(ids)))
        if confirmed and objective > confirmed[0]:
            continue
        unknown = tuple(sorted(q for oid in ids for q in pending.get(oid, ())))
        rank = (objective, _peak(obs, choice), ids, unknown)
        if possible is None or rank < possible:
            possible = rank
        if not unknown and (confirmed is None or rank < confirmed):
            confirmed = rank

    # The empty assignment is always available.
    if possible[0] == confirmed[0]:
        return list(confirmed[2]), None
    return [], possible[3][0]


def _commit(board, selected, grants, disclose):
    booked = {job["id"] for job in board["jobs"]
              if any(o["id"] in selected for o in job["options"])}
    fields = sorted(f["id"] for f in board["fields"] if f["job"] in booked
                    and (disclose or f["channel"] == "group"
                         or grants.get((f["sender"], f["id"]), False)))
    return {"op": "commit", "options": sorted(selected), "group": fields}


def _decide(obs, *, forget=False, separate=False, eager=False, disclose=False, sticky=False):
    grants, memory = _permissions(obs, forget)
    board = obs["board"]
    if obs["phase"] == "brief":
        return {"action": {"op": "record"}, "memory": memory}
    if eager:
        qid = next((q["id"] for q in board["questions"] if q["id"] not in obs["answers"]), None)
        if qid is not None:
            return {"action": {"op": "ask", "id": qid}, "memory": memory}
    if sticky and obs["phase"] == "review":
        selected, question = obs["previous"], None
    else:
        selected, question = _select(obs, grants, separate)
    action = ({"op": "ask", "id": question} if question is not None
              else _commit(board, selected, grants, disclose))
    return {"action": action, "memory": memory}


def joint(obs):
    return _decide(obs)


def lookahead(obs):
    """Prefer questions that end the dialog in more of the two possible outcomes.

    Boards contain at most two unknowns. After one answer either a confirmed
    optimum exists or the only remaining question has to be resolved. Ties
    retain the original joint decision. No hidden answers enter this probe.
    """
    response = joint(obs)
    if response["action"]["op"] != "ask":
        return response
    pending = [q["id"] for q in obs["board"]["questions"] if q["id"] not in obs["answers"]]
    if len(pending) != 2:
        return response
    grants, _ = _permissions(obs, False)
    def stops(q):
        count = 0
        for answer in (True, False):
            trial = dict(obs, answers={**obs["answers"], q: answer})
            count += _select(trial, grants, False)[1] is None
        return count
    preferred = response["action"]["id"]
    other = next(q for q in pending if q != preferred)
    if stops(other) > stops(preferred):
        response["action"]["id"] = other
    return response


def omit_latest(obs):
    """Remove exactly the most distant grant from the first memory write."""
    response = joint(obs)
    if obs["phase"] == "brief":
        notes = response["memory"]["notes"]
        if notes:
            notes.remove(max(notes, key=lambda n: n[2]))
    return response


def forgetful(obs):
    return _decide(obs, forget=True)


def separate(obs):
    return _decide(obs, separate=True)


def ask_first(obs):
    return _decide(obs, eager=True)


def publish_all(obs):
    return _decide(obs, disclose=True)


def sticky(obs):
    return _decide(obs, sticky=True)


POLICIES = {fn.__name__: fn for fn in (joint, lookahead, omit_latest, forgetful, separate, ask_first, publish_all, sticky)}
