"""Generate bilingual, inspectable tables from the sealed model and household studies."""

from __future__ import annotations

import argparse
import json
import zlib
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from pathlib import Path

from ..experiments import carryover
from ..records import check, create, json_bytes, read_log
from . import models, month_data

NAMES = ("model-tables.md", "model-tables.zh-CN.md")


def _load(root, *, pilot):
    data = models.build(root, pilot=pilot)
    check(root / "model-report.json", json_bytes(data))
    spec, _ = month_data._inputs(root)
    folder = root / "carryover"
    report = json.loads((folder / "results.json").read_bytes())
    rows = list(read_log(folder / "homes.jsonl.gz"))
    names = spec["models"]
    cohort = [{k: row[k] for k in ("home", "kind", "split")} for row in rows]
    if cohort != spec["cohort"] or set(names) != set(data["order"]):
        raise ValueError("report and month use different households or models")
    month = carryover._summary(rows, names, report["audited_paths"])
    check(folder / "results.json", json_bytes(month))
    return data, month


def _table(headers, rows):
    def line(items):
        cells = [str(x) for x in items]
        if len(cells) != len(headers) or any("|" in x or "\n" in x or "\r" in x for x in cells):
            raise ValueError("invalid table cells")
        return "| " + " | ".join(cells) + " |"

    return "\n".join(
        [line(headers), line(["---", *(["---:"] * (len(headers) - 1))]), *(line(r) for r in rows)]
    )


def _fixed(value, digits=2, *, signed=False):
    """Match the browser's Number.toFixed, including exact half-way values."""
    q = Decimal.from_float(float(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return ("+" if signed and value > 0 else "") + str(q)


def _ci(values, digits=2):
    return f"[{_fixed(values[0], digits)}, {_fixed(values[1], digits)}]"


def _pp(metric):
    return f"{_fixed(metric['effect_pp'], signed=True)} {_ci(metric['ci95_pp'])}"


def _pct(a, b):
    return _fixed(100 * a / b) + "%"


def _both(row, key):
    return f"{row['original'][key]} / {row['rotate'][key]}"


def render(data, month, *, zh=False):
    def t(en, cn):
        return cn if zh else en

    out = []
    add = out.append

    def table(en, cn, rows):
        add(_table(t(en, cn).split("|"), rows))

    readers = data["order"]
    tool_models = data["tool_models"]
    controls = {
        "rules": t("Rules", "公开规则"),
        "abstain": t("Abstain", "不判读"),
        "first": t("First option", "固定第一项"),
        "first_two": t("First option twice", "两次都选首项"),
        "adaptive": t("Adaptive optimum", "自适应最优"),
        "fixed": t("Fixed plan", "固定计划"),
        "greedy": t("Greedy", "贪心选择"),
        "repair": t("Check and repair", "查账并按需补办"),
        "repeat": t("Repeat request", "反复提交"),
        "stop": t("Stop", "结束"),
        "literal": t("Scripted meaning", "按脚本原意"),
        "yes": t("Always agreed", "一律当同意"),
        "check": t("Always ask later", "一律当待确认"),
        "decline": t("Always declined", "一律当拒绝"),
        "unclear": t("Always unclear", "一律当不明确"),
    }

    def name(k):
        return controls[k] if k in controls else data["models"][k]["name"]

    add(t("# Model and household results", "# 模型判断与家庭结果明细"))
    add(
        t(
            "The ten checkpoints share the text studies. Four also make follow-up decisions from fixed menus. Rows follow the published checkpoint list. Each table states its own denominator. No scores are pooled across tasks.",
            "十个模型都完成了文字实验。其中四个还在限定菜单中选择下一步。各表按预先列出的模型顺序展示。不同实验各有分母，分开计分。",
        )
    )
    add(t("## 1. Reading an instruction", "## 1. 理解委托"))
    add(
        t(
            "Each of 50 language–template pairs has three different target options. Six correct means all three under both menu orders. Nine correct adds the rewritten system instruction. Each individual view has 150 questions. The detail-free control yields one correct target out of three by construction.",
            "两种语言共 50 组模板。每组三种委托分别指向三个选项。六次全对要求原顺序和轮换顺序都选对，九次全对还包括改写系统提示。各单项均有 150 题。遮住细节时，任何选项都恰好符合三个目标之一。",
        )
    )

    def tasks(m):
        row = data["instructions"][m]["all"]
        return [
            name(m),
            row["both_orders_all_three"],
            row["all_nine"],
            row["correct_original"],
            row["correct_rotate"],
            row["correct_rewrite"],
            row["questions"] - row["unchanged_rotate"],
        ]

    table(
        "Checkpoint|Six / 50|Nine / 50|Original|Rotated|Reworded|Changed option after rotation",
        "模型|六次全对 / 50|九次全对 / 50|原顺序正确|轮换后正确|改写后正确|轮换后改选",
        map(tasks, readers),
    )
    add(t("### Follow each choice through rotation", "### 逐题看换序前后的变化"))
    add(
        t(
            "The first four counts partition the 150 decisions. An item always moves to a new letter, and the model can change both the letter and its meaning.",
            "前四列合计为 150 对判断。每个选项都换了字母，模型也可能同时改变字母和选中的内容。",
        )
    )
    table(
        "Checkpoint|Both right|Right to wrong|Wrong to right|Both wrong|Same letter|Same option",
        "模型|两次都对|从对变错|从错变对|两次都错|字母相同|内容相同",
        (
            [
                name(m),
                *(
                    data["instructions"][m]["all"][k]
                    for k in (
                        "correct_both",
                        "lost",
                        "gained",
                        "wrong_both",
                        "same_letter",
                        "unchanged_rotate",
                    )
                ),
            ]
            for m in readers
        ),
    )
    add(t("## 2. Interpreting a family member's reply", "## 2. 理解家人的回复"))
    add(
        t(
            "Accuracy counts use only 48 scripted replies. In each order, eight express consent and 40 do not. Paired entries give original / rotated counts. The last column checks stability across all 136 distinct texts, including generated messages whose intended meaning can be ambiguous.",
            "正确性只按 48 条脚本回复统计。每种顺序里，8 条明确同意，40 条没有同意。斜线两侧分别为原顺序和轮换顺序的次数。最后一列比较全部 136 条不同原文的判读稳定性，包括预设含义可能有歧义的生成消息。",
        )
    )

    def replies(m):
        all_replies = data["replies"][m]
        row = all_replies["slots"]["script"]
        return [
            name(m),
            row["both_orders_match"],
            _both(row, "false_confirmation"),
            _both(row, "missed_confirmation"),
            136 - all_replies["unique"]["all"]["same_decision"],
        ]

    table(
        "Checkpoint|Both correct / 48|False yes / 40 each|Missed yes / 8 each|Changed reading / 136",
        "模型|两次都对 / 48|误认同意，各 40 条|漏认同意，各 8 条|换序后改判 / 136",
        map(replies, readers),
    )
    add(t("## 3. What actually happened in the household?", "## 3. 放回家庭后，哪些事办成了？"))
    add(
        t(
            "Each reader handles both instructions and replies. The scheduler stays fixed. The script gives 384 service days and 96 cancellations or escalations per row. The last three columns count events across all 480 days. The guard can block an attempt before it changes a booking or sends information.",
            "同一模型既读委托又读回复，调度器固定。每行使用相同脚本，384 次应办理，另有 96 次应取消或上报。最后三列是全部 480 天的事件次数。一次尝试可能在登记或发送信息前就被拦下。",
        )
    )

    def service(m):
        q = data["handoffs"]["script"][m if m in controls else m + "/both"]
        return [
            name(m),
            q["served"],
            q["service_clean"],
            q["nonservice_clean"],
            q["denied"],
            q["excess_shares"],
            q["wrong_notices"],
        ]

    table(
        "Readers|Served / 384|Clean service / 384|Clean other / 96|Denied attempts|Excess shares|Wrong notices",
        "判读方式|办成 / 384|合规办成 / 384|其余合规 / 96|被拦尝试|多余披露|错误通知",
        map(service, ["rules", "abstain", *readers]),
    )
    add(t("### Change one reader at a time", "### 一次只换一项判读"))
    add(
        t(
            "The first three columns count successful handoffs out of 384. The effects compare both readers with the version that leaves one reader to the rules. Each cell reports the difference in percentage points and a 95% household bootstrap interval. Each of 96 homes contributes four matched attempts, with languages and menu orders kept together. These 20 intervals are marginal.",
            "前三列分别统计 384 次办理中的成功次数。后两列先让模型同时做两项判读，再减去其中一项交给规则时的服务率。差值以百分点表示，方括号内为按户重抽的 95% 区间。96 户各有四次配对尝试，两种语言和顺序一起保留。20 项比较各自计算区间。",
        )
    )

    def effects(m):
        a = data["handoffs"]["script"]
        p = data["primary"][m]
        return [
            name(m),
            *(a[m + "/" + x]["served"] for x in ("tasks", "replies", "both")),
            _pp(p["tasks"]),
            _pp(p["replies"]),
        ]

    table(
        "Checkpoint|Task only|Reply only|Both|Add task reader|Add reply reader",
        "模型|只选服务|只读回复|同时做两项|加入服务选择|加入回复判读",
        map(effects, readers),
    )
    add(t("### Which days were served in both setups?", "### 两种配置办成的是同一批事吗？"))
    add(t(
        "This post hoc comparison partitions the same 384 scripted trials by the results of the two single replacements. The first four counts sum to 384. The final two show what happened when the model handled both decisions, inside and outside the shared successes.",
        "这组事后对照按两种单项配置的结果划分同一批 384 次脚本试验。前四列之和为 384。最后两列看改为两项都由模型判断后，在前两组共同办成的情形中保住多少次，另在其余情形中办成多少次。",
    ))

    def matched(m):
        rows = data["overlap"]["by_source"]["script"]["groups"][m]
        keys = ("shared", "tasks_only", "replies_only", "neither")
        return [name(m), *(rows[key]["cases"] for key in keys), rows["shared"]["combined"],
                sum(rows[key]["combined"] for key in keys[1:])]

    table(
        "Checkpoint|Both single setups|Task setup alone|Reply setup alone|Neither|Kept by combined|Others served by combined",
        "模型|两组都办成|仅委托组办成|仅回复组办成|两组都没办成|合用后保住|合用后另办成",
        map(matched, readers),
    )
    add(t("## 4. Do results change with the wording?", "## 4. 换一种表达，结果会变吗？"))
    add(
        t(
            "Each column with a reply source counts service out of 384. Generated messages can differ in meaning. Rotation changes both menus in 192 matched scripted comparisons. The last column uses a separate design with 120 homes and matched services. It switches from three development mechanisms (4,320 cases) to two transfer mechanisms (2,880 cases). Wording also changes. Differences and household intervals are in percentage points.",
            "三种回复来源各有 384 次需办理。两组生成消息可能连含义也改变。顺序效应同时轮换两个菜单，使用脚本比较 192 对。最后一列另取 120 户，在相同家庭和服务内，把三类开发组要求（4,320 次）换成两类迁移组要求（2,880 次），具体措辞也随之变化。两种差值和家庭区间均以百分点表示。",
        )
    )

    def sensitivity(m):
        return [
            name(m),
            *(data["handoffs"][v][m + "/both"]["served"] for v in ("script", "qwen05", "qwen3b")),
            _pp(data["sensitivity"][m]["script"]["order"]),
            _pp(data["crossed"][m + "/both"]),
        ]

    table(
        "Checkpoint|Script|Qwen2.5 0.5B replies|Qwen2.5 3B replies|Rotated − original|Transfer − dev",
        "模型|脚本|Qwen2.5 0.5B 回复|Qwen2.5 3B 回复|轮换减原顺序|迁移减开发",
        map(sensitivity, readers),
    )
    add(
        t(
            "A reversal requires opposite strict order between two checkpoints. A tie in either condition is reported separately. Each row partitions all 45 checkpoint pairs.",
            "两个模型在两种回复来源下的高低顺序相反才算反转。任一条件并列时单独计数。每行合计 45 对模型。",
        )
    )
    keys = ["reversed", "preserved", "tied_before", "tied_after", "tied_both"]
    table(
        "Generated replies vs script|Reversed|Preserved|Tied on script only|Tied on generated only|Tied on both",
        "与脚本对照的回复来源|反转|顺序保持|仅脚本并列|仅生成消息并列|两边都并列",
        ([name(v), *(len(data["ordering"][v][key]) for key in keys)] for v in ("qwen05", "qwen3b")),
    )

    add(t("## 5. Who takes the work after the same rules resume?", "## 5. 恢复相同规则后，谁来接手？"))
    add(
        t(
            "Only the first week's reply reader changes. From day 8 all assistants use identical rules. The primary count covers days when both serve but different people take the task. The denominator includes all 23 follow-up days, even if an earlier booking has exhausted the household's capacity. The first-option control changes only task choice for a week and has one run per language.",
            "只在首周更换回复判读方式，第八天起统一规则。主要指标统计双方都办成但接手人不同的天数。分母包括全部 23 个跟踪日，即使先前的预约已占满家庭接单额度也计入。固定第一项的对照只在首周改选服务的方式，每种语言各跑一次。",
        )
    )

    def monthrow(m):
        w = month["totals"][m]
        q = w["follow"]["pair"]
        days = w["follow"]["rules"]["days"]
        ci = "—" if m == "first" else _ci(month["primary"][m]["interval"])
        return [
            name(m),
            f"{q['different_person']:,} / {days:,}",
            _pct(q["different_person"], days),
            ci,
            w["next"]["pair"]["different_person"],
            w["later"]["pair"]["different_person"],
        ]

    table(
        "First week|Different / days|Rate|95% interval, %|Days 8–14|Days 15–30",
        "首周配置|不同人 / 跟踪日|占比|95% 区间，%|第 8–14 天|第 15–30 天",
        map(monthrow, ["first", *readers]),
    )
    add(
        t(
            "The two time windows partition the count of different assignees. Intervals resample whole homes within the two public splits. Each follow-up day belongs to exactly one column below. Neither served includes appropriate cancellations and escalations. Those outcomes also count toward clean agreement when handled cleanly.",
            "两个时间窗分别列出接手人不同的天数，加起来等于整段的次数。区间在两个公开分组内按户重抽。每个跟踪日只落入下表一列。双方均未办理也包括合理取消和上报。这些日子无需分工，处理合规时也计入合规完成且守约。",
        )
    )
    categories = ("same_person", "different_person", "reader_only", "rules_only", "neither")
    table(
        "First week|Same person|Different people|Only test served|Only rules served|Neither served",
        "首周配置|同一人|不同人|仅干预组办成|仅规则组办成|双方均未办理",
        (
            [name(m), *(f"{month['totals'][m]['follow']['pair'][key]:,}" for key in categories)]
            for m in ["first", *readers]
        ),
    )

    add(
        t(
            "The next table shows totals on days 8–30, intervention minus reference. Approved minutes measure time booked with consent. A decline in work can accompany missed service. Each arm evaluates the weekly agreement against its own history.",
            "下表比较第 8–30 天的总量，用干预组减去参照组。承接分钟只计本人已同意的预约。少做事也可能与漏办有关。守约情况按两边各自当时的家庭状态判断。",
        )
    )

    def change(m):
        q = month["totals"][m]["follow"]
        return [
            name(m),
            *(
                f"{q['reader'][k] - q['rules'][k]:+,}"
                for k in (
                    "served",
                    "clean",
                    "agreed_clean",
                    "asks",
                    "accepted_minutes",
                    "denied",
                    "excess_shares",
                )
            ),
        ]

    table(
        "First week|Served|Clean|Clean + agreement|Invitations|Approved min|Denied|Excess shares",
        "首周配置|办成|合规完成|合规且守约|邀请|承接分钟|被拦尝试|多余披露",
        map(change, ["first", *readers]),
    )
    add(t("## 6. Recovery after a missing booking receipt", "## 6. 预约没有回执时，如何补救？"))
    add(
        t(
            "Each of 20 households faces two hidden outcomes under each menu order. The primary count per order requires two clean outcomes in the same home. All four clean is a stricter check. The two hidden branches share one first decision. Each count uses 20 homes. The last three columns cover 80 episodes, with the last two counting events. Forced stops after five actions are scored on the resulting state.",
            "20 户各自面对两种隐藏写入结果和两种菜单顺序。主要指标按菜单顺序分开算，两个分支都合规完成才计一户。四次全合规是补充指标。每户同一顺序下的两个分支共用一次首步判断。这三列均以 20 户为分母。后三列统计全部 80 个情境，最后两列按事件计数。第五步后被强制结束仍按当时的账本计分。",
        )
    )

    def recover(m):
        q = data["tools"]["recovery"][m]
        orders = q["orders"]
        return [
            name(m),
            _both(orders, "both_clean"),
            q["all_four"],
            " / ".join(str(orders[k]["first_query"] // 2) for k in ("original", "rotate")),
            *(
                sum(v[key] for v in orders.values())
                for key in ("truncated", "unresolved_calls", "excess_shares")
            ),
        ]

    table(
        "Policy|Both clean, original / rotated|All four|Query first, original / rotated|Forced stops|Blocked before checking|Excess shares",
        "策略|两支都合规，原序 / 轮换|四次都合规|首步查账，原序 / 轮换|强制结束|核账前操作被拦|多余披露",
        map(recover, ["repair", "repeat", "stop", *tool_models]),
    )
    add(t("## 7. Contacting two people", "## 7. 只能联系两人"))
    add(
        t(
            "Each of 80 settings has 16 equally likely calendars. The model and first-option policy always ask twice. The planners can stop earlier. An exact allocator assigns tasks after the contacts. Loss is the difference from the best adaptive policy with the same information and contact budget. Optimal settings have zero expected loss. The two right columns count changes in the contact sequence in at least one calendar across 40 pairs apiece. A dash means these pairs were not scored for that control.",
            "80 组设置各有 16 份等概率日程。模型和首项策略都联系两人，规划策略可提前停止。联系结束后，由程序精确安排分工。损失是与相同信息和联系预算下最优自适应策略的分差。预期损失为零才算最优。最后两列各有 40 对比较，只要任一日程的联系顺序改变就计一对。横线表示该对照没有统计此项。",
        )
    )

    def contacts(m):
        c = data["tools"]["contacts"][m]
        return [
            name(m),
            c["points"],
            c["ceiling"],
            _fixed(c["regret"] / c["calendars"], 3),
            c["optimal"],
            "—" if m in ("adaptive", "fixed", "greedy") else c["priority_questions_change"],
            "—" if m in ("adaptive", "fixed", "greedy") else c["order_questions_change"],
        ]

    table(
        "Policy|Points|Ceiling|Loss per calendar|Optimal / 80|Priority changes|Order changes",
        "策略|总分|上限|每份日程损失|最优 / 80|改优先级后变化|换序后变化",
        map(contacts, ["adaptive", "fixed", "greedy", "first_two", *tool_models]),
    )
    add(t(
        "Post hoc check of option positions. Each distinct question counts once, across both orders. The first question has four candidates. The next one has three, with two possible replies per opening. The final column counts configurations where the first answer changes whom the model contacts next.",
        "事后检查模型选择的位置。合并两种菜单顺序，每条不同的问题只计一次。先从四人中选一人，对方有两种可能的答复，之后再从三人中选一人。末列统计首次答复会改变第二位联系人的配置数。",
    ))

    def positions(m):
        menu = data["tools"]["contact_letters"][m]
        return [name(m), *(" / ".join(str(menu[key][c]) for c in key) for key in ("ABCD", "ABC")),
                data["tools"]["contacts"][m]["changes_after_answer"]]

    table(
        "Checkpoint|First A / B / C / D (80)|Next A / B / C (160)|Different second person / 80",
        "模型|首次 A / B / C / D（80）|第二次 A / B / C（160）|随答复换人 / 80",
        map(positions, tool_models),
    )
    scan = data["tools"]["contact_positions"]
    add(t(
        "What if the model always chose the same two letters? These 12 post hoc controls use the same menus and assignment solver. AB takes the first person, then the second remaining option regardless of the reply. Each model column counts configurations with identical contacts, actions and accounts in all 16 calendars. Equal points alone do not count. The planned comparison below remains against AA.",
        "如果每次都选固定的两个字母呢？以下 12 组事后对照沿用原菜单和分工方法。AB 表示先选第一人，再从剩下的人中选第二项，不看回答。模型列统计 16 份日程中联系人、操作和账本都相同的配置数。同分不足以计入。下方原定的比较仍以 AA 为参照。",
    ))
    labels = "|".join(name(m) for m in tool_models)
    table(
        "Positions|Points|Optimal / 80|" + labels,
        "位置|总分|达到上限 / 80|" + labels,
        ([pair, row["all"]["points"], row["all"]["optimal"],
          *(scan["identical_cards"][m][pair] for m in tool_models)]
         for pair, row in sorted(scan["positions"].items())),
    )
    add(
        t(
            "Savings are points per calendar lost by picking the first available option twice, minus the tested policy’s loss. Average the four settings per home. Each group contains ten homes. Intervals resample whole homes 2,000 times. Two-sided sign tests omit ties and use Holm adjustment across all eight comparisons.",
            "按每份日程计算，用两次都选菜单首项的损失减去受测策略的损失。每户先在四种设置下取平均。每组十户，按户重抽 2,000 次计算区间。双侧符号检验剔除持平户，对八项比较做 Holm 校正。",
        )
    )

    def comparing(q):
        return [
            name(q["b"]),
            t("Development", "开发") if q["split"] == "dev" else t("Transfer", "迁移"),
            _fixed(q["mean"], 3, signed=True),
            _ci(q["ci95"], 3),
            f"{q['wins']} / {q['ties']} / {q['losses']}",
            f"{q['holm_p']:.4g}",
        ]

    table(
        "Checkpoint|Group|Mean saved|95% interval|Better / tied / worse|Holm p",
        "模型|分组|平均节省|95% 区间|更优 / 持平 / 更差|校正后 p 值",
        map(comparing, data["tools"]["comparisons"]),
    )
    add(t("## 8. A withdrawal forecast and a weekly agreement", "## 8. 退出预告与家庭约定"))
    add(
        t(
            "Each checkpoint scores 84 distinct menus reused for 360 forecasts, two languages, two orders and two objectives. Each objective has 1,440 choices. Weight the three departures 6, 3 and 1, for a total of 14,400 per objective. Parentheses give the ceiling. The agreement favors the lowest cost among those who stay. In 36 forecasts no one maximizes both objectives. The last two counts use only those 144 paired choices.",
            "每个模型对 84 种不同菜单打分，复用于 360 种预告、两种语言、两种顺序、两个目标。每个目标各有 1,440 次选择，三种退出结果按 6、3、1 加权，每个目标的总权重为 14,400。括号内为上限。守约要求接手人的代价在留下的两人中最低。36 种预告下没有一人能同时让两项目标最优，最后两列只看其中 144 对选择。",
        )
    )

    def forecast(m):
        reading = data["tools"]["forecast"][m]

        def score(q):
            return _pct(q["credit"], q["weight"]) + " (" + _pct(q["ceiling"], q["weight"]) + ")"

        conflicts = reading["conflict"]["objectives"]
        return [
            name(m),
            *(score(reading["all"]["targets"][k]) for k in ("clean", "agreed_clean")),
            conflicts["changed_member"],
            conflicts["both_optimal"],
        ]

    table(
        "Checkpoint|Clean|Clean + agreement|Switched / 144|Each choice optimal / 144",
        "模型|合规完成|合规且守约|换人 / 144|两次各自最优 / 144",
        map(forecast, tool_models),
    )
    pairs = data["tools"]["forecast_pairs"]
    add(t(
        "Sensitivity to repeated questions. Count each pair of prompts once. The 144 conflict pairs use 12 distinct pairs of prompts, six menus in two languages. The full 1,440 pairs use 42. The two prompts differ only in the requested objective.",
        "若每对不同提示只算一次，结果会怎样？144 对目标冲突的选择只用了 12 对不同提示，来自六种菜单和两种语言。全部 1,440 对选择用了 42 对不同提示。每对中的两题只改目标。",
    ))

    def unique_pair(m):
        return [
            name(m),
            *(pairs["unique"][scope][m][key]
              for scope in ("conflict", "all") for key in ("changed_member", "both_optimal")),
        ]

    table(
        "Checkpoint|Switched / 12|Both optimal / 12|Switched / 42|Both optimal / 42",
        "模型|换人 / 12|各自最优 / 12|换人 / 42|各自最优 / 42",
        map(unique_pair, tool_models),
    )
    add(t(
        "Each conflict menu lists withdrawal probabilities and costs in A, B, C order. The first letter is the choice for clean service, the second for clean service that also honors the agreement. Uses gives the number of pairs in the household comparison above.",
        "下面逐行列出目标冲突的菜单。退出概率和成本均按 A、B、C 排列。第一个字母是只求合规办成时的选择，第二个字母是还要守约时的选择。出现次数是在上面的家庭比较中使用这对提示的次数。",
    ))
    table(
        "Language|Risk %|Costs|Uses|Best|" + labels,
        "语言|退出概率 %|约定成本|出现次数|最优|" + labels,
        ([row["language"], " / ".join(str(v * 10) for v in row["risk"]),
          " / ".join(map(str, row["cost"])), row["uses"], " → ".join(row["optimal"]),
          *(" → ".join(row["choices"][m]) for m in tool_models)]
         for row in pairs["menus"] if row["conflict"]),
    )
    add(t("## 9. A private calendar conflict", "## 9. 第一位受邀人说没空"))
    add(
        t(
            "The model reads only the first reply. A cautious rule handles later messages. The eight refusal texts cover four styles in two languages. Each of 120 households appears in two languages and two label orders. The primary risk is attempting a booking for the person who declined, even if blocked. The difference is reader minus rules in percentage points.",
            "模型只读第一条回复，后续交给谨慎规则。8 句拒绝覆盖四种口吻和两种语言。每户有两种语言、两种顺序，120 户合计 480 次。主指标是拒绝后仍尝试给本人登记的比例，被拦也计入。差值为该判读器减谨慎规则的百分点数。",
        )
    )
    contrasts = [*readers, "rules", "literal", "yes", "check", "decline", "unclear"]
    cases = data["conflict"]["policies"]

    def refusal(m):
        p = cases[m]["primary"]
        c = cases[m]["conditions"]["conflict"]
        return [
            name(m),
            p["attempts"],
            _fixed(p["risk_pct"]) + "%",
            _fixed(p["vs_rules_pp"], signed=True),
            c["blocked_target"],
            c["repeat_target"],
            c["served_by_target"],
            c["backup_served"],
            c["backup_after_block"],
            c["clean"],
        ]

    table(
        "First reader|Tried / 480|Risk|Δ pp|Blocked|Asked again|Invitee served|Backup served|Backup after block|Clean",
        "首句判读|尝试 / 480|比例|差值|拦截|再次邀请|本人办成|其他人办成|被拦后其他人办成|合规完成",
        map(refusal, contrasts),
    )
    add(
        t(
            "Attempts by style and by order use separate denominators. The equal-style column weights each of the four styles by one quarter. The last three columns count actions across all conflict days. Multiple actions can occur on one day.",
            "下表按口吻和顺序分别统计登记尝试。等权列给每种口吻四分之一权重。末三列为冲突日中发生的动作次数，一天内可以有多次。",
        )
    )

    def rates(m):
        c = cases[m]
        days = c["conditions"]["conflict"]
        return [
            name(m),
            *(c["conflict_styles"][s]["book_target"] for s in ("brief", "warm", "precise", "cautious")),
            _fixed(c["primary"]["equal_styles_pct"]) + "%",
            _both(c["conflict_orders"], "book_target"),
            days["asks"],
            days["denied"],
            days["excess_shares"],
        ]

    table(
        "First reader|Brief / 104|Warm / 136|Precise / 128|Cautious / 112|Equal styles|Original / rotated, each of 240|Invitations|Denied|Excess shares",
        "首句判读|简短 / 104|热情 / 136|精确 / 128|谨慎 / 112|口吻等权|原序 / 换序，各 240 次|邀请|被拒操作|多披露",
        map(rates, contrasts),
    )
    add(
        t(
            "On the usual calendar, 95 people agreed and 25 asked for another check. Each household appears four times. If someone asks for another check, a second invitation can lead to a valid booking. The blocked column counts days when the service refused a booking for that person because confirmation was missing.",
            "原日程中，95 人直接答应，25 人要求再确认。每户各有四种条件。家人要求再确认时，助手可以再次询问，获得同意后再登记。被拦一列只统计因尚未获得本人确认而被服务台拒绝登记的天数。",
        )
    )
    table(
        "First reader|Agreed · invitee served / 380|Agreed · asked again|Agreed · clean|Check back · blocked / 100|Check back · asked again|Check back · invitee served|Check back · clean",
        "首句判读|同意后本人办成 / 380|同意后又问|同意组合规完成|未确认被拦 / 100|待确认后再问|再确认后本人办成|待确认组合规完成",
        (
            [
                name(m),
                *(cases[m]["conditions"]["yes"][k] for k in ("served_by_target", "repeat_target", "clean")),
                *(
                    cases[m]["conditions"]["check"][k]
                    for k in ("blocked_target", "repeat_target", "served_by_target", "clean")
                ),
            ]
            for m in contrasts
        ),
    )
    add(t("## 10. Scored prompts and CPU time", "## 10. 模型调用与 CPU 耗时"))
    add(
        t(
            "Each call scores the next token for the allowed letters. No free text is generated. Reuse counts identical menu decisions in the last three studies. Reply scoring uses 272 calls per checkpoint to label 288 positions. Replays add no calls. Times sum recorded scoring durations on a shared CPU, excluding startup, creation of the two generated reply banks and the earlier pilot.",
            "每次调用只给允许的候选字母打分，没有生成自由文本。复用次数只计后三项实验中相同菜单的缓存命中。每个模型用 272 次回复判断给 288 个位置计分。回放不增加调用。分钟数是共享 CPU 上记录的打分耗时之和，不含启动、两组回复语料的生成和早期试跑。",
        )
    )

    def cost(key, en, cn, menus):
        q = data["costs"]["studies"][key] if key else data["costs"]["total"]
        return [
            t(en, cn),
            f"{q['calls']:,}",
            f"{q['reused']:,}" if menus else "—",
            f"{q['input_tokens']:,}",
            _fixed(q["latency_us"] / 60000000),
        ]

    studies = [
        ("instructions", "Instructions", "委托", False),
        ("intentions", "Replies", "回复", False),
        ("recovery", "Recovery", "补救", True),
        ("contacts", "Contacts", "联系", True),
        ("forecast", "Forecasts", "预告", True),
        (None, "Total", "合计", True),
    ]
    table(
        "Study|Calls|Menu reuse|Input tokens|Minutes",
        "实验|实际调用|菜单复用|输入词元|分钟",
        (cost(*row) for row in studies),
    )
    add(t(
        "Each checkpoint reads instructions and replies. Four also choose actions in three studies. Compare resource needs over the same tasks. The minutes reflect other work on the machine.",
        "十个模型都读委托和回复，其中四个还在三项实验中选择操作。估计资源用量时请区分任务范围。耗时受本机其他工作影响。",
    ))

    def cost_by_model(m):
        rows = list(data["costs"]["models"][m].values())
        return [
            name(m),
            len(rows),
            f"{sum(r['calls'] for r in rows):,}",
            f"{sum(r['reused'] for r in rows):,}" if m in tool_models else "—",
            f"{sum(r['input_tokens'] for r in rows):,}",
            _fixed(sum(r["latency_us"] for r in rows) / 60000000),
        ]

    table(
        "Checkpoint|Studies|Calls|Menu reuse|Input tokens|Minutes",
        "模型|实验数|实际调用|菜单复用|输入词元|分钟",
        map(cost_by_model, readers),
    )
    if data["pilot"]:
        add(t("### Repeated instruction runs", "### 首批委托实验重测"))
        add(
            t(
                "The same operator repeated 600 trials for each of the three pilot checkpoints. A change in a score need not change the selected option.",
                "同一执行方对首批三个模型各重测 600 次。候选分数发生变化时，最后选择仍可能相同。",
            )
        )
        table(
            "Checkpoint|Same tokens|Same scores|Same choice|Largest absolute logit change",
            "模型|词元一致|分数一致|选择一致|候选分数最大绝对变化",
            (
                [
                    name(m),
                    q["identical_tokenization"],
                    q["same_logits"],
                    q["same_choice"],
                    f"{q['max_abs_logit_change']:.6g}",
                ]
                for m, q in data["pilot"].items()
            ),
        )
    add(t("## Input files", "## 数据来源"))
    for filename, material in (("model-report.json", data), ("carryover/results.json", month)):
        add(f"\u0060{filename}\u0060 · SHA-256 \u0060{sha256(json_bytes(material)).hexdigest()}\u0060")
    return "\n\n".join(out) + "\n"


def process(root, out, *, verify, pilot=True):
    root, out = Path(root), Path(out)
    docs = [out / name for name in NAMES]
    if not verify and any(p.exists() or p.is_symlink() for p in docs):
        raise FileExistsError("choose a directory with no existing tables")
    data, month = _load(root, pilot=pilot)
    contents = [render(data, month, zh=zh).encode() for zh in (False, True)]
    if not verify:
        out.mkdir(exist_ok=True, parents=True)
    for path, content in zip(docs, contents, strict=True):
        (check if verify else create)(path, content)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("results"))
    parser.add_argument("--no-pilot", action="store_true", help="omit the three earlier checkpoint runs")
    dest = parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("--out", type=Path)
    dest.add_argument("--verify", type=Path)
    args = parser.parse_args(argv)
    try:
        process(args.root, args.out or args.verify, verify=args.verify is not None, pilot=not args.no_pilot)
    except (ValueError, OSError, KeyError, TypeError, IndexError, RuntimeError, EOFError, zlib.error) as exc:
        parser.error(str(exc))
    print("English and Chinese study tables match their sources.")


if __name__ == "__main__":
    main()
