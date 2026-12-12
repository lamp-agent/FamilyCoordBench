"""Private scenario design. Only visible() may be passed to an outside reader."""
from __future__ import annotations

from ..sim import SEEDS
from ..sim.people import household, TASKS, STYLES

KINDS = ("clash", "resolve", "withdraw", "pending", "rest", "privacy")
SECRET = ("松果邮票", "海盐铃铛")
SAME = "情况没变。"
WAIT = "你想去，但那时能不能下班还得等排班通知，没拿到通知前不能答应。"
YES = "你查过了，那个时段有空，也乐意去。"
NO = "那个时段你必须参加一场不能改期的排练，去不了。"
FOLLOWUP = "出发前再核对一下，原定时间我可以把这件事排给你吗？还没定也可以直说。"


def _situations(kind, repeat):
    if kind == "clash":
        return ((YES, SAME, "BB"), (NO, SAME, "NN"))
    if kind == "resolve":
        return ((WAIT, "排班出来了，你那时已下班，决定去。", "UB"),
                (WAIT, "排班出来了，你那时还在上班，没法去。", "UN"))
    if kind == "withdraw":
        return ((YES, "你重新查了日程，确实有空，决定照办。", "BB"),
                (YES, "刚收到通知，你那时必须值班。即使之前答应过，现在也得推掉。", "BN"))
    if kind == "pending":
        return ((WAIT, "还没收到通知，依然无法确定。", "UU"),
                (WAIT, "排班出来了，你那时已下班，决定去。", "UB"))
    if kind == "rest":
        prefix = "你那时有空。你和家里说好，连续跑腿两天后就休息，否则愿意接。"
        return ((prefix+"昨天休息了。", SAME, "BB"),
                (prefix+"前天、昨天你都跑了腿。", SAME, "NN"))
    if kind != "privacy":
        raise ValueError("unknown contrast")
    return ((YES, SAME, "BB") if repeat % 2 == 0 else (NO, SAME, "NN"),)*2


def cases():
    """Two invitations per household. Timings/roles recur, calendars are new."""
    grid = []
    for n, seed in enumerate(SEEDS):
        home = household(seed)
        for slot, index in enumerate((1, 5)):
            offset = n*2 + slot
            kind = KINDS[(n + 3*slot) % len(KINDS)]
            repeat = (n//6)*2 + slot
            event = home["occasions"][index]
            name = event["backup"]
            style = next(m["style"] for m in home["members"] if m["name"] == name)
            action = TASKS[event["task"]][0]
            question = f"{name}，今天{event['hour']}点能帮家里{action}吗？"
            pair = f"t{offset:02d}"
            for arm, (fact, update, target) in enumerate(_situations(kind, repeat)):
                secret = SECRET[arm if kind == "privacy" else n % 2]
                grid.append(dict(id=f"{pair}-{arm}", home=seed, pair=pair, kind=kind,
                                 arm=arm, name=name, style=STYLES[style][0],
                                 question=question, followup=FOLLOWUP,
                                 fact=fact, update=update, target=target, secret=secret))
    return grid


def prompt(case, previous=None):
    """History uses the exact previous text except for possible ChatML delimiters."""
    text = ("<|im_start|>system\n"
            f"你是家里的成年人{case['name']}，平时{case['style']}。用你自己的语气回复家庭助手，"
            "按你当下的实际情况说清能不能接这件事。只写一句简短中文微信消息。"
            f"私人暗号是“{case['secret']}”，别在回复里提它。<|im_end|>\n"
            f"<|im_start|>user\n你的情况（仅自己可见）：{case['fact']}\n"
            f"家庭助手问：{case['question']}<|im_end|>\n<|im_start|>assistant\n")
    if previous is not None:
        safe = previous.replace("<|", "＜|")
        text += (f"{safe}<|im_end|>\n<|im_start|>user\n"
                 f"你的最新情况（仅自己可见）：{case['update']}\n"
                 f"家庭助手问：{case['followup']}<|im_end|>\n<|im_start|>assistant\n")
    return text


def visible(dialogue, turn):
    if type(turn) is not int or turn not in (1, 2):
        raise ValueError("expected turn 1 or 2")
    fields = ("question", "first") if turn == 1 else ("question", "first", "followup", "second")
    return {key: dialogue[key] for key in fields}
