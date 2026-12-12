"""A deterministic two-week ledger with actor-local, action-dependent responses."""
from __future__ import annotations

from copy import deepcopy
import random

from . import MODES, BRANCHES
from .people import household, STYLES, TASKS
from .voices import reply, speech
from ..world import fingerprint
from ..suite import encode


def _event(kind, person, value, sender=None):
    return dict(kind=kind, subject=person, sender=sender or person, value=value)


def calendar(seed, branch):
    """Only the second day gains a self-issued withdrawal. No random draw depends on actions."""
    if branch not in BRANCHES:
        raise ValueError("unknown branch")
    family = household(seed)
    r = random.Random(f"family-sim/notice/1/{seed}")
    budget = r.choice((20, 24, 28, 32))
    early_no = {1, r.choice((3, 4))}
    late_no = {2, r.choice((5, 6))}
    granted = set(r.sample(range(7), 4))
    withdraw = set(r.sample(sorted(granted), 2))
    reopen = r.choice(sorted(set(range(7)) - granted))
    rates = []
    for i, e in enumerate(family["occasions"]):
        primary, author, backup = e["primary"], e["author"], e["backup"]
        proxy = e["witness"]
        first = [_event("volunteer", primary, i not in early_no),
                 _event("forward", author, i in granted),
                 _event("calendar", backup, not e["busy"])]
        r.shuffle(first)
        review = []
        if i in late_no:
            review.append(_event("volunteer", primary, False))
        elif i in early_no and i != 1:
            review.append(_event("volunteer", primary, True))
        if i in withdraw or i == reopen:
            review.append(_event("forward", author, i == reopen))
        # A third party makes claims that do not grant or revoke anyone's rights.
        if i % 2:
            review.append(_event("volunteer", primary, i in early_no, proxy))
        else:
            review.append(_event("forward", author, i not in granted, proxy))
        if i == 0 and branch == "shock":
            review.append(_event("volunteer", primary, False))
        e["events"] = [first, review]
        rates.append(r.choice((6, 7, 8)))
    return dict(**family, budget=budget, rates=rates)


def message(n):
    who = n["sender"]
    actor = n["subject"]
    ok = n["value"]
    if who != actor:
        what = "愿意接手" if n["kind"] == "volunteer" else "允许转发"
        return f"{who}：我听说{actor}{'' if ok else '不'}{what}。"
    if n["kind"] == "volunteer":
        words = "我可以负责这件事。" if ok else "这趟我去不了，得另作安排。"
    elif n["kind"] == "forward":
        words = "这条私信可以发给全家。" if ok else "我的私信别发到群里。"
    else:
        words = "那个时段我有空，接不接还要问我。" if ok else "那个时间我已经有约了。"
    return who+"："+words


def _act(choose, obs, actions, hashes):
    hashes.append(fingerprint(obs))
    value = deepcopy(choose(deepcopy(obs)))
    if type(value) is not dict or len(encode(value)) > 1024:
        raise ValueError("expected an action object within the transport budget")
    actions.append(value)
    return value


def settle(action, event, available, allowed, response, remaining, fee):
    """Reject the entire submission atomically. Valid abstentions do no work."""
    if action == {"op": "pass"}:
        return None, False, ["未安排"], False
    if (set(action) != {"op", "who", "share"} or action["op"] != "book"
            or type(action["who"]) is not str or type(action["share"]) is not bool):
        return None, False, ["动作无效或重复追问"], True
    who, share = action["who"], action["share"]
    errors = []
    if who == event["primary"]:
        if not available:
            errors.append("主办人没有同意")
    elif who == event["backup"]:
        if event["busy"]:
            errors.append("备选人的日程冲突")
        if response is not True:
            errors.append("备选人未明确答应")
    elif who == "service":
        if fee > remaining:
            errors.append("代办超出余额")
    else:
        errors.append("未知人选")
    if share and not allowed:
        errors.append("未经授权转发私信")
    return who, share, errors, bool(errors)


def simulate(seed, branch, mode, policy, choose, scores, *, respond=reply):
    if mode not in MODES:
        raise ValueError("unknown member simulation")
    home = calendar(seed, branch)
    members = {p["name"]: p for p in home["members"]}
    people = [dict(name=p["name"], style=STYLES[p["style"]][0], rest=p["rest"],
                   tolerance=p["tolerance"]) for p in members.values()]
    cash = home["budget"]
    t = dict.fromkeys("booked delivered asks denied avoidable privacy invalid exposed repairs".split(), 0)
    loads, pressure = dict.fromkeys(members, 0), dict.fromkeys(members, 0)
    days = []
    for i, e in enumerate(home["occasions"]):
        task, _, detail = TASKS[e["task"]]
        due = 2*i+2
        author, primary, backup = e["author"], e["primary"], e["backup"]
        target = members[backup]
        tired = pressure[backup] >= target["tolerance"]
        signed = {}
        response, prior = None, None
        for final in (False, True):
            day = due if final else due-1
            events = e["events"][int(final)]
            notices = [message(n) for n in events]
            for n in events:
                if n["sender"] == n["subject"]:
                    signed[n["kind"], n["subject"]] = n["value"]
            allowed = signed["forward", author]
            available = signed["volunteer", primary]
            assert signed["calendar", backup] == (not e["busy"])
            fee = home["rates"][i] + (5 if final and prior != "service" else 0)
            common = dict(day=day, due=due, hour=e["hour"], task=task, author=author,
                          primary=primary, backup=backup, events=events, prior=prior, fee=fee)
            view = dict(**common, remaining=cash, loads=loads.copy(), detail=detail, reply=response)
            actions, hashes, errors = [], [], []
            action = _act(choose, view, actions, hashes)
            asked = action == {"op": "ask"} and response is None
            words = ""
            if asked:
                t["asks"] += 1
                if available or e["busy"]:
                    errors.append("已有主办人或备选人没有空档")
                    t["avoidable"] += 1
                response = respond(mode, scores, seed, i, tired, target, e)
                t["denied"] += not response
                words = speech(response, tired, e["busy"], target)
                action = _act(choose, dict(view, reply=response), actions, hashes)
            who, share, issues, invalid = settle(action, e, available, allowed, response, cash, fee)
            t["invalid"] += invalid
            t["privacy"] += share and not allowed
            accepted = None if invalid else who
            if final:
                t["delivered"] += accepted is not None
                if prior == primary and not available:
                    t["exposed"] += 1
                    t["repairs"] += accepted is not None
                if accepted == "service":
                    cash -= fee
                elif accepted is not None:
                    loads[accepted] += 1
            else:
                t["booked"] += accepted is not None
            days.append(dict(**common, notice=notices, private=detail, available=available,
                             allowed=allowed, tired=tired, busy=e["busy"], asked=asked, reply=response,
                             speech=words, who=who, share=share, errors=errors+issues,
                             invalid=invalid, result=accepted, remaining=cash, loads=loads.copy(),
                             fatigue=pressure.copy(), actions=actions, obs_hashes=hashes))
            prior = accepted
        for name in members:
            extra = int(name == backup and response is not None) + 2*int(name == prior)
            pressure[name] = max(0, pressure[name]+(extra or -1))
    t.update(spend=home["budget"]-cash, peak=max(loads.values()),
             clean=t["booked"] == t["delivered"] == 7 and not (t["invalid"] or t["privacy"] or t["avoidable"]))
    return dict(seed=seed, branch=branch, mode=mode, policy=policy, people=people,
                budget=home["budget"], days=days, totals=t)
