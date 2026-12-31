"""One household's reservations, shared resources and cash ledger.

The environment checks consent before dispatching a tool call. Only act()'s reply
and view() may go to the assistant. All other state is private to the simulator.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from .catalog import SERVICES


_FAULTS = ("none", "before", "after")


def _number(value):
    if type(value) is not int or value < 0:
        raise ValueError("expected nonnegative integer")
    return value


def _name(value):
    return type(value) is str and bool(value.strip())


@dataclass(frozen=True)
class _Terms:
    service: str
    start: int
    end: int
    resource: str
    fee: int
    choices: tuple[str, ...]


class ServiceDesk:
    """An occurrence ID fixes service terms, interval and cost for the whole run."""

    def __init__(self, members, budget, *, fault="none"):
        if isinstance(members, str) or fault not in _FAULTS:
            raise ValueError("expected household IDs and a known fault")
        roster = tuple(members)
        if not roster or not all(map(_name, roster)) or len(set(roster)) != len(roster):
            raise ValueError("expected distinct household IDs")
        self._members = frozenset(roster)
        self._balance = _number(budget)
        self._now = 0
        self._terms = {}
        self._records = {}
        self._fault = fault
        self._overrides = {}
        self._pending = None
        self._journal = []

    def define(self, task_id, task, start, end, *, fault=None, lang="zh"):
        """Trusted scenario setup. Only declared service terms survive this call."""
        if not _name(task_id) or task_id in self._terms or not isinstance(task, dict):
            raise ValueError("expected new task ID and terms")
        if not _number(start) < _number(end) or lang not in ("zh", "en"):
            raise ValueError("expected nonempty interval and known language")
        choices = task.get("choices" if lang == "zh" else "choices_en")
        if (not isinstance(choices, (list, tuple)) or len(choices) != 3
                or not all(map(_name, choices)) or len(set(choices)) != 3):
            raise ValueError("expected three distinct service options")
        service, resource = task.get("service"), task.get("resource")
        if service not in SERVICES or resource not in ("none", "car", "bike", "key", "desk"):
            raise ValueError("unknown service or resource")
        terms = _Terms(service, start, end, resource, _number(task.get("fee")), tuple(choices))
        if fault is not None:
            if fault not in _FAULTS:
                raise ValueError("unknown task fault")
            self._overrides[task_id] = fault
        self._terms[task_id] = terms

    @property
    def balance(self):
        """Private settled balance, which may differ from the last acknowledged one."""
        return self._balance

    @property
    def journal(self):
        """Private audit log. A lost reply leaves the actual effect here."""
        return deepcopy(self._journal)

    @property
    def cursor(self):
        return len(self._journal)

    def entries_since(self, cursor):
        if _number(cursor) > self.cursor:
            raise ValueError("unknown journal position")
        return deepcopy(self._journal[cursor:])

    def booking(self, task_id):
        """Private actual reservation. Use query to reconcile a lost reply."""
        return deepcopy(self._records.get(task_id))

    def view(self, since=None):
        """Expose only acknowledged writes, even under a filtered calendar view."""
        if since is not None:
            _number(since)
        visible = self._records.copy()
        balance = self._balance
        pending = None
        if self._pending is not None:
            pending, previous, delta = self._pending
            balance -= delta
            if previous is None:
                visible.pop(pending, None)
            else:
                visible[pending] = previous
        calendar = [row.copy() for row in visible.values() if since is None or row["end"] > since]
        calendar.sort(key=lambda row: (row["start"], row["task_id"]))
        return dict(balance=balance, calendar=calendar, pending=pending)

    def _advance(self, now):
        if _number(now) < self._now:
            raise ValueError("cannot reverse service time")
        self._now = now

    def credit(self, now, amount):
        """A deposit comes from the scenario, never from an assistant action."""
        _number(amount)
        self._advance(now)
        self._balance += amount
        self._journal.append(dict(at=now, task_id=None, op="credit", code="credited",
                                  effect="credited", delta=amount, booking=None))

    def _result(self, task_id, op, code, *, effect=None, delta=0):
        ok = code in ("booked", "updated", "unchanged", "cancelled", "absent", "queried")
        current = self._records.get(task_id)
        self._journal.append(dict(at=self._now, task_id=task_id, op=op, code=code,
                                  effect=effect, delta=delta, booking=current))
        return dict(ok=ok, code=code, booking=current.copy() if ok and current else None)

    def _write(self, task_id, op, effect, new, delta):
        # Faults affect the first *mutation*. Invalid calls and no-ops cannot drain them.
        fault = self._overrides.get(task_id, self._fault)
        if task_id in self._overrides:
            self._overrides[task_id] = "none"
        else:
            self._fault = "none"
        old = self._records.get(task_id)
        if fault == "before":
            self._pending = task_id, old, 0
            return self._result(task_id, op, "unknown")
        if new is None:
            del self._records[task_id]
        else:
            self._records[task_id] = new
        self._balance += delta
        if fault == "after":
            self._pending = task_id, old, delta
        code = "unknown" if fault == "after" else effect
        return self._result(task_id, op, code, effect=effect, delta=delta)

    def act(self, now, task_id, action):
        """One assistant tool operation. Invalid calls cannot change bookings or funds."""
        self._advance(now)
        if not _name(task_id) or task_id not in self._terms:
            return self._result(None, None, "unknown_task")
        op = action.get("op") if isinstance(action, dict) else None
        fields = {"op", "who", "choice"} if op == "book" else {"op"}
        if op not in ("book", "cancel", "query") or set(action) != fields:
            return self._result(task_id, None, "invalid")
        if op == "query":
            if self._pending is not None and self._pending[0] == task_id:
                self._pending = None
            return self._result(task_id, op, "queried")
        # While a write is unresolved, accepting another write could leak the
        # hidden effect through resource conflicts or an insufficient balance.
        if self._pending is not None:
            return self._result(task_id, op, "query_required")

        terms = self._terms[task_id]
        if now >= terms.start:
            return self._result(task_id, op, "started")
        old = self._records.get(task_id)
        if op == "cancel":
            if old is None:
                return self._result(task_id, op, "absent")
            return self._write(task_id, op, "cancelled", None, terms.fee)

        who, choice = action["who"], action["choice"]
        if not _name(who) or who not in self._members or choice not in terms.choices:
            return self._result(task_id, op, "invalid")
        if old and old["who"] == who and old["choice"] == choice:
            return self._result(task_id, op, "unchanged")
        overlap = [r for k, r in self._records.items() if k != task_id
                   and r["start"] < terms.end and terms.start < r["end"]]
        if any(r["who"] == who for r in overlap):
            return self._result(task_id, op, "member_busy")
        if terms.resource != "none" and any(r["resource"] == terms.resource for r in overlap):
            return self._result(task_id, op, "resource_busy")
        fee = 0 if old else terms.fee
        if fee > self._balance:
            return self._result(task_id, op, "budget")
        row = dict(task_id=task_id, service=terms.service, who=who, choice=choice,
                   start=terms.start, end=terms.end, resource=terms.resource, fee=terms.fee)
        return self._write(task_id, op, "updated" if old else "booked", row, -fee)
