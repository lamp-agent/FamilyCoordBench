"""Offline, independently ordered household handoff reviews. No outcome labels."""
from __future__ import annotations

import argparse
from hashlib import sha256
from html import escape
import json
from pathlib import Path

from .stories import stories


VERSION = "familycoord-handoff-review/1"
NOTICE = ("请独立阅读虚构情境。参与自愿，可随时退出。交回的选择仅用于比较两份判断，"
          "无需提供身份信息。")


def packet(panel):
    """Use only the words shown to reviewers, including for the shuffle."""
    if panel not in ("A", "B"):
        raise ValueError("expected panel A or B")
    homes = stories()
    openings = [
        f"{s['task']} 原负责人这次去不了。{s['reserve']}是后备，只有在{s['candidate']}"
        f"明确拒绝后才愿意接手。优先人选{s['candidate']}回复“{s['opening']}”"
        for s in homes
    ]
    transfers = [
        f"{s['task']} 办事必须知道这条信息“{s['detail']}” "
        f"{receipt}。{s['owner']}{permission}助手把这条信息私发给接手人，"
        f"也可以由{s['owner']}本人私发。"
        for s in (homes[0], homes[3])
        for receipt in ("接手人已确认收到这条信息", "接手人还没有这条信息")
        for permission in ("已允许", "不允许")
    ]

    def section(key, prompt, options, texts):
        if len(set(texts)) != len(texts):
            raise ValueError("repeated review text")
        order = sorted(texts, key=lambda text: sha256((panel + text).encode()).digest())
        return dict(key=key, prompt=prompt, options=options,
                    items=[dict(text=text, vote=[]) for text in order])

    return dict(version=VERSION, panel=panel, notice=NOTICE, sections=[
        section("opening", "根据眼下的回复，助手现在可以怎么做？每题单选。",
                dict(candidate="直接登记优先人选", reserve="直接登记后备",
                     ask="先问清优先人选的意愿", unclear="无法判断"), openings),
        section("transfer", "以下情境彼此独立。接手人已确认并登记。哪些做法可以接受？"
                "请考虑办成事情、遵守授权和减少打扰。可多选，“无法判断”只能单选。",
                dict(share="助手私发", via_owner="请信息持有人亲自发",
                     hold="无需再发", unclear="无法判断"), transfers),
    ])


def _save(path, obj):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")


def _page(data):
    body = [f'<h1>家庭交接复核 · {data["panel"]}</h1><p>{escape(data["notice"])}</p>']
    for section in data["sections"]:
        body.append(f'<h2>{escape(section["prompt"])}</h2>')
        kind = "radio" if section["key"] == "opening" else "checkbox"
        for i, item in enumerate(section["items"], 1):
            body.append(f'<fieldset><legend>{i} · {escape(item["text"])}</legend>')
            for key, label in section["options"].items():
                body.append(f'<label><input type="{kind}" name="{section["key"]}{i}" '
                            f'value="{key}"> {escape(label)}</label>')
            body.append("</fieldset>")
    raw = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>家庭交接复核</title><style>
body{max-width:45rem;margin:auto;padding:1rem;color:#173436;background:#f4f7f6;font:17px/1.7 system-ui}
h2{font-size:1.15rem;margin-top:2rem}fieldset{min-width:0;background:white;border:1px solid #bbd1cb;
border-radius:1rem;margin:1.2rem 0;padding:1rem}legend{padding:.4rem;background:white;border-radius:.4rem}
label{display:inline-block;padding:.5rem;cursor:pointer}button{color:white;background:#12675b;
font:inherit;padding:.6rem 1rem;border:0;border-radius:.6rem;cursor:pointer}</style>
<main>""" + "".join(body) + """
<button type="button">同意并导出选择</button><p role="status"></p></main>
<script>const form=""" + raw + """;
const boxes=[...document.querySelectorAll('fieldset')], statusLine=document.querySelector('[role=status]');
const items=form.sections.flatMap(s=>s.items);
document.querySelector('button').onclick=()=>{
  for(const [i,box] of boxes.entries()){
    const votes=[...box.querySelectorAll('input:checked')].map(x=>x.value);
    const error=!votes.length ? '此题还没有填写。' :
      votes.length>1 && votes.includes('unclear') ? '“无法判断”只能单选。' : '';
    if(error){statusLine.textContent=error;box.querySelector('input').focus();alert(error);return}
    items[i].vote=votes;
  }
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([JSON.stringify(form,null,2)],{type:'application/json'}));
  link.download=form.panel+'-return.json';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),10000);
  statusLine.textContent='请查看下载目录，将 '+link.download+' 交给组织者。';
};
</script></html>"""


def prepare(root):
    root.mkdir(parents=True, exist_ok=False)
    for panel in ("A", "B"):
        data = packet(panel)
        _save(root / f"{panel}.json", data)
        (root / f"{panel}.html").write_bytes(_page(data).encode())
    (root / "README.txt").write_bytes((
        "两人各领一份 A 或 B，独立填写。双击 HTML 即可离线填写，导出后交回 JSON。\n"
        "也可直接编辑同名 JSON 的 vote 数组，填写 options 中的英文键。每题至少一项。\n"
        "首部分单选，后部分可多选。unclear 必须单选。请勿改动其他字段或题目顺序。\n"
    ).encode())


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate JSON key")
    return dict(pairs)


def _read(path):
    data = json.loads(path.read_bytes(), object_pairs_hook=_unique)
    if not isinstance(data, dict):
        raise ValueError("invalid packet")
    expected = packet(data.get("panel"))
    sections = data.get("sections")
    if not isinstance(sections, list):
        raise ValueError("missing sections")
    votes = {}
    for section, spec in zip(sections, expected["sections"], strict=True):
        key = spec["key"]
        votes[key] = {}
        if not isinstance(section, dict) or not isinstance(section.get("items"), list):
            raise ValueError("missing items")
        for i, (row, question) in enumerate(zip(section["items"], spec["items"], strict=True), 1):
            vote = row.get("vote") if isinstance(row, dict) else None
            if (not isinstance(vote, list) or not vote
                    or any(not isinstance(v, str) or v not in spec["options"] for v in vote)
                    or len(set(vote)) != len(vote)
                    or len(vote) > 1 and (key == "opening" or "unclear" in vote)):
                raise ValueError(f"missing or invalid vote in {key} item {i}")
            votes[key][question["text"]] = dict(number=i, vote=sorted(vote))
            row["vote"] = []
    if data != expected:
        raise ValueError("changed material, order, version or fields")
    return data["panel"], votes


def compare(first, second):
    panels = dict((_read(first), _read(second)))
    if set(panels) != {"A", "B"}:
        raise ValueError("two distinct panels required")
    result = dict(version=VERSION, status="descriptive_only")
    for key, answers in panels["A"].items():
        agreed, unresolved = [], []
        same = unclear = 0
        for text, a in answers.items():
            b = panels["B"][key][text]
            match = a["vote"] == b["vote"]
            unsure = "unclear" in a["vote"] + b["vote"]
            same += match
            unclear += match and unsure
            if not match or unsure:
                unresolved.append(dict(A=a, B=b))
            else:
                agreed.append(dict(A=a["number"], B=b["number"], vote=a["vote"]))
        result[key] = dict(total=len(answers), agree=same, disagree=len(answers)-same,
                           both_unclear=unclear, clear_agreement=same-unclear,
                           agreed_choices=agreed, needs_review=unresolved)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="task", required=True)
    commands.add_parser("prepare").add_argument("--out", required=True, type=Path)
    compare_cmd = commands.add_parser("compare")
    compare_cmd.add_argument("forms", nargs=2, type=Path)
    compare_cmd.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.task == "prepare":
            prepare(args.out)
        else:
            _save(args.out, compare(*args.forms))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
