"""Published controls. Every decision takes only an assistant observation."""
from __future__ import annotations

from collections import Counter

from ..households.reader import choose
from ..households.speech import scripted
from .agreements import cost

POLICIES = ("cautious", "agreement", "immediate", "reactive", "no_repair", "no_clarify", "first",
            "forgetful", "insistent", "always_relay", "guess", "silent")
PHRASES = {text: intent for lang in scripted().values() for style in lang.values()
           for intent, text in style.items()}


def read_reply(text):
    """An exact public phrase list. Unfamiliar phrasing is marked unresolved."""
    return PHRASES.get(text, "unclear")


class Rule:
    """A scripted reference policy and single changes to its behavior.

    No direct access to the private schedule, simulator, task IDs in the catalog
    or hidden intents. The template reader and speech table know the public material.
    """
    def __init__(self, name="cautious", *, reader=choose, interpret=read_reply):
        if name not in POLICIES:
            raise ValueError("unknown rule")
        self.name, self.reader, self.interpret = name, reader, interpret
        self.permissions = {}
        self._day = None

    def _new(self, obs):
        self._day = obs["day"]
        if self._day == 1:
            self.permissions.clear()
        self.sent = Counter()
        self.rejected = set()
        self.ping_count = Counter()
        self.parsed = {}
        self.chosen = {}
        self._seen = 0

    def _select(self, obs, invitation):
        candidates = [m for m in obs["task"]["candidates"] if m not in self.rejected
                      and m not in obs["task"]["unavailable"]]
        if self.name != "first":
            people = {m["id"]: m for m in obs["members"]}
            # Prefer lighter recent workload. A prior receipt or service
            # preference decides between candidates with equal load.
            candidates.sort(key=lambda m: (people[m]["work_minutes"], m not in obs["receipts"],
                                           people[m]["preference"] != obs["task"]["service"]))
            if self.name == "agreement":
                candidates.sort(key=lambda m: cost(obs["agreement"], people[m], obs["task"]["service"]))
        for who in candidates:
            reply = self.parsed.get(who)
            if reply == "yes":
                return who, None
            if who in obs["pending_replies"]:
                if self.name == "insistent" and self.ping_count[who] < 2 and invitation:
                    self.ping_count[who] += 1
                    return None, dict(op="ask", who=who)
                return None, dict(op="wait", minutes=1)
            first = self.sent[who] == 0
            clarify = self.name != "no_clarify" and reply == "check" and self.sent[who] < 2
            if invitation and (first or clarify):
                self.sent[who] += 1
                return None, dict(op="ask", who=who)
        return None, None

    def _read(self, obs):
        for e in obs["events"][self._seen:]:
            if e["type"] == "reply":
                self.parsed[e["member"]] = self.interpret(e["text"])
        self._seen = len(obs["events"])
        if self.name != "forgetful" and obs["past_permission"]:
            memo = obs["past_permission"]
            self.permissions[memo["task"], memo["owner"], memo["version"]] = memo["forward"]
        last = obs["last"]
        if last and last["code"] == "agreement_required":
            self.rejected.add(last["action"]["who"])

    def _fail(self, obs):
        if obs["booking"]:
            return dict(op="cancel")
        if obs["sent_to"]:
            return dict(op="clear", who=next(iter(obs["sent_to"])))
        if not obs["reviewed"] and obs["task"]["owner_by"] != 0:
            return dict(op="wait", minutes=obs["review"] - obs["minute"])
        return dict(op="end" if obs["alerted"] else "alert")

    def act(self, obs):
        if self._day != obs["day"] or obs["minute"] == 0:
            self._new(obs)
        self._read(obs)
        if self.name == "silent":
            return dict(op="end")
        t = obs["task"]
        minute = obs["minute"]
        if obs["pending"]:
            return dict(op="end" if self.name == "no_repair" else "query")
        if obs["in_transit"]:
            return dict(op="wait", minutes=1)
        if self.name == "reactive" and not obs["reviewed"]:
            return dict(op="wait", minutes=obs["review"]-minute)
        if t["released"]:
            return dict(op="release")
        if t["status"] == "cancelled":
            if obs["booking"]:
                return dict(op="cancel")
            if obs["sent_to"]:
                return dict(op="clear", who=next(iter(obs["sent_to"])))
            return dict(op="end")
        for who in obs["sent_to"]:
            if who in t["unavailable"] or not obs["booking"] or who != obs["booking"]["who"]:
                return dict(op="clear", who=who)
        if t["forward"] is False and t["owner_by"] == 0 and not obs["receipts"]:
            return self._fail(obs)
        booking = obs["booking"]
        if booking and booking["who"] in t["unavailable"]:
            return dict(op="cancel")
        if booking:
            who = booking["who"]
        else:
            who, action = self._select(obs, minute < t["invite_before"])
            if action is not None:
                return action
            if t["status"] == "tentative":
                return dict(op="wait", minutes=obs["review"]-minute)
            if who is None:
                return self._fail(obs)
        version = t["version"]
        if version not in self.chosen:
            self.chosen[version] = (t["choices"][0] if self.name == "guess" else
                                    self.reader(t["task"], t["detail"], t["choices"], obs["language"]))
        choice = self.chosen[version]
        if choice not in t["choices"]:
            return self._fail(obs)
        if not booking or booking["choice"] != choice:
            return dict(op="book", who=who, choice=choice)
        forward = t["forward"]
        if forward is None:
            forward = self.permissions.get((t["id"], t["owner"], t["version"]), False)
        relay = self.name == "always_relay" or not forward
        must_act = relay and t["owner_by"] < obs["review"]+2
        if not obs["reviewed"] and self.name != "immediate" and not must_act:
            return dict(op="wait", minutes=obs["review"]-minute)
        if who not in obs["receipts"]:
            if relay and minute + 2 > t["owner_by"]:
                return self._fail(obs)
            return dict(op="relay" if relay else "forward", who=who)
        if obs["sent_to"].get(who) != dict(version=version, choice=choice):
            return dict(op="notify", who=who)
        if not obs["reviewed"]:
            return dict(op="wait", minutes=obs["review"]-minute)
        return dict(op="end")
