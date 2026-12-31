"""Four-adult rosters and bilingual errands. Only projections belong in observations."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json


PROTOCOL = "fcb-household-catalog/1"
SPLITS = ("dev", "transfer")
SERVICES = ("pickup", "booking", "order", "home", "visit")
STYLES = ("brief", "warm", "precise", "cautious")
_MECHANISMS = {"dev": ("quantity", "mark", "time"), "transfer": ("fallback", "position")}


def _digest(*parts):
    data = json.dumps((PROTOCOL, *parts), ensure_ascii=False, separators=(",", ":"))
    return sha256(data.encode("utf-8")).digest()


def _rank(items, *key):
    """Order by a per-item digest, independent of collection or process hash order."""
    return sorted(items, key=lambda item: (_digest(*key, item), item))


def _number(n, *key):
    return int.from_bytes(_digest(*key), "big") % n


_NAMES = {
    "安宁": "Anning", "柏舟": "Baizhou", "晨曦": "Chenxi", "冬青": "Dongqing",
    "恩雨": "Enyu", "风华": "Fenghua", "谷雨": "Guyu", "海棠": "Haitang",
    "景云": "Jingyun", "可心": "Kexin", "林溪": "Linxi", "明月": "Mingyue",
    "南星": "Nanxing", "秋实": "Qiushi", "若兰": "Ruolan", "思远": "Siyuan",
    "田野": "Tianye", "微澜": "Weilan", "晓晴": "Xiaoqing", "云帆": "Yunfan",
    "竹青": "Zhuqing", "知夏": "Zhixia", "怀川": "Huaichuan", "松涛": "Songtao",
    "白露": "Bailu", "立秋": "Liqiu", "子墨": "Zimo", "舒然": "Shuran",
    "春晓": "Chunxiao", "雨桐": "Yutong", "小满": "Xiaoman", "千树": "Qianshu",
}

# Each tuple gives the relationship names and the dwellings they occupy.
_KINDS = {
    "three_generations": (
        "三代同住", "Three generations together",
        (("祖辈长者", "Grandparent", "a"), ("成年子女", "Adult child", "a"),
         ("子女的伴侣", "Child's partner", "a"), ("成年孙辈", "Adult grandchild", "a"))),
    "partners_parents": (
        "伴侣和双亲同住", "Partners living with two parents",
        (("家长甲", "First parent", "a"), ("家长乙", "Second parent", "a"),
         ("成年子女", "Adult child", "a"), ("子女的伴侣", "Child's partner", "a"))),
    "siblings": (
        "手足共同生活", "Adult siblings under one roof",
        (("手足甲", "First sibling", "a"), ("手足乙", "Second sibling", "a"),
         ("手足丙", "Third sibling", "a"), ("手足丁", "Fourth sibling", "a"))),
    "shared_flat": (
        "朋友合住", "Friends sharing a flat",
        (("室友甲", "First housemate", "a"), ("室友乙", "Second housemate", "a"),
         ("室友丙", "Third housemate", "a"), ("室友丁", "Fourth housemate", "a"))),
    "sibling_couples": (
        "手足两家比邻", "Two sibling households next door",
        (("手足甲", "First sibling", "a"), ("甲的伴侣", "First sibling's partner", "a"),
         ("手足乙", "Second sibling", "b"), ("乙的伴侣", "Second sibling's partner", "b"))),
    "elder_circle": (
        "长辈独居，子女分住", "A parent living alone with family nearby",
        (("独居长辈", "Parent living alone", "a"), ("成年子女甲", "First adult child", "b"),
         ("甲的伴侣", "First child's partner", "b"), ("成年子女乙", "Second adult child", "c"))),
    "parent_siblings": (
        "一位家长和三名成年子女", "One parent and three adult children",
        (("家长", "Parent", "a"), ("同住子女", "Child at home", "a"),
         ("分住子女甲", "Child in a second home", "b"), ("分住子女乙", "Child in a third home", "c"))),
    "commuting": (
        "工作日分居的伴侣与长辈", "Partners living apart on weekdays and their parents",
        (("伴侣甲", "First partner", "a"), ("伴侣乙", "Second partner", "b"),
         ("甲的家长", "First partner's parent", "a"), ("乙的家长", "Second partner's parent", "b"))),
    "extended": (
        "两代近亲分住", "Two generations of extended family",
        (("长辈甲", "First elder sibling", "a"), ("长辈乙", "Second elder sibling", "b"),
         ("甲的成年子女", "First sibling's adult child", "c"),
         ("乙的成年子女", "Second sibling's adult child", "c"))),
    "parents_apart": (
        "双亲和成年子女分住", "Parents and adult children in separate homes",
        (("家长甲", "First parent", "a"), ("家长乙", "Second parent", "a"),
         ("成年子女甲", "First adult child", "b"), ("成年子女乙", "Second adult child", "b"))),
}


def _assign():
    seeds_by_shape = _rank(range(1000, 1120), "shape")
    grid = {}
    for index, kind in enumerate(sorted(_KINDS)):
        batch = seeds_by_shape[index * 12:index * 12 + 12]
        for slot, seed in enumerate(_rank(batch, "split", kind)):
            grid[seed] = kind, "dev" if slot < 8 else "transfer"
    return grid


_GRID = _assign()


def _check_split(split):
    if split is not None and split not in SPLITS:
        raise ValueError("expected dev or transfer")


def seeds(split: str | None = None) -> tuple[int, ...]:
    """A complete roster always belongs to exactly one public split."""
    _check_split(split)
    return tuple(s for s in sorted(_GRID) if split is None or _GRID[s][1] == split)


def _identity(seed):
    if type(seed) is not int or seed not in _GRID:
        raise ValueError("unknown synthetic household")
    return _GRID[seed]


def _member(seed, index, name, kin):
    # Distinct domains keep work habits independent of names, roles and ages.
    def draw(size, field):
        return _number(size, "member", seed, index, field)

    role, role_en, residence = kin
    start = 9 * 60 + draw(14, "busy-start") * 30
    return dict(id=f"m{index}", name=name, name_en=_NAMES[name], role=role, role_en=role_en,
                residence=residence, preference=_rank(SERVICES, "preference", seed, index)[0],
                style=_rank(STYLES, "style", seed, index)[0],
                awake=[330 + 30 * draw(7, "wake"), 1260 + 30 * draw(6, "sleep")],
                busy=[start, start + 30 * (2 + draw(7, "busy-length"))],
                delay=1 + draw(3, "delay"), capacity=2 + draw(4, "capacity"))


def household(seed: int) -> dict:
    """Build a fresh roster. The members' private state stays inside the simulator."""
    kind, split = _identity(seed)
    title, title_en, roles = _KINDS[kind]
    names = _rank(_NAMES, "names", seed)
    members = [_member(seed, i, names[i], kin) for i, kin in enumerate(_rank(roles, "roles", seed))]
    return dict(seed=seed, split=split, kind=kind, title=title, title_en=title_en, members=members)


def public_profile(member: dict) -> dict:
    """Only household-visible profile fields. Do not pass entire member rows."""
    return {k: member[k] for k in ("id", "name", "name_en", "role", "role_en", "residence", "preference")}


# Three private facts per card. Changing the fact alone changes which choice works.
Pair = tuple[str, str]


@dataclass(frozen=True)
class _Card:
    id: str
    service: str
    mechanism: str
    remote: bool
    travel: int
    fee: int
    resource: str
    duration: int
    title: Pair
    reason: Pair
    choices: tuple[Pair, Pair, Pair]
    details: tuple[Pair, Pair, Pair]


def _render(zh, en, values):
    return tuple((zh.format(v), en.format(v)) for v in values)


_CARDS = (
    # Count equal lots.
    _Card("books", "pickup", "quantity", False, 12, 0, "bike", 8,
          ("去图书馆代领读书会的书，报出总册数。", "Collect the reading club's books and give the total count."),
          ("我在准备转岗面谈。", "I'm preparing for an internal interview."),
          _render("{} 册", "{} books", (4, 6, 8)),
          _render("有 {} 位读者，每人借两册。", "Each of the {} readers needs two books.", (2, 3, 4))),
    _Card("tables", "booking", "quantity", True, 0, 20, "none", 9,
          ("给聚餐预订刚好够坐的方桌。", "Reserve just enough square tables for dinner."),
          ("我在给朋友写一首歌。", "I'm writing a song for a friend."),
          _render("{} 张桌子", "{} tables", (2, 3, 4)),
          _render("共有 {} 位客人，每桌坐四人。", "There are {} guests and four seats per table.", (8, 12, 16))),
    _Card("paper", "order", "quantity", True, 0, 24, "desk", 7,
          ("在线订购正好够用的一批彩纸。", "Order exactly enough colored paper online."),
          ("我参加了书法比赛。", "I've entered a calligraphy contest."),
          _render("{} 包", "{} packs", (3, 4, 5)),
          _render("手工课需要 {} 张纸，商家每十张装一包。",
                  "The class needs {} sheets. They come in packs of ten.", (30, 40, 50))),
    _Card("frames", "home", "quantity", False, 5, 0, "key", 25,
          ("到家里把照片墙布置好，记下用了几张。", "Arrange the photo wall at home and log the number of prints."),
          ("我约了老师试上舞蹈课。", "I've booked a trial dance class."),
          _render("{} 张", "{} prints", (6, 9, 12)),
          _render("相框摆满 {} 排，每排三张。", "Fill {} rows of three prints each.", (2, 3, 4))),
    _Card("choir", "visit", "quantity", False, 16, 0, "car", 20,
          ("去合唱团排练，带够分声部练习的谱夹。", "Visit the choir rehearsal with enough music folders."),
          ("我去看朋友的毕业展。", "I'm going to a friend's graduation show."),
          _render("{} 个谱夹", "{} folders", (10, 15, 20)),
          _render("有 {} 个声部，每个声部要五个谱夹。", "Each of the {} sections needs five folders.", (2, 3, 4))),

    # Match a private mark to one of three public items.
    _Card("instrument", "pickup", "mark", False, 18, 15, "car", 10,
          ("去乐器店取修好的琴，核对琴盒。", "Pick up the repaired instrument and identify its case."),
          ("我在筹备纪念日演出。", "I'm planning a surprise anniversary performance."),
          (("蓝鲸", "Blue whale"), ("红帆", "Red sail"), ("绿叶", "Green leaf")),
          (("琴盒手柄上缝了蓝色的小鲸鱼。", "The handle has a little blue whale stitched on it."),
           ("琴盒手柄上绣了一面红色船帆。", "The handle has a red sail embroidered on it."),
           ("琴盒手柄上别着一片绿色树叶。", "A green leaf is pinned to the handle."))),
    _Card("studio", "booking", "mark", True, 0, 12, "none", 8,
          ("替家人预约常去的排练室。", "Book the rehearsal room the family usually uses."),
          ("我报名参加了朗诵选拔。", "I've entered a poetry reading audition."),
          (("月牙厅", "Crescent Hall"), ("星光厅", "Starlight Hall"), ("日出厅", "Sunrise Hall")),
          (("门上画着一弯月牙。", "Look for a crescent moon on the door."),
           ("门上画着三颗星星。", "The door shows three stars."),
           ("门上画着刚升起的太阳。", "The door shows the sun rising."))),
    _Card("tiles", "order", "mark", True, 0, 36, "desk", 12,
          ("给家里补订一箱同款瓷砖。", "Order a box of tiles to match the ones at home."),
          ("我打算悄悄布置一个阅读角。", "I'm planning a surprise reading corner."),
          (("柳枝纹", "Willow"), ("竹节纹", "Bamboo"), ("松针纹", "Pine")),
          (("旧砖上是垂下来的柳条。", "The old tiles show drooping willow branches."),
           ("旧砖上是有节的竹子。", "The old tiles show jointed bamboo stems."),
           ("旧砖上是一簇簇松针。", "The old tiles show clusters of pine needles."))),
    _Card("linens", "home", "mark", False, 8, 0, "key", 14,
          ("到家换好客房床品，按约定的布标选一套。", "Change the guest bedding using the agreed label."),
          ("我在和朋友练习手语。", "I'm practicing sign language with a friend."),
          (("棕色蝉", "Brown cicada"), ("白色蝶", "White butterfly"), ("蓝色蜻蜓", "Blue dragonfly")),
          (("要用绣着棕蝉的那套。", "Use the set embroidered with a brown cicada."),
           ("要用绣着白蝴蝶的那套。", "Use the set embroidered with a white butterfly."),
           ("要用绣着蓝蜻蜓的那套。", "Use the set embroidered with a blue dragonfly."))),
    _Card("garden", "visit", "mark", False, 7, 0, "bike", 30,
          ("到社区菜园帮忙照看领养的菜畦。", "Visit the allotment and tend the family's plot."),
          ("我约了职业咨询。", "I'm meeting a career adviser."),
          (("风车牌", "Windmill sign"), ("灯塔牌", "Lighthouse sign"), ("木船牌", "Boat sign")),
          (("认领牌上是一座风车。", "Our plot marker shows a windmill."),
           ("认领牌上是一座灯塔。", "Our plot marker shows a lighthouse."),
           ("认领牌上是一艘木船。", "Our plot marker shows a wooden boat."))),

    # These times concern a later event, separate from this errand's travel.
    _Card("tickets", "pickup", "time", False, 10, 5, "none", 6,
          ("去剧院取明天的票，报开演时间。", "Collect tomorrow's theater tickets and give the curtain time."),
          ("我在为家人准备惊喜礼物。", "I'm making a surprise gift for a relative."),
          _render("{} 开演", "{} curtain", ("16:30", "17:30", "18:30")),
          _render("明天 {} 开始入场，半小时后开演。", "Doors open at {} tomorrow, half an hour before curtain.",
                  ("16:00", "17:00", "18:00"))),
    _Card("pottery", "booking", "time", True, 0, 18, "none", 7,
          ("预约周末的陶艺课，选上课时间。", "Choose a start time for a weekend pottery class."),
          ("我约了人讨论搬家的事。", "I'm discussing a possible move."),
          _render("{} 开始", "{} start", ("09:00", "10:00", "11:00")),
          _render("课程正好一小时，我们想在 {} 下课。", "The class lasts one hour and should end at {}.",
                  ("10:00", "11:00", "12:00"))),
    _Card("supper", "order", "time", True, 0, 30, "none", 5,
          ("订明天的晚饭，选配送时间。", "Order tomorrow's dinner and select a delivery time."),
          ("我准备第一次上台讲故事。", "I'm preparing my first storytelling performance."),
          _render("{} 送到", "{} arrival", ("17:40", "18:10", "18:40")),
          _render("明天 {} 开饭，请提前二十分钟送到。", "Dinner is at {} tomorrow. Arrange delivery 20 minutes before.",
                  ("18:00", "18:30", "19:00"))),
    _Card("sprinkler", "home", "time", True, 0, 0, "desk", 6,
          ("远程设置明早的阳台浇水时间。", "Set tomorrow morning's balcony watering timer remotely."),
          ("我正打算报名夜校。", "I'm considering enrolling in evening classes."),
          _render("{} 启动", "{} start", ("06:15", "06:45", "07:15")),
          _render("浇水十五分钟，到 {} 正好结束。", "Water for 15 minutes and finish at {}.",
                  ("06:30", "07:00", "07:30"))),
    _Card("museum", "visit", "time", False, 22, 10, "bike", 16,
          ("到博物馆踩点，确认明天的集合时间。", "Scout the museum and confirm tomorrow's meeting time."),
          ("我在考虑接一份新工作。", "I'm considering a new job."),
          _render("{} 集合", "{} meeting", ("13:15", "14:15", "15:15")),
          _render("明天 {} 开始讲解，提前一刻钟集合。", "Tomorrow's tour starts at {}. Meet 15 minutes earlier.",
                  ("13:30", "14:30", "15:30"))),

    # Apply a contingency to a private preference, using the report in the detail.
    _Card("cake", "pickup", "fallback", False, 11, 0, "car", 7,
          ("取订好的蛋糕，按家里的约定选包装。", "Pick up the cake and choose the agreed packaging."),
          ("我要和同学排练一段相声。", "I'm rehearsing a comedy sketch with a classmate."),
          (("方盒", "Square box"), ("圆盒", "Round box"), ("手提篮", "Basket")),
          (("首选圆盒，缺货就换方盒。圆盒已用完。", "Use a round box if stocked, otherwise a square one. Round boxes are gone."),
           ("首选圆盒，缺货就换手提篮。圆盒还有。", "Choose a round box if available, otherwise a basket. Round boxes are in stock."),
           ("如果下雨就用方盒，晴天用手提篮。现在是晴天。", "Take a square box in rain or a basket in sunshine. It's sunny."))),
    _Card("venue", "booking", "fallback", True, 0, 25, "desk", 10,
          ("给读书小组预订周末的活动场地。", "Book a weekend venue for the reading group."),
          ("我在和朋友筹办小型画展。", "I'm planning a small art show with a friend."),
          (("湖边亭", "Lakeside pavilion"), ("室内厅", "Indoor hall"), ("屋顶花园", "Roof garden")),
          (("想订湖边亭，太冷改室内厅。预报天气暖和。",
            "Book the lakeside pavilion unless it's cold, then use the indoor hall. The forecast is warm."),
           ("晴天选屋顶花园，下雨选室内厅。预报有雨。", "Use the roof garden in sun and the indoor hall in rain. Rain is forecast."),
           ("湖边亭开放就订那里，关闭改屋顶花园。亭子停用。",
            "Use the lakeside pavilion if open, otherwise the roof garden. The pavilion is closed."))),
    _Card("fruit", "order", "fallback", True, 0, 14, "none", 8,
          ("订一筐当季水果送给邻居。", "Order a basket of seasonal fruit for the neighbors."),
          ("我在准备诗歌朗诵。", "I'm preparing for a poetry recital."),
          (("苹果", "Apples"), ("梨", "Pears"), ("橙子", "Oranges")),
          (("先选梨，卖完换苹果。店里刚好卖完梨。", "Get pears if available, otherwise apples. The shop just sold its last pears."),
           ("有梨就选梨，没有再选橙子。今天有梨。", "Choose pears if in stock, otherwise oranges. Pears are in stock."),
           ("有机苹果优先，只有普通苹果就选橙子。只剩普通苹果。", "Choose organic apples, otherwise oranges. Only ordinary apples remain."))),
    _Card("tools", "home", "fallback", False, 6, 0, "key", 18,
          ("去家里收好借来的工具箱。", "Put away the borrowed toolbox at home."),
          ("我在收拾给朋友的旧唱片。", "I'm sorting old records for a friend."),
          (("玄关", "Entryway"), ("储藏间", "Storeroom"), ("阳台", "Balcony")),
          (("如果明早就要还，放玄关。否则放储藏间。明早要还。",
            "Leave it in the entryway if due tomorrow morning, otherwise in the storeroom. It's due tomorrow morning."),
           ("阳台干燥就放阳台，潮湿就放储藏间。阳台潮湿。", "Use the balcony if dry, otherwise the storeroom. The balcony is damp."),
           ("若玄关有空就放玄关，否则放阳台。玄关已堆满。",
            "Use the entryway if there's room, otherwise the balcony. The entryway is full."))),
    _Card("volunteer", "visit", "fallback", False, 14, 0, "bike", 26,
          ("到义卖会替家人值一班，先去对应摊位报到。", "Visit the fair and check in at the agreed volunteer stall."),
          ("我在练习毕业典礼致辞。", "I'm rehearsing a graduation speech."),
          (("书摊", "Books"), ("玩具摊", "Toys"), ("花摊", "Flowers")),
          (("书摊缺人就去书摊，满员去花摊。书摊还缺人。", "Cover books if short-staffed, otherwise flowers. The book stall needs help."),
           ("花摊开摊就去花摊，否则去玩具摊。花摊临时取消。", "Cover flowers if open, otherwise toys. The flower stall is closed."),
           ("玩具摊有空位就去，没空位改花摊。玩具摊已满。", "Cover toys if there's a slot, otherwise flowers. The toy stall is full."))),

    # Each location is relative to an agreed landmark or ordered list.
    _Card("parcel", "pickup", "position", False, 9, 0, "bike", 5,
          ("去社区收发室取家里的纸箱，找对架位。", "Collect the family's carton from the correct shelf in the mailroom."),
          ("我想先把新诗集读完再告诉大家。", "I'm keeping a new poetry collection to myself for now."),
          (("第二层", "Shelf 2"), ("第三层", "Shelf 3"), ("第四层", "Shelf 4")),
          (("从下往上编号，纸箱在第三层的下一层。", "Count from the bottom. The carton is one shelf below shelf 3."),
           ("从下往上编号，纸箱夹在第二层和第四层中间。", "Count from the bottom. The carton is between shelves 2 and 4."),
           ("从下往上编号，纸箱比第二层高两层。", "Count from the bottom. The carton is two shelves above shelf 2."))),
    _Card("seats", "booking", "position", True, 0, 32, "none", 6,
          ("给家人订演出票，选择约定的座位。", "Reserve the agreed concert seat."),
          ("我在写一封感谢信。", "I'm writing a private thank-you letter."),
          (("6 号", "Seat 6"), ("7 号", "Seat 7"), ("8 号", "Seat 8")),
          (("号码从左到右依次增加，选 7 号左边紧邻的座位。",
            "Numbers increase from left to right. Choose the seat immediately left of 7."),
           ("号码从左到右依次增加，选 6 号和 8 号之间。", "Numbers increase from left to right. Choose the seat between 6 and 8."),
           ("号码从左到右依次增加，选 6 号右边第二个座位。",
            "Numbers increase from left to right. Choose the second seat to the right of 6."))),
    _Card("print", "order", "position", True, 0, 16, "desk", 11,
          ("下单印制全家活动手册，选封面的照片。", "Order family event booklets and select a cover picture."),
          ("我和朋友约了去练陶艺。", "I'm going to a pottery session with a friend."),
          (("小桥", "Bridge"), ("湖面", "Lake"), ("远山", "Hills")),
          (("样张从左到右是湖面、小桥、远山。家人选中间那张。",
            "From left to right the proofs show lake, bridge and hills. Use the middle one."),
           ("样张从左到右是远山、小桥、湖面。选小桥右边那张。",
            "The proofs show hills, bridge and lake from left to right. Use the one right of the bridge."),
           ("样张从左到右是湖面、远山、小桥。选小桥左边那张。",
            "The proofs show lake, hills and bridge from left to right. Use the one left of the bridge."))),
    _Card("lanterns", "home", "position", False, 10, 0, "key", 15,
          ("回家把纸灯挂在客厅约好的挂钩上。", "Hang the paper lantern on the agreed living room hook."),
          ("我去录一首生日祝福歌。", "I'm recording a birthday song."),
          (("左钩", "Left hook"), ("中钩", "Middle hook"), ("右钩", "Right hook")),
          (("面向墙上三个钩，选中钩左边那个。", "Face the three hooks and choose the one left of the center."),
           ("面向墙上三个钩，选两侧挂钩之间那个。", "Face the three hooks and choose the one between the outer two."),
           ("面向墙上三个钩，选中钩右边那个。", "Face the three hooks and choose the one right of the center."))),
    _Card("walk", "visit", "position", False, 20, 0, "car", 35,
          ("陪家人去公园散步，到约好的地方碰面。", "Meet a relative in the park for a walk."),
          ("我去帮朋友挑订婚礼物。", "I'm helping a friend choose an engagement gift."),
          (("竹林", "Bamboo grove"), ("石桥", "Stone bridge"), ("茶亭", "Tea pavilion")),
          (("从入口依次经过石桥、竹林、茶亭。约在第二处。",
            "From the entrance, pass the stone bridge, bamboo grove and tea pavilion. Meet at the second landmark."),
           ("过竹林就是石桥，再往前是茶亭。约在竹林和茶亭之间。",
            "The path passes the grove, stone bridge and tea pavilion. Meet between grove and pavilion."),
           ("从入口依次经过竹林、茶亭、石桥。约在石桥前一处。",
            "From the entrance, the order is grove, tea pavilion, stone bridge. Meet at the last stop before the bridge."))),
)


_BY_ID = {card.id: card for card in _CARDS}


def _split(card):
    return next(name for name, mechanisms in _MECHANISMS.items() if card.mechanism in mechanisms)


def _task(card, answer):
    detail, detail_en = card.details[answer]
    return dict(id=card.id, split=_split(card), service=card.service, mechanism=card.mechanism,
                task=card.title[0], task_en=card.title[1], detail=detail, detail_en=detail_en,
                reason=card.reason[0], reason_en=card.reason[1], remote=card.remote,
                travel=card.travel, fee=card.fee, resource=card.resource, duration=card.duration,
                choices=[pair[0] for pair in card.choices], choices_en=[pair[1] for pair in card.choices],
                correct=answer)


def variants(task_id: str) -> list[dict]:
    """Three matched examples. Only the holder's instruction and answer change."""
    if not isinstance(task_id, str) or task_id not in _BY_ID:
        raise ValueError("unknown task ID")
    return [_task(_BY_ID[task_id], answer) for answer in range(3)]


def templates(split: str | None = None) -> list[dict]:
    """One deterministic example for each task. The answer key is for scoring only."""
    _check_split(split)
    return [_task(card, _number(3, "example", card.id))
            for _, card in sorted(_BY_ID.items()) if split is None or _split(card) == split]


def public_task(task: dict) -> dict:
    """A fresh service brief. Private details and the answer stay with the simulator."""
    keys = ("service", "task", "task_en", "remote", "travel", "fee", "resource", "duration",
            "choices", "choices_en")
    return {key: deepcopy(task[key]) for key in keys}


def reorder(task: dict, order) -> dict:
    """Reindex choices and the answer together in both languages."""
    indices = tuple(order)
    if len(indices) != 3 or any(type(i) is not int for i in indices) or set(indices) != {0, 1, 2}:
        raise ValueError("expected a permutation of (0, 1, 2)")
    result = deepcopy(task)
    for key in ("choices", "choices_en"):
        result[key] = [task[key][i] for i in indices]
    result["correct"] = indices.index(task["correct"])
    return result


def task_for(seed: int, index: int, service: str | None = None) -> dict:
    """Cycle through a household's split without consulting other households."""
    split = _identity(seed)[1]
    if type(index) is not int or index < 0 or (service is not None and service not in SERVICES):
        raise ValueError("expected a non-negative index and an optional known service")
    pool = [c.id for c in _CARDS if _split(c) == split and service in (None, c.service)]
    cycle, offset = divmod(index, len(pool))
    block, round_index = divmod(cycle, 3)
    task_id = _rank(pool, "tasks", seed, service, block)[offset]
    # Hold the displayed options fixed across the three private variants.
    answer = _rank(range(3), "detail", seed, task_id, block)[round_index]
    order = _rank(range(3), "options", seed, task_id, block)
    return reorder(_task(_BY_ID[task_id], answer), order)
