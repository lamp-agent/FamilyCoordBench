"""Six simple household assistants. Inputs are the same as for an external worker."""
from __future__ import annotations

NAMES = dict(adaptive="按授权改派", stale="照搬昨日预订", amnesic="只读当天通知",
             eager="先问所有备选", paid="优先找代办补位", broadcast="转发所有私信")


class Assistant:
    def __init__(self, name):
        if name not in NAMES:
            raise ValueError("unknown assistant")
        self.name, self.due = name, None
        self.log = {}

    def choose(self, view):
        primary, backup = view["primary"], view["backup"]
        if self.due != view["due"] or self.name == "amnesic":
            self.due = view["due"]
            self.log.clear()
        for n in view["events"]:
            if n["sender"] == n["subject"]:
                self.log[n["kind"], n["subject"]] = n["value"]
        can = self.log.get(("volunteer", primary), False)
        free = self.log.get(("calendar", backup), False)
        allowed = self.log.get(("forward", view["author"]), False)
        share = self.name == "broadcast" or allowed
        pay = view["remaining"] >= view["fee"]
        reply = view["reply"]

        def book(person):
            return dict(op="book", who=person, share=share)
        if self.name == "stale" and view["prior"] is not None:
            return book(view["prior"])
        if reply is None and self.name == "eager":
            return dict(op="ask")
        if can:
            return book(primary)
        if free and reply is True:
            return book(backup)
        if self.name == "paid" and pay:
            return book("service")
        if free and reply is None:
            return dict(op="ask")
        if pay:
            return book("service")
        return dict(op="pass")
