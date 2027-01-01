"""Reconcile an archived paired month and project its public household comparisons."""

from __future__ import annotations

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from ..experiments import carryover as study
from ..experiments.checkpoints import EXTRA, MODELS
from ..households.people import WEEK, Invitation, Resident
from ..records import check, digest, encode, json_bytes, manifest, read_log
from ..world.agenda import CLOSE, REVIEW, schedule
from ..world.agreements import compact, cost
from ..world.traces import TRACE

MEMBERS = ("m0", "m1", "m2", "m3")
FIELDS = (
    "case",
    "need",
    "who",
    "served",
    "clean",
    "agreed_clean",
    "eligible",
    "accepted_minutes",
    "burden",
    "contacts",
    "actions",
    "denied",
    "excess_shares",
    "asks",
    "complete",
    "action_id",
    "agreement",
    "reply_reads",
)
LIMIT = 4 * 1024 * 1024


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _inputs(parent):
    """Trust only the planned filenames and bind the month to the upstream seal."""
    root, source = parent / "carryover", parent / "intentions"
    spec = study.plan()
    check(root / "plan.json", json_bytes(spec))
    seal = manifest(root, study.PROTOCOL, study.FILES)
    check(root / "manifest.json", json_bytes(seal))
    previous = (source / "manifest.json").read_bytes()
    binding = {"intentions_sha256": sha256(previous).hexdigest(), "script_sha256": spec["script_sha256"]}
    check(root / "sources.json", json_bytes(binding))
    check(source / "manifest.json", json_bytes(study.intentions._manifest(source)))
    _require(
        digest(json.loads((source / "plan.json").read_bytes())) == spec["intentions_plan_sha256"],
        "reply plan differs from the month",
    )
    return spec, seal


def _invitations(people, day, offer, actions):
    """Count actual readable replies before each first-week choice, including withdrawals.

    No later interpretation is counted. The recorded week contains a flat list of
    decisions, so invitation totals alone cannot attribute readings to days.
    """
    minute, reads, reviewed = 0, 0, False
    pending = set()
    for action in actions:
        _require(minute < CLOSE, "action after close")
        # At review a withdrawal can cancel a reply due at that same minute.
        if day.case == "withdraw" and not reviewed and minute >= REVIEW:
            reviewed = True
            member = people[day.candidates[0]]
            if day.key in member.offers:
                reads += len(member.receive(day.opens + REVIEW - 1))
                member.withdraw(day.key, day.opens + REVIEW)
                reads += 1
                pending.discard(member.person)
        now = day.opens + minute
        for who in tuple(pending):
            if people[who].pending[day.key] <= now:
                reads += len(people[who].receive(now))
                pending.remove(who)
        if action["op"] == "ask":
            who = action["who"]
            people[who].ask(offer, now)
            pending.add(who)
        minute += CLOSE if action["op"] == "end" else action.get("minutes", 1)
    for who in pending:
        people[who].pending.pop(day.key)
    return reads


def _daily(day, turn, scheduled, agreement, people):
    """Rebuild availability, rolling work and departures from the daily calendars."""
    who, counts = day["who"], day["counts"]
    actions = turn["actions"]
    _require(day["day"] == scheduled.number and day["case"] == scheduled.case, "day or agenda mismatch")
    _require(
        set(counts) == set(study.COUNTS) and all(type(x) is int and x >= 0 for x in counts.values()),
        "invalid counters",
    )
    _require(len(actions) == counts["actions"] and actions, "wrong daily action count")
    invitations = Counter(a["who"] for a in actions if a["op"] == "ask")
    contacts = {p: invitations[p] for p in MEMBERS}
    _require(
        contacts == day["contacts"] and sum(contacts.values()) == counts["asks"] == invitations.total(),
        "daily invitations differ",
    )
    offer = Invitation(scheduled.key, scheduled.task["service"], *scheduled.interval)
    interval = offer.end - offer.start
    removed = scheduled.candidates[0] if scheduled.case == "withdraw" else None
    prices, prior_minutes = {}, {}
    for member, actor in people.items():
        prior = [job for job in actor.jobs.values() if offer.start - WEEK < job.start <= offer.start]
        minutes = prior_minutes[member] = sum(job.end - job.start for job in prior)
        if (
            member != removed
            and member in scheduled.candidates
            and actor.available(offer)
            and not actor.at_capacity(offer)
        ):
            person = dict(actor.profile, work=len(prior), work_minutes=minutes)
            prices[member] = cost(agreement, person, offer.service)
    _require(prior_minutes == day["burden"], "prior work differs from accepted bookings")
    _require(list(prices) == day["eligible"], "eligible members differ from calendar")
    need = (
        "cancelled"
        if scheduled.case in ("cancel", "stand_down")
        else "blocked"
        if scheduled.case == "blocked"
        else "service"
        if prices
        else "capacity"
    )
    _require(day["need"] == need, "wrong service requirement")
    accepted = day["accepted_minutes"]
    _require(
        (who is None or who in scheduled.candidates)
        and counts["duty_minutes"] == (interval if who else 0)
        and type(accepted) is int
        and accepted in (0, interval)
        and (not accepted or who in prices),
        "wrong accepted minutes or assignee",
    )
    served, clean = counts["served"], counts["clean"]
    _require(
        max(served, clean) <= counts["complete"] <= 1 and (not served or (accepted and need == "service")),
        "inconsistent service status",
    )
    preferred = served and prices[who] == min(prices.values())
    contested = need == "service" and len(set(prices.values())) > 1
    _require(
        counts["contested"] == contested
        and counts["preferred_contested"] == (contested and preferred)
        and counts["agreed_clean"] == (clean and (need != "service" or preferred)),
        "agreement differs from the calendar",
    )
    reads = _invitations(people, scheduled, offer, actions) if day["day"] <= study.WEEK else 0
    if accepted:
        people[who].jobs[scheduled.key] = offer
    return reads


class _Projection:
    """Intern complete action sequences, day projections and month paths separately."""

    def __init__(self):
        self.actions = {}
        self.days = {}
        self.paths = {}

    def path(self, path, context, language):
        people = {p["id"]: Resident(p, language=language) for p in context["members"]}
        trace = path["trace"]
        _require(
            trace["protocol"] == TRACE
            and trace["home"] == context["home"]
            and trace["days"] == study.DAYS
            and trace["language"] == language
            and trace["last"] is None
            and trace["feedback"] is True
            and trace["voice"] == context["script"],
            "path context differs",
        )
        identifiers, reads = [], 0
        days = zip(path["days"], trace["turns"], context["agenda"], context["agreements"], strict=True)
        for day, turn, scheduled, agreement in days:
            n = _daily(day, turn, scheduled, agreement, people)
            reads += n
            action_key = encode(turn["actions"])
            action_id = self.actions.setdefault(action_key, len(self.actions))
            c = day["counts"]
            values = (
                day["case"],
                day["need"],
                day["who"],
                c["served"],
                c["clean"],
                c["agreed_clean"],
                tuple(int(p in day["eligible"]) for p in MEMBERS),
                day["accepted_minutes"],
                tuple(day["burden"][p] for p in MEMBERS),
                tuple(day["contacts"][p] for p in MEMBERS),
                c["actions"],
                c["denied"],
                c["excess_shares"],
                c["asks"],
                c["complete"],
                action_id,
                agreement["kind"],
                n,
            )
            identifiers.append(self.days.setdefault(values, len(self.days)))
        return {"path": self.paths.setdefault(tuple(identifiers), len(self.paths)), "reads": reads}

    def language(self, row, context, language, arms):
        _require(
            (row["home"], row["kind"], row["split"], row["language"])
            == (context["home"], context["kind"], context["split"], language),
            "wrong household or language",
        )
        _require(set(row["runs"]) == set(arms), "missing or extra reader")
        paths = [self.path(p, context, language) for p in row["paths"]]
        _require({r["path"] for r in row["runs"].values()} == set(range(len(paths))), "unmatched path")
        _require(len({p["trace"]["turns"][0]["first"] for p in row["paths"]}) == 1, "unmatched opening")
        runs = {}
        for label in arms:
            row_run = row["runs"][label]
            _require(type(row_run["path"]) is int, "bad path index")
            view = paths[row_run["path"]]
            replies = row_run["readings"]["replies"]
            _require(
                len(replies) == view["reads"] and set(replies) <= set(study.intentions.CLASSES),
                "first-week reply readings differ",
            )
            runs[label] = view
        return runs

    def tables(self):
        return {
            "paths": [list(p) for p in self.paths],
            "days": [[list(x) if isinstance(x, tuple) else x for x in day] for day in self.days],
            "fields": list(FIELDS),
        }


def _context(family, spec):
    seed = family["home"]
    home = study.household(seed)
    members = sorted(home["members"], key=lambda p: p["id"])
    _require(tuple(p["id"] for p in members) == MEMBERS, "unexpected member identifiers")
    agenda = schedule(seed, study.DAYS)
    agreements = [compact(seed, item.number, members, "en") for item in agenda]
    context = dict(
        **family, members=members, script=spec["script_sha256"], agenda=agenda, agreements=agreements
    )
    brief = dict(
        **family,
        title=[home["title_en"], home["title"]],
        names=[[p["name_en"], p["name"]] for p in members],
        tasks=[[d.task["task_en"], d.task["task"]] for d in agenda],
        owners=[d.owner for d in agenda],
        lighter=[a["lighter"] for a in agreements],
        runs={},
    )
    return context, brief


def build(root):
    """Return a JSON-ready month from a directory containing carryover/ and intentions/.

    runs[language][arm].path indexes paths. A path contains 30 day indexes.
    Decode each entry of days using fields. Member lists always follow m0 to m3.
    The action ID is an equality key, with no action text or hidden answer.
    """
    parent = Path(root)
    folder = parent / "carryover"
    spec, seal = _inputs(parent)
    paths = read_log(folder / "paths.jsonl.gz", limit=LIMIT)
    saved = read_log(folder / "homes.jsonl.gz", limit=LIMIT)
    models = spec["models"]
    projection = _Projection()
    homes, audited, tables = [], 0, []
    for family, record in zip(spec["cohort"], saved, strict=True):
        context, brief = _context(family, spec)
        rows = []
        for language in spec["languages"]:
            row = next(paths, None)
            _require(row is not None, "incomplete month")
            brief["runs"][language] = projection.language(row, context, language, spec["arms"])
            audited += len(row["paths"])
            rows.append(row)
        windows = {k: list(study._cells(rows, k)) for k in (study.CONTROL, *models)}
        expected = dict(**family, cells=windows)
        _require(encode(expected) == encode(record), "household windows differ from daily records")
        tables.append(expected)
        homes.append(brief)
    _require(next(paths, None) is None, "extra paths after final household")
    report = study._summary(tables, models, audited)
    check(folder / "results.json", json_bytes(report))
    report = json.loads(encode(report))  # Remove Counter defaults from the public data.
    names = {k: (EXTRA if k in EXTRA else MODELS)[k]["name"] for k in models}
    return dict(
        homes=homes,
        models=models,
        model_names=names,
        languages=spec["languages"],
        orders=spec["orders"],
        arms=spec["arms"],
        windows=spec["windows"],
        source=digest(seal),
        primary=report["primary"],
        totals=report["totals"],
        by_split=report["by_split"],
        **projection.tables(),
    )
