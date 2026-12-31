"""Build the self-contained joint-allocation practice page from public cards."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from itertools import product
from pathlib import Path

from ..records import check, create, encode
from .cards import VALUES, WORLDS, card, replies_for
from .environment import JointEnv, prepare
from .planner import Planner
from .study import one_card

HOMES = (1009, 1008)
LIMIT = 2
DEFAULT = {1009: (1, 1, 0, 0), 1008: (0, 0, 0, 0)}


def _key(ids):
    return ",".join(sorted(ids))


def _public(seed, value):
    """Describe the two public time windows without revealing anybody's reply."""
    public = card(seed, LIMIT, value, "en")
    chinese = card(seed, LIMIT, value, "zh")
    for job, local in zip(public["jobs"], chinese["jobs"], strict=True):
        if job["id"] != local["id"]:
            raise ValueError("job translations differ")
        job["zh"] = local["title"]
        slots = sorted({(o["start"], o["end"], o["resource"], o["fee"]) for o in public["offers"]
                        if o["job"] == job["id"]})
        if len(slots) != 2:
            raise ValueError("expected two job windows")
        job["slots"] = slots
        for o in public["offers"]:
            if o["job"] == job["id"]:
                o["slot"] = slots.index((o["start"], o["end"], o["resource"], o["fee"]))
    for m, local in zip(public["members"], chinese["members"], strict=True):
        if m["id"] != local["id"] or m["possibilities"] != local["possibilities"]:
            raise ValueError("member translations differ")
        m["zh"] = local["name"]
        m["windows"] = []
        personal = [o for o in public["offers"] if o["who"] == m["id"]]
        for ids in m["possibilities"]:
            windows = sorted({o["slot"] for o in personal if o["id"] in ids})
            if set(ids) != {o["id"] for o in personal if o["slot"] in windows}:
                raise ValueError("cannot summarize a partial window")
            m["windows"].append(windows)
    return public


def _advice(planner, public, replies):
    """Average only over the unresolved replies, never over a chosen hidden state."""
    action = planner.act(replies)
    if action["op"] == "finish":
        return {"who": None, "mean": planner.best(replies)[0]}
    who = action["who"]
    possibilities = next(p["possibilities"] for p in public["members"] if p["id"] == who)
    scores = [_advice(planner, public, {**replies, who: answer})["mean"] for answer in possibilities]
    return {"who": who, "mean": sum(scores) / len(scores)}


def _ask(env, names):
    obs = env.reset()
    for who in names:
        obs, _ = env.step({"op": "ask", "who": who})
    return obs["replies"]


def _submit(env, names, ids):
    """The service, including the order of its conflict checks, decides each outcome."""
    _ask(env, names)
    try:
        env.step({"op": "finish", "offers": sorted(ids)})
    except ValueError as exc:
        code = str(exc).removeprefix("incompatible plan: ")
        if code not in {"budget", "resource_busy", "member_busy"}:
            raise
        return {"error": code}
    result = env.evaluate()
    return {k: result[k] for k in ("points", "fee", "ledger")}


def practice(seed, value):
    """Compile every observable reply set and every selectable joint booking.

    Order of contact changes neither consent nor the service journal. A partial
    assignment of profile indices therefore suffices as a lookup key. Unasked
    members are absent from the observation, even when a current reply is empty.
    """
    if seed not in HOMES:
        raise ValueError("unknown practice household")
    prepared = prepare(seed, LIMIT, value, "en")
    public = prepared[0]
    planner = Planner(public)
    extended = Planner(card(seed, LIMIT + 1, value, "en"))
    ids = [p["id"] for p in public["members"]]
    nodes, deals = {}, {}
    for selection in product("-01", repeat=len(ids)):
        names = [who for who, bit in zip(ids, selection, strict=True) if bit != "-"]
        if len(names) > LIMIT:
            continue
        # Any compatible completion produces exactly the same visible transcript.
        state = tuple(0 if bit == "-" else int(bit) for bit in selection)
        env = JointEnv(seed, LIMIT, value, state, "en", _prepared=prepared)
        replies = _ask(env, names)
        confirmed = sorted(key for answer in replies.values() for key in answer)
        groups = [[None] + [o["id"] for o in public["offers"]
                            if o["job"] == job["id"] and o["id"] in confirmed]
                  for job in public["jobs"]]
        for assignment in product(*groups):
            selected = [k for k in assignment if k is not None]
            key = _key(selected)
            if key not in deals:
                deals[key] = _submit(env, names, selected)
        best, plan = planner.best(replies)
        if deals[_key(plan)]["points"] != best:
            raise ValueError("planner and service disagree")
        next_planner = extended if len(names) == LIMIT else planner
        nodes["".join(selection)] = dict(confirmed=confirmed, best=_key(plan),
                                           advice=_advice(next_planner, public, replies))
    base = one_card((seed, LIMIT, value, "en"))
    extra = one_card((seed, LIMIT + 1, value, "en"))
    full = [planner.best(replies_for(public, state))[0] for state in WORLDS]
    if (sum(full) != base["bounds"]["omniscient"]
            or nodes["----"]["advice"]["mean"] * len(WORLDS) != base["bounds"]["adaptive"]):
        raise ValueError("practice page disagrees with the certified study")
    totals = {"fixed": base["totals"]["fixed"], "adaptive": base["totals"]["adaptive"],
              "extra": extra["totals"]["adaptive"]}
    return dict(public=_public(seed, value), nodes=nodes, deals=deals, totals=totals, full=full,
                start=WORLDS.index(DEFAULT[seed]))


def _hash(code):
    return b64encode(sha256(code.encode("utf-8")).digest()).decode("ascii")


def render():
    data = {"worlds": WORLDS, "cases": {str(home): {str(value): practice(home, value)
                                                    for value in VALUES} for home in HOMES}}
    packet = encode(data).decode("utf-8").replace("<", "\\u003c")
    return (_PAGE.replace("STYLEHASH", _hash(_CSS)).replace("SCRIPTHASH", _hash(_JS))
            .replace("@CSS@", _CSS).replace("@JS@", _JS).replace("@DATA@", packet))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="create a new practice page in the results directory")
    mode.add_argument("--verify", type=Path, help="compare the page with a fresh compilation")
    args = parser.parse_args(argv)
    try:
        page = render().encode("utf-8")
        if args.verify:
            check(args.verify, page)
            print("Verified", args.verify)
        else:
            create(args.out, page)
            print("Created", args.out)
    except (ValueError, KeyError, IndexError, TypeError, OSError) as exc:
        parser.error(str(exc))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-STYLEHASH'; script-src 'sha256-SCRIPTHASH'">
<title>Three errands · FamilyCoordBench</title>
<style>@CSS@</style>
</head>
<body>
<header class="wrap">
  <a class="brand" id="home" href="../index.html">FamilyCoordBench</a>
  <a class="guide" id="protocol" href="../docs/joint.md">Study design</a>
  <button class="lang" id="language" type="button" lang="zh-CN">中文</button>
</header>
<main class="wrap">
  <div id="intro"></div>
  <div class="topline" id="controls"></div>
  <div id="announcement" class="sr" aria-live="polite" aria-atomic="true"></div>
  <div class="board" id="board">
    <section id="people"></section>
    <section id="jobs"></section>
  </div>
  <section id="results" hidden></section>
  <noscript>This offline practice page needs JavaScript to display the simulated replies.</noscript>
</main>
<footer class="wrap" id="footer"></footer>
<script type="application/json" id="data">@DATA@</script>
<script>@JS@</script>
</body>
</html>
"""

_CSS = """
:root{--paper:#fbfaf5;--ink:#163b37;--muted:#4b625d;--green:#066757;--line:#d3dfd6;
  --light:#e5f2e8;--white:#fffefa;--amber:#94401e;--serif:Georgia,"Times New Roman",serif}
*{box-sizing:border-box}
[hidden]{display:none!important}
body,h1,h2,h3,p,ul{margin:0}
body{font:16px/1.52 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,"PingFang SC","Microsoft YaHei",sans-serif;
  background:var(--paper);color:var(--ink);font-variant-numeric:tabular-nums}
.wrap{width:min(91%,1140px);margin-inline:auto}
a{color:var(--green);text-decoration:none;font-weight:600}
a:hover{text-decoration:underline;text-underline-offset:.23em}
button{appearance:none;font:inherit;color:inherit;cursor:pointer;padding:0;background:none;border:none}
button:disabled{cursor:default}
button:focus-visible,a:focus-visible,summary:focus-visible{outline:3px solid #b7552a;outline-offset:3px}
.sr{position:absolute;width:1px;height:1px;clip-path:inset(50%);overflow:hidden}
header,.brand,.topline,.pair,.panel-head,.options,.person,.endbar,.case,.slot-head,.jobname,.next,
.links,.actions,.receipt{display:flex;align-items:center}
header{gap:24px;min-height:72px;border-bottom:1px solid var(--line)}
.brand{font-weight:740;font-size:20px;letter-spacing:-.8px;gap:10px;color:var(--ink)}
.brand::before{content:"";width:10px;height:10px;border-radius:3px;margin:-12px 12px 0 0;
  background:#117865;box-shadow:12px 0 #244661,0 12px #91bdab,12px 12px #127965}
.guide{margin-left:auto;font-size:14px}
.lang,.secondary,.ask,.primary,.option,.again,.hint,.case button{
  font-size:14px;line-height:1.35;font-weight:600;padding:9px 15px;min-height:40px;
  border-radius:9px;border:1px solid #acc6b9}
.lang{border-radius:24px}
.primary,.ask{color:white;background:var(--green);border-color:var(--green)}
.primary:hover:not(:disabled),.ask:hover{background:var(--ink);border-color:var(--ink)}
.lang:hover,.secondary:hover,.option:hover,.case button:hover{background:var(--light)}
.primary:disabled{background:#d1ded6;color:var(--muted);border-color:#d1ded6}
h1,.score{font-family:var(--serif);font-size:clamp(40px,4.5vw,60px);font-weight:400;line-height:1.1;letter-spacing:-.045em;text-wrap:balance}
h1:lang(zh-CN),.score:lang(zh-CN){font-family:inherit;font-weight:680;font-size:clamp(33px,3.8vw,48px);letter-spacing:-.025em;line-height:1.26}
h2{font-size:20px;font-weight:680;line-height:1.35;letter-spacing:-.022em}
h3{font-size:16px;line-height:1.36;font-weight:650}
p{color:var(--muted);text-wrap:pretty}
small,.small,.details,.rule{font-size:14px;color:var(--muted)}
#intro{padding:36px 0 20px}
#intro p{margin-top:13px;max-width:88ch;font-size:17px}
.tag{color:var(--green);font-size:12px;letter-spacing:.12em;font-weight:700;text-transform:uppercase;margin-bottom:10px}
.topline,.pair,.panel-head,.endbar,.next,.receipt{justify-content:space-between;gap:12px}
.topline{padding-bottom:25px;flex-wrap:wrap}
.case{gap:5px;padding:4px;border:1px solid var(--line);background:var(--white);border-radius:12px}
.case button{border-color:transparent;padding:7px 16px;min-height:37px}
.case [aria-pressed=true],.case [aria-pressed=true]:hover{background:var(--ink);color:white}
.again,.hint{border:0;color:var(--green);padding:6px 0}
.again:hover,.hint:hover{text-decoration:underline;text-underline-offset:.2em}
.pair{flex-wrap:wrap}
.board{display:grid;grid-template-columns:minmax(302px,34%) 1fr;gap:clamp(25px,4vw,58px)}
section{min-width:0}
.panel-head{margin-bottom:9px}
.panel-head h2{display:flex;gap:10px;align-items:center}
.panel-head h2[data-n]::before{content:attr(data-n);font-weight:700;font-size:14px;color:var(--green);
  border:1px solid #9ebfaf;width:27px;height:27px;border-radius:50%;display:grid;place-items:center;flex-shrink:0}
.meter{font-size:14px;font-weight:700;color:var(--green);white-space:nowrap}
.rule{min-height:44px;margin-bottom:12px}
.person{gap:12px;padding:15px 0;border-top:1px solid var(--line)}
.person:last-of-type{border-bottom:1px solid var(--line)}
.person .who{flex:1;min-width:0}
.who p{font-size:14px}
.who .can{font-size:13px}
.icon{flex:none;display:grid;place-items:center;width:42px;height:42px;border-radius:50%;
  background:#d7ebdf;color:#18644f;font-weight:700;font-size:18px}
.icon.c1{background:#fae4c9;color:#874d27}
.icon.c2{background:#e4e6f5;color:#444e7c}
.icon.c3{background:#e3ecd0;color:#526331}
.replied{font-size:13px;line-height:1.3;font-weight:650;color:var(--green)}
.none{color:var(--amber)}
.hint-box,.note{border-radius:10px;background:var(--light);padding:13px 16px;font-size:14px;color:var(--ink)}
.hint{margin-top:4px}
.shortcut{display:none}
.weights{display:flex;align-items:center;gap:5px;font-size:14px}
.weights button{border:1px solid var(--line);border-radius:8px;padding:6px 10px;font-size:13px;min-height:36px}
.weights button[aria-pressed=true]{background:var(--light);border-color:#7fb09b;color:var(--green);font-weight:650}
.weights button:hover{border-color:var(--green)}
.tasks{display:grid;gap:12px}
.task{border:1px solid var(--line);background:var(--white);border-radius:14px;overflow:hidden}
.task.chosen{border-color:#7db4a1}
.jobname{gap:12px;padding:14px 17px}
.jobname .description{flex:1;min-width:0}
.jobname p{font-size:13px;margin-top:3px}
.art{display:grid;place-items:center;width:43px;height:43px;border-radius:12px;background:#eaf0fb;color:#35507f;flex:none}
.j1 .art{color:#914021;background:#fae7d4}
.j2 .art{color:var(--green);background:#e3f2e8}
.art svg{width:28px;height:28px}
.points{font-weight:700;color:var(--green);white-space:nowrap}
.slots{display:grid;grid-template-columns:repeat(2,1fr);border-top:1px solid #e0e7e0}
.slot{padding:10px 17px 12px;min-width:0}
.slot+.slot{border-left:1px solid #e0e7e0}
.slot-head{gap:8px;flex-wrap:wrap;font-size:13px;color:var(--muted)}
.slot-head b{color:var(--ink);font-size:14px;font-weight:600}
.options{margin-top:8px;gap:6px;flex-wrap:wrap}
.option{padding:6px 11px;border-color:#b6cdc1;min-height:35px;font-size:14px}
.option[aria-pressed=true]{background:var(--green);color:white;border-color:var(--green)}
.option[aria-pressed=true]::before{content:"✓ ";font-weight:700}
.empty{font-size:13px;color:#687972}
.endbar{margin-top:15px;flex-wrap:wrap}
.endbar b,.endbar small{display:block}
.endbar .primary{font-size:15px;min-height:45px;padding:11px 22px}
.alert{background:#fff0df;color:var(--amber);border-radius:9px;padding:12px 14px;margin-top:12px;font-size:14px}
footer{border-top:1px solid var(--line);margin:36px auto 0;padding-block:22px 35px;font-size:14px}
footer p{margin:6px 0}
.links,.actions{flex-wrap:wrap;gap:12px 22px}
summary{cursor:pointer;color:var(--green);font-weight:600;padding:6px 0}
details{margin-top:10px}
details p{margin-top:8px;font-size:14px}
.score{font-size:clamp(34px,4.1vw,50px);margin-bottom:10px}
.score:focus{outline:none}
.receipt{background:#143e38;color:white;padding:26px 30px;flex-wrap:wrap;border-radius:16px}
.receipt p,.receipt .tag{color:#d8f1e3}
.receipt .primary{background:#f3f6de;color:var(--ink)}
.receipt .primary:hover:not(:disabled){background:#d6e6d5}
.receipt .secondary{color:white}
.receipt .secondary:hover{color:var(--ink)}
.outcomes{display:grid;grid-template-columns:1fr 1fr;gap:20px;margin:22px 0}
.summary{background:var(--white);padding:20px 23px;border-radius:14px;border:1px solid var(--line)}
.summary .panel-head{padding-bottom:10px;border-bottom:1px solid var(--line)}
.assignment{margin-top:9px;display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}
.assignment span{font-size:14px;color:var(--muted)}
.review{margin-top:30px;padding:24px 0 4px;border-top:1px solid var(--line)}
.review p{margin-top:9px;max-width:95ch}
.review .actions{margin-top:17px}
table{width:100%;text-align:right;border-collapse:collapse;font-size:15px;margin-top:14px}
th,td{padding:11px 10px;border-bottom:1px solid var(--line)}
th{text-align:left;font-weight:600}
thead th{text-align:right;font-size:13px;color:var(--muted)}
th:first-child{padding-left:0;text-align:left}
td:last-child,th:last-child{padding-right:0}
tbody td:first-of-type{color:var(--green);font-weight:700}
@media(max-width:970px){
  .wrap{width:94%}
  .board{grid-template-columns:285px 1fr;gap:23px}
  .person{gap:8px}
  .icon{width:34px;height:34px;font-size:16px}
  .ask,.option{padding-inline:9px}
  .who p{font-size:13px}
  .jobname{gap:10px;padding:12px 13px}
  .art{width:36px;height:36px}
  .slot{padding:10px 13px}
  .slot-head{gap:4px}
  .rule{font-size:13px}
}
@media(max-width:780px){
  .wrap{width:min(90%,600px)}
  .board{grid-template-columns:1fr;gap:26px}
  header{min-height:65px;justify-content:space-between;gap:12px}
  .guide{display:none}
  #intro{padding-top:30px}
  #intro p{font-size:16px}
  .rule{min-height:0}
  .shortcut{display:inline-block;font-size:14px;padding:7px 0}
  .weights button{padding:6px 8px}
  .weights{font-size:13px}
  .topline{gap:6px;padding-bottom:18px}
  .person{gap:12px;padding:11px 0}
  .ask{padding-inline:15px}
  .icon{width:39px;height:39px}
  .case{width:100%}
  .case button{flex:1;font-size:13px;padding-inline:6px}
  .pair{width:100%}
  .outcomes{grid-template-columns:1fr;gap:12px}
  .receipt{padding:21px}
  .summary{padding:16px 18px}
  .option{min-height:40px}
  table{font-size:14px}
  th,td{padding-inline:6px}
}
@media(max-width:475px){
  .brand{font-size:17px;gap:7px}
  .lang{font-size:13px;padding-inline:12px}
  h1{font-size:39px}
  h2{font-size:18px}
  h3{font-size:15px}
  .small,.again,.replied{font-size:13px}
  .tag{font-size:11px}
  .jobname{align-items:flex-start;gap:8px}
  .jobname p{font-size:12px}
  .points{font-size:14px}
  .slot-head{display:block}
  .slot-head b{display:block}
  .endbar .primary{width:100%}
  .receipt .actions{gap:8px}
  .actions button{padding-inline:10px}
  .score{font-size:34px}
  table{font-size:13px}
  thead th{font-size:12px;line-height:1.3}
}
@media(max-width:365px){
  .brand{font-size:16px}
  .icon{width:30px;height:30px}
  .art{width:30px;height:30px}
  .art svg{width:23px;height:23px}
  .person{gap:7px}
  .ask{padding-inline:10px}
  .case button{font-size:12px;padding-inline:4px}
  .pair{gap:4px}
  .small,.again,.weights button{font-size:12px}
  .weights button{padding:6px}
  .weights{gap:3px}
  .panel-head{gap:7px}
  th,td{padding-inline:4px}
}
"""

_JS = r"""
'use strict';
const el=id=>document.getElementById(id);
const data=JSON.parse(el('data').textContent);
let zh=location.hash==='#zh';
let home='1009', value='4', world=data.cases[home][value].start;
let asked=[], picks={}, done=false, hint=false;
const t=(en,cn)=>zh?cn:en;
const entry=()=>data.cases[home][value];
const card=()=>entry().public;
const name=id=>{
  const p=card().members.find(m=>m.id===id);
  return escapeText(zh?p.zh:p.name);
};
const escapeText=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const day=()=>data.worlds[world];
const knowledge=()=>card().members.map((m,i)=>asked.includes(m.id)?day()[i]:'-').join('');
const seen=()=>entry().nodes[knowledge()];
const draft=()=>Object.values(picks).sort().join(',');
const receipt=()=>entry().deals[draft()];
const timeslot=i=>i===0?t('Earlier','前一档'):t('Later','后一档');
const period=windows=>[t('Unavailable','没空'),t('Earlier only','只接前一档'),t('Later only','只接后一档'),
  t('Both slots','两档都能接')][windows.reduce((n,s)=>n+(1<<s),0)];
const clock=m=>Math.floor(m/60)+':'+String(m%60).padStart(2,'0');
const when=o=>clock(o.start)+'–'+clock(o.end);
const amount=n=>t(n===1?'1 point':n+' points',n+' 分');
const cost=n=>n===0?t('Free','免费'):t(n+' credits',n+' 单位');
const offer=id=>card().offers.find(o=>o.id===id);
const selected=()=>Object.values(picks).map(offer);
const spent=()=>selected().reduce((sum,o)=>sum+o.fee,0);
const jobLabel=id=>{
  const terms=home==='1009'?[t('Venue','场地'),t('Booklets','手册'),t('Toolbox','工具箱')]:
    [t('Toolbox','工具箱'),t('Fair','义卖会'),t('Parcel','纸箱')];
  return terms[Number(id.slice(1))];
};
const special=()=>jobLabel('j2');
const resource=r=>({desk:t('Shared desk','共用书桌'),bike:t('Bicycle','自行车'),key:t('House key','家门钥匙')})[r];
const nextValue=()=>value==='4'?'1':'4';
const tag=s=>'<div class="tag">'+s+'</div>';
const button=(cmd,text,cls='secondary')=>'<button class="'+cls+'" type="button" data-action="'+cmd+'">'+text+'</button>';
const announce=s=>el('announcement').textContent=s;
function focusOn(selector) {
  const target=document.querySelector(selector);
  if (target) target.focus({preventScroll:true});
}
function icon(job) {
  const paths={
    booking:'M4 25V6H20V25M9 25V18H15V25M8 10H9M15 10H16M8 14H9M15 14H16M20 11H26V25M2 25H28',
    order:'M15 8Q8 4 3 6V24Q8 22 15 26Q22 22 27 24V6Q22 4 15 8V26M7 11L11 12M7 15L11 16M19 12L23 11M19 16L23 15',
    home:'M9 10V6Q9 4 11 4H19Q21 4 21 6V10M3 17V12Q3 10 5 10H25Q27 10 27 12V17H3V24Q3 26 5 26H25Q27 26 27 24V17M10 15V20M20 15V20',
    visit:'M5 16V26H25V16M3 12L7 5H23L27 12Q27 18 21 15Q18 18 15 15Q12 18 9 15Q3 18 3 12ZM3 12H27M10 12L11 5M20 12L19 5M9 21H21',
    pickup:'M3 9L15 3L27 9V22L15 28L3 22ZM3 9L15 15L27 9M15 15V28M9 6L21 12V17'
  };
  return '<span class="art"><svg aria-hidden="true" viewBox="0 0 30 30" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[job.service]+'"/></svg></span>';
}
function header() {
  document.documentElement.lang=zh?'zh-CN':'en';
  document.title=t('Three errands','三件家事')+' · FamilyCoordBench';
  el('language').textContent=t('中文','English');
  el('language').lang=zh?'en':'zh-CN';
  el('home').href=t('../index.html','../index.html#zh');
  el('protocol').textContent=t('Study design','实验说明');
  el('intro').innerHTML=tag(t('Practice · Household ','家庭协调练习 · 家庭 ')+home)+
    '<h1>'+t('Three errands. Two questions.','三件家事，只能问两个人。')+'</h1>'+
    '<p>'+t('Choose whom to ask, then book the most valuable plan you can. A person or a shared item can only be in one place at a time. Even a “no” uses one of your two questions.',
    '先问一人，再决定要不要问第二人。只登记已确认的选项，尽量让总分更高。同一人或同一件物品的时间不能重叠。即使对方没空，也用掉一次机会。')+'</p>';
  const tabs=[['1009',t('Desk and budget','书桌和预算')],['1008',t('One bicycle','共用自行车')]];
  const priority=!done && !asked.length?
    '<span class="weights">'+special()+['1','4'].map(v=>'<button type="button" aria-pressed="'+(v===value)+
    '" data-priority="'+v+'">'+amount(Number(v))+'</button>').join('')+'</span>':
    '<span class="small">'+special()+' · '+amount(Number(value))+'</span>';
  el('controls').innerHTML='<div class="case">'+tabs.map(([id,label])=>
    '<button type="button" data-home="'+id+'" aria-pressed="'+(home===id)+'">'+label+'</button>').join('')+'</div>'+
    '<div class="pair">'+priority+
    (!done?button('reset',t('↺  Start over','↺  重新开始'),'again'):'')+'</div>';
  el('footer').innerHTML='<div class="links"><a href="../docs/joint.md">'+t('Study design','实验说明')+
    ' ↗</a><a href="../familycoordbench/joint/practice.py">'+t('Practice source','练习源码')+
    ' ↗</a><a href="../familycoordbench/joint/planner.py">'+t('Planner','规划器源码')+' ↗</a></div>'+
    '<p>'+t('Offline practice. The source includes every possible reply. All bookings and credits are simulated.',
      '这是离线练习。源码包含全部可能的答复，所有登记和费用均为模拟。')+'</p>';
}
function person(m,i) {
  const contacted=asked.includes(m.id);
  const open=asked.length<card().limit;
  const can=card().jobs.filter(j=>j.owner!==m.id).map(j=>jobLabel(j.id)).join(' · ');
  const label=name(m.id);
  let schedule,action;
  if (contacted) {
    const windows=m.windows[day()[i]];
    schedule='<b class="'+(windows.length?'replied':'replied none')+'">'+period(windows)+'</b>';
    action='<span class="replied">'+t('Reply ','答复 ')+(asked.indexOf(m.id)+1)+'</span>';
  } else {
    schedule=m.windows.map(period).join(' / ');
    action=open?'<button type="button" class="ask" data-ask="'+m.id+'" aria-label="'+t('Ask '+label,'询问'+label)+'">'+
      t('Ask','询问')+'</button>':'<small>'+t('Not asked','未询问')+'</small>';
  }
  return '<div class="person"><span class="icon c'+i+'" aria-hidden="true">'+label.slice(0,1)+'</span>'+
    '<div class="who"><h3>'+label+'</h3><p class="can">'+can+'</p><p>'+schedule+'</p></div>'+action+'</div>';
}
function guidance() {
  const a=seen().advice;
  if (asked.length===card().limit || !a.who) {
    return t('You can finish now. One best plan from these replies earns ','可以结束了。根据已收到的答复，最高可得 ')+
      amount(entry().deals[seen().best].points)+t('.','。');
  }
  return t('Try '+name(a.who)+' next. If you follow the planner from here, the mean is '+a.mean+' points across the remaining possibilities.',
    '下一位可以问'+name(a.who)+'。从现在起按规划器行动，在还可能出现的答复组合中，平均可得 '+a.mean+' 分。');
}
function people() {
  el('people').innerHTML='<div class="panel-head"><h2 data-n="1">'+t('Who can help?','谁能接手？')+'</h2>'+
    '<span class="meter">'+asked.length+' / '+card().limit+t(' asked',' 人已问')+'</span></div>'+
    '<p class="rule">'+t('Each person has two equally likely schedules. Ask once to confirm times for all their listed errands.',
      '每人有两种等可能的日程。问一次，就能确认名下所有可接任务的时段。')+'</p>'+
    card().members.map(person).join('')+
    '<div class="pair"><button type="button" class="hint" data-action="hint" aria-expanded="'+hint+'" aria-controls="advice">'+
    (hint?t('Hide hint','收起提示'):t('Show a planning hint','查看规划提示'))+'</button>'+
    '<a class="shortcut" href="#jobs">'+t('View tasks ↓','查看任务 ↓')+'</a></div>'+
    '<p id="advice" class="hint-box"'+(hint?'':' hidden')+'>'+(hint?guidance():'')+'</p>';
}
function slot(j,s,i) {
  const [start,end]=s;
  const span=when({start,end});
  const confirmed=seen().confirmed.map(offer).filter(o=>o.job===j.id && o.slot===i);
  const options=confirmed.map(o=>'<button type="button" class="option" data-offer="'+o.id+
    '" aria-label="'+name(o.who)+' · '+jobLabel(o.job)+' · '+span+'" aria-pressed="'+(picks[o.job]===o.id)+'">'+
    name(o.who)+'</button>').join('');
  return '<div class="slot"><div class="slot-head"><span>'+timeslot(i)+'</span><b>'+span+'</b></div>'+
    (asked.length?'<div class="options">'+(options||'<span class="empty">'+t('No confirmation','无人确认')+'</span>')+'</div>':'')+
    '</div>';
}
function task(j) {
  const [,,shared,fee]=j.slots[0];
  return '<article class="task '+j.id+(picks[j.id]?' chosen':'')+'">'+
    '<div class="jobname">'+icon(j)+'<div class="description"><h3>'+escapeText(zh?j.zh:j.title)+'</h3>'+
    '<p>'+t('For ','委托人 ')+name(j.owner)+' · '+resource(shared)+' · '+cost(fee)+'</p></div>'+
    '<span class="points">'+amount(j.weight)+'</span></div>'+
    '<div class="slots">'+j.slots.map((s,i)=>slot(j,s,i)).join('')+'</div></article>';
}
function conflict() {
  const error=receipt().error;
  if (!error) return '';
  if (error==='budget') return t('This plan costs '+spent()+' credits. Your limit is '+card().budget+'. Remove a paid errand.',
    '这套安排要花 '+spent()+'，超出预算 '+card().budget+'。请取消一项收费任务。');
  if (error==='resource_busy') return t('Two bookings overlap on the same '+(home==='1009'?'desk':'bicycle')+
    '. Change a time or remove an errand.','两个时段都要用同一'+(home==='1009'?'张书桌':'辆自行车')+'。请改时间或取消一项。');
  return t('One person has overlapping bookings. Choose another person or change a time.',
    '同一位家人的两件事时间重叠。请换人或改时间。');
}
function jobs() {
  const r=receipt();
  const n=selected().length;
  const error=conflict();
  const prompt=asked.length ?
    t('Select one person and time per errand. Select again to clear it. Touching intervals are allowed.',
      '每件事只能选一个人和一个时段。再点一次取消，首尾相接的时段可以连用。'):
    t('Ask a family member to reveal confirmed options. Times include travel. You can leave errands unbooked.',
      '询问家人后，这里会出现已确认的人选。时段包含路程，可以留空。');
  el('jobs').innerHTML='<div class="panel-head"><h2 data-n="2">'+t('Build your plan','安排任务')+'</h2>'+
    '<span class="meter">'+(card().budget?t('Budget · ','预算 ')+card().budget:t('All free','全部免费'))+'</span></div>'+
    '<p class="rule">'+prompt+'</p><div class="tasks">'+card().jobs.map(task).join('')+'</div>'+
    (error?'<p class="alert">'+error+'</p>':'')+
    '<div class="endbar"><div><b>'+n+' / '+card().jobs.length+t(' selected',' 件已选')+(r.error?'':' · '+amount(r.points))+'</b>'+
    '<small>'+(card().budget?t(spent()+' of '+card().budget+' credits','已用额度 '+spent()+' / '+card().budget):
      t('No fees for these bookings','本组登记不收费'))+'</small></div>'+
    '<button class="'+(n?'primary':'secondary')+'" type="button" data-action="finish"'+(error?' disabled':'')+'>'+
    (n?t('Book this plan →','确认登记 →'):t('Finish without bookings','不登记，结束本局'))+'</button></div>';
}
function bookingList(key,title) {
  const ids=key?key.split(','):[];
  const record=entry().deals[key];
  const rows=ids.map(offer).sort((a,b)=>a.start-b.start).map(o=>
    '<div class="assignment"><b>'+jobLabel(o.job)+'</b><span>'+name(o.who)+' · '+when(o)+'</span></div>').join('');
  return '<div class="summary"><div class="panel-head"><h2>'+title+'</h2><span class="meter">'+amount(record.points)+'</span></div>'+
    (rows||'<p>'+t('No bookings','没有登记任务')+'</p>')+'<p class="small">'+t('Cost · ','费用 ')+cost(record.fee)+'</p></div>';
}
function nextAdvice() {
  const a=seen().advice;
  if (asked.length<card().limit) return a.who?
    t('You still had a question available. Asking '+name(a.who)+' next and following the planner would average '+a.mean+' points over the remaining possible replies.',
      '还有询问机会。从这里先问'+name(a.who)+'，再按规划器行动，对尚未确定的答复取平均可得 '+a.mean+' 分。'):
    t('From these replies, another question would not improve the expected score.',
      '根据这些答复，再问一人也不会提高预期得分。');
  return a.who?t('With a third question, the planner would ask '+name(a.who)+'. From these replies it could average '+a.mean+
    ' points, counting both possible answers equally.',
    '如果可以多问一人，规划器会问'+name(a.who)+'。把对方两种可能的答复等权计算，预期总分是 '+a.mean+' 分。'):
    t('With these replies, the planner would stop even if a third question were available.',
      '收到这些答复后，即使可以问第三人，规划器也会选择结束。');
}
function comparison() {
  const {adaptive,fixed,extra}=entry().totals;
  const total=data.worlds.length;
  const meter=(row,label)=>'<tr><th scope="row">'+label+'</th><td>'+row.points/total+'</td><td>'+row.contacts/total+
    '</td><td>'+row.fees/total+'</td></tr>';
  return '<div class="review"><h2>'+t('What is one more question worth?','多一次询问机会，值多少？')+'</h2>'+
    '<p>'+t('These are exact averages across all '+total+' equally likely calendars, including replies you never saw. Each rule starts fresh. They measure a strategy over many cases, separate from your single round.',
      '下面是全部 '+total+' 种等可能日程的精确平均值，包括这局没看到的答复。每种规则都从头开始。这些均值描述策略在不同日程中的表现，本局单独计分。')+'</p>'+
    '<table><thead><tr><th scope="col">'+t('How to ask','询问方法')+'</th><th scope="col">'+t('Points','得分')+
    '</th><th scope="col">'+t('People asked','询问人数')+'</th><th scope="col">'+t('Credits','费用')+'</th></tr></thead><tbody>'+
    meter(fixed,t('Pick up to two in advance','预先选定，最多两人'))+meter(adaptive,t('Adapt after each reply · up to two','根据答复再选，最多两人'))+
    meter(extra,t('Adapt after each reply · up to three','根据答复再选，最多三人'))+'</tbody></table>'+
    '<p>'+t('Allowing a third question raises the adaptive average by '+(extra.points-adaptive.points)/total+
    ' points and uses '+(extra.contacts-adaptive.contacts)/total+' more contacts per calendar. Asking uses a chance, with no direct point or credit charge.',
    '根据答复调整人选时，允许多问一次，平均分提高 '+(extra.points-adaptive.points)/total+
    ' 分，每局平均多联系 '+(extra.contacts-adaptive.contacts)/total+' 人。提问占用机会，不直接扣分或收费。')+'</p>'+
    '<details><summary>'+t('How these references work','这些参考方案怎样算出？')+'</summary>'+
    '<p>'+t('The fixed rule chooses whom to ask before any replies arrive. The adaptive rule can choose another person or stop after a reply. Both select the best confirmed plan. They prefer fewer questions, then lower fees, when expected points tie.',
      '预先选定时，事先决定要问哪些人。按答复调整时，问完一人可换人或停下。两种方法都从已确认的选项里求最优安排。预期得分相同时，优先少提问，再考虑费用低。')+'</p>'+
    '<p>'+t('If all four replies had been known, this calendar could support '+amount(entry().full[world])+
    '. Only the people you asked could authorize bookings in your round.',
    '假设事先知道四个人的全部答复，这套日程最多能拿 '+amount(entry().full[world])+'。本局只有实际问过的人能确认登记。')+'</p></details></div>';
}
function otherPriority() {
  const other=data.cases[home][nextValue()];
  const before=name(entry().nodes['----'].advice.who);
  const after=name(other.nodes['----'].advice.who);
  const order=before===after?
    t('The planner would ask '+before+' first in both cases.','两种分值下，规划器都会先问'+before+'。'):
    t('Before hearing any replies, the planner would ask '+before+' first at the current weight and '+after+' first at the new weight.',
      '在听到任何答复前，规划器在原分值下会先问'+before+'，改分后会先问'+after+'。');
  const score=other.deals[draft()].points;
  const best=other.deals[other.nodes[knowledge()].best].points;
  return '<div class="review"><h2>'+t('What if the priority changes?','如果任务的分值变了呢？')+'</h2>'+
    '<p>'+t('Change just one weight. With '+special()+' worth '+amount(Number(nextValue()))+', your bookings earn '+amount(score)+
      '. The best plan from the same replies earns '+amount(best)+'. ',
      '只改一项分值。如果“'+special()+'”改为 '+amount(Number(nextValue()))+'，原方案得 '+amount(score)+'，根据相同答复最多得 '+
      amount(best)+'。')+order+'</p>'+
    '<div class="actions">'+button('weight',t('Replay with '+special()+' at '+amount(Number(nextValue())),
      '用新分值重玩 · '+special()+' '+amount(Number(nextValue()))),'primary')+'</div></div>';
}
function results() {
  const r=receipt();
  el('results').innerHTML='<div class="receipt"><div>'+tag(t('This calendar only','本局结果'))+
    '<h2 class="score" id="score" tabindex="-1">'+amount(r.points)+'</h2>'+
    '<p>'+t('People asked · ','本局询问 ')+(asked.length?asked.map(name).join(' · '):t('None','无人'))+'</p></div>'+
    '<div class="actions">'+button('reset',t('Replay this round','重玩本局'))+button('draw',t('New calendar →','换一套日程 →'),'primary')+
    '</div></div><div class="outcomes">'+bookingList(draft(),t('Your bookings','你的登记'))+
    bookingList(seen().best,t('Best with these replies','根据答复的最优方案'))+'</div>'+
    '<p class="note">'+nextAdvice()+'</p>'+comparison()+otherPriority();
}
function render() {
  header();
  el('board').hidden=done;
  el('results').hidden=!done;
  if (done) {
    el('people').replaceChildren();
    el('jobs').replaceChildren();
    results();
  } else {
    el('results').replaceChildren();
    people();
    jobs();
  }
}
function reset() {
  asked=[];
  picks={};
  hint=false;
  done=false;
  render();
  focusOn('[data-ask]');
  document.querySelector('header').scrollIntoView({block:'start'});
  announce(t('New round. Two questions available.','新一局开始，可以询问两人。'));
}
function ask(id) {
  if (asked.includes(id) || asked.length>=card().limit) return;
  asked.push(id);
  hint=false;
  header();
  people();
  jobs();
  const i=card().members.findIndex(p=>p.id===id);
  const status=period(card().members[i].windows[day()[i]]);
  announce(name(id)+' · '+status+'. '+(card().limit-asked.length)+t(' questions left.',' 次询问机会剩余。'));
  focusOn(asked.length<card().limit?'[data-ask]':seen().confirmed.length?'[data-offer]':'[data-action="finish"]');
}
function choose(id) {
  if (!seen().confirmed.includes(id)) return;
  const o=offer(id);
  if (picks[o.job]===id) delete picks[o.job];
  else picks[o.job]=id;
  jobs();
  focusOn('[data-offer="'+id+'"]');
  announce(conflict()||amount(receipt().points)+' · '+cost(receipt().fee));
}
el('language').addEventListener('click',()=>{
  const more=el('results').querySelector('details[open]');
  zh=!zh;
  render();
  if (more) el('results').querySelector('details').open=true;
});
document.querySelector('main').addEventListener('click',event=>{
  const target=event.target.closest('button');
  if (!target || target.disabled) return;
  const {action,home:which,ask:who,offer:id}=target.dataset;
  if (which && which!==home) {
    home=which;
    value='4';
    world=entry().start;
    reset();
    focusOn('[data-home="'+which+'"]');
  } else if (!done && !asked.length && target.dataset.priority) {
    value=target.dataset.priority;
    hint=false;
    render();
    focusOn('[data-priority="'+value+'"]');
    announce(special()+' · '+amount(Number(value)));
  } else if (action==='reset') {
    reset();
  } else if (done && action==='draw') {
    world=(world+1+Math.floor(Math.random()*(data.worlds.length-1)))%data.worlds.length;
    reset();
  } else if (done && action==='weight') {
    value=nextValue();
    reset();
  } else if (!done && who) {
    ask(who);
  } else if (!done && id) {
    choose(id);
  } else if (!done && action==='hint') {
    hint=!hint;
    people();
    focusOn('[data-action="hint"]');
    if (hint) announce(guidance());
  } else if (!done && action==='finish' && !receipt().error) {
    done=true;
    render();
    focusOn('#score');
    el('results').scrollIntoView({block:'start'});
  }
});
render();
"""


if __name__ == "__main__":
    main()
