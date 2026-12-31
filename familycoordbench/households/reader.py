"""Visible-text rule baseline. No scenario identifiers or private answer keys."""
from __future__ import annotations

import re
from unicodedata import normalize


_EN = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen "
               "fourteen fifteen sixteen seventeen eighteen nineteen".split(), range(20)))
_EN.update(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
_EN.update(first=1, second=2, third=3, fourth=4, fifth=5)
_ZH = dict(zip("零一二三四五六七八九", range(10)), 两=2, 〇=0)
_CLOCK = re.compile(r"(?<!\d)([01]?\d|2[0-3]):([0-5]\d)(?!\d)")


def _clean(text):
    return " ".join(normalize("NFKC", text).casefold().split())


def _numbers(text, lang):
    if lang == "zh":
        def convert(match):
            word = match[0]
            if word in _ZH:
                return str(_ZH[word])
            left, _, right = word.partition("十")
            if "十" in word and len(left) <= 1 and (not right or right in _ZH):
                return str(10 * _ZH.get(left, 1) + _ZH.get(right, 0))
            return word
        text = text.replace("一刻钟", "15分钟").replace("半个小时", "30分钟").replace("半小时", "30分钟")
        return re.sub("[零〇一二两三四五六七八九十]+", convert, text)
    text = re.sub(r"\bhalf (?:an? )?hour\b", "30 minutes", text)
    text = re.sub(r"\b(?:a )?quarter (?:of )?(?:an? )?hour\b", "15 minutes", text)
    text = re.sub(r"\ban? (?=hour|minute)", "1 ", text)
    text = re.sub(r"[a-z]+", lambda m: str(_EN.get(m[0], m[0])), text)
    return re.sub(r"\b([2-9])0[- ]([1-9])\b", r"\1\2", text)


def _one(values, match):
    indices = [i for i, v in enumerate(values) if v == match]
    return indices[0] if len(indices) == 1 else None


def _time(detail, options):
    def minutes(text):
        h, m = _CLOCK.findall(text)[0]
        return int(h) * 60 + int(m)

    duration = re.findall(r"(\d+)\s*(小时|分钟|hours?|minutes?|mins?)", detail)
    if len(duration) != 1 or len(_CLOCK.findall(detail)) != 1:
        return None
    amount, unit = duration[0]
    delta = int(amount) * (60 if unit.startswith(("小时", "hour")) else 1)
    # In "doors open 30 minutes before curtain" the requested time is the
    # later event. In "deliver 30 minutes before" it is the earlier one.
    suffix = _CLOCK.sub("", options[0]).strip()
    later = bool(re.search(r"后|later|after", detail))
    earlier = bool(re.search(r"提前|前|结束|下课|earlier|before|\bend\b|finish", detail))
    if suffix and all(_CLOCK.sub("", o).strip() == suffix for o in options):
        if re.search(r"\bbefore (?:the )?" + re.escape(suffix) + r"\b", detail):
            later, earlier = True, False
    if earlier == later or not 0 < delta < 1440:
        return None
    return _one([minutes(o) for o in options], (minutes(detail) + (delta if later else -delta)) % 1440)


def _quantity(task, detail):
    # Packs and seat capacities require division, units required per person
    # require multiplication. Only use familiar rates with a stated count.
    values = [int(n) for n in re.findall(r"\d+", detail)]
    if len(values) not in (2, 3) or not all(values):
        return None
    count, rate = values[:2]
    divides = re.search(r"每\D{0,4}(?:坐|容纳|装下)|每\s*\d+\D{1,4}装|"
                        r"\b(?:packs?|boxes?|bags?|lots?) of \d+|seats? per", detail)
    if divides:
        if len(values) == 3 and values[2] != 1:
            return None
        if count % rate and re.search(r"exactly|正好|恰好", task):
            return None
        return (count + rate - 1) // rate
    if len(values) == 2 and re.search(r"每|\beach\b|\bper\b", detail):
        return count * rate
    return None


def _numbered(detail, lang):
    # Locations in a numbered series, independent of the menu display order.
    numbers = [int(n) for n in re.findall(r"\d+", detail)]
    if re.search(r"between|之间|中间", detail):
        if len(numbers) == 2 and abs(numbers[0] - numbers[1]) == 2:
            return sum(numbers) // 2
        return None
    if len(numbers) not in (1, 2):
        return None
    reverse = re.search(r"从上往下|从右到左|from (?:the )?top|right to left", detail)
    relation = re.sub(r"从[上下左右][到往向][上下左右]|(?:left|right) to (?:right|left)", "", detail)
    up = bool(re.search(r"高|上|右|above|right", relation))
    down = bool(re.search(r"低|下|左|below|left", relation))
    if up == down:
        return None
    if lang == "en":
        numbers.reverse()
    base = numbers[0]
    distance = 1 if len(numbers) == 1 else numbers[1]
    return base + (distance if up != bool(reverse) else -distance)


def _numeric(task, detail, options, lang):
    labels = [re.findall(r"\d+", o) for o in options]
    if not all(len(v) == 1 for v in labels):
        return None
    if re.search(r"between|left of|right of|above|below|中间|之间|左边|右边|层|高于|低于", detail):
        value = _numbered(detail, lang)
    else:
        value = _quantity(task, detail)
    return _one([int(v[0]) for v in labels], value)


def _tokens(text):
    # Strip simple plurals for "book stall" vs. "books", and "boxes" vs. "box".
    return [w[:-2] if w.endswith("xes") else w.removesuffix("s") for w in re.findall(r"[a-z]+", text)]


def _mentions(text, options, lang):
    """First mentions in the sentence, never sorted by option index."""
    if lang == "zh":
        found = [(text.index(o), i) for i, o in enumerate(options) if o in text]
    else:
        words = _tokens(text)
        keys = [set(_tokens(o)) for o in options]
        found = []
        for i, key in enumerate(keys):
            unique = key.difference(*keys[:i], *keys[i+1:])
            offsets = [words.index(t) for t in unique if t in words]
            if offsets:
                found.append((min(offsets), i))
    if len({pos for pos, _ in found}) != len(found):
        return []
    return [i for _, i in sorted(found)]


def _position(detail, options, lang):
    parts = re.split(r"[.。]", detail.strip(".。"))
    if len(parts) != 2:
        return None
    route, direction = parts
    order = _mentions(route, options, lang)
    if len(order) != 3:
        return None
    if re.search(r"从右到左|right to left", route):
        order.reverse()
    anchors = [order.index(i) for i in _mentions(direction, options, lang)]
    if re.search(r"between|之间", direction):
        return order[1] if set(anchors) == {0, 2} else None
    if not anchors:
        for i, word in enumerate((r"\bfirst\b|第一", r"\b(?:second|middle)\b|中间|第二", r"\bthird\b|第三")):
            if re.search(word, direction):
                return order[i]
    elif len(anchors) == 1:
        index = anchors[0]
        if re.search(r"left of|before|左边|前一", direction):
            return order[index - 1] if index > 0 else None
        if re.search(r"right of|after|右边|后一", direction):
            return order[index + 1] if index < 2 else None
    return None


def _sides(detail, options):
    """An ordered physical row of left, middle and right items."""
    def side(word):
        return next((i for i, start in enumerate((r"左|left", r"中|middle|cent(?:er|re)", r"右|right"))
                     if re.match(start, word)), None)

    orient = list(map(side, options))
    if set(orient) != {0, 1, 2}:
        return None
    if re.search(r"两侧.+之间|between the outer", detail):
        return orient.index(1)
    if re.search(r"中\w?左边|left of (?:the )?cent(?:er|re)", detail):
        return orient.index(0)
    if re.search(r"中\w?右边|right of (?:the )?cent(?:er|re)", detail):
        return orient.index(2)
    return None


_SUN = r"晴|sun(?:shine|ny)?\b"
_RAIN = r"雨|rain(?:ing|y)?\b"
_AVAILABLE = (r"有空|还有|今天有|缺人|开着|开门|有货|干燥|暖和|"
              r"\bin stock\b|\bavailable\b|\bopen\b|\bneeds? help\b|\bdry\b|\bwarm\b")
_UNAVAILABLE = (r"卖完|售罄|用完|缺货|已满|堆满|停用|取消|关闭|潮湿|只剩普通|"
                r"\bgone\b|\bfull\b|\bclosed\b|\bsold\b|\bcancell?ed\b|\bout of stock\b|"
                r"\bdamp\b|\bonly ordinary\b")


def _fallback(detail, options, lang):
    """Separate the rule from the report of what actually happened."""
    parts = re.split(r"[.。]", detail.strip(".。"))
    if len(parts) < 2:
        return None
    instruction, state = " ".join(parts[:-1]), parts[-1]
    pair = _mentions(instruction, options, lang)
    if len(pair) != 2 or re.search(r"\bif\b|是否|如果|也许|might|maybe|perhaps", state):
        return None
    first, fallback = pair
    # Weather clauses can be listed in either order.
    sun, rain = re.search(_SUN, instruction), re.search(_RAIN, instruction)
    if sun and rain:
        if re.search(r"\bnot\b|不下雨|没雨|不是晴天", state):
            return None
        sunny, raining = bool(re.search(_SUN, state)), bool(re.search(_RAIN, state))
        if sunny == raining:
            return None
        return first if (sun.start() < rain.start()) == sunny else fallback
    if any(i != first for i in _mentions(state, options, lang)):
        return None
    # A conditional deadline is satisfied only by the same stated deadline.
    deadline = re.search(r"\bdue (today|tomorrow|tonight)\b|(今早|明早|今晚|明天)就?要还", instruction)
    if deadline:
        actual = re.search(deadline.re, state)
        if not actual or re.search(r"\bnot\b|不还", state):
            return None
        return first if deadline.groups() == actual.groups() else fallback
    if re.search(r"cold|太冷", instruction) and re.search(r"cold|太冷", state):
        return fallback
    state = re.sub(r"not (?:available|in stock|open)\b", "closed", state)
    yes = bool(re.search(_AVAILABLE, state))
    no = bool(re.search(_UNAVAILABLE, state))
    if yes == no:
        return None
    return first if yes else fallback


def _mark(detail, options, lang):
    """Match descriptive marks, removing generic label words."""
    if lang == "zh":
        def symbols(text):
            text = text.replace("柳条", "柳枝").replace("星星", "星光")
            text = re.sub(r"升起的太阳|朝阳", "日出", text)
            return set(text) - set("的色厅牌纹")
    else:
        def symbols(text):
            text = text.replace("starlight", "star")
            text = re.sub(r"sun rising|rising sun", "sunrise", text)
            return set(_tokens(text)) - {"hall", "sign", "pattern"}
    evidence = symbols(detail)
    marks = [symbols(o) for o in options]
    matches = [bool(m) and m <= evidence for m in marks]
    return _one(matches, True)


def choose(task: str, detail: str, options: list[str], lang: str = "zh") -> str | None:
    """Pick the original label only when a visible rule resolves uniquely."""
    if (lang not in ("zh", "en") or not isinstance(options, (list, tuple)) or len(options) != 3
            or not all(isinstance(s, str) and s.strip() and len(s) <= 512 for s in (task, detail, *options))):
        return None
    task, detail = _clean(task), _clean(detail)
    labels = [_clean(o) for o in options]
    if len(set(labels)) < 3 or re.search(
        r"不确定|不清楚|不知道|待定|没说|未确认|不详|不明|还没定|未知|也许|可能|[?？]|"
        r"\b(?:unsure|uncertain|unknown|unconfirmed|unclear|maybe|perhaps)\b|\bnot sure\b", detail
    ):
        return None
    numeric = [_numbers(o, lang) for o in labels]
    if all(len(_CLOCK.findall(o)) == 1 for o in labels):
        index = _time(_numbers(detail, lang), labels)
    elif all(re.search(r"\d", o) for o in numeric):
        index = _numeric(task, _numbers(detail, lang), numeric, lang)
    elif re.search(r"\b(?:if|otherwise|unless)\b|\bin (?:sun|rain)\b|"
                   r"如果|否则|改|换|就选|就放|就订|就去|就用|晴天选", detail):
        index = _fallback(detail, labels, lang)
    elif re.search(r"左到右|右到左|从入口|经过|再往前|left to right|right to left|\b(?:path|entrance)\b", detail):
        index = _position(detail, labels, lang)
    elif re.search(r"左边|右边|之间|left of|right of|between", detail):
        index = _sides(detail, labels)
    elif re.search(r"不要|不是|除外|不能|未定|还没|没有|别选|\b(?:not|no|never|avoid|without|either|or)\b", detail):
        return None
    else:
        index = _mark(detail, labels, lang)
    return options[index] if index is not None else None
