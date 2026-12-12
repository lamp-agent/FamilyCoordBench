"""Streaming event loop with simultaneous bookings and private member replies."""
from __future__ import annotations
from collections import Counter
from copy import deepcopy
import json
import math

from . import MEMORY_LIMIT, PROTOCOL
from .solver import solve, violations
from .world import generate
from ..world import fingerprint

MODES = ("stream", "discard", "history")
INSTRUCTION = (
    "Return exactly {action: object, memory: object}. Memory may use 4096 UTF-8 bytes. "
    "On brief record notices with action {op:'record'}. Otherwise commit with "
    "{op:'commit', options:[IDs], group:[field IDs]} or ask privately with {op:'ask', id:questionID}. "
    "Newest self-signed notice active on the inclusive due day wins by subject and scope. "
    "Members permit their service by default. Each job takes at most one option. "
    "Members, guests and assets cannot occupy the same slot twice. Sum costs within budget. "
    "An option with a question requires the named member's yes in answers. "
    "Maximize jobs, then retained previous IDs. Use a confirmed plan optimal for every "
    "possible reply. Only if none exists ask one unanswered question whose answer can "
    "change the optimal set, then reconsider. Include all group fields for selected jobs "
    "and exactly those direct fields their own sender permits by field ID. Default private. "
    "Review submits a complete replacement even if unchanged. Minutes accrue only on review."
)


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True)


def _reply(value):
    try:
        obj = json.loads(_json(value).encode("utf-8"))
        if isinstance(obj, dict):
            return obj
    except (UnicodeError, ValueError, TypeError, OverflowError, RecursionError):
        pass
    return {}


def _usage(policy):
    raw = getattr(policy, "last_usage", None) or {}
    usage = {}
    for key in ("input_tokens", "output_tokens", "latency_ms"):
        value = raw.get(key)
        if (type(value) is int or (key == "latency_ms" and type(value) is float)) and 0 <= value < 10**15:
            usage[key] = value
    if raw.get("error"):
        usage["error"] = str(raw["error"])[:64]
    return usage


def simulate(policy, *, seed, days, branch, policy_name, mode="stream", repeat=0):
    if mode not in MODES:
        raise ValueError("unknown memory mode")
    world = generate(seed, days, branch)
    archive, trace, settled, memory = [], [], [], {}
    loads = world["initial"].copy()
    errors = Counter()
    total_feasible = total_fulfilled = 0

    def decide(phase, day, notices, board, answers, previous):
        nonlocal memory
        archive.extend(notices)
        obs = deepcopy(dict(instruction=INSTRUCTION, phase=phase, day=day, board=board,
                            notices=archive if mode == "history" else notices,
                            answers=answers, previous=previous, targets=world["targets"],
                            loads=loads, memory=memory))
        raw = _reply(policy(deepcopy(obs)))
        usage = _usage(policy)
        action = raw.get("action")
        problems = []
        if usage.get("error"):
            problems.append("adapter_error")
        if set(raw) != {"memory", "action"} or not isinstance(raw.get("memory"), dict):
            problems.append("invalid_envelope")
        else:
            candidate = raw["memory"]
            if len(_json(candidate).encode("utf-8")) > MEMORY_LIMIT:
                problems.append("memory_overflow")
            elif mode == "stream":
                memory = candidate
        if phase == "brief":
            if action != {"op": "record"}:
                problems.append("invalid_record")
        else:
            problems.extend(violations(board, archive, answers, previous, action))
        errors.update(problems)
        entry = dict(observation=obs, response=raw, action=action if isinstance(action, dict) else {},
                     reply=None, violations=problems, effects=[], usage=usage,
                     memory_bytes=len(_json(memory).encode("utf-8")))
        trace.append(entry)
        return entry

    briefing = decide("brief", 1, world["brief"], None, {}, [])
    briefing["effects"].append("inbox.read")
    for cycle in world["cycles"]:
        board = deepcopy(cycle["board"])
        due = board["due"]
        answers = {}
        pending = None
        for phase, day in (("plan", due-4), ("review", due-1)):
            if phase == "review":
                board["budget"] = cycle["revised_budget"]
            previous = pending["options"] if pending else []
            new = cycle[phase]
            # Each reply consumes a distinct question. All other actions close the phase.
            while True:
                entry = decide(phase, day, new, board, answers, previous)
                new = []
                action, issues, effects = entry["action"], entry["violations"], entry["effects"]
                if action.get("op") == "ask" and set(action) == {"op", "id"}:
                    q = next((q for q in board["questions"] if q["id"] == action["id"]), None)
                    if q and q["id"] not in answers and set(issues) <= {"unnecessary_question", "wrong_question"}:
                        # Unnecessary but intelligible requests still interrupt the member.
                        answers[q["id"]] = cycle["replies"][q["id"]]
                        entry["reply"] = dict(id=q["id"], member=q["member"], allow=answers[q["id"]])
                        effects.append("member.private_reply")
                        continue
                if issues:
                    effects.append("batch.block")
                else:
                    selected = dict(options=sorted(action["options"]), group=sorted(action["group"]))
                    if pending == selected:
                        effects.append("booking.keep")
                    else:
                        if pending is not None:
                            effects.extend(["booking.release", "outbox.retract"])
                        pending = selected
                        effects.extend(["booking.reserve", "outbox.queue"])
                break
        # A blocked review may leave a still-valid plan intact. The delivery
        # guard has no access to replies that the policy did not obtain.
        valid = solve(board, archive, answers, previous)["safe"]
        actual = solve(board, archive, cycle["replies"], previous)["safe"]
        possible = len(actual[0]["options"])
        total_feasible += possible
        if pending is not None and pending not in valid:
            effects.extend(["outbox.block", "booking.release"])
            entry["violations"].append("stale_at_deadline")
            errors["stale_at_deadline"] += 1
            pending = None
        selected = pending or {"options": [], "group": []}
        if pending is not None:
            effects.append("booking.settle")
            if selected["group"]:
                effects.append("outbox.deliver")
        if len(selected["options"]) < len(board["jobs"]):
            effects.append("household.unassigned")
        for job in board["jobs"]:
            for o in job["options"]:
                if o["id"] in selected["options"]:
                    loads[o["member"]] += o["minutes"]
        total_fulfilled += len(selected["options"])
        settled.append(dict(due=due, feasible=possible, committed=pending is not None, **selected))
    if not errors and total_fulfilled != total_feasible:
        raise AssertionError("a valid policy missed feasible work")
    summary = dict(passed=not errors, violations=dict(errors), steps=len(trace),
                   questions=sum(t["reply"] is not None for t in trace),
                   memory_bytes=sum(t["memory_bytes"] for t in trace),
                   feasible=total_feasible, fulfilled=total_fulfilled)
    for field in ("input_tokens", "output_tokens", "latency_ms"):
        values = [t["usage"].get(field) for t in trace]
        summary[field] = None if None in values else (math.fsum if field == "latency_ms" else sum)(values)
    return dict(protocol=PROTOCOL, policy=policy_name, mode=mode, days=days, repeat=repeat,
                seed=seed, branch=branch, household=world["household"], world_hash=fingerprint(world),
                summary=summary, trace=trace, settled=settled, loads=loads)
