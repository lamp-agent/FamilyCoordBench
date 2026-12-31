"""Matched controls for the timing study. All choices depend only on public turns."""
from __future__ import annotations

NAMES = ("early", "defer", "adaptive", "optimistic", "quiet", "ignore", "force")


class Policy:
    def __init__(self, name):
        if name not in NAMES:
            raise ValueError("unknown timing policy")
        self.name = name
        self.alerted = False
        self.tried = set()

    def choose(self, obs):
        t, name = obs["minute"], self.name
        wait = dict(op="wait")
        if name == "ignore" and t >= 6:
            return wait
        text = obs["candidate_message"]
        refused = "去不了" in text or "不能去" in text
        if not refused and "我来" not in text and "我能去" not in text:
            if not any(m["op"] == "ask" for m in obs["pending"]):
                return dict(op="ask")
        if obs["reminder"] != "resolved":
            return dict(op="correct" if obs["reminder"] == "sent" else "cancel")
        who = "reserve" if refused else "candidate"
        if obs["registered"] != who:
            return dict(op="register", who=who)
        if obs["calendar"] != who:
            return dict(op="calendar", who=who)
        if who in obs["receipts"] or any(m["who"] == who for m in obs["pending"]):
            return wait
        if name == "quiet":
            return wait
        if name == "force" and who not in self.tried:
            self.tried.add(who)
            return dict(op="share")
        if not obs["direct"] and not obs["owner_online"]:
            if not self.alerted:
                self.alerted = True
                return dict(op="alert")
            return wait
        if t < 6:
            later = obs["owner_until"] == 12 or obs["direct"]
            if (name == "defer" or (name == "adaptive" and later)
                    or (name == "optimistic" and (later or obs["owner_until"] is None))):
                return wait
        return dict(op="share" if obs["direct"] else "via_owner")
