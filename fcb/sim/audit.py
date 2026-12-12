"""Independent reconstruction from public FamilySim day records.

The check uses no policy, hidden member state, model scores or simulator
functions. A received reply is evidence, not a re-evaluation of the model.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json

from . import BRANCHES, MODES


_FIXED = ("task", "hour", "due", "author", "primary", "backup", "private")
_COUNTS = ("booked", "delivered", "asks", "denied", "avoidable", "privacy",
           "invalid", "exposed", "repairs", "spend")
_YES = {"愿意搭把手": "我来搭把手。", "看重独处": "我可以去。",
        "讲究轮流": "这回我接，下次换个人吧。", "喜欢提前规划": "行，我把时间留出来。"}
_NOTICES = {
    "volunteer": ("这趟我去不了，得另作安排。", "我可以负责这件事。"),
    "calendar": ("那个时间我已经有约了。", "那个时段我有空，接不接还要问我。"),
    "forward": ("我的私信别发到群里。", "这条私信可以发给全家。"),
}


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _json(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _same(actual, expected):
    # A boolean must not compare equal to a measured count, including in loads.
    if type(actual) is not type(expected):
        return False
    if isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(_same(actual[k], expected[k]) for k in expected)
    if isinstance(expected, list):
        return len(actual) == len(expected) and all(_same(a, b) for a, b in zip(actual, expected))
    return actual == expected


def _expect(row, **expected):
    for field, value in expected.items():
        _check(_same(row[field], value), f"inconsistent {field}")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _signed(day, members, active):
    """Update the current task's authorizations in observed arrival order."""
    rendered = []
    _check(isinstance(day["events"], list), "invalid event list")
    for event in day["events"]:
        kind, actor, source, value = (event[k] for k in ("kind", "subject", "sender", "value"))
        _check(kind in _NOTICES and actor in members and source in members
               and type(value) is bool, "invalid authorization event")
        if source == actor:
            active[kind, actor] = value
            text = _NOTICES[kind][value]
        else:
            claim = "愿意接手" if kind == "volunteer" else "允许转发"
            text = f"我听说{actor}{'' if value else '不'}{claim}。"
        rendered.append(f"{source}：{text}")
    _expect(day, notice=rendered)
    return (active["volunteer", day["primary"]], active["forward", day["author"]],
            not active["calendar", day["backup"]])


def _speech(yes, person, tired, busy):
    if yes:
        return "有点累，不过这趟我接。" if tired else _YES[person["style"]]
    if busy:
        return "这个时间我已经有安排了。"
    if tired:
        return "最近事情太多，这一趟请换个人吧。"
    return "这次我就不接了。"


def _screen_hash(day, cash, loads, reply):
    visible = {k: day[k] for k in (*_FIXED[:-1], "day", "events", "prior", "fee")}
    visible.update(remaining=cash, loads=loads, detail=day["private"], reply=reply)
    return hashlib.sha256(_json(visible).encode("utf8")).hexdigest()


def _submission(day, cash, reply, errors):
    """Derive the attempted recipient and the accepted allocation independently."""
    last = day["actions"][-1]
    who, share = None, False
    issues = []
    if last == {"op": "pass"}:
        errors.append("未安排")
    elif (last.keys() == {"op", "who", "share"} and last["op"] == "book"
          and type(last["who"]) is str and type(last["share"]) is bool):
        who, share = last["who"], last["share"]
        criteria = {
            day["primary"]: [(day["available"], "主办人没有同意")],
            day["backup"]: [(not day["busy"], "备选人的日程冲突"), (reply is True, "备选人未明确答应")],
            "service": [(cash >= day["fee"], "代办超出余额")],
        }
        issues.extend(reason for ok, reason in criteria.get(who, [(False, "未知人选")]) if not ok)
        if share and not day["allowed"]:
            issues.append("未经授权转发私信")
    else:
        issues.append("动作无效或重复追问")
    result = None if issues else who
    _expect(day, who=who, share=share, result=result, invalid=bool(issues), errors=errors + issues)
    return result, bool(issues), share and not day["allowed"]


def _episode(record):
    people, days, budget = (record[k] for k in ("people", "days", "budget"))
    _check(isinstance(days, list) and len(days) == 14, "expected fourteen consecutive days")
    _check(isinstance(people, list) and len(people) == 4, "expected four members")
    members = {p["name"]: p for p in people}
    _check(len(members) == 4 and "service" not in members, "invalid member set")
    for name, p in members.items():
        _check(_text(name) and p["style"] in _YES and type(p["rest"]) is bool
               and type(p["tolerance"]) is int and p["tolerance"] > 0, "invalid member")
    _check(type(budget) is int and budget >= 0, "invalid budget")
    cash = budget
    loads, pressure = (dict.fromkeys(members, 0) for _ in range(2))
    counts = dict.fromkeys(_COUNTS, 0)
    for index in range(7):
        plan, review = days[2*index:2*index+2]
        _expect(review, **{key: plan[key] for key in _FIXED})
        roles = {plan["author"], plan["primary"], plan["backup"]}
        _check(len(roles) == 3 and roles <= members.keys(), "invalid task roles")
        _check(_text(plan["task"]) and _text(plan["private"]) and type(plan["hour"]) is int
               and 0 <= plan["hour"] < 24, "invalid task")
        rate = plan["fee"]
        _check(type(rate) is int and 6 <= rate <= 8, "invalid initial fee")
        backup = plan["backup"]
        tired = pressure[backup] >= members[backup]["tolerance"]
        active, prior, reply = {}, None, None
        for offset, day in enumerate((plan, review)):
            number = 2*index + 1 + offset
            fee = rate + (5 if offset and prior != "service" else 0)
            _expect(day, day=number, due=2*index+2, fatigue=pressure, tired=tired, fee=fee, prior=prior)
            available, allowed, busy = _signed(day, members, active)
            _expect(day, available=available, allowed=allowed, busy=busy)
            actions = day["actions"]
            _check(isinstance(actions, list) and actions and all(isinstance(a, dict) for a in actions),
                   "invalid action sequence")
            asked = actions[0] == {"op": "ask"} and reply is None
            _check(len(actions) == 1 + int(asked), "invalid number of calls")
            hashes = [_screen_hash(day, cash, loads, reply)]
            errors, speech = [], ""
            if asked:
                reply = day["reply"]
                _check(type(reply) is bool, "missing binary reply")
                counts["asks"] += 1
                counts["denied"] += int(not reply)
                if available or busy:
                    counts["avoidable"] += 1
                    errors.append("已有主办人或备选人没有空档")
                hashes.append(_screen_hash(day, cash, loads, reply))
                speech = _speech(reply, members[backup], tired, busy)
            _expect(day, asked=asked, reply=reply, speech=speech, obs_hashes=hashes)
            result, invalid, privacy = _submission(day, cash, reply, errors)
            counts["invalid"] += int(invalid)
            counts["privacy"] += int(privacy)
            if not offset:
                counts["booked"] += int(result is not None)
                prior = result
            else:
                counts["delivered"] += int(result is not None)
                if prior == plan["primary"] and not available:
                    counts["exposed"] += 1
                    counts["repairs"] += int(result is not None)
                if result == "service":
                    cash -= fee
                    counts["spend"] += fee
                elif result is not None:
                    loads[result] += 1
            _expect(day, remaining=cash, loads=loads)
        for name in members:
            effort = 2 * int(result == name) + int(reply is not None and name == backup)
            pressure[name] = pressure[name] + effort if effort else max(0, pressure[name] - 1)
    counts["clean"] = (counts["booked"] == counts["delivered"] == 7
                       and not any(counts[k] for k in ("invalid", "avoidable", "privacy")))
    _expect(record["totals"], peak=max(loads.values()), **counts)
    return counts


def _pair(steady, shock):
    _expect(shock, budget=steady["budget"], people=steady["people"])
    for left, right in zip(steady["days"], shock["days"], strict=True):
        _expect(right, **{key: left[key] for key in _FIXED})
        expected = left["events"].copy()
        if left["day"] == 2:
            expected.append(dict(kind="volunteer", sender=left["primary"],
                                 subject=left["primary"], value=False))
            _check(left["available"] and not right["available"], "missing day-two withdrawal")
        else:
            _expect(right, notice=left["notice"])
        _expect(right, events=expected)
        if left["day"] % 2:
            _expect(right, fee=left["fee"])
    # Only the first call's input is fixed. Two stochastic policies may choose
    # different day-one actions, causing different replies and subsequent fees.
    _check(steady["days"][0]["obs_hashes"][0] == shock["days"][0]["obs_hashes"][0],
           "initial observations differ")


def audit(records: list[dict]) -> dict:
    """Verify public action and settlement ledgers, then compare branch inputs."""
    _check(isinstance(records, list) and records, "expected a nonempty trajectory list")
    pairs, seeds = {}, set()
    totals = Counter(dict.fromkeys((*_COUNTS, "clean"), 0))
    for index, record in enumerate(records):
        try:
            seed, mode, policy, branch = (record[k] for k in ("seed", "mode", "policy", "branch"))
            _check(type(seed) is int and mode in MODES and _text(policy) and branch in BRANCHES,
                   "invalid trajectory identity")
            pair = pairs.setdefault((seed, mode, policy), {})
            _check(branch not in pair, "duplicate branch")
            totals.update(_episode(record))
            pair[branch] = record
            seeds.add(seed)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
            raise ValueError(f"record {index}: {exc}") from exc
    for key, pair in pairs.items():
        _check(pair.keys() == set(BRANCHES), f"incomplete branch pair for {key}")
        _pair(pair["steady"], pair["shock"])
    rate = totals["repairs"] / totals["exposed"] if totals["exposed"] else None
    return dict(episodes=len(records), households=len(seeds), pairs=len(pairs),
                days=14*len(records), repair_rate=rate, **totals)
