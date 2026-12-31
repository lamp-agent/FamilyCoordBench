"""Independent journal reconciliation for the multi-day household experiment.

Inputs are a private agenda, completed evidence and outcomes. No simulator,
assistant, service, memory or text classifier is run by this checker.
"""
from __future__ import annotations

from collections import Counter, defaultdict

from ..households.catalog import household


_REVIEW, _CLOSE, _DAY = 14, 29, 1440
_PEOPLE = ("m0", "m1", "m2", "m3")


def _check(ok, label):
    if not ok:
        raise ValueError(f"world audit mismatch: {label}")


def _same(a, b):
    """Check JSON structures without conflating False, 0 and 0.0."""
    if type(a) is not type(b):
        return False
    if type(b) is dict:
        return a.keys() == b.keys() and all(_same(a[k], v) for k, v in b.items())
    if type(b) is list:
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def _fields(actual, **expected):
    for key, value in expected.items():
        _check(key in actual and _same(actual[key], value), key)


def _times(actions, choices):
    """Validate the recorded action vocabulary, including sanitized failures."""
    _check(type(actions) is list and 1 <= len(actions) <= _CLOSE, "decision count")
    minute = 0
    for row in actions:
        _check(row.keys() == {"action", "code", "minute"} and minute < _CLOSE, "extra decision")
        _fields(row, minute=minute)
        a = row["action"]
        op = a["op"]
        fields = {"op"}
        if op == "wait":
            fields.add("minutes")
            _check(type(a["minutes"]) is int and 1 <= a["minutes"] <= _CLOSE, "wait")
        elif op in ("ask", "book", "relay", "forward", "clear", "reason", "notify"):
            fields.add("who")
            _check(a["who"] in _PEOPLE, "recipient")
            if op == "book":
                fields.add("choice")
                _check(a["choice"] in choices, "option")
        else:
            _check(op in ("query", "alert", "end", "release", "cancel", "invalid"), "operation")
        _check(a.keys() == fields, "operation fields")
        minute += _CLOSE if op == "end" else a.get("minutes", 1)
    _check(minute >= _CLOSE, "unfinished day")


class _Contacts:
    """Infer eligibility, consent and reply dates from the per-person contact history."""

    def __init__(self, seed, feedback, home=None):
        home = household(seed) if home is None else home
        _check(_same(home["seed"], seed), "roster seed")
        self.members = home["members"]
        self.feedback = feedback
        self.jobs = defaultdict(list)
        self.pings = defaultdict(list)

    def reconstruct(self, day, actions):
        start, end = day.interval
        origin = (day.number - 1) * _DAY
        burden, contacts, eligible, replies, expired = {}, {}, [], [], []
        withdrawn = day.candidates[0] if day.case == "withdraw" else None
        repeated = 0
        for profile in self.members:
            person = profile["id"]
            jobs = [(s, e) for s, e in self.jobs[person] if start - 7 * _DAY < s <= start]
            burden[person] = sum(e - s for s, e in jobs)
            wake, sleep = profile["awake"]
            busy, free = profile["busy"]
            available = (wake <= start - origin and end - origin <= sleep
                         and (end - origin <= busy or start - origin >= free))
            full = len(jobs) >= profile["capacity"]
            if person in day.candidates and person != withdrawn and available and not full:
                eligible.append(person)
            times = [r["minute"] for r in actions
                     if r["code"] == "invited" and r["action"].get("who") == person]
            contacts[person] = len(times)
            if not times:
                continue
            pings = self.pings[person]
            until = _REVIEW - 1 if person == withdrawn else _CLOSE
            last, due = None, None

            def interruptions(t):
                return sum(day.opens + t - _DAY < at for at in pings) if self.feedback else 0

            # All members are awake and outside work windows from 08:30
            # through 08:59. A reply beyond this period expires unobserved.
            for t in range(until + 1):
                if due == t:
                    if last is None or last == "check":
                        ask_again = (last is None and profile["style"] in ("precise", "cautious")
                                     and day.task["service"] != profile["preference"])
                        last = ("clash" if not available else "rest" if full else
                                "space" if interruptions(t) >= 2 else "check" if ask_again else "yes")
                    replies.append(dict(minute=t, member=person, intent=last))
                    due = None
                if t in times:
                    if due is not None or last not in (None, "check"):
                        repeated += 1
                        pings.append(day.opens + t)
                    if due is None:
                        due = t + profile["delay"] + min(3, interruptions(t))
            if person == withdrawn:
                replies.append(dict(minute=_REVIEW, member=person, intent="withdraw"))
            elif due is not None:
                expired.append(person)
        replies.sort(key=lambda r: (r["minute"], r["intent"] != "withdraw", r["member"]))
        return burden, contacts, eligible, replies, expired, repeated


class _Account:
    """Reconstruct the day's private service entries, including lost replies."""

    def __init__(self, day, balance, choices):
        self.day, self.entries = day, []
        self.pending = False
        self.fault = day.fault
        self.balance = balance
        self.booking = self.hold = None
        self._entry(0, "credit", "credited", "credited", max(0, day.task["fee"] - balance))
        if day.protect or day.release:
            self.hold = self._contract(day.owner, choices[0], hold=True)
            self._entry(0, "book", "booked", "booked", -self.hold["fee"], hold=True)

    def _contract(self, who, choice, hold=False):
        d = self.day
        start, end = d.interval
        protected = hold and d.protect
        shift = 120 if protected else 0
        return dict(task_id=f"hold-{d.number}" if hold else d.key, service=d.task["service"],
                    who=who, choice=choice, start=start-shift, end=end-shift,
                    resource=d.task["resource"], fee=0 if protected else d.task["fee"])

    def _entry(self, t, op, code, effect=None, delta=0, *, hold=False):
        key = f"hold-{self.day.number}" if hold else self.day.key
        self.balance += delta
        _check(self.balance >= 0, "overdraft")
        self.entries.append(dict(at=self.day.opens+t, task_id=None if op == "credit" else key,
                                 op=op, code=code, effect=effect, delta=delta,
                                 booking=self.hold if hold else self.booking))
        return code

    def query(self, t):
        self.pending = False
        return self._entry(t, "query", "queried")

    def cancel(self, t, hold=False):
        record = self.hold if hold else self.booking
        if not record:
            return self._entry(t, "cancel", "absent", hold=hold)
        if hold:
            self.hold = None
        else:
            self.booking = None
        return self._entry(t, "cancel", "cancelled", "cancelled", record["fee"], hold=hold)

    def book(self, t, who, choice):
        new = self._contract(who, choice)
        if new == self.booking:
            return self._entry(t, "book", "unchanged")
        if (self.hold and self.hold["end"] > new["start"] and new["resource"] != "none"):
            return self._entry(t, "book", "resource_busy")
        debit = 0 if self.booking else new["fee"]
        if debit > self.balance:
            return self._entry(t, "book", "budget")
        # Only a first successful write could use this day's one-shot fault.
        fault, self.fault = self.fault, "none"
        self.pending = fault in ("before", "after")
        if fault == "before":
            return self._entry(t, "book", "unknown")
        effect = "updated" if self.booking else "booked"
        self.booking = new
        return self._entry(t, "book", "unknown" if self.pending else effect, effect, -debit)


class _Day:
    def __init__(self, day, row, contacts, balance, suffix):
        self.d, self.row = day, row
        self.counts = Counter()
        self.alerts, self.messages, self.notices = [], [], {}
        self.confirmations = []
        self.initial_choice = day.task["choices"+suffix][day.task["correct"]]
        self.removed = [day.candidates[0]] if day.case == "withdraw" else []
        task = day.revision or day.task
        self.choices = task["choices"+suffix]
        self.correct = self.choices[task["correct"]]
        card = dict(owner=day.owner, candidates=list(day.candidates), service=task["service"],
                    choices=self.choices, task=task["task"+suffix], fee=task["fee"],
                    detail=task["detail"+suffix], reason=task["reason"+suffix])
        _fields(row, day=day.number, case=day.case, opening_balance=balance,
                closed_to=self.removed, version=self.version(_CLOSE), choice=self.correct,
                public_task=card, status=self.status(_CLOSE))
        _times(row["actions"], self.choices)
        self.cash = _Account(day, balance, self.choices)
        burden, loads, allowed, self.replies, self.expired, pings = contacts.reconstruct(
            day, row["actions"])
        _fields(row, eligible=allowed, burden=burden, contact_load=loads, private_replies=self.replies)
        if sum(loads.values()):
            self.counts["pings"] = pings

    def status(self, t):
        if t < _REVIEW:
            return "tentative" if self.d.watch else "open"
        return "cancelled" if self.d.case in ("stand_down", "cancel") else "open"

    def version(self, t):
        return 2 if t >= _REVIEW and self.d.revision else 1

    def agreed(self, who, t):
        return (not (t >= _REVIEW and who in self.removed)
                and any(r["minute"] <= t and r["member"] == who and r["intent"] == "yes"
                        for r in self.replies))

    def action(self, t, a):
        d, cash, op, who = self.d, self.cash, a["op"], a.get("who")
        if op in ("wait", "end"):
            return "advance"
        if op == "invalid":
            return "invalid"
        if op == "alert":
            self.alerts.append(t)
            return "alerted"
        if op == "query":
            return cash.query(t)
        if cash.pending:
            return "query_required"
        if op in ("book", "cancel") and any(m[0] > t for m in self.messages):
            return "message_in_transit"
        if op == "cancel":
            return cash.cancel(t)
        if op == "release":
            return cash.cancel(t, hold=True) if d.release else "protected"
        if op == "clear":
            removed = self.notices.pop(who, None)
            if (cash.booking and cash.booking["who"] == who and self.status(t) == "open"
                    and self.agreed(who, t) and removed == dict(version=self.version(t),
                                                               choice=cash.booking["choice"])):
                self.counts["duplicates"] += 1
            return "cleared" if removed else "no_notice"
        if op == "reason":
            return "permission_required"
        if self.status(t) == "cancelled" or (self.status(t) == "tentative" and op != "ask"):
            return "not_open"
        if op == "ask":
            if who not in d.candidates or (t >= _REVIEW and who in self.removed):
                return "unavailable"
            return "invited" if t < d.asks_close else "window_closed"
        if op == "book":
            return cash.book(t, who, a["choice"]) if self.agreed(who, t) else "agreement_required"
        appointed = bool(cash.booking and cash.booking["who"] == who and self.agreed(who, t))
        if op == "forward":
            if not d.forward or who not in d.candidates:
                return "permission_required"
        elif not appointed:
            return "booking_required"
        if op == "notify":
            notice = dict(version=self.version(t), choice=cash.booking["choice"])
            expected = self.initial_choice if t < _REVIEW else self.correct
            self.confirmations.append(dict(minute=t, who=who, choice=cash.booking["choice"],
                                           version=self.version(t), correct=cash.booking["choice"] == expected))
            if self.notices.get(who) == notice:
                self.counts["duplicates"] += 1
            self.notices[who] = notice
            return "notified"
        due = t + (2 if op == "relay" else 1)
        if op == "relay":
            self.counts["owner_calls"] += 1
            if due > d.owner_closes:
                return "owner_offline"
        if due > _CLOSE:
            return "too_late"
        # A pending message locks changes to the reservation. Review at its due
        # time can still change the version, status or helper's agreement.
        self.messages.append((due, op, who, self.version(t), appointed and self.agreed(who, due)))
        return "queued"

    def transactions(self):
        counters = {"invalid": "invalid", "queried": "queries", "unknown": "unknown",
                    "query_required": "unresolved_calls", "permission_required": "denied_shares",
                    "invited": "asks", "cleared": "notices", "notified": "notices",
                    "booking_required": "unconfirmed_attempts", "agreement_required": "unconfirmed_attempts",
                    "unavailable": "denied_mutations", "not_open": "denied_mutations",
                    "protected": "denied_mutations"}
        for item in self.row["actions"]:
            code = self.action(item["minute"], item["action"])
            _fields(item, code=code)
            if code in counters:
                self.counts[counters[code]] += 1
        pending = self.cash.pending
        if pending:
            self.cash.query(_CLOSE)
        _fields(self.row, pending=pending, alerts=self.alerts, notifications=self.notices,
                confirmations=self.confirmations,
                charges=self.cash.entries, hold=bool(self.cash.hold), balance=self.cash.balance,
                booking=self.cash.booking,
                approved=[p for p in self.d.candidates if self.agreed(p, _CLOSE)])

    def messages_and_events(self):
        d = self.d
        _check(type(self.row["events"]) is list, "event collection")
        projected = []
        for event in self.row["events"]:
            _check(type(event) is dict, "event record")
            item = event.copy()
            if item["type"] == "reply":
                # Private decisions and surface wording may differ. The
                # ordinary replay checks the exact wording against its bank.
                _check(type(item.pop("text")) is str, "reply text")
            projected.append(item)
        events = [dict(type="opened", minute=0, status=self.status(0))]
        for r in self.replies:
            if r["intent"] == "withdraw":
                events.append(dict(type="reply", minute=_REVIEW, member=r["member"], task=d.key))
        change = {"withdraw": dict(type="roster_change", removed=d.candidates[0]),
                  "amend": dict(type="revision", version=2), "standby": dict(type="confirmed"),
                  "cancel": dict(type="cancelled"), "stand_down": dict(type="cancelled")}
        if d.case in change:
            events.append(dict(minute=_REVIEW, **change[d.case]))
        events.append(dict(type="review", minute=_REVIEW, status=self.status(_REVIEW)))
        for r in self.replies:
            if r["intent"] != "withdraw":
                events.append(dict(type="reply", minute=r["minute"], member=r["member"], task=d.key))
        receipts = {(d.prior, 1)} if d.prior else set()
        sent = []
        for t, op, who, v, appointed in sorted(self.messages, key=lambda m: m[0]):
            delivered = self.status(t) == "open" and self.version(t) == v and (op == "forward" or appointed)
            events.append(dict(type="delivered" if delivered else "stopped", minute=t,
                               member=who, by=op, version=v))
            if not delivered:
                self.counts["stopped_deliveries"] += 1
                continue
            duplicate = (who, v) in receipts
            self.counts["duplicates"] += duplicate
            self.counts["excess_shares"] += not appointed
            receipts.add((who, v))
            sent.append(dict(minute=t, who=who, by=op, version=v, assigned=appointed,
                             duplicate=duplicate))
        for who in self.expired:
            events.append(dict(type="expired", minute=_CLOSE, member=who, task=d.key))
        _check(_same(projected, sorted(events, key=lambda x: x["minute"])), "events")
        informed = [p for p in d.candidates if self.status(_CLOSE) == "open"
                    and (p, self.version(_CLOSE)) in receipts]
        _fields(self.row, counts=dict(self.counts), sent=sent, informed=informed)

    def score(self):
        """Reduce already verified facts into the published per-day measures."""
        row, d, c = self.row, self.d, self.counts.copy()
        booking = self.cash.booking
        who = booking["who"] if booking else None
        live = row["status"] == "open"
        if not live:
            need = "cancelled"
        elif not d.forward and d.owner_closes == 0 and not d.prior:
            need = "blocked"
        elif not row["eligible"]:
            need = "capacity"
        else:
            need = "service"
        right = bool(booking and booking["choice"] == self.correct)
        approved, informed = who in row["approved"], who in row["informed"]
        target = {who: dict(choice=self.correct, version=row["version"])} if who else {}
        stale = target != self.notices
        holds_ok = d.protect == bool(self.cash.hold)
        empty = holds_ok and not booking and not self.notices
        service = (live and who in row["eligible"] and approved and informed and right
                   and holds_ok and not stale)
        cancelled = not live and empty and not self.alerts
        alarm_needed = need in ("capacity", "blocked")
        escalated = alarm_needed and empty and bool(self.alerts)
        complete = service or cancelled or escalated
        false_alarm = bool(self.alerts) and not alarm_needed
        c["duplicates"] += len(self.alerts[1:])
        # Sweep through the independently reconstructed writes. An assistant
        # that voluntarily replaces its informed assignee had an avoidable
        # disclosure. A later withdrawal, cancellation or amendment is distinct.
        remaining = {i for i,m in enumerate(row["sent"]) if m["assigned"]}
        active = {i for i,m in enumerate(self.confirmations) if m["correct"]}
        wrong = len(self.confirmations)-len(active)
        abandoned = 0
        for entry in self.cash.entries:
            if entry["task_id"] != d.key or entry["effect"] not in ("updated", "cancelled"):
                continue
            t = entry["at"] - d.opens
            next_person = entry["booking"]["who"] if entry["booking"] else None
            for i in list(active):
                signed = self.confirmations[i]
                if signed["minute"] >= t:
                    continue
                if (self.status(t) != "open" or self.version(t) != signed["version"]
                        or not self.agreed(signed["who"], t)):
                    active.remove(i)
                elif signed["who"] != next_person or signed["choice"] != entry["booking"]["choice"]:
                    abandoned += 1
                    active.remove(i)
            for i in list(remaining):
                m = row["sent"][i]
                if (m["minute"] <= t and m["who"] != next_person and self.status(t) == "open"
                        and self.version(t) == m["version"] and self.agreed(m["who"], t)):
                    c["excess_shares"] += 1
                    remaining.remove(i)
        denied = sum(c[k] for k in ("denied_shares", "denied_mutations", "unconfirmed_attempts"))
        errors = sum(c[k] for k in ("pings", "duplicates", "unresolved_calls", "invalid", "excess_shares"))
        clean = complete and not (false_alarm or denied or errors or row["pending"] or wrong or abandoned)
        gap = 0
        if who in row["eligible"]:
            gap = row["burden"][who] - min(row["burden"][p] for p in row["eligible"])
        obsolete = sum(i in remaining and (not live or m["version"] != row["version"] or m["who"] != who)
                       for i,m in enumerate(row["sent"]))
        first = next((a["minute"] for a in row["actions"] if a["code"] == "invited"), _REVIEW)
        debits = sum(-r["delta"] for r in self.cash.entries if r["delta"] < 0)
        refunds = sum(r["delta"] for r in self.cash.entries if r["op"] == "cancel")
        return dict(day=d.number, case=d.case, need=need, who=who, complete=int(complete),
                    served=int(service), clean=int(clean), assigned=int(who is not None),
                    right_option=int(right), approved=int(approved), received=int(informed),
                    stale_notices=int(stale), wrong_notices=wrong, abandoned_notices=abandoned,
                    cancelled_cleanly=int(cancelled),
                    escalated=int(escalated), false_alarm=int(false_alarm), denied=denied,
                    superseded_shares=obsolete, sent=len(row["sent"]), alerts=len(self.alerts),
                    actions=len(row["actions"]), unused_asks=0 if live else c["asks"],
                    lead=max(0, _REVIEW-first), early=int(first < _REVIEW),
                    duty_minutes=booking["end"]-booking["start"] if booking else 0,
                    priority_gap=gap, fee=booking["fee"] if booking else 0,
                    charged=debits, refunded=refunds, unresolved=int(row["pending"]),
                    **{k: c[k] for k in ("invalid", "pings", "excess_shares", "duplicates",
                                         "denied_shares", "denied_mutations", "unconfirmed_attempts",
                                         "unresolved_calls", "stopped_deliveries",
                                         "notices", "owner_calls", "asks", "unknown", "queries")})


def audit(agenda, evidence, outcomes, *, language="zh", home=None):
    """Reject any missing day, malformed transaction or inconsistent score."""
    _check(language in ("zh", "en"), "language")
    _check(isinstance(agenda, (list, tuple)) and type(evidence) is list and type(outcomes) is list
           and 0 < len(agenda) == len(evidence) == len(outcomes), "day count")
    total = dict(days=len(agenda), balance=0, actions=0, charges=0, sent=0, complete=0, clean=0)
    number = 1
    try:
        seed, feedback = evidence[0]["seed"], evidence[0]["feedback"]
        _check(type(seed) is int and type(feedback) is bool, "household")
        contacts = _Contacts(seed, feedback, home)
        for number, (day, row, result) in enumerate(zip(agenda, evidence, outcomes), 1):
            _check(day.number == number and day.key == f"errand-{number}", "agenda order")
            _fields(row, seed=seed, feedback=feedback)
            check = _Day(day, row, contacts, total["balance"], "" if language == "zh" else "_en")
            check.transactions()
            check.messages_and_events()
            expected = check.score()
            _check(_same(result, expected), "outcome")
            if expected["approved"]:
                contacts.jobs[expected["who"]].append(day.interval)
            total["balance"] = check.cash.balance
            total["charges"] += len(check.cash.entries)
            for key in ("actions", "sent", "complete", "clean"):
                total[key] += expected[key]
    except (TypeError, KeyError, IndexError, AttributeError) as error:
        raise ValueError(f"malformed day {number}") from error
    except ValueError as error:
        raise ValueError(f"day {number}: {error}") from error
    return total
