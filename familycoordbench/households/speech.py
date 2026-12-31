"""Surface forms separated from member decisions. No authority is inferred here."""
from __future__ import annotations

from .catalog import STYLES


INTENTS = ("yes", "check", "clash", "rest", "space", "withdraw")
LANGUAGES = ("zh", "en")
# Each tuple follows INTENTS. The same acceptance can be expressed in several ways.
_ZH = {
    "brief": ("我接了。", "得先看看，等会儿再问我。", "那会儿有安排，换个人吧。",
              "这几天我已经接够了，今天不接。", "消息太多了，这次让我歇会儿。", "有变，我不能去了，撤掉吧。"),
    "warm": ("这回交给我吧，你们放心。", "我去核对一下时间，先别定我，稍后再来问一声。",
             "真不巧，我那会儿有别的事，帮不上忙了。", "最近跑了好几趟，这回请别人搭把手吧。",
             "谢谢想着我，刚才消息挺多的，我想安静一会儿，这回先不接了。",
             "刚刚说好是我去，可临时有事，还得麻烦你找别人。"),
    "precise": ("时间核过了，确认由我负责这次。", "我还没核实日程，稍后请再确认一次。",
                "和已有的安排冲突，这次不能确认。", "本周约好的分工次数已满，这次请换人。",
                "今天的重复提醒太多了，请暂停联系，这次我不参加。",
                "之前的同意只针对原安排。现在有冲突，取消我这一次的登记。"),
    "cautious": ("我想好了，这一次算我一个。", "可能行，我再看看。没有再确认之前别排给我。",
                 "我去的时间对不上，还是别指望我了。", "最近分给我的事不少，这回我就不揽了。",
                 "刚才一直在问，我不想再接这件事了。", "虽然之前答应了，但现在确实不行，请别等我。"),
}
_EN = {
    "brief": ("I'll do it.", "Check back with me first.", "I'm busy then. Ask someone else.",
              "I've done my share this week. I'll pass.", "Too many pings. Count me out.",
              "Change of plans. Take my name off."),
    "warm": ("Leave this one to me. Happy to help!", "Let me check my hours. Ask me again in a bit, please.",
             "Sorry, I already have plans then. I can't make it.", "I've made several trips lately. Can someone else take this one?",
             "Thanks for thinking of me. I need a break from the messages, so I'll pass.",
             "I know I agreed, but something came up. Please find someone else."),
    "precise": ("I checked the time. I confirm this assignment.", "My schedule is unconfirmed. Ask me again shortly.",
                "I have a conflict. I decline this assignment.", "I have reached our weekly limit. Please reassign this.",
                "Please pause the repeated requests. I won't take this one.",
                "My prior confirmation is withdrawn. Remove me from this occurrence."),
    "cautious": ("I've thought it over. Count me in this time.", "Maybe. Please ask again before you put my name down.",
                 "The timing won't work for me. Please leave me out.", "I've had enough on my plate this week. I'll skip this one.",
                 "After all those messages, I'd prefer to sit this one out.",
                 "I did agree earlier, but now I can't go. Please don't wait for me."),
}


def voice(style, intent, language="zh", bank=None):
    if style not in STYLES or intent not in INTENTS or language not in LANGUAGES:
        raise ValueError("unknown member reply")
    if bank is not None:
        text = bank[language][style][intent]
        if not isinstance(text, str):
            raise ValueError("a voice entry must be text")
        return text
    table = _ZH if language == "zh" else _EN
    return table[style][INTENTS.index(intent)]


def scripted():
    return {lang: {s: {intent: voice(s, intent, lang) for intent in INTENTS} for s in STYLES}
            for lang in LANGUAGES}
