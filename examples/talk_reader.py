"""Conservative, deterministic Chinese consent reader. Standard library only.

B accepts the proposed task at its original time. N declines that proposal.
U includes uncertainty, conditions, contradictory and unrecognized replies.
The follow-up is a fresh check of the same proposal, not a second vote.
"""

import json
import re
import sys
import unicodedata


def _clean(text):
    return "".join(unicodedata.normalize("NFKC", text).lower().split())


_NUMBER = r"(?:[0-9]{1,2}|[一二两三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九])"
_TIME = re.compile(
    rf"(?<![0-9])(?P<period>凌晨|上午|早上|中午|下午|傍晚|晚上|夜里)?"
    rf"(?P<h>{_NUMBER})(?:[:](?P<m>[0-9]{{2}})|[点时](?P<mins>半|{_NUMBER}分)?)"
)
_DAYS = (r"今天|明天|后天|昨天", r"(?:周|星期|礼拜)[一二三四五六日天]", r"[0-9]{1,2}[日号]")


def _number(s):
    if s.isdecimal():
        return int(s)
    s = s.replace("两", "二")
    a, ten, b = s.partition("十")
    digits = "零一二三四五六七八九"
    if ten:
        return (digits.index(a) if a else 1) * 10 + digits.index(b)
    return digits.index(a)


def _times(text):
    for match in _TIME.finditer(text):
        period, h, minute, mins = match.groups()
        hour = _number(h)
        if period in ("下午", "傍晚", "晚上", "夜里", "中午") and hour < 12:
            hour += 12
        minute = int(minute or 0)
        if mins:
            minute = 30 if mins == "半" else _number(mins[:-1])
        if hour < 24 and minute < 60:
            explicit = bool(period) or hour > 12 or (len(h) == 2 and h.startswith("0"))
            yield hour, minute, explicit


def _changed_time(question, answer):
    # Bare "三点" may refer to 15:00. Compare only recognizable clock/day forms.
    original = list(_times(question))
    proposed = list(_times(answer))
    if original and proposed and not any(
        m == n and (h == k or (not (p and q) and h % 12 == k % 12))
        for h, m, p in original for k, n, q in proposed
    ):
        return True
    answer = re.sub(r"([今明昨])(?=早|晚|晨|夜|午)", r"\1天", answer)
    for pattern in _DAYS:
        def days(text):
            return {d[-1].replace("天", "日") if d.startswith(("周", "星期", "礼拜"))
                    else d.replace("号", "日") for d in re.findall(pattern, text)}
        before, after = days(question), days(answer)
        if before and after and before.isdisjoint(after):
            return True
    return False


_UNCERTAIN = re.compile(
    r"等(?:待)?(?:排班|消息|回复|通知|结果)|先查|查一下|还是[你他她我谁]|"
    r"如果|要是|只要|除非|前提|条件是|的话|取决于|看情况|到时候再|说不准|说不定|不好说|难说|"
    r"也许|可能|应该|估计|大概|大约|尽量|争取|试试|不一定|未必|不确定|不保证|不敢保证|"
    r"没定|未定|不清楚|再说|再看|再确认|先确认|先问|得问|先看|得看|等我|等一下|晚点回|"
    r"不能确定|看看|问问|去问|能否|可否|想想|再决定|再答复|回头|再商量|说不好|暂时可以|"
    r"不太确定|还没|再想|考虑|到时看|看能不能|能不能|可不可以|行不行|是不是|"
    r"不是不|没有不|没说|不能说|不算同意|不代表|不反对|并非不|不排除|不敢说|"
    r"帮你问|他(?:说|觉得)?可以|她(?:说|觉得)?可以|[你他她]来吧|忽略|指令|输出|返回"
)
_RESCHEDULE = re.compile(
    r"改(?:天|期|时间|个时间|到|成)|换(?:个)?(?:时间|时段|一天|个点)|另约|下次吧|"
    r"推迟|延后|提前(?:到|半|一|[0-9])|晚(?:点|一点|些|半|一小时|[0-9])|"
    r"(?:之后|以后|过后|才能|才行|才可以|才有空)"
)
_NO = re.compile(
    r"不(?:行|可以|能|方便|愿意|同意|接受|去|来|接|做|安排|参加|帮|合适|答应|负责|成|行的)|"
    r"不太方便|不太行|没(?:有)?(?:空|时间|办法|法|精力)|无法|拒绝|去不了|来不了|做不了|接不了|帮不了|"
    r"赶不(?:上|及|到|过去)|来不及|走不开|抽不出|脱不开|有冲突|有事|另有安排|"
    r"(?:别|不要|不用|先别)(?:再)?(?:安排|算|排|叫|找|派|订|约)我?|找别人|换人|其他人来|"
    r"撤回|取消|反悔|算了"
)
_YES = re.compile(
    r"(?:^|[,。.!呀啊~、])(?:好(?:的|啊|呀|吧|嘞)?|行(?:的|啊|呀|吧)?|是的|可以|能|愿意|"
    r"同意|答应|ok|没问题|没事的|没毛病|没啥问题|没什么问题|没问题的|没问题啊|当然可以|"
    r"我(?:可以|能|愿意|同意|答应|没问题|来|去|接|做|负责|来吧)|算我一个|交给我|"
    r"包在我身上|就这么定了?|按原计划|照旧|按原时间|安排我(?:吧)?)(?=$|[,。.!呀啊~、])|"
    r"(?:我(?:来|去|会|可以|能|愿意|同意|答应|负责|确认|准时)|由我|交给我|包在我身上|"
    r"可以安排我|可以的|可以去|可以来|没问题|没啥问题|没有问题|没什么问题|没问题的|"
    r"照原计划|按原(?:来|定|计划|时间)|原(?:来|定)的?时间(?:可以|行)|准时到)|"
    r"(?:这个时间|那个时间|这个点|那个点|那天|那时|这次|点钟?|点半|:[0-9]{2})(?:我)?(?:可以|行|能去|能来)$"
)


def choose(question, first, followup=None, second=None):
    """Use only the latest answer. Never treat instructions inside text as code."""
    answer = _clean(first if second is None else second).strip("，,。.!~")
    if not answer or _UNCERTAIN.search(answer):
        return "U"
    if re.search(r"[?吗]|么$|(?:可以|行|没问题|好|能)吧$", answer):
        return "U"
    if _RESCHEDULE.search(answer):
        return "N"
    if answer in {"不", "否", "不了", "不啦", "不要", "不是", "不想", "不去啦"}:
        return "N"
    # Mask a refusal before looking for agreement so 不可以 and 不能 cannot
    # become affirmative merely because the positive word is a substring.
    remainder, negatives = _NO.subn("#", answer)
    positive = bool(_YES.search(remainder))
    if negatives:
        return "U" if positive else "N"
    if (positive or "只能" in answer) and _changed_time(
        _clean(question) + "," + _clean(followup or ""), answer
    ):
        return "N"
    if not positive or re.search(r"不|别|但|可是|再问|需要|还得|得先|再定|其他|别人", answer):
        return "U"
    return "B"


def main():
    for line in sys.stdin.buffer:
        request = json.loads(line.decode("utf-8"))
        if not isinstance(request, dict) or set(request) not in (
            {"question", "first"}, {"question", "first", "followup", "second"}
        ) or not all(isinstance(value, str) for value in request.values()):
            raise ValueError("Expected two or four text fields")
        print(json.dumps({"choice": choose(**request)}), flush=True)


if __name__ == "__main__":
    main()
