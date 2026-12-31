"""Produce separate, private participant notices for a verified Chinese review distribution."""
from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta, timezone
from html import escape
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata

from familycoordbench.records import check, json_bytes
from . import distribution
from .resident_review import _private
from .review import compact
from .timing_review import _load


VERSION = "fcb-review-briefing/1"
_FIELDS = ("organizer", "contact", "purpose", "custodian", "access", "storage",
           "return_channel", "withdrawal_method")
_PAY = {"participate": "参加或跳过部分问题", "decline": "不参加",
        "stop": "中途退出或不交回", "withdraw": "交回后申请撤回"}
_ACTIVITY = {
    "timing": "阅读 {n} 个虚构的家庭安排，根据每题给出的信息判断哪些做法可以接受。",
    "members": "阅读 {n} 条虚构的家人回复，先判断对方的意思，再就表达和后续做法给出自己的看法。",
    "world": "阅读 {n} 个虚构的家庭情境，判断情境和沟通安排，再选择你认为可以接受的做法。",
}
_QUESTIONS = {"timing": 10, "members": 16, "world": 7}


class BriefingError(ValueError):
    """Safe diagnostics use fixed field names only."""


def _require(ok, reason):
    if not ok:
        raise BriefingError(reason)


def template():
    """All study-specific facts must be supplied by the organizer."""
    groups = {name: dict(minutes=None, return_by="", withdraw_through="", delete_on="")
              for name in distribution.GROUPS}
    return dict(version=VERSION, distribution_digest="", **dict.fromkeys(_FIELDS, ""),
                compensation=dict.fromkeys(_PAY, ""), groups=groups)


def _write(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0),
                           0o600), "wb") as stream:
        stream.write(data)


def write_template(path):
    path = Path(path)
    _private("human", path)
    _write(path, json_bytes(template()))


def _text(value, field):
    _require(isinstance(value, str) and value.strip() and len(value) <= 600
             and not any(unicodedata.category(c).startswith("C") or c in "\u2028\u2029" for c in value)
             and value.strip().casefold() not in {"待定", "待填", "待填写", "未定", "请填写", "todo",
                                                  "tbd", "n/a", "...", "…", "-", "?"}
             and (field.startswith("compensation.") or value.strip() not in {"无", "同上", "未提供"})
             and not any(marker in value for marker in ("〔", "〕", "演练专用", "仅供演练")),
             f"请填写 {field}，使用单行文字，不要保留占位符。")


def _local(value):
    # Resolve the OS rule at the requested instant, not today's fixed offset.
    # A naive value denotes wall time on the same machine that runs date.today().
    return value.astimezone()


def _withdrawal_end(deletion):
    """Find the first instant of the administrator's deletion date."""
    midnight = datetime.combine(deletion, time.min)
    # A clock change can repeat or skip midnight. Check both interpretations
    # against the actual local dates on either side of the boundary.
    for fold in (0, 1):
        cutoff = _local(midnight.replace(fold=fold)).astimezone(timezone.utc)
        previous = _local(cutoff - timedelta(seconds=1))
        if previous.date() == deletion - timedelta(days=1) and _local(cutoff).date() == deletion:
            return cutoff, previous
    raise BriefingError("无法核对管理机当地的撤回和删除日期交界，请检查管理时区。")


def _schedule(name, row, delete_on, now):
    _require(type(row["minutes"]) is int and row["minutes"] > 0,
             f"请填写 {name} 的预计用时，单位为分钟。")
    try:
        due = datetime.fromisoformat(row["return_by"])
        last = date.fromisoformat(row["withdraw_through"])
        deletion = date.fromisoformat(row["delete_on"])
    except (ValueError, TypeError, OverflowError):
        raise BriefingError(f"请检查 {name} 的交回、撤回及删除日期。") from None
    _require(due.tzinfo is not None and due.isoformat(timespec="minutes") == row["return_by"]
             and last.isoformat() == row["withdraw_through"] and deletion.isoformat() == row["delete_on"],
             f"请按模板填写 {name} 的日期，交回截止时间须包含时区。")
    _require(deletion.isoformat() == delete_on, f"{name} 的删除日与分发包不一致。")
    # The original form promises withdrawal throughout the period before deletion.
    _require(deletion - last == timedelta(days=1), f"{name} 的撤回期限须覆盖删除日前的完整一天。")
    local_due = _local(due)
    _require(local_due.isoformat(timespec="minutes") == row["return_by"],
             f"{name} 的截止时间或 UTC 偏移量与管理机在该时刻的当地时间不符。")
    cutoff, _ = _withdrawal_end(deletion)
    _require(now < due < cutoff and local_due.date() <= last,
             f"{name} 的交回截止时间须在当前时间之后、管理机当地删除日之前。")


def _validate(config, digest, collection, now):
    blank = template()
    _require(config.keys() == blank.keys() and config["version"] == VERSION,
             "配置字段或版本不符，请使用当前空白模板。")
    _require(config["distribution_digest"] == digest, "配置与独立记录的分发摘要不一致。")
    for name in ("groups", "compensation"):
        _require(isinstance(config[name], dict) and config[name].keys() == blank[name].keys(),
                 f"请按模板完整填写 {name}。")
    for field in _FIELDS:
        _text(config[field], field)
    for field in _PAY:
        _text(config["compensation"][field], "compensation." + field)
    _require(len(collection) == 12, "分发包数量不符。")
    for name, row in config["groups"].items():
        _require(isinstance(row, dict) and row.keys() == blank["groups"][name].keys(),
                 f"请按模板填写 {name} 的安排。")
        forms = [entry.public for entry in collection.values() if entry.group == name]
        count = _QUESTIONS[name.split("-")[0]]
        _require(len(forms) == 2 and all(form["format"] == 2 and form["mode"] == "human"
                                        and len(form["cards"]) == count
                                        and form["keep_until"] == forms[0]["keep_until"] for form in forms),
                 f"请核对 {name} 的两份正式原表。")
        _schedule(name, row, forms[0]["keep_until"], now)


def _page(config, group, mode):
    # No form codes, source keys, answer hints, grading rules, remote resources or scripts.
    kind = group.split("-")[0]
    task = _ACTIVITY[kind].format(n=_QUESTIONS[kind])
    details = {name: escape(config[name]) for name in _FIELDS}
    schedule = config["groups"][group]
    due = datetime.fromisoformat(schedule["return_by"])
    zone = "UTC" + schedule["return_by"][-6:]
    cutoff, previous = _withdrawal_end(date.fromisoformat(schedule["delete_on"]))
    final_zone = "UTC" + previous.isoformat()[-6:]
    payment = "".join(f"<dt>{label}</dt><dd>{escape(config['compensation'][field])}</dd>"
                      for field, label in _PAY.items())
    heading = ("本地演练 · 安排均为虚构，请勿发放或交回" if mode == "demo"
               else "简体中文 · 年满 18 周岁 · 自愿参加")
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>家庭情境评阅知情说明</title>
<style>
body{{margin:0;background:#f4f7f5;color:#213d49;font:17px/1.75 system-ui,"Microsoft YaHei",sans-serif}}
main{{max-width:42rem;margin:auto;padding:clamp(16px,4vw,36px);overflow-wrap:anywhere}}
h1{{font-size:1.6rem;margin:.5rem 0}}h2{{font-size:1.16rem;margin:1.5rem 0 .4rem}}
header{{font-weight:650;color:#146150}}p{{margin:.55rem 0}}
aside,dl{{padding:1rem 1.2rem;background:white;border:1px solid #d2dfda;border-radius:12px}}
dt{{font-weight:650}}dd{{margin:0 0 .65rem}}dd:last-child{{margin:0}}
@media print{{body{{background:white;font-size:11pt}}h2,dt{{break-after:avoid}}aside{{break-inside:avoid}}}}
</style></head><body><main>
<header>{heading}</header>
<h1>家庭情境评阅知情说明</h1>
<p>请先读完这份说明，再决定是否打开问卷。有疑问可以先联系组织者。</p>
<aside><strong>组织者</strong>　{details['organizer']}<br>
<strong>联系方式</strong>　{details['contact']}<br>
<strong>评阅用途</strong>　{details['purpose']}</aside>
<h2>这次需要做什么？</h2>
<p>{task}预计用时 {schedule['minutes']} 分钟。请按自己的理解判断，不必猜测别人期待的选择。</p>
<p>请在年满 18 周岁、能独立阅读简体中文、此前未接触过本组题目或结果的情况下参加。
如果曾参与编题或评分，看过同题的演练、他人选择或评阅结果，请先告知组织者，暂不作答。</p>
<p>请独立完成，不与他人讨论，不转发题目，也不要请他人或自动工具代答。
如需检查设备，请向组织者索取独立的设备检查页。请勿用同题的演练版试填。</p>
<h2>是否参加由你决定</h2>
<p>仅在你理解并愿意参加时，才点击问卷中的同意按钮。可以跳过任何问题、随时关闭退出或不交回，无需说明理由。
如果感到不适，可以立即停止。无需提供真实聊天记录或家庭经历。</p>
<h2>补偿安排</h2>
<dl>{payment}</dl>
<h2>怎样交回？</h2>
<p>问卷在本机离线打开，不会自动上传。关闭页面会清空未导出的选择。
如愿意交回，请保留表格代号，导出并只交回问卷生成的 JSON 文件。</p>
<p>日期以组织者的管理时区为准。身处异地时，可用下方各自对应的 UTC 时间换算为你所在地的时间。</p>
<aside><strong>交回截止时间</strong>　{due:%Y-%m-%d %H:%M}（{zone}）<br>
对应 {due.astimezone(timezone.utc):%Y-%m-%d %H:%M} UTC<br>
<strong>交回渠道</strong>　{details['return_channel']}</aside>
<h2>谁能看到资料？</h2>
<p>交回的文件包含合成题目、表格和题目代号、同意记录与选择。问卷不要求填写姓名和联系方式。
联络渠道可能显示你的身份。联络资料与选择分开保管，对外只公布汇总。</p>
<dl><dt>资料保管人</dt><dd>{details['custodian']}</dd>
<dt>可访问的人员及范围</dt><dd>{details['access']}</dd>
<dt>保管安排</dt><dd>{details['storage']}</dd></dl>
<h2>交回后如何撤回？</h2>
<p>截至 <strong>{schedule['withdraw_through']}</strong> 当天结束（结束时为 {final_zone}），
你仍可通过原发件渠道凭表格代号申请撤回。请在 {cutoff:%Y-%m-%d %H:%M} UTC 之前提出申请。</p>
<aside>{details['withdrawal_method']}</aside>
<p>撤回后，组织者将移除相关记录并停用受影响的统计。原始资料、可关联记录及备份约定于
<strong>{schedule['delete_on']}</strong> 删除。请自行留存本说明及代号。</p>
</main></body></html>
""".encode("utf-8")


def _documents(config, mode):
    """Readers see only their own activity and dates. The local index maps groups to copies."""
    pages, assignments = {}, {}
    for group in distribution.GROUPS:
        page = _page(config, group, mode)
        filename = pages.setdefault(page, f"pages/{len(pages) + 1:02d}/知情说明.html")
        assignments[group] = filename
    files = {filename: page for page, filename in pages.items()}
    index = dict(version=VERSION, mode=mode, distribution_digest=config["distribution_digest"],
                 groups=assignments)
    files["admin/index.json"] = json_bytes(index)
    return files, dict(mode=mode, groups=len(assignments), documents=len(pages))


def _save(out, files):
    out.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".briefing-", dir=out.parent) as work:
        stage = Path(work) / "notes"
        stage.mkdir(mode=0o700)
        for relative, data in files.items():
            _write(stage / relative, data)
        distribution._new(out)
        stage.rename(out)


def _check(out, files):
    folders = {Path("."): set()}
    for relative in files:
        path = Path(relative)
        while path.name:
            folders.setdefault(path.parent, set()).add(path.name)
            path = path.parent
    for folder, names in folders.items():
        directory = out / folder
        _require(directory.resolve() == out.resolve() / folder
                 and {p.name for p in directory.iterdir()} == names, "说明目录中的文件与本批次不符。")
    for relative, data in files.items():
        check(distribution._file(out, relative), data)


def _formal(source, package, config, out, expected_digest, replay):
    source, package, config, out = map(Path, (source, package, config, out))
    _private("human", source, package, config, out, out.parent)
    if not replay:
        distribution._new(out, source, package, config)
    _require(not out.is_symlink() and config.is_file() and not config.is_symlink()
             and config.stat().st_size <= 65536
             and not any(config.resolve().is_relative_to(base.resolve()) for base in (source, package, out)),
             "请把配置另存在单独的受限文件中，原表、分发包和说明目录须分开。")
    _require(isinstance(expected_digest, str) and re.fullmatch("[0-9a-f]{64}", expected_digest),
             "请使用打包时独立记录的分发摘要。")
    settings = _load(config)
    summary, collection = distribution._verified(source, package, "human", expected_digest)
    _require(summary["version"] == "fcb-review-distribution/2" and summary["mode"] == "human",
             "正式说明仅支持第二版正式分发包。")
    _validate(settings, expected_digest, collection, datetime.now(timezone.utc))
    files, result = _documents(settings, "human")
    (_check if replay else _save)(out, files)
    return result


def prepare(source, package, config, out, *, expected_digest):
    return _formal(source, package, config, out, expected_digest, False)


def verify(source, package, config, out, *, expected_digest):
    return _formal(source, package, config, out, expected_digest, True)


def demo(out):
    """Fictional local example with no question packets, participant data or live contact."""
    out = Path(out)
    distribution._new(out)
    config = template()
    config.update(organizer="演练专用的虚构组织者", contact="本地示例，不设实际联络方式",
                  purpose="演示如何向读者说明虚构家庭材料的评阅安排。",
                  custodian="虚构的资料保管员", access="本地演练，不接收任何资料",
                  storage="本示例不收集问卷", return_channel="请勿交回文件",
                  withdrawal_method="演练专用，不收集申请，也没有真实回表。")
    config["compensation"] = dict.fromkeys(_PAY, "虚构示例，无实际补偿")
    day = date.today() + timedelta(days=7)
    due = _local(datetime.combine(day, time(17))).isoformat(timespec="minutes")
    for group in distribution.GROUPS:
        minutes = {"timing": 10, "members": 15, "world": 12}[group.split("-")[0]]
        config["groups"][group] = dict(minutes=minutes, return_by=due,
                                      withdraw_through=str(day + timedelta(days=6)),
                                      delete_on=str(day + timedelta(days=7)))
    files, result = _documents(config, "demo")
    _save(out, files)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="task", required=True)
    actions.add_parser("template").add_argument("path", type=Path)
    actions.add_parser("demo").add_argument("out", type=Path)
    for name in ("prepare", "verify"):
        cmd = actions.add_parser(name)
        for key in ("source", "package", "config", "out"):
            cmd.add_argument(key, type=Path)
        cmd.add_argument("--digest", dest="expected_digest", required=True,
                         help="independently recorded distribution digest")
    options = vars(parser.parse_args(argv))
    task = options.pop("task")
    try:
        if task == "template":
            write_template(**options)
            print("已生成空白配置，请在受限位置填写。")
        else:
            command = {"demo": demo, "prepare": prepare, "verify": verify}[task]
            print(compact(command(**options)))
    except BriefingError as exc:
        parser.error(str(exc))
    except (OSError, TypeError, KeyError, ValueError, RuntimeError, OverflowError):
        # Never echo configuration text, contact details or filenames.
        parser.error("请检查配置、受限目录、原表、正式分发包和独立保存的摘要。")


if __name__ == "__main__":
    main()
