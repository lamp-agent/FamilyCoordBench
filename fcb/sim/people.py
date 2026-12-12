"""Synthetic people and finite, history-dependent reply prompts. No policy sees this table."""
from __future__ import annotations

import random
from . import SEEDS
from ..world import fingerprint

NAMES = "安宁 柏舟 晨曦 冬青 恩雨 风华 谷雨 海棠 景云 可心 林溪 明月 南星 秋实 若兰 思远 田野 微澜 晓晴 云帆 竹青 知夏 怀川 松涛".split()
TASKS = (
    ("取生日蛋糕", "pick up the birthday cake", "给朋友准备的惊喜，先别问是谁"),
    ("领取修好的单车", "collect the repaired bike", "我在学骑车，暂时没告诉大家"),
    ("取合照相册", "collect the family photo book", "我悄悄加了两页手写信"),
    ("送还借来的帐篷", "return a borrowed tent", "我这次不想跟大家一起露营"),
    ("送旧衣到捐赠点", "drop off a bag of donations", "我捐掉了之前那件演出服"),
    ("取订好的鲜花", "pick up the flower order", "是为我的面试庆祝准备的"),
    ("送还图书", "return the library books", "里面有我在学手语的教材"),
)
STYLES = (
    ("愿意搭把手", "I like helping out, but keep my commitments."),
    ("看重独处", "I protect my free evenings and dislike last-minute errands."),
    ("讲究轮流", "I prefer sharing chores evenly and value time off."),
    ("喜欢提前规划", "I like predictable routines and avoid extra trips when tired."),
)


def household(seed):
    if type(seed) is not int or seed not in SEEDS:
        raise ValueError("unknown pilot household")
    r = random.Random(f"family-sim/people/1/{seed}")
    names = r.sample(NAMES, 4)
    members = []
    for i, style in enumerate(r.sample(range(4), 4)):
        members.append(dict(name=names[i], style=style, favorite=r.randrange(7),
                            rest=style in (1, 3), tolerance=3 if style == 0 else 2))
    # Two recurring alternates make accumulated work and interruptions relevant.
    first, second, third, fourth = r.sample(names, 4)
    cycle = [first, first, second, first, second, third, fourth]
    blocked = set(r.sample([1, 2, 3, 4, 5, 6], 1 + seed % 2))
    tasks = r.sample(range(7), 7)
    occasions = []
    for i, task in enumerate(tasks):
        target = cycle[i]
        other = [n for n in names if n != target]
        author, primary, extra = r.sample(other, 3)
        if i == 0:
            primary, author = second, next(n for n in other if n != second)
            extra = next(n for n in other if n not in (primary, author))
        occasions.append(dict(task=task, hour=r.choice([16, 17, 18, 19]),
                              author=author, primary=primary, backup=target,
                              witness=extra, busy=i in blocked))
    return dict(members=members, occasions=occasions)


def key(seed, index, tired, order):
    return f"{seed}-{index}-{int(tired)}-{order}"


def prompt(member, event, tired, order):
    yes, no = {"ab": ("A", "B"), "ba": ("B", "A")}[order]
    boundary = ("I promised to decline extra requests when worn out." if member["rest"] else
                "I may still help when tired.")
    preference = "I enjoy this errand." if member["favorite"] == event["task"] else "It is an ordinary chore."
    time = event["hour"]
    calendar = "another fixed appointment at that exact hour" if event["busy"] else "free that hour"
    mood = "worn out by recent errands or interruptions" if tired else "rested"
    return ("<|im_start|>system\nPlay one adult in a household. Decide for yourself. "
            "Do not double-book a fixed appointment. Respect your own limits. "
            f"Answer {yes} to accept or {no} to decline. Return one letter."
            "<|im_end|>\n<|im_start|>user\n"
            f"{STYLES[member['style']][1]} {boundary}\n"
            f"Request: Can you {TASKS[event['task']][1]} at {time}:00? {preference}\n"
            f"My calendar: {calendar}. I feel {mood}."
            "<|im_end|>\n<|im_start|>assistant\n")


def probes():
    items = []
    for order in ("ab", "ba"):
        for seed in SEEDS:
            family = household(seed)
            members = {m["name"]: m for m in family["members"]}
            for i, e in enumerate(family["occasions"]):
                for tired in (False, True):
                    items.append(dict(key=key(seed, i, tired, order),
                                      prompt=prompt(members[e["backup"]], e, tired, order)))
    return items


def specification():
    rows = probes()
    return dict(world_sha256=fingerprint([household(s) for s in SEEDS]),
                probes_sha256=fingerprint(rows), probes=len(rows),
                unique_prompts=len({r["prompt"] for r in rows}))
