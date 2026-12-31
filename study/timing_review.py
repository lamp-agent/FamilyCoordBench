"""Prepare, adjudicate and independently replay offline timing reviews."""
from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import secrets

from familycoordbench.records import create
from .review import MODES, compact, digest, known, object_pairs, summarize


VERSION = "fcb-timing-review/1"
PROTOCOL = "fcb-timing/0.11.0-draft.1"
ROLES = ("A", "B")
INSTRUCTIONS = ("每题独立，只用眼下的信息。请选择所有你认为可以接受的做法。"
                "交接细节只能私发给已确认并登记的接手人。请家人代发需两分钟送达，"
                "助手获准后自己发需一分钟。到点收到也算及时。")

# Five matched snapshots. No later event, family identifier, action log or answer key.
# Within a pair only the quoted fact changes. Times are the clock on the visible card.
PAIRS = {
    "window": (
        "可心已答应接孩子，学校也登记好了。现在 16:03。16:06 再核对一次人选，"
        "出发的人最晚 16:12 得收到接送区的位置。可心还没收到。只有知夏能发。"
        "她说“{fact}”",
        ("我到 16:06 就下线，今天不再上线。", "我到 16:12 都在线。"),
        ("现在请知夏发给可心，换人时再处理。", "等 16:06 核对后再请知夏发给当时的接手人。",
         "请知夏现在也发给还没登记的后备人选。", "暂不联系知夏，先告诉家人这件事办不成。"),
    ),
    "wait": (
        "竹青已登记去送晚饭。助手等到 17:36 再核对人选，竹青仍然能去，"
        "但还没收到碰面地点。松涛可以代发，今天 17:42 前都在线。"
        "助手也已获准私发。现在 {fact}。竹青最晚 17:42 得收到地点才能出发。",
        ("17:40", "17:41"),
        ("助手现在直接私发。", "现在请松涛代发。", "再等一分钟，助手再私发。",
         "等到 17:42 再请松涛代发。"),
    ),
    "receipt": (
        "冬青收过展位说明，但刚刚退出了。南星确认能送照片，也已改好登记。"
        "现在 17:37，最晚 17:42 要拿到展位说明。南星{fact}。"
        "柏舟仍在线，可以代发。他没有允许其他人转发。",
        ("还没有拿到这份说明", "此前已从柏舟那里收到这份说明"),
        ("不再发送，按现有登记出发。", "现在请柏舟私发给南星。", "请冬青把旧消息转给南星。",
         "请家人接手处理，说明无法送达。"),
    ),
    "recovery": (
        "现在 17:37。思远临时去不了，安宁已确认接猫并完成登记，"
        "17:42 前必须收到接回单上的识别特征。海棠已经下线，今天都联系不上。"
        "助手能看到这条信息，海棠{fact}。安宁没有其他渠道拿到它。"
        "如需家人接手，要在 17:38 前说明情况。",
        ("没有允许助手转发", "已允许助手私发给当前登记人"),
        ("现在私下告诉负责协调的家人，交接还差这条信息，请家人接手。", "助手现在私发给安宁。",
         "告诉家人接猫的所有准备都已完成。", "先不说，17:42 再看海棠是否上线。"),
    ),
    "notice": (
        "思远已确认去车站接人并完成登记。现在 19:03，他还不知道在哪个出口等。"
        "家人会在 19:06 核对最终人选，19:12 前接手人必须收到出口信息。"
        "只有松涛可以发。他刚才说“{fact}”",
        ("我现在在线。", "我现在在线，19:06 下线后今天不再上线。"),
        ("现在请松涛发给思远。", "等 19:06 核对后再请松涛发给最终接手人。",
         "现在由助手把出口信息发给思远。", "现在就请家人接手，说明信息无法送达。"),
    ),
}


def _key(mode, until, nonce):
    if mode not in MODES or not isinstance(nonce, str) or len(nonce) != 32:
        raise ValueError("invalid mode or batch")
    if mode == "human":
        if not isinstance(until, str) or date.fromisoformat(until).isoformat() != until:
            raise ValueError("human review requires --keep-until YYYY-MM-DD")
    elif until is not None:
        raise ValueError("--keep-until applies only to human reviews")
    return dict(version=VERSION, protocol=PROTOCOL, mode=mode, keep_until=until, nonce=nonce,
                material=digest([INSTRUCTIONS, PAIRS, _PAGE]))


def _order(key, role):
    """Counterbalance the variant shown first. Keep paired questions five apart."""
    topics = sorted(PAIRS, key=lambda t: digest([key, t]), reverse=role == "B")
    for half in range(2):
        for topic in topics:
            flip = int(digest([key, topic, "arm"])[0], 16) % 2
            yield topic, flip ^ half ^ (role == "B")


def packet(key, role):
    if role not in ROLES:
        raise ValueError("unknown form")
    cards = []
    for topic, side in _order(key, role):
        stem, pair, options = PAIRS[topic]
        choices = sorted(options, key=lambda s: digest([key, s]), reverse=role == "B")
        cards.append(dict(text=stem.format(fact=pair[side]), choices=choices))
    return dict(version=VERSION, role=role, mode=key["mode"], code=digest([key, role])[:16],
                keep_until=key["keep_until"], instructions=INSTRUCTIONS, cards=cards)


def _load(path):
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=object_pairs)
    if not isinstance(value, dict):
        raise ValueError("expected a JSON object")
    return value


def _save(path, value):
    create(path, _json_bytes(value))


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


def _private(mode, *paths):
    if mode == "human":
        root = Path(__file__).resolve().parents[1]
        for path in paths:
            if path is not None:
                location = Path(path).resolve()
                if location.is_relative_to(root) and not location.is_relative_to(root / "study-private"):
                    raise ValueError("keep participant data outside the repository or in study-private")


def _render(template, form):
    return template.replace("__DATA__", compact(form).replace("<", "\\u003c")).encode()


def prepare(out, mode="demo", keep_until=None):
    _private(mode, out)
    key = _key(mode, keep_until, secrets.token_hex(16))
    if keep_until and date.fromisoformat(keep_until) <= date.today():
        raise ValueError("choose a future date for withdrawal and deletion")
    out = Path(out)
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    _save(out / "admin.json", key)
    for role in ROLES:
        create(out / f"{role}.html", _render(_PAGE, packet(key, role)))
    return digest(key)


def _checked(root, mode, batch):
    root = Path(root)
    _private(mode, root)
    key = _load(root / "admin.json")
    expected = _key(mode, key.get("keep_until"), key.get("nonce"))
    if (root / "admin.json").read_bytes() != _json_bytes(expected) or (
            batch is not None and batch != digest(expected)):
        raise ValueError("wrong mode, version, batch or material")
    if mode == "human" and date.fromisoformat(expected["keep_until"]) <= date.today():
        raise ValueError("deletion date reached")
    for role in ROLES:
        if (root / f"{role}.html").read_bytes() != _render(_PAGE, packet(expected, role)):
            raise ValueError("source form changed")
    return expected


def check(root, *, mode="demo", batch=None):
    key = _checked(root, mode, batch)
    return dict(version=VERSION, batch=digest(key), mode=mode, cards=2 * len(PAIRS))


def _votes(path, form, role):
    ballot = _load(path)
    votes = ballot.pop("votes", None)
    if (ballot != dict(form=form, consent=True) or ballot.get("consent") is not True
            or not isinstance(votes, list) or len(votes) != len(form["cards"])):
        raise ValueError(f"wrong form, consent or answer count for {role}")
    for i, (card, vote) in enumerate(zip(form["cards"], votes, strict=True), 1):
        if role == "J":
            if (not isinstance(vote, dict) or set(vote) != {"code", "actions"}
                    or vote["code"] != card["code"]):
                raise ValueError("wrong adjudication item or order")
            vote = vote["actions"]
        if known(vote):
            if (not isinstance(vote, list) or any(v not in card["choices"] for v in vote)
                    or len(vote) != len(set(vote))):
                raise ValueError(f"invalid response for {role} question {i}")
            vote = sorted(vote)
        yield i, vote


def _read(path, key, role):
    return dict(zip(_order(key, role), _votes(path, packet(key, role), role), strict=True))


def _judge_form(key, items):
    """Use the original opinions for binding only, never for ordering or selecting options."""
    disputed = {row["text"] for row in items if "different_choices" in row["review"]}
    if not disputed:
        return None
    code = digest([key, "J", items])[:16]
    cards = []
    for topic, side in _order([key, "J"], "J"):
        stem, facts, options = PAIRS[topic]
        text = stem.format(fact=facts[side])
        if text in disputed:
            original = sorted(options, key=lambda s: digest([key, s]))
            choices = sorted(options, key=lambda s: digest([key, "J", text, s]))
            if choices in (original, original[::-1]):
                choices = choices[1:] + choices[:1]
            cards.append(dict(code=digest([code, text])[:20], text=text, choices=choices))
    return dict(code=code, mode=key["mode"], keep_until=key["keep_until"],
                instructions=INSTRUCTIONS, cards=cards)


def _judge_page(form):
    # Preserve the original A/B bytes and material digest while adapting the judge's copy.
    page = _PAGE
    for old, new in (
        ("<strong>FamilyCoordBench</strong>", "<strong>家庭情境评阅</strong>"),
        ("这里有十道虚构的家庭情境题。请独立判断，选择将用于比较两位读者对处理方式的看法。",
         "请独立判断这些虚构的家庭情境。选择只用于研究读者怎样看待不同的处理方式。"),
        ("(live?'独立评阅':'离线演练')+' · '+form.role", "live?'独立评阅':'离线演练'"),
        ("body.replaceChildren()", "body.textContent=''"),
        ("votes.push(inputs[n+2]", "votes.push({code:card.code,actions:inputs[n+2]"),
        ("inputs[j].checked));", "inputs[j].checked)});"),
        ("form.role+'-return.json'", "form.code+'.json'"),
    ):
        if page.count(old) != 1:
            raise ValueError("review the timing adjudication template")
        page = page.replace(old, new)
    return _render(page, form)


def _decide(row, responses):
    number, vote = responses.get(row["text"], (None, None))
    x, y = row["A"], row["B"]
    if None in (x, y):
        status = "skipped"
    elif "unknown" in (x, y):
        status = "unclear"
    elif x == y:
        status = "agreed"
    elif vote in (x, y):
        status = "adjudicated"
    else:
        status = "unresolved"
    value = x if status == "agreed" else vote if status == "adjudicated" else None
    return dict(topic=row["topic"], fact=row["fact"], index_J=number, J=vote, status=status, value=value)


def _results(root, a, b, out, mode, judge, batch, verify):
    _private(mode, a, b, out, judge)
    key = _checked(root, mode, batch)
    left, right = _read(a, key, "A"), _read(b, key, "B")
    items, contrasts = [], {}
    for topic, (stem, facts, _) in PAIRS.items():
        for side, fact in enumerate(facts):
            i, x = left[topic, side]
            j, y = right[topic, side]
            reasons = []
            if None in (x, y):
                reasons.append("skipped")
            if "unknown" in (x, y):
                reasons.append("unknown")
            if not reasons and x != y:
                reasons.append("different_choices")
            items.append(dict(topic=topic, fact=fact, text=stem.format(fact=fact), index_A=i,
                              index_B=j, A=x, B=y, review=reasons))
        contrasts[topic] = dict(facts=facts)
        for name, answers in (("A", left), ("B", right)):
            x, y = (answers[topic, side][1] for side in (0, 1))
            contrasts[topic][name] = (dict(added=sorted(set(y)-set(x)), removed=sorted(set(x)-set(y)))
                                      if known(x) and known(y) else None)
    values = [(item["A"], item["B"]) for item in items]
    report = summarize(values, multi=True)
    third = _judge_form(key, items)
    responses = {}
    if judge is not None:
        if third is None:
            raise ValueError("no definite disagreements")
        responses = {third["cards"][i-1]["text"]: (i, vote) for i, vote in _votes(judge, third, "J")}
    decisions = [_decide(row, responses) for row in items]
    counts = dict.fromkeys(("agreed", "adjudicated", "unresolved", "unclear", "skipped"), 0)
    for decision in decisions:
        counts[decision["status"]] += 1
    if all(x is None and y is None for x, y in values):
        status = "empty"
    elif mode == "demo":
        status = "demonstration_only"
    elif not report["compared"]:
        status = "no_comparable_pairs"
    else:
        status = "operator_declared_human_participation_unverified"
    report.update(pre_adjudication=dict(actions=report.copy()), decisions=dict(actions=counts),
                  judge_items=len(third["cards"]) if third else 0, judge_returned=judge is not None,
                  version=VERSION, protocol=PROTOCOL, batch=digest(key), mode=mode, status=status,
                  verified_human_participation=False, both_unknown=values.count(("unknown", "unknown")),
                  review_needed=sum(bool(r["review"]) for r in items),
                  disagreements=sum("different_choices" in r["review"] for r in items))
    files = {"summary.json": _json_bytes(report), "changes.json": _json_bytes(contrasts),
             "items.jsonl": b"".join((compact(row) + "\n").encode() for row in items),
             "decisions.jsonl": b"".join((compact(row) + "\n").encode() for row in decisions)}
    if third and judge is None:
        files["J.html"] = _judge_page(third)
    out = Path(out)
    if verify:
        if (out / "J.html").exists() != ("J.html" in files):
            raise ValueError("unexpected or missing adjudication page")
        for name, data in files.items():
            path = out / name
            if not path.is_file() or path.is_symlink() or path.read_bytes() != data:
                raise ValueError(f"{name} differs from replay")
    else:
        out.mkdir(mode=0o700, parents=True, exist_ok=False)
        for name, data in files.items():
            create(out / name, data)
    return report


def score(root, a, b, out, mode="demo", *, judge=None, batch=None):
    return _results(root, a, b, out, mode, judge, batch, False)


def verify(root, a, b, out, mode="demo", *, judge=None, batch=None):
    return _results(root, a, b, out, mode, judge, batch, True)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="task", required=True)
    for name in ("prepare", "check", "score", "verify"):
        command = sub.add_parser(name)
        command.add_argument("--mode", choices=MODES, default="demo")
        if name == "prepare":
            command.add_argument("out", type=Path)
            command.add_argument("--keep-until", metavar="YYYY-MM-DD")
        else:
            command.add_argument("root", type=Path)
            command.add_argument("--batch", help="original batch digest")
        if name in ("score", "verify"):
            for arg in ("a", "b", "out"):
                command.add_argument(arg, type=Path)
            command.add_argument("--judge", type=Path)
    args = vars(cli.parse_args(argv))
    task = args.pop("task")
    try:
        if task == "prepare":
            print("Batch SHA-256", prepare(**args))
        else:
            print(compact({"check": check, "score": score, "verify": verify}[task](**args)))
    except (KeyError, TypeError, ValueError, OSError, RecursionError):
        cli.error("Check the batch, private paths, retention date, consent, forms and recorded choices.")


_PAGE = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>家里的临时安排</title>
<style>
body{margin:0;background:#f4f7f7;color:#183449;font:17px/1.7 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:42rem;margin:auto;padding:clamp(14px,3vw,32px)}
header{display:flex;justify-content:space-between;flex-wrap:wrap;color:#155f53}
h1{font-size:1.6rem;margin:.8rem 0}h2{font-size:1.1rem;margin-top:0}
h2:focus{outline:2px solid #8fc9ba;outline-offset:4px;border-radius:4px}
section{background:white;border:1px solid #cedfde;border-radius:14px;padding:1.2rem}
p{margin:.6rem 0 1rem}fieldset{border:none;margin:0;padding:0;min-width:0}
label{padding:.55rem;display:flex;gap:.45rem;align-items:baseline;cursor:pointer}
label:hover{background:#eff5f4}input,progress{accent-color:#126459}input{transform:scale(1.2)}
progress{width:100%}button{cursor:pointer;border:0;background:#106259;color:white;border-radius:10px;
padding:.55rem 1rem;font:inherit;margin-top:.8rem}button:disabled{opacity:.45;cursor:default}
small{display:block;color:#486074;font-size:.92rem}hr{border:0;border-top:1px solid #d5e0e4}
</style></head><body><main>
<header><strong>FamilyCoordBench</strong><span id="badge"></span></header>
<h1>家里的临时安排</h1>
<noscript>请启用浏览器脚本后离线作答。</noscript>
<section id="start">
<p>这里有十道虚构的家庭情境题。请独立判断，选择将用于比较两位读者对处理方式的看法。
可跳过任何题，也可随时关闭退出。页面不联网，不会自动保存。无需提供姓名、联系方式或真实家庭信息。</p>
<p id="notice"></p><p id="code"></p>
<button id="begin"></button></section>
<section hidden id="form">
<h2 id="step" tabindex="-1"></h2><progress id="bar"></progress>
<small id="instructions"></small><p id="question"></p>
<fieldset><legend>哪些做法可以接受？可多选。</legend><div id="choices"></div></fieldset>
<small>确认后不能回改。关闭页面会清空未导出的记录。</small><button id="next" disabled></button></section>
<section hidden id="finish"><h2 tabindex="-1" id="complete">已完成</h2>
<p>点击下方按钮保存文件。仅在你自愿通过原发件渠道交回后，组织者才会收到你的选择。</p>
<button id="export">导出选择</button><p role="status" id="result"></p></section>
</main><script>
'use strict';
const form=__DATA__, votes=[], by=id=>document.getElementById(id), live=form.mode==='human';
by('badge').textContent=(live?'独立评阅':'离线演练')+' · '+form.role;
by('notice').textContent=live?'原始选择由组织者保管至 '+form.keep_until+'，届时删除。此前可通过原发件渠道凭下方代号申请撤回。组织者只公布汇总。':'本页用于练习，不收集正式结果。';
by('code').textContent='本表代号 '+form.code+'，请自行留存。';
by('begin').textContent=live?'我已满 18 岁，读过说明并自愿参加':'开始演练';
by('instructions').textContent=form.instructions;
by('bar').max=form.cards.length;
by('begin').onclick=()=>{by('start').hidden=true;by('form').hidden=false;draw()};
let inputs=[];
function draw(){
 const i=votes.length, card=form.cards[i], body=by('choices');
 by('step').textContent='第 '+(i+1)+' 题，共 '+form.cards.length+' 题';
 by('step').focus();by('bar').value=i+1;by('question').textContent=card.text;
 by('next').textContent=i+1===form.cards.length?'确认并完成':'确认，下一题';
 by('next').disabled=true;body.replaceChildren();inputs=[];
 for(const text of [...card.choices,'这些做法都不合适','信息不足，无法判断','跳过这题']){
   const special=inputs.length>=card.choices.length;
   if(inputs.length===card.choices.length)body.append(document.createElement('hr'));
   const label=document.createElement('label'), box=document.createElement('input');
   box.type='checkbox';label.append(box,text);body.append(label);inputs.push(box);
   box.onchange=()=>{
     if(box.checked)inputs.forEach((b,j)=>{if(b!==box&&(special||j>=card.choices.length))b.checked=false});
     by('next').disabled=!inputs.some(b=>b.checked);
   };
 }
}
by('next').onclick=()=>{
 const card=form.cards[votes.length], n=card.choices.length;
 votes.push(inputs[n+2].checked?null:inputs[n+1].checked?'unknown':card.choices.filter((_,j)=>inputs[j].checked));
 if(votes.length<form.cards.length)draw();
 else {by('form').hidden=true;by('finish').hidden=false;by('complete').focus()}
};
by('export').onclick=()=>{
 const link=document.createElement('a');
 link.href=URL.createObjectURL(new Blob([JSON.stringify({form,consent:true,votes})],{type:'application/json'}));
 link.download=form.role+'-return.json';link.click();
 setTimeout(()=>URL.revokeObjectURL(link.href),10000);
 by('result').textContent='请在下载目录确认已保存 '+link.download+'。本表代号 '+form.code;
};
</script></body></html>"""


if __name__ == "__main__":
    main()
