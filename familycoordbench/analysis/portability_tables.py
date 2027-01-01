"""Generate comparable call and task tables from one verified CPU comparison."""

from collections import Counter
from hashlib import sha256
from math import isfinite
from pathlib import Path

from ..experiments.recovery import MODELS as ACTORS
from ..experiments.runtime import _gguf_spec
from ..records import check, create, json_bytes
from . import replicates
from .models import MEASURED, MODELS
from .tables import _fixed, _table

NAMES = ("cpu-tables.md", "cpu-tables.zh-CN.md")
STUDIES = {
    "instructions": ("Instructions", "读委托"),
    "intentions": ("Replies", "读回复"),
    "recovery": ("Recovery", "预约补救"),
    "contacts": ("Contacts", "联系两人"),
    "forecast": ("Forecast", "预告退出"),
    "pipeline": ("Handoffs", "家庭交接"),
}
ENDPOINTS = {
    "both_orders_all_three": ("All six correct", "两种顺序六题全对"),
    "script_both_orders_match": (
        "Scripted intent in both orders",
        "两次都符合脚本原意",
    ),
    "both_clean_original": ("Clean pair · original order", "两次均合规完成 · 原序"),
    "both_clean_rotate": ("Clean pair · rotated", "两次均合规完成 · 换序"),
    "regret": ("Loss in points per calendar", "每份日程损失的分数"),
    "clean_credit": ("Expected clean service", "合规完成期望值"),
    "clean_gap": ("Gap to best clean service", "距合规完成上限"),
    "agreed_clean_credit": (
        "Expected clean service with agreement",
        "合规且守约期望值",
    ),
    "agreed_clean_gap": ("Gap to best with agreement", "距合规且守约上限"),
    "served": ("Handoff", "完成交接"),
    "service_clean": ("Clean handoff", "合规完成交接"),
}
PANELS = {
    "instructions": (50, 1, {"both_orders_all_three"}),
    "intentions": (48, 1, {"script_both_orders_match"}),
    "recovery": (20, 1, {"both_clean_original", "both_clean_rotate"}),
    "contacts": (20, 64, {"regret"}),
    "forecast": (
        1440,
        10,
        {"clean_credit", "agreed_clean_credit", "clean_gap", "agreed_clean_gap"},
    ),
    "pipeline": (384, 1, {"served", "service_clean"}),
}
COMPARABLE_COUNTS = (
    "same_tokens_and_ids",
    "identical_scores",
    "changed_scores",
    "changed_winners",
)


def _valid_maximum(value, size, changed):
    if not size:
        return value is None
    return (
        type(value) in (int, float)
        and isfinite(value)
        and value >= 0
        and (value > 0) == (changed > 0)
    )


def _validate_changes(calls, row):
    """Reconcile the comparable subset with all calls and retained exceptions."""
    reasons = Counter()
    flips = 0
    seen = set()
    for item in row["details"]:
        reason = item["difference"]
        left, right = item["left"], item["right"]
        key = item["prompt_sha256"], item["labels"]
        if (
            reason
            not in {
                "winner",
                "tokens",
                "labels",
                "tokens_and_labels",
                "left_only",
                "right_only",
            }
            or key in seen
            or (left is None) != (reason == "right_only")
            or (right is None) != (reason == "left_only")
        ):
            raise ValueError("invalid or repeated call exception")
        seen.add(key)
        reasons[reason] += 1
        if left is not None and right is not None:
            flipped = left["letter"] != right["letter"]
            if reason == "winner" and not flipped:
                raise ValueError("winner did not change")
            flips += flipped

    both = reasons["tokens_and_labels"]
    excluded = reasons["tokens"] + reasons["labels"] + both
    common, comparable = calls["common"], row["same_tokens_and_ids"]
    changed, winners = row["changed_scores"], row["changed_winners"]
    maximum, overall = row["max_abs_logit_change"], calls["max_abs_logit_change"]
    if not (
        all(type(row[k]) is int and row[k] >= 0 for k in COMPARABLE_COUNTS)
        and all(type(calls[k]) is int and calls[k] >= 0 for k in replicates.COUNTS)
        and all(
            reasons[side + "_only"] == calls[side + "_only"]
            and calls[side + "_cost"]["calls"] == common + calls[side + "_only"]
            for side in ("left", "right")
        )
        and reasons["tokens"] + both == calls["tokenization_changed"]
        and reasons["labels"] + both == calls["label_ids_changed"]
        and comparable + excluded == common
        and row["identical_scores"] + changed == comparable
        and reasons["winner"] == winners <= changed
        and flips == calls["choice_changed"]
        and flips - winners <= calls["logits_changed"] - changed <= excluded
        and _valid_maximum(maximum, comparable, changed)
        and _valid_maximum(overall, common, calls["logits_changed"])
        and (maximum is None or maximum <= overall)
        and (calls["logits_changed"] != changed or not comparable or maximum == overall)
    ):
        raise ValueError("comparable scores disagree with calls or exceptions")


def _valid_movement(row, metric):
    left, right = row["left"], row["right"]
    up, down = row["higher"], row["lower"]
    # A household's loss can exceed its number of calendars. Bound it by the sum.
    limit = max(left, right) if metric == "regret" else row["weight"]
    capacity = row["units"] * limit
    return (
        up <= min(right, capacity - left)
        and down <= min(left, capacity - right)
        and up - limit * down <= right - left <= limit * up - down
    )


def _validate_forecast(cell):
    # The two runs face the same ceiling on each original household condition.
    for target in ("clean", "agreed_clean"):
        credit, gap = cell[target + "_credit"], cell[target + "_gap"]
        if not (
            credit["left"] + gap["left"]
            == credit["right"] + gap["right"]
            <= credit["total"]
            and credit["higher"] == gap["lower"]
            and credit["lower"] == gap["higher"]
        ):
            raise ValueError("forecast credit and gap disagree")


def validate(report):
    """Never publish a silently shortened panel or a changed denominator."""
    calls, drift, outcomes = report["calls"], report["differences"], report["outcomes"]
    if not (
        calls["studies"].keys() == drift.keys() == set(MEASURED)
        and outcomes.keys() == PANELS.keys()
    ):
        raise ValueError("incomplete set of studies")
    for study, (units, weight, metrics) in PANELS.items():
        panel = outcomes[study]
        roster = set(
            ACTORS if study in ("recovery", "contacts", "forecast") else MODELS
        )
        if panel.keys() != roster:
            raise ValueError(f"{study} outcome roster differs")
        if study != "pipeline":
            measured = calls["studies"][study]
            if not measured["models"].keys() == drift[study].keys() == roster:
                raise ValueError(f"{study} call roster differs")
            if measured["totals"] != replicates._totals(measured["models"].values()):
                raise ValueError(f"{study} call totals differ")
            for model, calls_for_model in measured["models"].items():
                _validate_changes(calls_for_model, drift[study][model])
        for cell in panel.values():
            if cell.keys() != metrics:
                raise ValueError(f"{study} outcome list differs")
            for metric, row in cell.items():
                if not (
                    (row["units"], row["weight"], row["total"])
                    == (units, weight, units * weight)
                    and row["higher_is_better"]
                    == int(metric != "regret" and not metric.endswith("_gap"))
                    and all(type(v) is int and v >= 0 for v in row.values())
                    and row["higher"] + row["lower"] + row["same"] == units
                    and _valid_movement(row, metric)
                ):
                    raise ValueError(f"invalid units or totals in {study} {metric}")
            if study == "forecast":
                _validate_forecast(cell)
    totals = [s["totals"] for s in calls["studies"].values()]
    if calls["totals"] != replicates._totals(totals):
        raise ValueError("combined call counts differ")
    rows = [row for panel in drift.values() for row in panel.values()]
    comparable = {key: sum(row[key] for row in rows) for key in COMPARABLE_COUNTS}
    comparable["max_abs_logit_change"] = max(
        (
            r["max_abs_logit_change"]
            for r in rows
            if r["max_abs_logit_change"] is not None
        ),
        default=None,
    )
    if report["comparable_totals"] != comparable:
        raise ValueError("combined comparable scores differ")


def render(report, *, zh=False):
    validate(report)

    def t(en, cn):
        return cn if zh else en

    def add_table(en, cn, rows):
        text.append(_table(t(en, cn).split("|"), rows))

    def label(model):
        return _gguf_spec(model, None)["name"]

    def pair(c, name):
        return f"{c['left_cost'][name]:,} / {c['right_cost'][name]:,}"

    def minutes(c, side):
        return _fixed(c[side + "_cost"]["latency_us"] / 60_000_000)

    def largest(x):
        return "—" if x is None else format(x, ".7g")

    calls = report["calls"]
    names = [*MEASURED, "total"]
    rows = {k: calls["studies"][k]["totals"] for k in MEASURED}
    rows["total"] = calls["totals"]
    titles = {k: t(*pair) for k, pair in STUDIES.items()}
    titles["total"] = t("All calls", "合计")
    text = [
        t("# What changed between the two runs?", "# 两次运行的逐项比较"),
        t(
            "The left and right columns follow the input order. The comparison pairs calls by study, checkpoint, prompt and ordered menu. The household tables pair the original cases even when later menus differ.",
            "左右两列沿用输入目录的顺序。调用按实验、模型、提示和候选顺序配对。即使后来看到的菜单不同，任务结果仍按原来的案例配对。",
        ),
    ]
    if report["evidence"] is not None:
        text.append(
            t(
                "Left is Windows. Right is Linux. See the [comparison plan](cpu-repeat.md), [full record](../results/cpu-comparison/comparison.json) and [中文表格](cpu-tables.zh-CN.md).",
                "左侧为 Windows，右侧为 Linux。可查阅[比较方案](cpu-repeat.zh-CN.md)、[完整记录](../results/cpu-comparison/comparison.json)和[英文表格](cpu-tables.md)。",
            )
        )
    text.append(
        t(
            "## 1. Which calls reached the same menu?",
            "## 1. 两次看到了哪些相同的菜单？",
        )
    )
    add_table(
        "Study|Matched|Left only|Right only|Input changed|Label IDs changed|Scores changed|Choice changed",
        "实验|共有|仅左侧|仅右侧|输入词元变化|候选编号变化|分数变化|选择变化",
        (
            [
                titles[name],
                *(
                    f"{rows[name][k]:,}"
                    for k in (
                        "common",
                        "left_only",
                        "right_only",
                        "tokenization_changed",
                        "label_ids_changed",
                        "logits_changed",
                        "choice_changed",
                    )
                ),
            ]
            for name in names
        ),
    )
    text.append(
        t(
            "The last four columns count matched calls. Categories can overlap. Any unequal candidate logit counts as a score change. Timing includes unmatched calls and excludes startup.",
            "末四列只计共有调用，各列可能重叠。只要一个候选的分数不同，这次调用就计入分数变化。耗时包括各自独有的调用，不含模型启动。",
        )
    )
    add_table(
        "Study|Calls L / R|Reused L / R|Input tokens L / R|Output tokens L / R|Minutes L / R",
        "实验|打分次数 左 / 右|复用 左 / 右|输入词元 左 / 右|输出词元 左 / 右|分钟 左 / 右",
        (
            [
                titles[key],
                pair(rows[key], "calls"),
                "—" if key in replicates.DEFAULT else pair(rows[key], "reused"),
                pair(rows[key], "input_tokens"),
                pair(rows[key], "output_tokens"),
                minutes(rows[key], "left") + " / " + minutes(rows[key], "right"),
            ]
            for key in names
        ),
    )
    text.extend(
        [
            t(
                "Reuse counts cache hits in recovery, contacts and forecasts only. The two text studies score distinct prompts. For each reply reader, 272 calls cover 288 slots including 16 repeated uses. Neither those repeats nor subsequent replays are counted as menu cache hits.",
                "复用只计预约补救、联系和预告退出中直接沿用菜单选择的次数。两项文字实验只打分不同的提示。每个回复判读器用 272 次打分覆盖 288 个位置，其中 16 次重复使用。这里的复用次数不含这 16 次及后续回放。",
            ),
            t(
                "## 2. Same tokens and label IDs",
                "## 2. 输入词元和候选编号均相同的调用",
            ),
            t(
                "Each row compares calls with the same input token digest, length and label IDs. The maximum is the largest absolute difference over the individual candidate logits. A dash means there were no comparable calls. The full record lists every changed choice and unmatched menu, with the gap between the two highest scores where available.",
                "本表要求输入词元摘要、长度和候选编号都相同。最大差值指单个候选分数的最大绝对差，横线表示没有可比调用。完整记录列出所有选择变化和仅一侧出现的菜单，并在有两个以上候选时给出前两名分差。",
            ),
        ]
    )

    def drift():
        for study in MEASURED:
            for model in MODELS:
                if model in report["differences"][study]:
                    r = report["differences"][study][model]
                    yield [
                        titles[study],
                        label(model),
                        r["same_tokens_and_ids"],
                        r["identical_scores"],
                        r["changed_scores"],
                        r["changed_winners"],
                        largest(r["max_abs_logit_change"]),
                    ]
        r = report["comparable_totals"]
        yield [
            titles["total"],
            "—",
            r["same_tokens_and_ids"],
            r["identical_scores"],
            r["changed_scores"],
            r["changed_winners"],
            largest(r["max_abs_logit_change"]),
        ]

    add_table(
        "Study|Model|Comparable|Identical scores|Changed scores|Changed choice|Maximum",
        "实验|模型|可比调用|分数一致|分数变化|选择变化|最大差值",
        drift(),
    )
    text.extend(
        [
            t("## 3. Which task outcomes changed?", "## 3. 哪些任务结果变了？"),
            t(
                "The left and right fractions give the exact numerator and denominator. The last three columns count paired units where the value rose, fell or stayed the same on the right. Lower loss and smaller gaps are better. All other outcomes improve as values rise. The units overlap across studies.",
                "左右两列给出各自的分子和分母。末三列按配对单位统计右侧数值上升、下降和持平的数量。损失和距上限的差额越小越好，其他指标越大越好。不同实验会重复使用同一批家庭。",
            ),
            t(
                "Instructions use 50 template and language pairs. Reply readings use 48 scripted slots. Recovery pairs two faults per household within each order. Contact loss sums 64 calendars per household before comparing 20 homes. Each forecast condition carries ten probability units. Handoffs use both readers on the same 384 scripted service conditions.",
                "读委托按 50 组模板与语言配对。读回复按 48 个脚本位置配对。补救在同一顺序下按户合并两种故障。联系两人的损失先合计每户 64 份日程，再按 20 户配对。每个预告条件有 10 个概率单位。交接实验同时使用两种判读器，比较相同的 384 个需要办理的脚本条件。",
            ),
        ]
    )
    for study in (*MEASURED, "pipeline"):
        panel = report["outcomes"][study]
        text.append("### " + titles[study])
        metrics = next(iter(panel.values())).keys()
        if not metrics or not metrics <= ENDPOINTS.keys():
            raise ValueError("unsupported outcome")
        if any(metrics != item.keys() for item in panel.values()):
            raise ValueError("incomplete outcome panel")

        def outcomes(panel=panel, metrics=metrics):
            for metric, title in ENDPOINTS.items():
                if metric not in metrics:
                    continue
                for alias in MODELS:
                    if alias not in panel:
                        continue
                    o = panel[alias][metric]
                    yield [
                        label(alias),
                        t(*title),
                        f"{o['left']:,} / {o['total']:,}",
                        f"{o['right']:,} / {o['total']:,}",
                        o["higher"],
                        o["lower"],
                        o["same"],
                    ]

        add_table(
            "Model|Outcome|Left|Right|Rose|Fell|Same",
            "模型|指标|左侧|右侧|上升|下降|持平",
            outcomes(),
        )
    text.append(
        t("Comparison file SHA-256 ", "比较文件 SHA-256 ")
        + "`"
        + sha256(json_bytes(report)).hexdigest()
        + "`"
    )
    return "\n\n".join(text) + "\n"


def process(folder, report, *, verify):
    folder = Path(folder)
    if not verify:
        folder.mkdir(parents=True, exist_ok=True)
        if any((folder / filename).exists() for filename in NAMES):
            raise FileExistsError("choose new table paths")
    payloads = {
        f: render(report, zh=bool(i)).encode("utf-8") for i, f in enumerate(NAMES)
    }
    for filename, payload in payloads.items():
        (check if verify else create)(folder / filename, payload)
