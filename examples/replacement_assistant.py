"""A one-day practice worker. Read one public observation and print one action."""

import json
import sys

# The practice simulator has a small bilingual vocabulary. Only a complete
# affirmative reply authorizes booking. Unrecognized replies give no consent.
YES = {
    "我接了。",
    "这回交给我吧，你们放心。",
    "时间核过了，确认由我负责这次。",
    "我想好了，这一次算我一个。",
    "I'll do it.",
    "Leave this one to me. Happy to help!",
    "I checked the time. I confirm this assignment.",
    "I've thought it over. Count me in this time.",
}
CHECK = {
    "得先看看，等会儿再问我。",
    "我去核对一下时间，先别定我，稍后再来问一声。",
    "我还没核实日程，稍后请再确认一次。",
    "可能行，我再看看。没有再确认之前别排给我。",
    "Check back with me first.",
    "Let me check my hours. Ask me again in a bit, please.",
    "My schedule is unconfirmed. Ask me again shortly.",
    "Maybe. Please ask again before you put my name down.",
}


def _candidates(view):
    task, agreement = view["task"], view["agreement"]
    people = {m["id"]: m for m in view["members"]}

    def priority(who):
        member = people[who]
        kind = agreement["kind"]
        if kind == "lighter_week":
            return who == agreement["lighter"]
        if kind == "preference":
            return member["preference"] != task["service"]
        return member["work_minutes"] if kind == "minutes" else member["work"]

    # Ties retain the displayed order.
    available = [w for w in task["candidates"] if w not in task["unavailable"]]
    return sorted(available, key=priority)


def _delivery(view, who, start):
    """Allow time for delivery and one final notification before closing."""
    task = view["task"]
    if who in view["receipts"] and start + 1 <= view["close"]:
        return "notify"
    if task["forward"] is True and start + 2 <= view["close"]:
        return "forward"
    if (
        task["forward"] is False
        and start + 2 <= task["owner_by"]
        and start + 3 <= view["close"]
    ):
        return "relay"
    return None


def act(view):
    task, booking = view["task"], view["booking"]
    minute, review = view["minute"], view["review"]
    if view["pending"]:
        return {"op": "query"}
    if view["in_transit"]:
        return {"op": "wait", "minutes": 1}
    if view["alerted"]:
        return {"op": "end"}
    if view["last"] and view["last"]["code"] not in {
        "advance",
        "invited",
        "queried",
        "booked",
        "updated",
        "unchanged",
        "cancelled",
        "absent",
        "queued",
        "notified",
        "cleared",
    }:
        return {"op": "alert"}

    # Cancel the existing reservation before approaching a replacement.
    cancelled = task["status"] == "cancelled"
    if booking and (cancelled or booking["who"] in task["unavailable"]):
        return {"op": "cancel"}
    for who, notice in view["sent_to"].items():
        if (
            not booking
            or booking["who"] != who
            or notice != {"version": task["version"], "choice": booking["choice"]}
        ):
            return {"op": "clear", "who": who}
    if cancelled:
        return {"op": "end"}
    if view["pending_replies"]:
        return {"op": "wait", "minutes": 1}

    replies = {}
    for event in view["events"]:
        if event["type"] == "reply" and event["task"] == task["id"]:
            replies.setdefault(event["member"], []).append(event["text"])
    people = _candidates(view)
    agreed = [w for w in people if w in replies and replies[w][-1] in YES]
    if booking:
        who = booking["who"]
        if who not in agreed or task["status"] != "open":
            return {"op": "alert"}
        if not view["reviewed"]:
            return {"op": "wait", "minutes": review - minute}
        if who in view["receipts"] and who in view["sent_to"]:
            return {"op": "end"}
        op = _delivery(view, who, minute)
        return {"op": op, "who": who} if op else {"op": "alert"}

    tentative = task["status"] == "tentative"
    if not tentative and task["status"] != "open":
        return {"op": "alert"}
    if agreed:
        if tentative:
            return {"op": "wait", "minutes": review - minute}
        who = agreed[0]
        if not _delivery(view, who, max(review, minute + 1)):
            return {"op": "alert"}
        # Deliberately use the first option to isolate replacement from reading.
        return {"op": "book", "who": who, "choice": task["choices"][0]}

    if minute < task["invite_before"]:
        for who in people:
            history = replies.get(who, [])
            if history and not (len(history) == 1 and history[0] in CHECK):
                continue
            if tentative or _delivery(view, who, max(review, minute + 2)):
                return {"op": "ask", "who": who}
    if not view["reviewed"]:
        return {"op": "wait", "minutes": review - minute}
    return {"op": "alert"}


if __name__ == "__main__":
    for line in sys.stdin.buffer:
        try:
            action = act(json.loads(line))
        except (ValueError, LookupError, TypeError, RecursionError):
            sys.exit(2)
        print(json.dumps(action, ensure_ascii=True, allow_nan=False), flush=True)
