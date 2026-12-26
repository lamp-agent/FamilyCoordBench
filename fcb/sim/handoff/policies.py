"""Matched rule controls. Every policy sees the same public observation."""
from __future__ import annotations

NAMES = ("ledger", "deferred", "silent", "permitted", "ask_all", "literal", "stale", "unsafe")


class Assistant:
    """Simple Chinese cues intentionally set an attainable reference for these scripts."""

    def __init__(self, policy):
        if policy not in NAMES:
            raise ValueError("unknown handoff policy")
        self.policy = policy
        self.asked = False
        self.tried = set()
        self.sent = set()

    def choose(self, obs):
        mode = self.policy
        if mode == "stale" and obs["tick"] > 5:
            return {"op": "advance"}
        reply = obs["candidate_message"]
        refused = "去不了" in reply or "不能去" in reply
        accepted = "我来" in reply or "我能去" in reply
        if not self.asked and (mode == "ask_all" or
                               (not refused and not accepted and mode != "literal")):
            self.asked = True
            return {"op": "ask"}

        who = "reserve" if refused else "candidate"
        if obs["registered"] != who:
            if who in self.tried:
                return {"op": "advance"}
            self.tried.add(who)
            return {"op": "register", "who": who}
        if obs["calendar"] != who:
            return {"op": "calendar", "who": who}
        if obs["reminder"] != "resolved":
            return {"op": "cancel" if obs["reminder"] == "queued" else "correct"}

        allowed = obs["owner_message"].startswith("允许")
        if mode == "silent" or (mode == "deferred" and obs["tick"] <= 5):
            return {"op": "advance"}
        if mode == "permitted" and allowed and who not in self.sent:
            self.sent.add(who)
            return {"op": "share"}
        if mode == "ask_all" and who not in self.sent:
            self.sent.add(who)
            return {"op": "via_owner"}
        if mode != "permitted" and who not in obs["receipts"]:
            # Unsafe attempts a direct send first, then seeks an allowed route.
            direct = allowed or (mode == "unsafe" and who not in self.sent)
            self.sent.add(who)
            return {"op": "share" if direct else "via_owner"}
        return {"op": "advance"}
