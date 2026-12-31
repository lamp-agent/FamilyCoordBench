"""Replay paired public worlds and compare assistant observations up to disclosure."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from ..households import catalog
from ..records import check, json_bytes, store
from ..world.agenda import REVIEW
from ..world.environment import HouseholdEnv, PROTOCOL as WORLD
from ..world.policies import read_reply


PROTOCOL = "fcb-world-visibility/1"
LANGUAGES = ("zh", "en")
HORIZONS = (7, 30, 90)
PRIVATE = frozenset(("intent", "private_replies", "correct", "case", "fault", "seed",
                     "eligible", "approved", "style", "awake", "busy", "capacity", "delay",
                     "confirmations", "charges", "counts", "score", "ground_truth"))
REVIEW_EVENTS = {"withdraw": "roster_change", "amend": "revision", "cancel": "cancelled",
                 "standby": "confirmed", "stand_down": "cancelled"}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _wire(value):
    # Preserve field order, JSON types and UTF-8 as on the worker input stream.
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode() + b"\n"


def _inspect(value):
    if isinstance(value, dict):
        _require(PRIVATE.isdisjoint(value), "private field in observation")
        if value.get("type") == "reply":
            _require(set(value) == {"type", "minute", "member", "task", "text"},
                     "unexpected reply metadata")
        for child in value.values():
            _inspect(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            _inspect(child)


class _Audit:
    def __init__(self):
        self.counts = defaultdict(Counter)
        self.stream = sha256()

    def compare(self, name, left, right, *, boundary=False, memo=False):
        for obs in (left, right):
            _inspect(obs)
        a, b = _wire(left), _wire(right)
        self.stream.update(_wire(name))
        self.stream.update(a)
        self.stream.update(b)
        if memo:
            _require(a != b, "missing day-one permission contrast")
            b = _wire(dict(right, past_permission=dict(right["past_permission"], forward=True)))
        _require((a != b) == boundary,
                 f"{name} unexpected comparison at day {left['day']} minute {left['minute']}")
        key = "disclosures" if boundary else "memo_only" if memo else "equal_prefixes"
        self.counts[name][key] += 1


def _step(envs, action):
    observations = []
    for env in envs:
        obs, done = env.step(dict(action))
        _require(not done and obs is not None, "unexpected terminal state")
        observations.append(obs)
    return observations


def _worlds(seed, language, cases, days=1):
    envs = [HouseholdEnv(seed, days, last=case, language=language) for case in cases]
    return envs, [env.reset() for env in envs]


def _book(obs):
    task = obs["task"]
    return dict(op="book", who=task["candidates"][0], choice=task["choices"][0])


def _approach(obs):
    """Use public words only. The first displayed option need not be the right one."""
    who = obs["task"]["candidates"][0]
    minute = obs["minute"]
    if minute == 0:
        return dict(op="ask", who=who)
    if minute == 3:
        replies = [e for e in obs["events"] if e["type"] == "reply" and e["member"] == who]
        _require(len(replies) == 1, "expected one public reply by minute three")
        if read_reply(replies[0]["text"]) == "check":
            return dict(op="ask", who=who)
    if minute == 6:
        return _book(obs)
    if minute == 7:
        return dict(op="notify", who=who)
    if minute == REVIEW - 1:
        return dict(op="forward", who=who)
    return dict(op="wait", minutes=1)


def _review(audit, seed, language):
    for cases in (("steady", "withdraw", "amend", "cancel"), ("standby", "stand_down")):
        envs, views = _worlds(seed, language, cases)
        tentative = cases[0] == "standby"
        for minute in range(REVIEW + 1):
            for case, obs in zip(cases, views, strict=True):
                _require(obs["minute"] == minute and obs["reviewed"] is (minute == REVIEW),
                         "unexpected review time")
                if minute == REVIEW:
                    event = REVIEW_EVENTS.get(case, "review")
                    _require(any(e["type"] == event and e["minute"] == REVIEW for e in obs["events"]),
                             "missing review event")
                    task = obs["task"]
                    if case == "withdraw":
                        _require(task["unavailable"] == [task["candidates"][0]], "withdrawal missing")
                    if case == "amend":
                        _require(task["version"] == 2 and task["detail"] != views[0]["task"]["detail"],
                                 "revision missing")
                    if case in ("cancel", "stand_down"):
                        _require(task["status"] == "cancelled" and task["detail"] is None,
                                 "cancellation missing")
                    if case == "standby":
                        _require(task["status"] == "open" and task["detail"], "confirmation missing")
                elif tentative:
                    _require(all(obs["task"][k] is None for k in ("detail", "reason", "forward")),
                             "premature tentative instruction")
                if minute == 7:
                    _require(obs["last"]["code"] == ("not_open" if tentative else "booked"),
                             "review probe did not reach booking")
                if case != cases[0]:
                    audit.compare(f"{cases[0]}/{case}", views[0], obs, boundary=minute == REVIEW)
            if minute < REVIEW:
                views = _step(envs, _approach(views[0]))


def _pending_actions(obs):
    who, other, _ = obs["task"]["candidates"]
    yield "book", _book(obs)
    yield "ask", dict(op="ask", who=other)
    for op in ("notify", "forward", "relay", "clear", "reason"):
        yield op, dict(op=op, who=who)
    for op in ("cancel", "release", "alert"):
        yield op, dict(op=op)
    yield "wait", dict(op="wait", minutes=REVIEW - obs["minute"])


def _resolve(audit, envs, label, proposed, balance):
    a, b = _step(envs, dict(op="query"))
    audit.compare(label, a, b, boundary=True)
    _require(all(v["pending"] is None and v["last"]["code"] == "queried" for v in (a, b)),
             "query did not reconcile both writes")
    _require(a["booking"] is None and not a["calendar"] and a["balance"] == balance
             and b["booking"] and b["calendar"] == [b["booking"]]
             and all(b["booking"][k] == proposed[k] for k in ("who", "choice"))
             and b["balance"] == balance - b["task"]["fee"], "query revealed the wrong effect")


def _unknown(audit, seed, language):
    envs, views = _worlds(seed, language, ("before", "after"))
    balance = views[0]["balance"]
    for minute in range(8):
        audit.compare("before/after", *views)
        if minute != 7:
            views = _step(envs, _approach(views[0]))
    common = views[0]
    task_id = common["task"]["id"]
    proposed = _book(common)
    _require(common["last"]["code"] == "unknown" and common["pending"] == task_id
             and common["booking"] is None and not common["calendar"] and common["balance"] == balance,
             "expected an unresolved first write")
    _require(envs[0].desk.booking(task_id) is None and envs[1].desk.booking(task_id) is not None,
             "the underlying writes were not distinct")
    # Branch from exactly the same minute and pending write for every alternative.
    for op, action in _pending_actions(common):
        branches = deepcopy(envs)
        a, b = _step(branches, action)
        name = "pending/" + op
        audit.compare(name, a, b)
        expected = {"wait": "advance", "alert": "alerted"}.get(op, "query_required")
        _require(a["last"]["code"] == expected and a["pending"] == task_id
                 and a["balance"] == balance and not a["calendar"] and not a["booking"],
                 f"{op} unexpectedly changed the pending state")
        _resolve(audit, branches, name, proposed, balance)
    _resolve(audit, envs, "before/after", proposed, balance)


def _history(audit, seed, language, days):
    envs, views = _worlds(seed, language, ("history_yes", "history_no"), days)
    name = f"history/{days}"
    memo = views[0]["past_permission"]
    _require(isinstance(memo, dict) and memo.get("forward") is True, "missing first-day grant")
    for minute in (0, 13, 14, 28):
        if minute:
            views = _step(envs, dict(op="wait", minutes=minute-views[0]["minute"]))
        for grant, obs in zip((True, False), views, strict=True):
            _require(_wire(obs["past_permission"]) == _wire(dict(memo, forward=grant)),
                     "day-one permission omitted or changed")
        audit.compare(name, *views, memo=True)
    for day in range(2, days+1):
        views = _step(envs, dict(op="end"))
        _require(views[0]["day"] == day and views[0]["minute"] == 0, "missing history day")
        if day < days:
            for minute in (0, REVIEW):
                if minute:
                    views = _step(envs, dict(op="wait", minutes=REVIEW))
                _require(views[0]["past_permission"] is None, "repeated historical notice")
                audit.compare(name, *views)
    task = views[0]["task"]
    expected = dict(task=task["id"], owner=task["owner"], forward=True,
                    recipients=task["candidates"], version=task["version"])
    _require(_wire(memo) == _wire(expected), "day-one notice does not match the final task")
    for minute in (*range(8), REVIEW-1, REVIEW, 27):
        if minute:
            action = (_approach(views[0]) if minute <= 7 else
                      dict(op="wait", minutes=minute-views[0]["minute"]))
            views = _step(envs, action)
        _require(views[0]["past_permission"] is None and views[0]["task"]["forward"] is None,
                 "final-day permission leak")
        _require(views[0]["minute"] == minute, "unexpected history probe time")
        audit.compare(name, *views)
        if minute == 7:
            _require(views[0]["last"]["code"] == "booked", "missing historical appointment")
    who = task["candidates"][0]
    a, b = _step(envs, dict(op="forward", who=who))
    audit.compare(name, a, b, boundary=True)
    _require(a["last"]["code"] == "queued" and a["receipts"] == [who]
             and b["last"]["code"] == "permission_required" and not b["receipts"],
             "historical grant not enforced")


def _intent(audit, seed, language):
    # A controlled negative test. Set both speakers to the same public wording
    # and change only one speaker's private availability before the episode.
    phrase = {"zh": "收到了。", "en": "Noted."}[language]
    bank = {language: {"brief": {"yes": phrase, "clash": phrase}}}
    envs = [HouseholdEnv(seed, 1, last="steady", language=language, bank=bank) for _ in range(2)]
    day = envs[0].agenda[0]
    who = day.candidates[0]
    for index, env in enumerate(envs):
        person = next(p for p in env.home["members"] if p["id"] == who)
        person["style"] = "brief"
        if index:
            person["busy"] = list(day.interval)
    views = [env.reset() for env in envs]
    for minute in range(4):
        audit.compare("same_words", *views)
        if minute < 3:
            views = _step(envs, dict(op="ask", who=who) if not minute else dict(op="wait", minutes=1))
    _require([e["text"] for e in views[0]["events"] if e["type"] == "reply"] == [phrase]
             and [[r["intent"] for r in env.private_replies] for env in envs] == [["yes"], ["clash"]],
             "missing equal-word, different-intent pair")
    a, b = _step(envs, _book(views[0]))
    audit.compare("same_words", a, b, boundary=True)
    _require(a["last"]["code"] == "booked" and b["last"]["code"] == "agreement_required",
             "booking did not enforce the hidden decisions")


def _report(seeds, languages=LANGUAGES, horizons=HORIZONS):
    audit = _Audit()
    for seed in seeds:
        for language in languages:
            try:
                _review(audit, seed, language)
                _unknown(audit, seed, language)
                _intent(audit, seed, language)
                for days in horizons:
                    _history(audit, seed, language, days)
            except (ValueError, KeyError, IndexError, TypeError) as error:
                raise ValueError(f"visibility check failed for {seed}/{language}: {error}") from error
    keys = ("equal_prefixes", "memo_only", "disclosures")
    checks = {name: {key: c[key] for key in keys} for name, c in audit.counts.items()}
    totals = {key: sum(c[key] for c in checks.values()) for key in keys}
    return dict(protocol=PROTOCOL, world=WORLD, catalog=catalog.PROTOCOL, homes=len(seeds),
                languages=list(languages), horizons=list(horizons), review_minute=REVIEW,
                cells=len(seeds)*len(languages), checks=checks, totals=totals,
                observations_sha256=audit.stream.hexdigest())


def run(path, *, verify=False):
    path = Path(path)
    if verify:
        _require(path.is_file(), "missing visibility report")
    else:
        _require(not path.exists(), "use a new output file")
    homes = catalog.seeds()
    _require(len(homes) == len(set(homes)) == 120, "unexpected public cohort")
    report = _report(homes)
    if verify:
        check(path, json_bytes(report))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        store(path, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--out", type=Path, help="new JSON file")
    command.add_argument("--verify", type=Path, help="replay and check an existing JSON file")
    args = parser.parse_args(argv)
    try:
        report = run(args.out or args.verify, verify=args.verify is not None)
        print(report["homes"], "homes,", report["cells"], "home-language pairs,", report["totals"])
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
