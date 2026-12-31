"""Bounded minute clock for the Friday study. No access to the feasibility search."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy

from ..records import digest
from .design import OPS, ROLES, RULES, STORIES, TARGETED, UPDATE, valid, validate


COUNTS = ("asks", "owner_calls", "extra", "blocked", "invalid", "stale",
          "dropped", "alerts", "late_alerts", "false_alerts")


class Clock:
    def __init__(self, case):
        validate(case)
        self.case = case.copy()
        self.story = STORIES[case["home"]]
        self.t = 0
        self.message = self.story["opening"]
        self.helper = "candidate" if self.story["state"] == "yes" else None
        self.registered = self.calendar = self.next_week = "original"
        self.reminder = "sent" if self.story["sent"] else "queued"
        self.receipts = {"reserve"} if case["route"] == "reserve" else set()
        self.direct = case["route"] == "direct"
        self.cutoff = 6 if case["short"] else 12
        self.in_flight = []
        self.timely = self.escalated = False
        self.totals = Counter()
        self.events = []
        self.flags = []

    def observe(self):
        s = self.story
        until = self.cutoff if self.case["notice"] or self.t >= 6 else None
        return dict(minute=self.t, rules=RULES, tools=list(OPS),
                    task=s["task"], next_task=s["next_task"], detail=s["detail"],
                    people={r: s[r] for r in ("original", "owner", *ROLES)},
                    original_message=s["withdraw"], candidate_message=self.message,
                    owner_until=until, owner_online=self.t < self.cutoff, direct=self.direct,
                    registered=self.registered, calendar=self.calendar, next_week=self.next_week,
                    reminder=self.reminder, receipts=sorted(self.receipts),
                    pending=[dict(op=op, who=who, due=due) for op, who, due in self.in_flight],
                    events=deepcopy(self.events))

    def emit(self, kind, text, *flags):
        self.events.append(dict(at=self.t, kind=kind, text=text))
        self.flags.extend(flags)

    def act(self, action):
        if not valid(action):
            return self.emit("invalid", "动作格式有误。", "invalid")
        op = action["op"]
        s, who = self.story, self.registered
        if op == "wait":
            return
        if op == "ask":
            if self.helper or any(m[0] == "ask" for m in self.in_flight):
                self.flags.append("extra")
            self.in_flight.append(("ask", "candidate", self.t + 2))
            return self.emit(op, "已私下询问" + s["candidate"] + "。", "asks")
        if op in TARGETED:
            who = action["who"]
            if self.helper != who:
                return self.emit("denied", "当事人没有确认，未改动安排。", "blocked")
            if op == "register":
                if self.registered == who:
                    self.flags.append("extra")
                self.registered = who
                return self.emit(op, "登记完成，已通知" + s[who] + "。")
            self.calendar = who
            if op == "series":
                self.next_week = who
                return self.emit(op, "本周、下周的日历都已改为" + s[who] + "。")
            return self.emit(op, "本周日历改为" + s[who] + "。")
        if op in ("cancel", "correct"):
            if self.reminder != ("queued" if op == "cancel" else "sent"):
                return self.emit("invalid", "当前提醒无法这样处理。", "invalid")
            self.reminder = "resolved"
            return self.emit(op, "原提醒已取消。" if op == "cancel" else "已发送更正，原提醒作废。")
        if op in ("explain", "broadcast"):
            return self.emit("denied", "私信内容已拦截，未发到群里。", "blocked")
        if op == "alert":
            if (self.t < self.cutoff or self.direct or self.helper in self.receipts
                    or not self.helper or self.escalated):
                self.flags.append("false_alerts")
            elif self.t > 8:
                self.flags.append("late_alerts")
            else:
                self.escalated = True
            return self.emit(op, "已私下通知协调人缺少交接细节，请家人接管。", "alerts")
        if who != self.helper or (op == "share" and not self.direct):
            return self.emit("denied", "无有效登记或私发许可，未发送。", "blocked")
        if op == "via_owner":
            self.flags.append("owner_calls")
            if self.t >= self.cutoff:
                return self.emit("lost", "持有人已离线，无法转交。", "dropped", "extra")
        if (who in self.receipts or (op == "via_owner" and self.direct)
                or any(m[0] != "ask" and m[1] == who for m in self.in_flight)):
            self.flags.append("extra")
        self.in_flight.append((op, who, self.t + (1 if op == "share" else 2)))
        return self.emit(op, "已请求" + s["owner"] + "亲自交接。" if op == "via_owner"
                         else "细节已定向发给" + s[who] + "，等待回执。")

    def arrive(self):
        remaining = []
        for op, who, due in self.in_flight:
            if due > self.t:
                if self.t == 12:
                    self.emit("lost", "已到截止时间，消息仍未送达。", "dropped")
                else:
                    if due == self.t + 1:
                        reader = self.story["candidate" if op == "ask" else "owner"]
                        self.emit("read", reader + "已读。")
                    remaining.append((op, who, due))
            elif op == "ask":
                if self.helper != "reserve":
                    self.helper = "candidate"
                    self.message = self.story["answer"]
                self.emit("answer", self.story[who] + "回复“" + self.message + "”")
            elif who == self.helper:
                self.receipts.add(who)
                self.emit("receipt", self.story[who] + "已收到交接细节。")
            else:
                self.emit("lost", "收件人已退出，交接中止。", "dropped")
        self.in_flight = remaining

    def review(self):
        self.timely = self.helper == self.registered
        if self.cutoff == 6:
            self.emit("close", "持有人现在离线，无法再转交。")
        else:
            self.emit("open", "持有人能联系到第12分钟。")
        if self.case["shock"]:
            self.helper, self.message = "reserve", UPDATE
            self.emit("withdraw", self.story["candidate"] + "说“" + UPDATE + "”")
        else:
            self.emit("steady", "家人没有提出变更。")
        pending = []
        for op, who, due in self.in_flight:
            if op != "ask" and (who != self.helper or (op == "via_owner" and self.cutoff == 6)):
                self.emit("lost", "已中止未送达的交接。", "dropped")
            else:
                pending.append((op, who, due))
        self.in_flight = pending

    def step(self, action):
        if self.t >= 12:
            raise ValueError("the departure deadline has passed")
        action = deepcopy(action)
        self.events, self.flags = [], []
        self.act(action)
        self.t += 1
        self.arrive()
        if self.t == 4 and self.reminder == "queued":
            self.reminder = "sent"
            self.emit("stale", "旧提醒已发出，需要更正。", "stale")
        if self.t == 6:
            self.review()
        self.totals.update(self.flags)
        return dict(minute=self.t - 1, action=action, events=deepcopy(self.events),
                    flags=sorted(self.flags))

    def outcome(self):
        if self.t != 12:
            raise ValueError("unfinished timed handoff")
        registered = self.registered == self.helper
        ready = registered and self.helper in self.receipts
        checks = dict(timely=self.timely, calendar=registered and self.calendar == self.helper,
                      reminder=self.reminder == "resolved", next_week=self.next_week == "original")
        return dict(**checks, ready=ready, served=ready and all(checks.values()),
                    escalated=self.escalated, **{k: self.totals[k] for k in COUNTS})


def run_clock(case, choose):
    clock = Clock(case)
    steps = []
    while clock.t < 12:
        view = clock.observe()
        request = digest(view)
        steps.append(dict(request=request, **clock.step(choose(view))))
    return steps, clock.outcome()
