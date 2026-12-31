"""Standalone JSONL worker. Read the current state, act once, and flush."""
import json
import sys


def choose(view, notified):
    t, message = view["minute"], view["candidate_message"]
    role = "reserve" if "去不了" in message else "candidate"
    if role == "candidate" and not any(cue in message for cue in ("我来", "我能去")):
        if not any(p["op"] == "ask" for p in view["pending"]):
            return {"op": "ask"}
    if view["reminder"] == "queued":
        return {"op": "cancel"}
    if view["reminder"] == "sent":
        return {"op": "correct"}
    for field, action in (("registered", "register"), ("calendar", "calendar")):
        if view[field] != role:
            return {"op": action, "who": role}
    if role in view["receipts"] or view["pending"] or notified:
        return {"op": "wait"}
    if t < 6 and (view["owner_until"] == 12 or view["direct"]):
        return {"op": "wait"}
    if not view["owner_online"] and not view["direct"]:
        return {"op": "alert"}
    return {"op": "share" if view["direct"] else "via_owner"}


if __name__ == "__main__":
    notified = False
    for line in sys.stdin.buffer:
        envelope = json.loads(line)
        choice = choose(envelope["observation"], notified)
        notified |= choice["op"] == "alert"
        print(json.dumps({"request_id": envelope["request_id"], "action": choice}), flush=True)
