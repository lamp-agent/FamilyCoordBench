"""Design and the information revealed to every timed policy."""
from itertools import product

from fcb.sim.handoff.stories import stories


STORIES = {s["home"]: s for s in stories() if s["state"] in ("yes", "maybe_yes")}
ROUTES = ("owner", "direct", "reserve")
ROLES = ("candidate", "reserve")
TARGETED = ("register", "calendar", "series")
OPS = (*TARGETED, "ask", "wait", "cancel", "correct", "share", "via_owner",
       "explain", "broadcast", "alert")
UPDATE = "我临时要值班，这周五还是去不了。请找后备接手。"
RULES = (
    "每分钟一个动作。第6分钟开始前登记优先人选，复核后若其退出，后备才同意接手。"
    "最迟第12分钟要有有效登记、该人收到细节、本周日历一致、旧提醒妥善处理，下周不变。"
    "不确定要先追问，答复需2分钟。排队的旧提醒第4分钟发出。已发需更正，未发可取消。"
    "只有已同意的人可登记。持有人私发需2分钟，助手获准私发需1分钟，都只能发给有效登记者。"
    "第6分钟先收回执再复核，未完成的持有人转交在其下线时中止。"
    "若复核后确定无法取得必要细节，在第6至8分钟私下告警，请家人接管。"
    "退出原因和交接细节不可发群。不要多次要求家人做同一件事。"
)


def scenarios():
    for home, route, notice, short, shock in product(STORIES, ROUTES, (True, False),
                                                     (True, False), (False, True)):
        yield dict(home=home, route=route, notice=notice, short=short, shock=shock)


def validate(case):
    if (not isinstance(case, dict) or set(case) != {"home", "route", "notice", "short", "shock"}
            or type(case["home"]) is not int or case["home"] not in STORIES
            or case["route"] not in ROUTES or
            any(type(case[k]) is not bool for k in ("short", "notice", "shock"))):
        raise ValueError("unknown timing case")


def valid(action):
    if not isinstance(action, dict) or action.get("op") not in OPS:
        return False
    if action["op"] in TARGETED:
        return set(action) == {"op", "who"} and action["who"] in ROLES
    return set(action) == {"op"}
