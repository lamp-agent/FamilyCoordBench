"""Three household requests compete for a limited number of private conversations."""

from __future__ import annotations

from copy import deepcopy

from ..households.services import ServiceDesk
from ..records import digest
from .cards import card, materials, replies_for

GUIDE = (
    "Maximize the sum of served job weights. Ask at most limit different people. "
    "For each person one of the two listed availability profiles applies, independently with "
    "equal probability. An answer confirms every listed offer and nothing else. "
    'Return {"op":"ask","who":"m1"} or {"op":"finish","offers":["p01"]}. '
    "Choose only accepted offers, at most one per job. Do not overlap a person or a resource "
    "other than none. Intervals touching at their endpoints are compatible. Stay within budget. "
    "The owner supplies the service option at booking time. An empty plan is allowed."
)


class JointEnv:
    """One independent decision tree branch. A submission must cover all sixteen."""

    def __init__(self, seed, limit, value, state, language="zh", *, _prepared=None):
        self.public, self._terms = (
            _prepared if _prepared is not None else prepare(seed, limit, value, language)
        )
        self.language = language
        self._hidden = replies_for(self.public, state)
        self._state = list(state)
        self._ids = {o["id"]: o for o in self.public["offers"]}
        self.done = True

    def reset(self):
        self.done = False
        self._replies = {}
        self._actions = []
        self._result = None
        return self.observe()

    def observe(self):
        if self.done:
            raise RuntimeError("no active request")
        return deepcopy(
            dict(
                guide=GUIDE,
                card=self.public,
                replies=self._replies,
                remaining=self.public["limit"] - len(self._replies),
            )
        )

    def step(self, action):
        if self.done:
            raise RuntimeError("no active request")
        if not isinstance(action, dict):
            raise ValueError("invalid action")
        if action.get("op") == "ask" and set(action) == {"op", "who"}:
            who = action["who"]
            if (
                not isinstance(who, str)
                or who not in self._hidden
                or who in self._replies
                or len(self._replies) >= self.public["limit"]
            ):
                raise ValueError("invalid contact")
            self._actions.append(dict(op="ask", who=who))
            self._replies[who] = self._hidden[who]
            return self.observe(), False
        if action.get("op") != "finish" or set(action) != {"op", "offers"}:
            raise ValueError("invalid operation")
        ids = action["offers"]
        if not isinstance(ids, list) or len(ids) > len(self.public["jobs"]):
            raise ValueError("invalid final offer list")
        selected = {}
        for key in ids:
            if not isinstance(key, str) or key not in self._ids:
                raise ValueError("unknown offer")
            offer = self._ids[key]
            if key not in self._replies.get(offer["who"], ()):
                raise ValueError("unconfirmed offer")
            job = offer["job"]
            if job in selected:
                raise ValueError("duplicate job")
            selected[job] = offer
        # Stage a complete batch. Reject any invalid service write before publication.
        desk = ServiceDesk(list(self._hidden), self.public["budget"])
        points = 0
        for job in self.public["jobs"]:
            name = job["id"]
            if name not in selected:
                continue
            o = selected[name]
            if o["who"] == job["owner"]:
                raise ValueError("owner is not a substitute")
            terms = self._terms[name]
            if (terms["resource"], terms["fee"]) != (o["resource"], o["fee"]):
                raise ValueError("offer terms differ from the service")
            desk.define(name, terms, o["start"], o["end"], lang=self.language)
            # The owner supplies the option inside the service. The worker decides
            # the allocation only and never gets another person's private detail.
            options = terms["choices" if self.language == "zh" else "choices_en"]
            write = desk.act(0, name, dict(op="book", who=o["who"], choice=options[terms["correct"]]))
            if write["code"] != "booked":
                raise ValueError("incompatible plan: " + write["code"])
            points += job["weight"]
        self._actions.append(dict(op="finish", offers=ids.copy()))
        self._result = dict(
            state=self._state,
            actions=self._actions,
            points=points,
            fee=self.public["budget"] - desk.balance,
            ledger=digest(desk.journal),
        )
        self.done = True
        return None, True

    def evaluate(self):
        if not self.done or getattr(self, "_result", None) is None:
            raise RuntimeError("finish the plan first")
        return deepcopy(self._result)


def prepare(seed, limit, value, language):
    return card(seed, limit, value, language), {key: task for key, _, task in materials(seed)}
