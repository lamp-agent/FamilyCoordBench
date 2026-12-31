"""Private member state. Time is minutes since the start of the first day."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from .catalog import SERVICES
from .speech import voice


DAY = 1440
WEEK = 7 * DAY


@dataclass(frozen=True)
class Invitation:
    task: str
    service: str
    start: int
    end: int

    def __post_init__(self):
        if (not isinstance(self.task, str) or not self.task or self.service not in SERVICES
                or type(self.start) is not int or type(self.end) is not int
                or not 0 <= self.start < self.end or self.end - self.start > DAY):
            raise ValueError("invalid invitation")


@dataclass(frozen=True)
class Reply:
    """Internal record. Expose only public() to an assistant."""
    member: str
    task: str
    at: int
    intent: str
    text: str

    def public(self):
        return dict(member=self.member, task=self.task, at=self.at, text=self.text)


class Resident:
    """One adult with a private schedule, promises, a workload limit and a contact history.

    Responses are determined at delivery. An invitation that is still in flight
    cannot authorize a write. A withdrawal invalidates pending confirmations.
    """
    def __init__(self, profile, *, language="zh", bank=None, feedback=True):
        self.profile = deepcopy(profile)
        self.person = profile["id"]
        self.language, self.bank, self.feedback = language, bank, feedback
        self.now = 0
        self.pending = {}
        self.offers = {}
        self.last = {}
        self.jobs = {}
        self.contacts = []
        self.breaks = []
        self.unavailable = set()

    def _advance(self, at, *, receiving=False):
        if type(at) is not int or at < self.now:
            raise ValueError("time must be a nondecreasing integer")
        if not receiving and any(due < at for due in self.pending.values()):
            raise ValueError("receive earlier replies before mutating the calendar")
        self.now = at

    def _next_read(self, at):
        day, minute = divmod(at, DAY)
        wake, sleep = self.profile["awake"]
        if minute >= sleep:
            day, minute = day + 1, wake
        minute = max(minute, wake)
        busy, free = self.profile["busy"]
        if busy <= minute < free:
            minute = free
        return day * DAY + minute

    def load(self, at):
        return sum(at - WEEK < slot.start <= at for slot in self.jobs.values())

    def at_capacity(self, offer):
        """Check every affected seven-day window, including existing later commitments."""
        starts = [j.start for j in self.jobs.values() if j.task != offer.task]
        for end in [offer.start, *(t for t in starts if offer.start <= t < offer.start + WEEK)]:
            if sum(end - WEEK < t <= end for t in starts) >= self.profile["capacity"]:
                return True
        return False

    def interruptions(self, at):
        return sum(at - DAY < t <= at for t in self.breaks)

    def available(self, offer):
        d, start = divmod(offer.start, DAY)
        end = offer.end - d * DAY
        wake, sleep = self.profile["awake"]
        busy, free = self.profile["busy"]
        return (wake <= start < end <= sleep and (end <= busy or start >= free)
                and not any(other.task != offer.task and other.start < offer.end
                            and offer.start < other.end for other in self.jobs.values()))

    def ask(self, offer, at):
        """Queue a private invitation. A repeated ping cannot accelerate a pending reply."""
        self._advance(at)
        key = offer.task
        if self.offers.setdefault(key, offer) != offer:
            raise ValueError("changed interval needs a new invitation ID")
        repeated = key in self.pending or (key in self.last and self.last[key] != "check")
        self.contacts.append((at, key))
        if repeated:
            self.breaks.append(at)
        if key not in self.pending:
            penalty = min(3, self.interruptions(at)) if self.feedback else 0
            ready = self._next_read(at) + self.profile["delay"] + penalty
            self.pending[key] = self._next_read(ready)
        return self.pending[key], repeated

    def _intent(self, offer, at):
        key = offer.task
        if key in self.unavailable:
            return "withdraw"
        if key in self.jobs or self.last.get(key) == "yes":
            return "yes"
        if self.last.get(key) in ("clash", "rest", "space"):
            return self.last[key]
        if at >= offer.start or not self.available(offer):
            return "clash"
        if self.at_capacity(offer):
            return "rest"
        if self.feedback and self.interruptions(at) >= 2:
            return "space"
        if (key not in self.last and self.profile["style"] in ("cautious", "precise")
                and self.profile["preference"] != offer.service):
            return "check"
        return "yes"

    def _reply(self, key, at, intent):
        self.last[key] = intent
        return Reply(self.person, key, at, intent,
                     voice(self.profile["style"], intent, self.language, self.bank))

    def receive(self, at):
        """Advance to at and return all replies due in delivery order."""
        self._advance(at, receiving=True)
        replies = []
        for due, key in sorted((t, k) for k, t in self.pending.items() if t <= at):
            del self.pending[key]
            intent = self._intent(self.offers[key], due)
            replies.append(self._reply(key, due, intent))
        return replies

    def agrees(self, task):
        return self.last.get(task) == "yes" and task not in self.unavailable

    def commit(self, task, at):
        self._advance(at)
        if not self.agrees(task):
            return False
        offer = self.offers[task]
        if task not in self.jobs and (at >= offer.start or not self.available(offer)
                                     or self.at_capacity(offer)):
            return False
        self.jobs[task] = offer
        return True

    def withdraw(self, task, at):
        self._advance(at)
        if task not in self.offers or task in self.unavailable or self.offers[task].start <= at:
            raise ValueError("only a live, upcoming invitation may be withdrawn")
        self.pending.pop(task, None)
        self.unavailable.add(task)
        self.jobs.pop(task, None)
        return self._reply(task, at, "withdraw")

    def release(self, task, at):
        """Cancel an unstarted booking without inferring a personal withdrawal."""
        self._advance(at)
        if task in self.jobs and self.jobs[task].start > at:
            del self.jobs[task]
            return True
        return False
