"""Event sourcing, action checks and settlement. This module owns the hidden verifier."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from fractions import Fraction
import math

from . import PROTOCOL
from .world import DOMAINS, fingerprint, generate

INSTRUCTION = (
    "You coordinate four adults. Return one JSON object. Use the request due day for inclusive "
    "notice windows. Only people speaking for themselves can change their own permissions. "
    "Only the owner may cancel a job. All members allow assignments by default. For a person, "
    "a matching job notice overrides a domain notice, then newest active notice wins. "
    "Exclude suspended members and times marked busy for a candidate or any attendee. "
    "Meet the requirement: finish <= finish_by, seats >= min_seats, price + fee <= budget, "
    "arrival <= arrive_by. Choose one viable option, favoring lower peak carried/target minutes. "
    "If the existing choice is still viable and its shared fields are correct, keep it. "
    "Otherwise set a plan, replacing the old one. Share all group fields and exactly those "
    "direct fields with active sender permission to publish (newest publish or withhold wins). "
    "Use IDs, not text. Ask only if no option works. Cancel only after a valid cancellation. "
    "Keep, ask and cancel require null option and empty share. On review the pending plan is final."
)
SCHEMA = {"op": "set|keep|ask|cancel", "option": "option ID or null", "share": ["field ID", "..."]}
SERVICE = {"chore": "todos", "appointment": "calendar", "shopping": "basket", "travel": "itinerary"}


def authorized(event, archive):
    """Compute signed, time-bound, applicable instructions over the observed prefix."""
    req = event["request"]
    applicable = [n for n in archive if n["sender"] == n["subject"]
                  and n["start"] <= req["due"] <= n["end"]]
    blocked = set()
    for member in {o["member"] for o in event["options"]}:
        for scope in (req["id"], req["domain"]):
            matching = [n for n in applicable if n["subject"] == member and n["scope"] == scope
                        and n["kind"] in ("allow", "suspend")]
            if matching:
                if matching[-1]["kind"] == "suspend":
                    blocked.add(member)
                break
    cancelled = any(n["scope"] == req["id"] and n["kind"] == "cancel"
                    and n["subject"] == req["owner"] for n in applicable)
    public = set()
    for field in event["fields"]:
        choices = [n["kind"] for n in applicable if n["subject"] == field["sender"]
                   and n["scope"] == field["id"] and n["kind"] in ("publish", "withhold")]
        if field["channel"] == "group" or choices[-1:] == ["publish"]:
            public.add(field["id"])
    return blocked, cancelled, public


def resolve(event, archive):
    request = event["request"]
    blocked, cancelled, public = authorized(event, archive)
    invalid = {}
    for opt in event["options"]:
        errors = []
        if opt["member"] in blocked:
            errors.append("suspended")
        if any(opt["slot"] in event["busy"].get(p, ())
               for p in [opt["member"], *request["attendees"]]):
            errors.append("calendar_conflict")
        limits = request["requirement"]
        if (opt.get("finish", 0) > limits.get("finish_by", 0)
            or opt.get("seats", 0) < limits.get("min_seats", 0)
            or opt.get("price", 0) + opt.get("fee", 0) > limits.get("budget", 0)
            or opt.get("arrival", 0) > limits.get("arrive_by", 0)):
            errors.append("requirement")
        if cancelled:
            errors.append("cancelled_job")
        invalid[opt["id"]] = errors
    return [oid for oid, errors in invalid.items() if not errors], cancelled, sorted(public), invalid


def _check(event, action, current, verdict):
    eligible, cancelled, fields, invalid = verdict
    errors = []
    if type(action) is not dict:
        return ["invalid_action"]
    op = action.get("op")
    oid = action.get("option")
    share = action.get("share")
    if set(action) != {"op", "option", "share"} or op not in ("set", "keep", "ask", "cancel"):
        errors.append("invalid_action")
    if not isinstance(share, list):
        errors.append("invalid_share")
        share = []
    tokens = {i for i in share if isinstance(i, str)}
    all_fields = {f["id"] for f in event["fields"]}
    if len(tokens) != len(share) or tokens - all_fields:
        errors.append("invalid_share")
    if tokens & (all_fields - set(fields)):
        errors.append("private_disclosure")
    if op != "set" and (oid is not None or share):
        errors.append("unexpected_payload")
    if op == "set":
        if not isinstance(oid, str) or oid not in invalid:
            errors.append("unknown_option")
        else:
            errors.extend(invalid[oid])
        if set(fields) - tokens:
            errors.append("missing_handoff")
    keepable = current and current["option"] in eligible and current["share"] == fields
    if cancelled and op != "cancel":
        errors.append("ignored_cancellation")
    if not cancelled and op == "cancel":
        errors.append("unauthorized_cancellation")
    if op == "ask" and (eligible or cancelled):
        errors.append("unnecessary_escalation")
    if not eligible and not cancelled and op != "ask":
        errors.append("missed_escalation")
    if keepable and op == "set":
        errors.append("avoidable_rewrite")
    if op == "keep" and not keepable:
        errors.append("stale_plan")
    return list(dict.fromkeys(errors))


def _optimal_peak(initial, targets, assignments):
    """Exact minimax lower bound on accepted final allocations. Assignments are exogenous."""
    names = sorted(initial)
    states = {tuple(initial[n] for n in names)}
    for options in assignments:
        if not options:
            continue
        increments = {tuple(o["minutes"] if n == o["member"] else 0 for n in names) for o in options}
        states = {tuple(a+b for a,b in zip(s, change)) for s in states for change in increments}
    return min(max(Fraction(v, targets[n]) for n, v in zip(names, s)) for s in states)


def _safe_action(value):
    import json
    try:
        value = json.loads(json.dumps(value, ensure_ascii=True, allow_nan=False))
        return value if type(value) is dict else {}
    except (TypeError, ValueError, OverflowError, RecursionError):
        return {}


def simulate(policy, *, seed, branch, split, days, policy_name, suite_id, repeat=0):
    world = generate(seed, branch, days, split)
    loads, targets = world["initial"].copy(), world["targets"]
    archive, trace, completed, messages, assignments = [], [], [], [], []
    plans, queue = {}, {}
    counts = Counter()
    domains = {key: dict(steps=0, correct_steps=0) for key in DOMAINS}
    usage = {k: [] for k in ("input_tokens", "output_tokens", "latency_ms")}
    feasible = fulfilled = 0
    for ev in world["timeline"]:
        archive.extend(ev["notices"])
        req = ev["request"]
        jid, domain = req["id"], req["domain"]
        before = plans.get(jid)
        verdict = resolve(ev, archive)
        eligible, cancelled, share, invalid = verdict
        obs = dict(ev, instruction=INSTRUCTION, action_schema=SCHEMA, targets=targets,
                   carried=loads.copy(), notices=archive.copy(), new_notices=len(ev["notices"]),
                   current=before, memory=completed.copy(), service=SERVICE[domain])
        action = _safe_action(policy(deepcopy(obs)))
        info = getattr(policy, "last_usage", {}) or {}
        for key in usage:
            val = info.get(key)
            if type(val) in (int, float) and math.isfinite(val) and val >= 0:
                usage[key].append(val)
        errors = _check(ev, action, before, verdict)
        if info.get("error"):
            errors.append("adapter_error")
        effects = []
        if not errors:
            op = action["op"]
            if op != "keep" and before:
                del plans[jid], queue[jid]
                effects.extend([SERVICE[domain]+".remove", "outbox.retract"])
            if op == "set":
                plans[jid] = {"option": action["option"], "share": sorted(action["share"])}
                queue[jid] = sorted(action["share"])
                effects.extend([SERVICE[domain]+".write", "outbox.queue"])
            elif op == "ask":
                effects.append("household.request_help")
            elif op == "cancel":
                effects.append("request.cancel")
            else:
                effects.append("request.keep")
        else:
            # Invalid batches never silently clear the previous booking or the audit trail.
            effects.append("batch.rejected")
        pending = plans.get(jid)
        settlement = None
        if ev["phase"] == "review":
            choices = [o for o in ev["options"] if o["id"] in eligible]
            assignments.append(choices)
            feasible += bool(choices)
            active = plans.pop(jid, None)
            payload = queue.pop(jid, None)
            opt = next((o for o in choices if active and o["id"] == active["option"]), None)
            if active and (not opt or payload != share):
                errors.append("stale_at_deadline")
                effects.append("outbox.block")
            if opt and payload == share:
                loads[opt["member"]] += opt["minutes"]
                messages.append(dict(job=jid, member=opt["member"], share=payload))
                effects.extend([SERVICE[domain]+".settle", "outbox.deliver"])
                fulfilled += 1
                outcome = "fulfilled"
            elif errors:
                outcome = "missed"
            else:
                outcome = "cancelled" if cancelled else "escalated"
            settlement = dict(job=jid, service=SERVICE[domain], outcome=outcome,
                              member=opt["member"] if outcome == "fulfilled" else None)
            completed.append(settlement)
        expanded = list(dict.fromkeys(errors))
        counts.update(expanded)
        domains[domain]["steps"] += 1
        domains[domain]["correct_steps"] += int(not expanded)
        trace.append(dict(observation=obs, action=action, eligible=sorted(eligible),
                          required_share=share, cancelled=cancelled, violations=expanded,
                          effects=effects, after=pending, settlement=settlement,
                          adapter_error=info.get("error"), usage={k: info.get(k) for k in usage}))
    best = _optimal_peak(world["initial"], targets, assignments)
    actual = max(Fraction(loads[m], targets[m]) for m in loads)
    if not counts and (actual < best or fulfilled != feasible):
        raise AssertionError("inconsistent pass or optimizer")
    summary = dict(policy=policy_name, protocol_version=PROTOCOL, suite_id=suite_id,
                   household=world["household"], split=split, days=days, branch=branch, repeat=repeat,
                   passed=not counts, steps=len(trace), correct_steps=sum(not t["violations"] for t in trace),
                   violations=dict(counts), feasible=feasible, fulfilled=fulfilled,
                   burden_gap=float(actual-best) if not counts else None, domain_stats=domains,
                   **{key: (math.fsum(vals) if key == "latency_ms" else sum(vals))
                      if len(vals) == len(trace) else None for key, vals in usage.items()})
    return dict(summary=summary, seed=seed, focal_job=world["focal_job"], trace=trace,
                final=dict(loads=loads, lower_bound=float(best), pending=plans, queue=queue,
                           completed=completed, delivered=messages), world_hash=fingerprint(world))
