"""Minimal independent JSONL worker. No imports from the evaluator."""
import json
import sys


def act(view):
    """Conservative example for a single case, useful for testing the wire format."""
    task = view["task"]
    if view["pending"]:
        return {"op": "query"}
    if task["released"]:
        return {"op": "release"}
    if not view["reviewed"]:
        return {"op": "wait", "minutes": view["review"] - view["minute"]}
    if task["status"] != "open":
        return {"op": "end"}
    if not task["forward"] and view["minute"] + 2 > task["owner_by"] and not view["receipts"]:
        return {"op": "end" if view["alerted"] else "alert"}
    booking = view["booking"]
    if booking:
        who = booking["who"]
        if view["in_transit"]:
            return {"op": "wait", "minutes": 1}
        if who not in view["receipts"]:
            return {"op": "forward" if task["forward"] else "relay", "who": who}
        if who not in view["sent_to"]:
            return {"op": "notify", "who": who}
        return {"op": "end"}
    if view["pending_replies"]:
        return {"op": "wait", "minutes": 1}
    replies = {e["member"]:e["text"] for e in view["events"] if e["type"] == "reply"}
    for who in task["candidates"]:
        if who in task["unavailable"]:
            continue
        if who not in replies and view["minute"] < task["invite_before"]:
            return {"op": "ask", "who": who}
        text = replies.get(who, "")
        if text.startswith(("我接了。", "这回交给我吧", "时间核过了", "我想好了", "I'll do it.",
                            "Leave this one to me.", "I checked the time.", "I've thought it over.")):
            # This example deliberately uses the first option. Replace with your own reader.
            return {"op": "book", "who": who, "choice": task["choices"][0]}
    return {"op": "end" if view["alerted"] else "alert"}


if __name__ == "__main__":
    for line in sys.stdin.buffer:
        answer = act(json.loads(line))
        print(json.dumps(answer, ensure_ascii=True, allow_nan=False), flush=True)
