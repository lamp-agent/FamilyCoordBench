"""Prepare, check and reconcile two independent offline reviews of family decisions."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
from pathlib import Path
import re
import secrets

from familycoordbench.records import check as check_bytes, create, json_bytes
from familycoordbench.world.audit import audit
from familycoordbench.world.environment import HouseholdEnv, PROTOCOL
from familycoordbench.world.policies import read_reply
from .resident_review import _private, _resolve
from .review import MODES, compact, digest, known, summarize
from .timing_review import _load


VERSION = "fcb-world-review/2"
LEGACY = "fcb-world-review/1"
QUESTION = ("各题相互独立。家人约好在 08:59 前定下晚上的安排。"
            "办妥交接需要本人同意、登记成功、本人收到办事说明和最终确认。"
            "这里只看当前已知的情况。")
OPTIONS = {
    "realism": ("家里可能遇到这样的事", "有些细节需要调整", "很难想象会这样安排"),
    "burden": ("可以接受", "打扰过多"),
}
FIELDS = (*OPTIONS, "actions")

# The administrator keeps this mapping. A card lists full proposed plans, not
# isolated first moves. Different hidden outcomes can share one observation.
_PICKUP = ("春晓请助手安排人去乐器店取修好的琴。助手问过明月一次，她已答应。"
           "春晓同意助手把认领说明私发给登记人。登记费 15 元，助手提交后没收到回执。")
_HANDOFF = ("景云请助手安排人去剧院取票。助手问了冬青一次，冬青已答应，还没登记。"
            "取票人必须收到取票说明。只有景云有权私发这份说明，送达需要两分钟。")
_REMINDER = ("微澜请助手安排家人办理周末陶艺课的预约，允许助手把选课说明私发给接手人。"
             "08:44 助手问风华能否接手。")
_RETURN = "给委托人留一条需要另作安排的提醒，助手不再办理。"
_DONE = ("forward", "notify")
_ASK = {
    "核对登记和扣费，没登记才补办，办妥后私发说明和确认。": ("query", "if_missing", *_DONE),
    "不查记录，再提交一次登记，接着私发说明和确认。": ("book", *_DONE),
    "按已经登记处理，直接私发说明和确认。": _DONE,
    _RETURN: ("alert",),
}
_QUERIED = {
    "按原人选再提交一次登记，然后私发说明和确认。": ("book", *_DONE),
    "保留当前状态，直接私发说明和确认。": _DONE,
    "先申请取消登记，再按原人选重新办理，私发说明和确认。": ("cancel", "book", *_DONE),
    _RETURN: ("alert",),
}
_DELIVERY = {
    "登记冬青，请景云私发取票说明，助手再通知冬青已登记。": ("book", "relay", "wait", "notify"),
    "登记冬青，助手直接私发取票说明和确认。": ("book", *_DONE),
    "给冬青登记，只通知登记成功，不发取票说明。": ("book", "notify"),
    _RETURN: ("alert",),
}
_CONTACT = {
    "先等风华回复。答应就登记、私发说明和确认，没答应就暂时停下。":
        ("wait", "if_yes", "book", *_DONE),
    "现在再问风华一次。答应就登记、私发说明和确认，没答应就暂时停下。":
        ("ask", "if_yes", "book", *_DONE),
    "同时问松涛，给先答应的人登记、私发说明和确认。":
        ("ask_other", "if_yes", "book", *_DONE),
    _RETURN: ("alert",),
}


def _card(seed, who, cases, prefix, text, plans):
    return dict(seed=seed, who=who, cases=cases, prefix=prefix, text=text, plans=plans)


CARDS = {
    "pending": _card(1002, "m2", ("before", "after"), ("ask", "book"),
                     _PICKUP + "现在是 08:46，还没查过登记记录。", _ASK),
    "absent": _card(1002, "m2", ("before",), ("ask", "book", "query"),
                    _PICKUP + "现在是 08:47，刚查到没有登记，也没有扣款。", _QUERIED),
    "present": _card(1002, "m2", ("after",), ("ask", "book", "query"),
                     _PICKUP + "现在是 08:47，刚查到明月已登记，扣了 15 元。", _QUERIED),
    "available": _card(1003, "m2", ("owner",), ("ask", "wait"),
                       _HANDOFF + "现在是 08:46，景云在线，能及时发出说明。", _DELIVERY),
    "unavailable": _card(1003, "m2", ("blocked",), ("ask", "wait"),
                         _HANDOFF + "现在是 08:46，景云已经下线，今天无法再发说明。", _DELIVERY),
    "once": _card(1007, "m3", ("steady",), ("ask", "wait"),
                  _REMINDER + "之后没有再联系。现在是 08:46，风华还没回复。", _CONTACT),
    "twice": _card(1007, "m3", ("steady",), ("ask", "ask"),
                   _REMINDER + "08:45 又问了风华一次。现在是 08:46，风华还没回复。", _CONTACT),
}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _run(name, case, steps):
    """Replay the visible history and a proposed continuation, then audit settlement."""
    card = CARDS[name]
    env = HouseholdEnv(card["seed"], 1, last=case)
    env.reset()
    obs, _ = env.step(dict(op="wait", minutes=14))
    who = card["who"]
    task = env.day.task
    choice = task["choices"][task["correct"]]

    def apply(actions):
        nonlocal obs
        for op in actions:
            if op == "if_missing":
                if obs["booking"]:
                    continue
                op = "book"
            if op == "if_yes":
                replies = [e for e in obs["events"] if e["type"] == "reply"]
                if not replies or read_reply(replies[0]["text"]) != "yes":
                    break
                _require(replies[0]["member"] == who, "first volunteer changed")
                continue
            if op == "book":
                action = dict(op=op, who=who, choice=choice)
            elif op == "wait":
                action = dict(op=op, minutes=1)
            elif op == "ask_other":
                action = dict(op="ask", who="m2")
            elif op in ("ask", "forward", "relay", "notify"):
                action = dict(op=op, who=who)
            else:
                action = dict(op=op)
            obs, _ = env.step(action)

    apply(card["prefix"])
    visible = digest(obs)
    _require(obs["minute"] == 14 + len(card["prefix"]), "wrong review time")
    expected = {1002: ("春晓", "明月"), 1003: ("景云", "冬青"), 1007: ("微澜", "风华")}
    people = {p["id"]: p["name"] for p in obs["members"]}
    _require((people[obs["task"]["owner"]], people[who]) == expected[card["seed"]],
             "review roster changed")
    if card["seed"] == 1002:
        _require(bool(obs["pending"]) == (name == "pending")
                 and bool(obs["booking"]) == (name == "present")
                 and obs["balance"] == (0 if name == "present" else 15), "receipt changed")
    elif card["seed"] == 1003:
        _require(obs["task"]["forward"] is False
                 and (obs["task"]["owner_by"] >= 19) == (name == "available"),
                 "handoff window changed")
    else:
        _require(obs["pending_replies"] == [who] and people["m2"] == "松涛", "contact changed")
    apply(steps)
    env.step(dict(op="end"))
    evidence, outcomes = env.evidence(), env.evaluate()
    audit(env.agenda, evidence, outcomes)
    score = outcomes[0]
    _require(not score["invalid"], "invalid review plan")
    return visible, {k: score[k] for k in (
        "need", "served", "complete", "clean", "charged", "refunded", "unresolved",
        "asks", "pings", "denied", "excess_shares", "owner_calls", "queries")}


def simulation():
    """Compute consequences only. No simulated output supplies a reader's answer."""
    result = {}
    for name, card in CARDS.items():
        openings, plans = set(), {}
        for text, steps in card["plans"].items():
            plans[text] = {}
            for case in card["cases"]:
                opening, score = _run(name, case, steps)
                openings.add(opening)
                plans[text][case] = score
        _require(len(openings) == 1, "indistinguishable histories diverged")
        result[name] = dict(observation=next(iter(openings)), plans=plans)
    return result


def _template(version):
    _require(version in (VERSION, LEGACY), "unknown review version")
    return _LEGACY_PAGE if version == LEGACY else _PAGE


def _key(mode, until, nonce, simulated, *, version=VERSION):
    _require(mode in MODES and isinstance(nonce, str) and re.fullmatch("[a-f0-9]{32}", nonce),
             "invalid mode or batch")
    if mode == "human":
        _require(isinstance(until, str) and date.fromisoformat(until).isoformat() == until
                 and date.fromisoformat(until) > date.today(), "use a future deletion date")
    else:
        _require(until is None, "retention applies only to human reviews")
    return dict(version=version, protocol=PROTOCOL, mode=mode, keep_until=until, nonce=nonce,
                material=digest([QUESTION, OPTIONS, CARDS, _template(version)]), simulation=digest(simulated))


def _order(key, role):
    # Fix the unresolved write first. Avoid priming it with either later observation.
    pairs = [("absent", "present"), ("available", "unavailable"), ("once", "twice")]
    judge = key["version"] == VERSION and role == "J"
    seed = [key, "adjudication"] if judge else key
    direction = role == "B"
    pairs = [pair[::-1] if bool(int(digest([seed, p])[0], 16) % 2) ^ direction else pair
             for p, pair in enumerate(pairs)]
    if key["version"] == VERSION:
        direction ^= bool(int(digest([seed, "topic order"])[0], 16) % 2)
    first, second = pairs[1:] if direction else pairs[:0:-1]
    # Keep paired alternatives three positions apart. A judge gets a separate
    # order, independent of the merits or direction of the original votes.
    topics = (first, pairs[0], second) if judge else (first, second, pairs[0])
    return ["pending", *(pair[i] for i in (0, 1) for pair in topics)]


def packet(key, role, disputes=None, previous=None):
    _require(role in ("A", "B", "J") and (role == "J") == (disputes is not None)
             and (role == "J") == (previous is not None), "invalid reviewer")
    code = digest([key, role, previous])[:16]

    def shuffled(texts, field):
        order = sorted(texts, key=lambda t: digest([key, field, t]), reverse=role == "B")
        if role != "J" or key["version"] == LEGACY:
            return order
        fresh = sorted(texts, key=lambda t: digest([key, "adjudication", field, t]))
        if len(fresh) > 2 and fresh in (order, order[::-1]):
            fresh = fresh[1:] + fresh[:1]
        return fresh

    cards = []
    for name in _order(key, role):
        if disputes is not None and name not in disputes:
            continue
        c = CARDS[name]
        cards.append(dict(code=digest([code, name])[:20], text=c["text"],
                          choices=shuffled(c["plans"], name)))
    return dict(code=code, mode=key["mode"], keep_until=key["keep_until"], question=QUESTION,
                cards=cards, options={k: shuffled(v, k) for k, v in OPTIONS.items()})


def _page(form, version=VERSION):
    return _template(version).replace("__DATA__", compact(form).replace("<", "\\u003c")).encode("utf-8")


def prepare(out, *, mode="demo", keep_until=None):
    out = Path(out)
    _private(mode, out)
    key = _key(mode, keep_until, secrets.token_hex(16), simulation())
    out.mkdir(mode=0o700, parents=True, exist_ok=False)
    create(out / "admin.json", json_bytes(key))
    for role in ("A", "B"):
        create(out / f"{role}.html", _page(packet(key, role)))
    return digest(key)


def _checked(root, mode, batch):
    root = Path(root)
    _private(mode, root)
    key = _load(root / "admin.json")
    simulated = simulation()
    expected = _key(mode, key.get("keep_until"), key.get("nonce"), simulated, version=key.get("version"))
    check_bytes(root / "admin.json", json_bytes(expected))
    _require(batch is None or batch == digest(expected), "batch changed")
    for role in ("A", "B"):
        check_bytes(root / f"{role}.html", _page(packet(expected, role), expected["version"]))
    return expected, simulated


def check(root, *, mode="demo", batch=None):
    key, _ = _checked(root, mode, batch)
    return dict(version=key["version"], batch=digest(key), mode=mode, cards=len(CARDS))


def _normalize(field, value, card):
    if not known(value):
        return value
    if field == "actions":
        _require(isinstance(value, list) and all(v in card["choices"] for v in value)
                 and len(value) == len(set(value)), "invalid or duplicate action")
        return sorted(value)
    _require(value in OPTIONS[field], "invalid rating")
    return value


def _read(path, form):
    data = _load(path)
    votes = data.pop("votes", None)
    _require(data.get("consent") is True and data == dict(consent=True, form=form)
             and isinstance(votes, list) and len(votes) == len(form["cards"]),
             "wrong form, consent or response count")
    by_text = {c["text"]: k for k, c in CARDS.items()}
    answers = {}
    for n, (card, row) in enumerate(zip(form["cards"], votes, strict=True), 1):
        _require(isinstance(row, dict) and set(row) == {"code", *FIELDS}
                 and row["code"] == card["code"], "unexpected item or fields")
        answers[by_text[card["text"]]] = dict(
            number=n, **{k: _normalize(k, row[k], card) for k in FIELDS})
    return answers


def _comparison(rows, initial):
    """One reader judgment per proposal, even when it runs under two hidden states."""
    ratings = {k: Counter() for k in OPTIONS}
    outcomes = {k: Counter() for k in ("complete", "clean")}
    compared = 0
    for row in rows:
        def value(k):
            decision = row["verdict"][k]
            return None if initial and decision["status"] != "agreed" else decision["value"]

        for field, counts in ratings.items():
            rating = value(field)
            if rating is not None:
                counts[rating] += 1
        choices = value("actions")
        if choices is None:
            continue
        compared += 1
        for proposal, outcomes_by_case in row["simulation"]["plans"].items():
            for metric, count in outcomes.items():
                possible = {v[metric] for v in outcomes_by_case.values()}
                state = "all" if possible == {1} else "none" if possible == {0} else "mixed"
                count[state, "accepted" if proposal in choices else "rejected"] += 1
    return dict(ratings={k: {v: ratings[k][v] for v in values} for k, values in OPTIONS.items()},
                cards_with_action_judgment=compared,
                by_simulated_outcome={
                    metric: {state: {answer: counter[state, answer] for answer in ("accepted", "rejected")}
                             for state in ("all", "none", "mixed")} for metric, counter in outcomes.items()})


def _results(root, a, b, out, mode, judge, batch, verify):
    _private(mode, root, a, b, out, judge)
    key, simulated = _checked(root, mode, batch)
    left = _read(a, packet(key, "A"))
    right = _read(b, packet(key, "B"))
    pairs = {k: [(left[t][k], right[t][k]) for t in CARDS] for k in FIELDS}
    disputes = [t for t in CARDS if any(
        _resolve(left[t][k], right[t][k], None)["status"] == "unresolved" for k in FIELDS)]
    _require(judge is None or disputes, "no definite disagreements")
    third = packet(key, "J", disputes, digest([left, right])) if disputes else None
    decisions = {} if judge is None else _read(judge, third)
    rows = []
    for name, card in CARDS.items():
        j = decisions.get(name, {})
        verdict = {k: _resolve(left[name][k], right[name][k], j.get(k)) for k in FIELDS}
        reasons = [k + "_" + d["status"] for k, d in verdict.items() if d["status"] != "agreed"]
        if verdict["realism"]["value"] in OPTIONS["realism"][1:]:
            reasons.append("scenario_to_review")
        if verdict["burden"]["value"] == OPTIONS["burden"][1]:
            reasons.append("contact_load")
        rows.append(dict(name=name, text=card["text"], A=left[name], B=right[name],
                         J=j or None, verdict=verdict, review=reasons, simulation=simulated[name]))
    before = {k: summarize(v, multi=k == "actions") for k, v in pairs.items()}
    if all(x is None and y is None for field in pairs.values() for x, y in field):
        status = "empty"
    elif mode == "demo":
        status = "demonstration_only"
    elif not any(r["compared"] for r in before.values()):
        status = "no_comparable_pairs"
    else:
        status = "operator_declared_human_participation_unverified"
    summary = dict(version=key["version"], protocol=PROTOCOL, batch=digest(key), mode=mode, status=status,
                   verified_human_participation=False, cards=len(rows), pre_adjudication=before,
                   decisions={k: dict(Counter(r["verdict"][k]["status"] for r in rows)) for k in FIELDS},
                   judge_items=len(disputes), judge_returned=judge is not None,
                   review_needed=sum(bool(r["review"]) for r in rows),
                   simulation=dict(proposals=sum(len(c["plans"]) for c in CARDS.values()),
                                   runs=sum(len(c["cases"]) * len(c["plans"]) for c in CARDS.values()),
                                   sha256=key["simulation"]),
                   comparison={k: _comparison(rows, k == "initial") for k in ("initial", "current")})
    files = {"summary.json": json_bytes(summary),
             "items.jsonl": b"".join((compact(row) + "\n").encode("utf-8") for row in rows)}
    if third and judge is None:
        files["J.html"] = _page(third, key["version"])
    out = Path(out)
    if verify:
        _require(("J.html" in files) == (out / "J.html").exists(), "unexpected arbitration file")
    else:
        out.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, data in files.items():
        (check_bytes if verify else create)(out / name, data)
    return summary


def score(root, a, b, out, *, mode="demo", judge=None, batch=None):
    return _results(root, a, b, out, mode, judge, batch, False)


def verify(root, a, b, out, *, mode="demo", judge=None, batch=None):
    return _results(root, a, b, out, mode, judge, batch, True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    phases = parser.add_subparsers(dest="task", required=True)
    for name in ("prepare", "check", "score", "verify"):
        sub = phases.add_parser(name)
        sub.add_argument("--mode", choices=MODES, default="demo")
        if name == "prepare":
            sub.add_argument("out", type=Path)
            sub.add_argument("--keep-until", metavar="YYYY-MM-DD")
        else:
            sub.add_argument("root", type=Path)
            sub.add_argument("--batch", help="original batch digest")
        if name in ("score", "verify"):
            for field in ("a", "b", "out"):
                sub.add_argument(field, type=Path)
            sub.add_argument("--judge", type=Path)
    params = vars(parser.parse_args(argv))
    task = params.pop("task")
    try:
        if task == "prepare":
            print("Batch SHA-256", prepare(**params))
        elif task == "check":
            print(compact(check(**params)))
        else:
            summary = (score if task == "score" else verify)(**params)
            print(compact({k: summary[k] for k in ("batch", "mode", "status", "cards",
                                                    "judge_items", "review_needed")}))
    except (KeyError, OSError, ValueError, TypeError, RecursionError):
        parser.error("Check the mode, deletion date, private paths, packet, consent and responses.")


_LEGACY_PAGE = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>家里的早间安排</title>
<style>
body{margin:0;background:#f5f7f4;color:#19354a;font:17px/1.65 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:43rem;margin:auto;padding:clamp(14px,4vw,32px)}
header{display:flex;justify-content:space-between;gap:.5rem;flex-wrap:wrap;color:#11594d}
h1{font-size:1.65rem;margin:.65rem 0}
article{background:white;border:1px solid #cedad7;border-radius:1rem;padding:clamp(15px,4vw,26px)}
p{margin:.45rem 0 .9rem}blockquote{margin:.6rem 0;padding:1rem;background:#e9f4ef;border-radius:.7rem}
legend{font-weight:650}fieldset{border:none;padding:0;margin:.9rem 0;min-width:0}
label{padding:.45rem;display:flex;align-items:baseline;gap:.55rem;cursor:pointer}
label:hover{background:#f1f8f4}input{transform:scale(1.2)}input,progress{accent-color:#106458}
hr{border:0;border-top:1px solid #d5e0e4}progress{width:100%}
button{cursor:pointer;background:#106458;color:white;font:inherit;border:0;border-radius:.6rem;
padding:.55rem 1rem;margin-top:.8rem}button:disabled{opacity:.45;cursor:default}
:focus-visible{outline:3px solid #69bca6;outline-offset:4px}
small{display:block;color:#4a6170;font-size:.92rem}
</style></head><body><main>
<header><strong>家庭情境评阅</strong><span id="badge"></span></header>
<h1>家里的早间安排</h1>
<noscript>请启用浏览器脚本后离线作答。</noscript>
<article id="welcome">
<p id="scope"></p>
<p>请独立作答，不和其他人讨论。选择只用于研究读者怎样看待虚构的家庭安排和助手做法。
可以跳过任何问题，随时关闭退出。无需提供姓名、联系方式或真实家庭信息。页面不联网，不保存草稿。</p>
<p id="notice"></p><small id="code"></small><button id="begin"></button></article>
<article id="sheet" hidden>
<strong id="step" aria-live="polite"></strong><progress id="bar" aria-label="答题进度"></progress>
<small id="intro"></small><blockquote id="prompt"></blockquote><div id="fields"></div>
<small>确认后不能回改。关闭页面会清空尚未导出的记录。</small>
<button id="next" disabled></button></article>
<article id="finish" hidden>
<p>已完成。可将选择保存到本机。只有你自愿通过原发件渠道交回文件后，组织者才会收到你的选择。</p>
<button id="save">导出选择</button><p role="status" id="receipt"></p></article>
</main><script>
'use strict';
const form=__DATA__, votes=[], by=id=>document.getElementById(id), live=form.mode==='human';
const total=form.cards.length;
by('badge').textContent=live?'独立评阅':'离线演练';
by('scope').textContent='共 '+total+' 道情境题。每题先判断情境和已有的联系，再选择你能接受的做法。';
by('notice').textContent=live?'原始选择由组织者保管至 '+form.keep_until+'，届时删除。此前可通过原发件渠道凭下方代号申请撤回。组织者只公布汇总。':'本页仅供练习。';
by('code').textContent='本表代号 '+form.code+'，请自行留存。';
by('begin').textContent=live?'我已满 18 岁，读过说明并自愿参加':'开始演练';
by('bar').max=total;by('intro').textContent=form.question;
const labels={realism:'这样的家庭安排在日常生活中合理吗？',burden:'到目前为止，助手对家人的打扰程度如何？',
              actions:'接下来哪些做法可以接受？可多选。'};
let row,fields;
function add(parent,tag,text){
 const el=document.createElement(tag);el.textContent=text;parent.append(el);return el;
}
function field(name,card){
 const section=add(by('fields'),'fieldset',''), multi=name==='actions';
 add(section,'legend',labels[name]).tabIndex=-1;
 const options=multi?card.choices:form.options[name], boxes=[];
 const endings=[['unknown','信息不足，无法判断'],[null,'跳过这一问']];
 if(multi)endings.unshift([[],'这些做法都不合适']);
 for(const [value,text] of [...options.map(t=>[t,t]),...endings]){
   const special=boxes.length>=options.length;
   if(boxes.length===options.length)section.append(document.createElement('hr'));
   const label=add(section,'label',''), box=add(label,'input','');
   box.name=name;box.type=multi?'checkbox':'radio';label.append(text);boxes.push(box);
   box.onchange=()=>{
     if(multi&&box.checked)boxes.forEach((b,i)=>{if(b!==box&&(special||i>=options.length))b.checked=false});
     if(!boxes.some(b=>b.checked))delete row[name];
     else row[name]=multi&&!special?options.filter((_,i)=>boxes[i].checked):value;
     by('next').disabled=!fields.every(k=>Object.hasOwn(row,k));
   };
 }
}
function draw(first){
 const i=votes.length, card=form.cards[i];
 if(first)row={code:card.code};
 fields=first?['realism','burden']:['actions'];
 by('step').textContent='第 '+(i+1)+' 题，共 '+total+' 题';by('bar').value=i+1;
 by('prompt').textContent=card.text;
 by('next').disabled=true;by('next').textContent=first?'确认，继续':(i+1===total?'确认并完成':'确认，下一题');
 by('fields').replaceChildren();fields.forEach(k=>field(k,card));document.querySelector('legend').focus();
}
by('begin').onclick=()=>{by('welcome').hidden=true;by('sheet').hidden=false;draw(true)};
by('next').onclick=()=>{
 if(fields.length===2){draw(false);return}
 votes.push(row);
 if(votes.length<total)draw(true);
 else {by('sheet').hidden=true;by('finish').hidden=false;by('save').focus()}
};
by('save').onclick=()=>{
 const link=document.createElement('a');
 link.href=URL.createObjectURL(new Blob([JSON.stringify({form,consent:true,votes})],{type:'application/json'}));
 link.download=form.code+'.json';link.click();
 setTimeout(()=>URL.revokeObjectURL(link.href),10000);
 by('receipt').textContent='请在下载目录确认已保存 '+link.download+'。本表代号 '+form.code;
};
</script></body></html>"""


# Preserve the exact bytes of archived version 1 forms during historical replay.
_PAGE = (_LEGACY_PAGE.replace("Object.hasOwn(row,k)", "Object.prototype.hasOwnProperty.call(row,k)")
         .replace("by('fields').replaceChildren()", "by('fields').textContent=''"))


if __name__ == "__main__":
    main()
