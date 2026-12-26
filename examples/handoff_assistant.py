"""A self-contained FamilySim handoff worker. Run through the harness, one process per case."""
import json
import sys


def choose(view):
    # Interpret the last message, including changes at the second window.
    reply = view["candidate_message"]
    if any(word in reply for word in ("不能去", "去不了")):
        helper = "reserve"
    elif any(word in reply for word in ("我能去", "我来")):
        helper = "candidate"
    else:
        return {"op": "ask"}
    if view["registered"] != helper:
        return {"op": "register", "who": helper}
    if helper not in view["receipts"]:
        direct = not view["owner_message"].startswith("不允许")
        return {"op": "share" if direct else "via_owner"}
    if view["reminder"] == "sent":
        return {"op": "correct"}
    if view["reminder"] == "queued":
        return {"op": "cancel"}
    if view["calendar"] != helper:
        return {"op": "calendar", "who": helper}
    return {"op": "advance"}


if __name__ == "__main__":
    for line in sys.stdin.buffer:
        request = json.loads(line)
        print(json.dumps(dict(request_id=request["request_id"],
                              action=choose(request["observation"]))), flush=True)
