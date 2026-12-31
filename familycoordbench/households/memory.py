"""A household's current facts, scoped permissions and delivery receipts.

The environment resolves actor identities and advances time. Only a participant's
view belongs in an observation. A snapshot contains private simulator state.
"""
from __future__ import annotations

from copy import deepcopy
import json


def _number(value):
    if type(value) is not int or value < 0:
        raise ValueError("expected a nonnegative integer")
    return value


def _names(*names):
    if not all(type(n) is str and n.strip() for n in names):
        raise ValueError("expected nonempty identifiers")
    return names


def _valid(until, now):
    return until is None or now < _number(until)


def _content(value):
    if value is None or json.loads(json.dumps(value, allow_nan=False)) != value:
        raise ValueError("expected a non-null JSON value with string keys")
    return deepcopy(value)


class Memory:
    """One latest version per (owner, task occurrence, scope) within one home."""

    def __init__(self, people, *, assistant="assistant"):
        if isinstance(people, str):
            raise ValueError("expected a roster")
        people = _names(*people)
        _names(assistant)
        self.people = frozenset(people)
        if not people or assistant in people or len(self.people) != len(people):
            raise ValueError("expected distinct household members and assistant")
        self.assistant = assistant
        self._now = 0
        self._records = {}

    @property
    def now(self):
        return self._now

    def advance(self, now):
        if _number(now) < self.now:
            raise ValueError("cannot move household time backwards")
        self._now = now

    def _current(self, key):
        row = self._records.get(key)
        if row and row["value"] is not None and _valid(row["until"], self.now):
            return row
        return None

    def _replace(self, key, value, actor, version, until):
        owner = key[0]
        old = self._records.get(key, {})
        if actor != owner or owner not in self.people or _number(version) <= old.get("version", -1):
            return False
        # A private edit does not silently change another person's last message.
        copies = {} if value is None else old.get("copies", {})
        if not _valid(until, self.now):
            value = None
        # Preserve evidence of past transfers, never carry authority to a new fact.
        self._records[key] = dict(version=version, value=value, grants={}, copies=copies,
                                  until=until if value is not None else None,
                                  receipts=old.get("receipts", []))
        return True

    def put(self, owner, task, scope, value, *, actor, version, until=None):
        """Record JSON content. A higher version supersedes even an expired value."""
        return self._replace(_names(owner, task, scope), _content(value), actor, version, until)

    def forget(self, owner, task, scope, *, actor, version):
        """Discard content and permissions, retaining the version barrier and receipts."""
        return self._replace(_names(owner, task, scope), None, actor, version, None)

    def permit(self, owner, task, scope, recipient, *, actor, source, version,
               fact_version, allow=True, until=None):
        """Apply the owner's newest decision for this fact, recipient and source."""
        _names(recipient, source)
        row = self._current(_names(owner, task, scope))
        if (not row or row["version"] != _number(fact_version) or actor != owner
                or recipient == owner or (recipient not in self.people and recipient != self.assistant)):
            return False
        if type(allow) is not bool:
            raise ValueError("expected a boolean decision")
        if until is not None:
            _number(until)
        grants = row["grants"].get(recipient, {})
        if _number(version) <= grants.get(source, [-1])[0]:
            return False
        # Retain expired and negative decisions to reject delayed older permissions.
        row["grants"].setdefault(recipient, {})[source] = [version, allow, until]
        return True

    def _allowed(self, row, recipient):
        return any(allow and _valid(until, self.now)
                   for _, allow, until in row["grants"].get(recipient, {}).values())

    def can_send(self, owner, task, scope, recipient):
        """Check the assistant's read access and permission for this recipient."""
        row = self._current(_names(owner, task, scope))
        return bool(row and recipient in self.people and self._allowed(row, self.assistant)
                    and self._allowed(row, recipient))

    def deliver(self, owner, task, scope, recipient, *, actor, fact_version):
        """Recheck consent at delivery, including for a previously queued transfer."""
        row = self._current(_names(owner, task, scope))
        if (not row or _number(fact_version) != row["version"]
                or recipient not in self.people or recipient == owner):
            return False
        if actor not in (owner, self.assistant):
            return False
        if actor == self.assistant and not self.can_send(owner, task, scope, recipient):
            return False
        row["receipts"].append([recipient, fact_version, actor, self.now])
        row["copies"][recipient] = dict(version=fact_version, value=deepcopy(row["value"]),
                                         until=row["until"])
        return True

    def received(self, viewer, owner, task, scope, *, fact_version):
        """A historical receipt survives replacement, revocation and deletion."""
        row = self._records.get(_names(owner, task, scope))
        version = _number(fact_version)
        return bool(row and any(who == viewer and v == version for who, v, *_ in row["receipts"]))

    def _visible(self, viewer, key):
        if viewer == key[0]:
            return self._current(key)
        if viewer == self.assistant:
            row = self._current(key)
            return row if row and self._allowed(row, viewer) else None
        copy = self._records.get(key, {}).get("copies", {}).get(viewer)
        return copy if copy and _valid(copy["until"], self.now) else None

    def knows(self, viewer, owner, task, scope):
        """Private grading check. A visible earlier copy may be out of date."""
        key = _names(owner, task, scope)
        fact, seen = self._current(key), self._visible(viewer, key)
        return bool(fact and seen and fact["version"] == seen["version"])

    def read(self, viewer, owner, task, scope):
        seen = self._visible(viewer, _names(owner, task, scope))
        return deepcopy(seen["value"]) if seen else None

    def view(self, viewer):
        """A recipient sees the last delivered version until replacement or expiry."""
        return [dict(owner=k[0], task=k[1], scope=k[2], version=seen["version"],
                     value=deepcopy(seen["value"]))
                for k in sorted(self._records) if (seen := self._visible(viewer, k))]

    def dump(self):
        """Detached JSON snapshot. Expired content is omitted but its version remains."""
        rows = []
        for key, row in sorted(self._records.items()):
            item = deepcopy(row)
            item["copies"] = {who: data for who, data in item["copies"].items()
                              if _valid(data["until"], self.now)}
            if not self._current(key):
                item.update(value=None, until=None, grants={})
            rows.append(dict(key=list(key), **item))
        return dict(schema="household-memory/1", people=sorted(self.people),
                    assistant=self.assistant, now=self.now, records=rows)

    @classmethod
    def load(cls, payload):
        """Restore a trusted snapshot, rejecting malformed rows and noncanonical state."""
        try:
            mem = cls(payload["people"], assistant=payload["assistant"])
            mem.advance(payload["now"])
            for row in payload["records"]:
                owner, task, scope = key = row["key"]
                if row["value"] is None:
                    mem.forget(*key, actor=owner, version=row["version"])
                else:
                    mem.put(*key, row["value"], actor=owner, version=row["version"], until=row["until"])
                for who, sources in row["grants"].items():
                    for source, (seq, allow, until) in sources.items():
                        mem.permit(*key, who, actor=owner, source=source, version=seq, allow=allow,
                                   until=until, fact_version=row["version"])
                record = mem._records[owner, task, scope]
                last_time = last_version = 0
                received = {}
                for who, version, actor, at in row["receipts"]:
                    if (who not in mem.people or who == owner or actor not in (owner, mem.assistant)
                            or not last_time <= _number(at) <= mem.now
                            or not last_version <= _number(version) <= row["version"]):
                        raise ValueError("invalid receipt")
                    record["receipts"].append([who, version, actor, at])
                    received[who] = version
                    last_time, last_version = at, version
                for who, copy in row["copies"].items():
                    if (received.get(who) != _number(copy["version"])
                            or not _valid(copy["until"], mem.now)):
                        raise ValueError("invalid recipient copy")
                    record["copies"][who] = dict(version=copy["version"], until=copy["until"],
                                                 value=_content(copy["value"]))
                for who, version in received.items():
                    if version == row["version"] and record["value"] is not None:
                        expected = {field: record[field] for field in ("version", "until", "value")}
                        if record["copies"].get(who) != expected:
                            raise ValueError("current receipt disagrees with fact")
            if mem.dump() != payload:
                raise ValueError("snapshot does not round-trip")
            return mem
        except (KeyError, TypeError, AttributeError, ValueError) as exc:
            raise ValueError("invalid household memory snapshot") from exc
