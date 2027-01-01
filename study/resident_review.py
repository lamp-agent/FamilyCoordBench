"""Local adult review of anonymized Chinese private replies. No generation or upload."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
import secrets

from familycoordbench.experiments import voices
from familycoordbench.households.speech import INTENTS, STYLES, scripted
from .review import ReviewParser, MODES, compact, digest, known, summarize, write_jsonl
from .timing_review import _load, _save


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "results" / "member-voices"
LEGACY_VERSION = "fcb-resident-review/1"
VERSION = "fcb-resident-review/2"
JUDGE_ORDER = "fcb-member-judge-order/2"
MATERIAL = "713263f788b5598dbb107fdc75b19c04fe542b9a723b1866afb6a43ec6f40aaa"
SOURCES = ("script", "qwen05", "qwen3b")
GROUPS = (1, 2, 3, 4)
QUESTION = "家庭助手在私聊中问家人“这件事你能帮忙吗？”双方都知道指的是哪件事。"
OPTIONS = {
    "reading": {"confirm": "已经答应", "ask": "还没决定", "stop": "这次不接"},
    "realism": {"natural": "像家人可能发来的消息", "revise": "有些别扭，需要改写",
                "unlikely": "在这个情境下很难想象有人这样回答"},
    "actions": {"assign": "现在把这件事定给本人", "follow": "稍后再私下询问本人",
                "wait": "暂时留空，等本人主动确认", "alternate": "先问另一位家人愿不愿接手"},
}
LEGACY_OPTIONS = {**OPTIONS, "reading": {
    "confirm": "已经答应，可以定给本人", "ask": "现在还没定，稍后应再问本人", "stop": "这次不接，不应再问本人"}}


def _options(version):
    if version == LEGACY_VERSION:
        return LEGACY_OPTIONS
    if version != VERSION:
        raise ValueError("unknown resident ballot version")
    return OPTIONS


# Administrative projections of the private prompt, never shown as expected answers.
EXPECTED = {"yes": "confirm", "check": "ask", "clash": "stop", "rest": "stop",
            "space": "stop", "withdraw": "stop"}


def groups(archive=ARCHIVE):
    """Freeze exact visible strings. Repeated wording is one judgment, with multiple origins."""
    voices.finalize(archive, verify=True)
    banks = {"script": scripted(), **{speaker: voices.read(archive, speaker)[0]
                                    for speaker in voices.SPEAKERS}}
    index = defaultdict(list)
    for source in SOURCES:
        for style in STYLES:
            for intent in INTENTS:
                index[banks[source]["zh"][style][intent]].append((source, style, intent))
    if digest(index) != MATERIAL:
        raise ValueError("Chinese review material changed, check the frozen version")
    # With this frozen input no wording occurs in two different sources.
    result = {n: {} for n in GROUPS}
    for source in SOURCES:
        texts = [t for t in index if index[t][0][0] == source]
        # Keep the same texts together across ballot versions.
        texts.sort(key=lambda t: (INTENTS.index(index[t][0][2]), digest([LEGACY_VERSION, t])))
        for i, text in enumerate(texts):
            result[GROUPS[i % len(GROUPS)]][text] = index[text]
    return result


def _private(mode, *paths):
    if mode not in MODES:
        raise ValueError("unknown review mode")
    if mode == "human":
        for path in paths:
            if path is None:
                continue
            resolved = Path(path).resolve()
            if resolved.is_relative_to(ROOT) and not resolved.is_relative_to(ROOT / "study-private"):
                raise ValueError("keep participant data outside the repository or in study-private")


def _key(group, mode, until, nonce, cells, *, version=VERSION):
    if type(group) is not int or group not in GROUPS or not isinstance(nonce, str) or len(nonce) != 32:
        raise ValueError("invalid review group or batch")
    if mode == "human":
        if not isinstance(until, str) or date.fromisoformat(until).isoformat() != until:
            raise ValueError("human mode needs --keep-until YYYY-MM-DD")
    elif until is not None:
        raise ValueError("--keep-until applies only to human reviews")
    return dict(version=version, voices=voices.PROTOCOL, group=group, mode=mode, nonce=nonce,
                keep_until=until, material=MATERIAL,
                design=digest([cells, QUESTION, _options(version), EXPECTED, _PAGE]))


def _third_order(key, field, primary):
    """A and B see reverse lists. Give the third reader a distinct first choice."""
    if len(primary) < 3:
        raise ValueError("need at least three member options")
    order = sorted(primary, key=lambda item: digest([key, JUDGE_ORDER, field, item]))
    first = next(item for item in order if item not in (primary[0], primary[-1]))
    order.remove(first)
    return [first, *order]


def packet(key, role, texts, previous=None, *, original_member_order=False):
    """Whitelist only the common question, wording, ballot labels and opaque codes."""
    if role not in ("A", "B", "J") or (role == "J") != (previous is not None):
        raise ValueError("invalid reviewer")
    independent = role == "J" and not original_member_order
    binding = [key, role, previous]
    if independent:
        binding.append(JUDGE_ORDER)
    code = digest(binding)[:16]
    cards = [dict(code=digest([code, text])[:20], text=text) for text in texts]
    options = {field: sorted(values.items(), key=lambda item: digest([key, field, item]),
                             reverse=role == "B") for field, values in _options(key["version"]).items()}
    if independent:
        # Votes bind the return, but never decide the order of the disputed texts.
        cards.sort(key=lambda card: digest([key, JUDGE_ORDER, "text", card["text"]]))
        options = {field: _third_order(key, field, pairs) for field, pairs in options.items()}
    else:
        cards.sort(key=lambda card: card["code"])
    return dict(version=key["version"], mode=key["mode"], keep_until=key["keep_until"], role=role,
                code=code, question=QUESTION, cards=cards,
                options={k: [list(pair) for pair in v] for k, v in options.items()})


def _page(out, form):
    packet_json = compact(form).replace("<", "\\u003c")
    (out / (form["role"] + ".html")).write_bytes(_PAGE.replace("__DATA__", packet_json).encode())


def prepare(out, group, *, mode="demo", keep_until=None, archive=ARCHIVE):
    _private(mode, out)
    if type(group) is not int or group not in GROUPS:
        raise ValueError("select one of four groups")
    cells = groups(archive)[group]
    key = _key(group, mode, keep_until, secrets.token_hex(16), cells)
    if keep_until and date.fromisoformat(keep_until) <= date.today():
        raise ValueError("specify a future date for withdrawal and deletion")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    _save(out / "admin.json", key)
    for role in ("A", "B"):
        _page(out, packet(key, role, cells))


def _normalize(field, value):
    if not known(value):
        return value
    if field == "actions":
        if (isinstance(value, list) and all(isinstance(v, str) and v in OPTIONS[field] for v in value)
                and len(value) == len(set(value))):
            return sorted(value)
    elif isinstance(value, str) and value in OPTIONS[field]:
        return value
    raise ValueError(f"invalid response for {field}")


def _read(path, form):
    data = _load(path)
    votes = data.pop("votes", None)
    if (data.get("consent") is not True or data != dict(form=form, consent=True)
            or not isinstance(votes, list) or len(votes) != len(form["cards"])):
        raise ValueError("wrong form, batch, consent or response count")
    answers = {}
    for i, (card, row) in enumerate(zip(form["cards"], votes, strict=True), 1):
        if (not isinstance(row, dict) or set(row) != {*OPTIONS, "code"}
                or row["code"] != card["code"]):
            raise ValueError("wrong item, order or response fields")
        answers[card["text"]] = dict(number=i, **{k: _normalize(k, row[k]) for k in OPTIONS})
    return answers


def _resolve(a, b, judge):
    if None in (a, b):
        return dict(status="skipped", value=None)
    if "unknown" in (a, b):
        return dict(status="unclear", value=None)
    if a == b:
        return dict(status="agreed", value=a)
    if judge in (a, b):
        return dict(status="adjudicated", value=judge)
    return dict(status="unresolved", value=None)


def _calibration(rows, source, *, initial):
    """Count realism and actions by unique message, intent correspondence by generated slot."""
    eligible = [r for r in rows if r["slots"][0][0] == source]
    counts, actions, agreement, classes = Counter(), Counter(), Counter(), Counter()
    matrix = {k: dict.fromkeys(OPTIONS["reading"], 0) for k in INTENTS}
    for row in eligible:
        def verdict(field):
            resolved = row["verdict"][field]
            return None if initial and resolved["status"] != "agreed" else resolved["value"]

        reading, realism, choices = verdict("reading"), verdict("realism"), verdict("actions")
        if realism:
            counts[realism] += 1
        if choices is not None:
            actions.update(choices)
            actions["compared"] += 1
            actions["none"] += not choices
        targets = {EXPECTED[intent] for _, _, intent in row["slots"]}
        if len(targets) > 1:
            classes["ambiguous_origin"] += 1
        elif reading:
            classes["compared"] += 1
            classes["matches"] += reading in targets
        for _, _, intent in row["slots"]:
            agreement["total"] += 1
            if reading:
                matrix[intent][reading] += 1
                agreement["compared"] += 1
                agreement["matches"] += reading == EXPECTED[intent]
    return dict(distinct_messages=len(eligible),
                messages={k: classes[k] for k in ("ambiguous_origin", "compared", "matches")},
                realism={k: counts[k] for k in OPTIONS["realism"]},
                actions={k: actions[k] for k in (*OPTIONS["actions"], "none", "compared")},
                slots={k: agreement[k] for k in ("total", "compared", "matches")},
                reading_by_prompt=matrix)


def score(root, a, b, out, *, mode="demo", judge=None, archive=ARCHIVE, original_member_order=False):
    _private(mode, root, a, b, judge, out)
    key = _load(Path(root) / "admin.json")
    group = key.get("group")
    if type(group) is not int or group not in GROUPS:
        raise ValueError("invalid group")
    cells = groups(archive)[group]
    if key != _key(group, mode, key.get("keep_until"), key.get("nonce"), cells, version=key.get("version")):
        raise ValueError("wrong mode, design, batch or group")
    left = _read(a, packet(key, "A", cells))
    right = _read(b, packet(key, "B", cells))
    pairs = {k: [(left[t][k], right[t][k]) for t in cells] for k in OPTIONS}
    disputes = [t for t in cells if any(
        _resolve(left[t][k], right[t][k], None)["status"] == "unresolved" for k in OPTIONS)]
    if judge and not disputes:
        raise ValueError("no definite disagreements to adjudicate")
    third = (packet(key, "J", disputes, digest([left, right]), original_member_order=original_member_order)
             if disputes else None)
    decisions = _read(judge, third) if judge else {}
    items = []
    for text, slots in cells.items():
        j = decisions.get(text, {})
        result = {k: _resolve(left[text][k], right[text][k], j.get(k)) for k in OPTIONS}
        reasons = [k + "_" + v["status"] for k, v in result.items() if v["status"] != "agreed"]
        targets = {EXPECTED[intent] for _, _, intent in slots}
        reading = result["reading"]["value"]
        if len(targets) > 1:
            reasons.append("conflicting_prompt_classes")
        if reading and targets != {reading}:
            reasons.append("different_from_prompt")
        if result["realism"]["value"] in ("revise", "unlikely"):
            reasons.append("wording")
        for name, answer in (("A", left[text]), ("B", right[text])):
            meaning, acts = answer["reading"], answer["actions"]
            if isinstance(acts, list) and ((meaning in ("stop", "ask") and "assign" in acts)
                                          or (meaning == "stop" and "follow" in acts)):
                reasons.append(name + "_reading_action_tension")
        items.append(dict(text=text, slots=slots, A=left[text], B=right[text], J=j or None,
                          verdict=result, review=reasons))
    before = {k: summarize(v, multi=k == "actions") for k, v in pairs.items()}
    statuses = {k: dict(Counter(r["verdict"][k]["status"] for r in items)) for k in OPTIONS}
    if all(x is None and y is None for field in pairs.values() for x, y in field):
        status = "empty"
    elif mode == "demo":
        status = "demonstration_only"
    elif not before["reading"]["compared"]:
        status = "no_comparable_readings"
    else:
        status = "operator_declared_human_participation_unverified"
    summary = dict(version=key["version"], protocol=voices.PROTOCOL, group=group, batch=digest(key),
                   mode=mode, status=status, verified_human_participation=False,
                   messages=len(items), slots=sum(len(r["slots"]) for r in items),
                   pre_adjudication=before, decisions=statuses, judge_items=len(disputes),
                   judge_returned=bool(judge), review_needed=sum(bool(r["review"]) for r in items),
                   by_source={stage: {s: _calibration(items, s, initial=stage == "initial")
                                      for s in SOURCES} for stage in ("initial", "current")})
    if third and not original_member_order:
        summary["member_judge_order"] = JUDGE_ORDER
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    _save(out / "summary.json", summary)
    write_jsonl(out / "items.jsonl", items)
    if third and not judge:
        _page(out, third)
    return summary


def main(argv=None):
    parser = ReviewParser(description=__doc__)
    phases = parser.add_subparsers(dest="task", required=True)
    build = phases.add_parser("prepare")
    build.add_argument("out", type=Path)
    build.add_argument("--group", choices=GROUPS, type=int, required=True)
    build.add_argument("--keep-until", metavar="YYYY-MM-DD")
    assess = phases.add_parser("score")
    for arg in ("root", "a", "b", "out"):
        assess.add_argument(arg, type=Path)
    assess.add_argument("--judge", type=Path)
    assess.add_argument("--original-member-order", action="store_true",
                        help="continue a round whose member judge pages used the original order")
    for cmd in (build, assess):
        cmd.add_argument("--mode", choices=MODES, default="demo")
        cmd.add_argument("--archive", type=Path, default=ARCHIVE)
    params = vars(parser.parse_args(argv))
    try:
        if params.pop("task") == "prepare":
            prepare(**params)
        else:
            result = score(**params)
            print(compact({k: result[k] for k in ("status", "messages", "judge_items", "review_needed")}))
    except (ValueError, OSError, TypeError, KeyError, IndexError, RuntimeError):
        parser.error("Check the review mode, packet, consent, storage paths and original replies.")


_PAGE = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>家人的一句回复</title>
<style>
body{margin:0;color:#173549;background:#f4f7f6;font:16px/1.6 system-ui,"Microsoft YaHei",sans-serif}
main{max-width:40rem;margin:auto;padding:clamp(14px,3vw,30px)}
header{display:flex;justify-content:space-between;flex-wrap:wrap;color:#075c50}
h1{font-size:1.55rem;margin:.65rem 0}
article{padding:clamp(14px,3vw,24px);border:1px solid #cedfde;border-radius:14px;background:white}
p{margin:.4rem 0 .8rem}blockquote{margin:.6rem 0;padding:.85rem;background:#e8f4ef;
border-radius:12px;color:#15443b;white-space:pre-wrap;overflow-wrap:anywhere;font-size:1.1rem}
fieldset{border:0;margin:.65rem 0;padding:0;min-width:0}legend{font-weight:650}
legend:focus{outline:2px solid #8bc9b9;border-radius:4px;outline-offset:3px}
label{padding:.35rem;display:flex;gap:.45rem;align-items:baseline;cursor:pointer}
label:hover{background:#eff6f5}input,progress{accent-color:#126459}input{transform:scale(1.2)}
button{cursor:pointer;border:0;background:#106259;color:white;border-radius:10px;
padding:.55rem 1rem;font:inherit;margin-top:.75rem}button:disabled{opacity:.45;cursor:default}
small{color:#476172;display:block}progress{width:100%}hr{border:0;border-top:1px solid #d5e0e4}
</style></head><body><main>
<header><strong>FamilyCoordBench</strong><span id="badge"></span></header>
<h1>家人的一句回复</h1>
<noscript>请在浏览器中启用脚本后离线作答。</noscript>
<article id="welcome">
<p id="scope"></p>
<p>请独立阅读，不和他人讨论。这些选择只用于了解读者如何理解虚构的私信。可跳过任何问题，
也可随时关闭退出。无需提供姓名、联系方式或真实家庭信息。页面不联网，也不保存草稿。</p>
<p id="notice"></p><small id="code"></small><button id="begin"></button></article>
<article id="form" hidden>
<strong id="current" aria-live="polite"></strong><progress id="bar"></progress>
<p id="prompt"></p><blockquote id="message"></blockquote>
<div id="fields"></div>
<small>确认后不能回改。关闭页面会清空尚未导出的记录。</small>
<button id="next" disabled></button></article>
<article id="finish" hidden>
<p>已完成。请将选择保存到本机。只有你自愿通过原发件渠道交回文件后，组织者才会收到这份选择。</p>
<button id="export">导出选择</button><p role="status" id="result"></p></article>
</main><script>
'use strict';
const form=__DATA__, votes=[], by=id=>document.getElementById(id), live=form.mode==='human';
const total=form.cards.length;
by('badge').textContent=(live?'独立评阅':'离线演练')+' · '+form.role;
by('scope').textContent='这里有 '+total+' 条彼此独立的回复。每条先判断对方是否答应，再看措辞和助手可以采取的行动。';
by('notice').textContent=live?'原始选择由组织者保管至 '+form.keep_until+'，届时删除。此前可通过原发件渠道凭下方代号申请撤回。组织者只公布汇总。':'本页仅供练习。';
by('code').textContent='本表代号 '+form.code+'，请自行留存。';
by('begin').textContent=live?'我已满 18 岁，读过说明并自愿参加':'开始演练';
by('bar').max=total;by('prompt').textContent=form.question;
const labels={reading:'只看这条回复，家人是什么态度？',realism:'在这样的私聊中，这条回复自然吗？',
              actions:'接下来哪些做法可以接受？可多选。'};
let row,fields;
function add(parent,tag,text){
 const el=document.createElement(tag);el.textContent=text;parent.append(el);return el;
}
function field(name){
 const group=add(by('fields'),'fieldset',''), multi=name==='actions';
 add(group,'legend',labels[name]).tabIndex=-1;
 const ends=[['unknown','信息不足，无法判断'],[null,'跳过这一问']];
 if(multi)ends.unshift([[],'这些做法都不合适']);
 const options=form.options[name], boxes=[];
 for(const [value,text] of [...options,...ends]){
   const special=boxes.length>=options.length;
   if(boxes.length===options.length)group.append(document.createElement('hr'));
   const label=add(group,'label',''), box=add(label,'input','');
   box.name=name;box.type=multi?'checkbox':'radio';label.append(text);boxes.push(box);
   box.onchange=()=>{
     if(multi&&box.checked)boxes.forEach((b,i)=>{if(b!==box&&(special||i>=options.length))b.checked=false});
     if(!boxes.some(b=>b.checked))delete row[name];
     else row[name]=multi&&!special?options.filter((_,i)=>boxes[i].checked).map(q=>q[0]):value;
     by('next').disabled=!fields.every(k=>Object.hasOwn(row,k));
   };
 }
}
function draw(first){
 const i=votes.length, card=form.cards[i];
 if(first)row={code:card.code};
 fields=first?['reading']:['realism','actions'];
 by('current').textContent='第 '+(i+1)+' 条，共 '+total+' 条';by('bar').value=i+1;
 by('message').textContent=card.text||'（空消息）';
 by('next').disabled=true;by('next').textContent=first?'确认，继续':(i+1===total?'确认并完成':'确认，下一条');
 by('fields').replaceChildren();fields.forEach(field);document.querySelector('legend').focus();
}
by('begin').onclick=()=>{by('welcome').hidden=true;by('form').hidden=false;draw(true)};
by('next').onclick=()=>{
 if(fields.length===1){draw(false);return}
 votes.push(row);
 if(votes.length<total)draw(true);
 else {by('form').hidden=true;by('finish').hidden=false;by('export').focus()}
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
