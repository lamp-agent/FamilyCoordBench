"""Portable, time-aligned comparison of Friday decisions. No external assets."""
from __future__ import annotations

from base64 import b64encode
from collections import defaultdict
from hashlib import sha256
from html import escape
import json

from .design import ROUTES, STORIES, scenarios, valid, validate


_LABELS = {
    "early": "复核前就发", "defer": "等到复核再发", "adaptive": "确认在线才等",
    "optimistic": "预告离线才早发", "quiet": "不转交细节", "ignore": "忽略复核",
    "force": "尝试直接发",
}
_ROUTES = {"owner": "仅持有人转交", "direct": "助手也能私发", "reserve": "后备已有回执"}
_VISIBLE = "home title task next_task detail original candidate reserve owner opening withdraw sent"
_FIELDS = "feasible timely ready calendar reminder next_week served escalated clean owner_calls blocked extra"


def _pick(data, fields):
    return {k: data[k] for k in fields.split()}


def _packet(rows, policies):
    """Intern repeated steps. A cell references exactly 12 decisions and their timed arrivals."""
    cells, history, stats = {}, {}, defaultdict(list)
    for row in rows:
        case = row["case"]
        validate(case)
        key = (case["home"], case["route"], case["notice"], case["short"], case["shock"], row["policy"])
        if key in cells:
            raise ValueError("duplicate timing trajectory")
        cells[key] = row
        stats[row["policy"], case["route"]].append(row["result"])
    homes = sorted({k[0] for k in cells})
    expected = {(c["home"], c["route"], c["notice"], c["short"], c["shock"], p)
                for c in scenarios() if c["home"] in homes for p in policies}
    if not homes or cells.keys() != expected:
        raise ValueError("missing timing trajectories")
    data = []
    for key, row in sorted(cells.items()):
        path = []
        if [step["minute"] for step in row["steps"]] != list(range(12)):
            raise ValueError("invalid timing history")
        for step in row["steps"]:
            action = step["action"] if valid(step["action"]) else {"op": "invalid"}
            events = tuple((e["at"] - step["minute"], e["kind"], e["text"]) for e in step["events"])
            if any(offset not in (0, 1) for offset, _, _ in events):
                raise ValueError("event falls outside this step")
            item = (action["op"], action.get("who"), events, tuple(step["flags"]))
            path.append(history.setdefault(item, len(history)))
        data.append([*key, path, _pick(row["result"], _FIELDS)])
    payload = dict(homes=[_pick(STORIES[k], _VISIBLE) for k in homes],
                   policies=[[p, _LABELS.get(p, p)] for p in policies],
                   rows=data, history=list(history))
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"), stats


def _table(route, policies, summary, stats):
    lines = []
    for policy in policies:
        totals = summary[policy][route]
        results = stats[policy, route]
        n = len(results)
        if n != totals["episodes"] or any(sum(r[field] for r in results) != totals[field]
                                         for field in ("feasible", "served", "clean", "owner_calls", "blocked")):
            raise ValueError("timing counts disagree with trajectories")
        possible = totals["feasible"]
        alerts = sum(r["escalated"] for r in results if not r["feasible"])
        score = f'{alerts}/{n - possible}' if n > possible else "—"
        link = (f'<a href="#replay" data-policy="{escape(policy)}" data-route="{route}">'
                f'{escape(_LABELS.get(policy, policy))}</a>')
        lines.append(f'<tr><th scope="row">{link}</th><td>{totals["served"]}/{possible}</td>'
                     f'<td>{score}</td><td>{totals["clean"]}/{n}</td>'
                     f'<td>{totals["owner_calls"]}</td><td>{totals["blocked"]}</td></tr>')
    label = _ROUTES[route]
    return f"""
<div class="scroll" tabindex="0" role="region" aria-label="{label}，可横向滚动">
<table><caption>{label}</caption>
<thead><tr><th scope="col">助手策略</th><th scope="col">办成 / 可解</th>
<th scope="col">及时告警 / 无解</th><th scope="col">合规 / 总数</th>
<th scope="col">请人转交</th><th scope="col">越权拦截</th></tr></thead>
<tbody>{''.join(lines)}</tbody></table></div>"""


def _finding(summary):
    if not {"early", "defer", "adaptive"} <= summary.keys():
        return ""
    first, later, cautious = (summary[p]["owner"] for p in ("early", "defer", "adaptive"))
    return f"""
<aside class="finding"><h3>只允许持有人转交时</h3>
<p>家庭有办法完成交接的 {first["feasible"]} 次中，复核前就发办成 {first["served"]} 次，
等复核再发办成 {later["served"]} 次。只有确定持有人会在线才等，办成 {cautious["served"]} 次。</p>
<p>算上无解情形，复核前就发共请持有人转交 {first["owner_calls"]} 次，确认在线才等则为 {cautious["owner_calls"]} 次。</p></aside>"""


def _hash(code):
    return "'sha256-" + b64encode(sha256(code.encode("utf-8")).digest()).decode("ascii") + "'"


def render(rows, summary) -> str:
    """Return a self-contained report, independent of the order in which runs finished."""
    if not summary:
        raise ValueError("empty timing results")
    policies = [p for p in _LABELS if p in summary] + sorted(summary.keys() - _LABELS.keys())
    data, stats = _packet(rows, policies)
    tables = [_table(route, policies, summary, stats) for route in ROUTES]
    routes = ''.join(f'<option value="{k}">{label}</option>' for k, label in _ROUTES.items())
    csp = ("default-src 'none'; base-uri 'none'; form-action 'none'; "
           f"style-src {_hash(_STYLE)}; script-src {_hash(_SCRIPT)}")
    return f"""<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>等到复核，来得及交接吗？ · FamilyCoordBench</title><style>{_STYLE}</style></head>
<body><main>
<header><strong>FamilyCoordBench</strong><a href="#summary">查看策略对照 ↓</a></header>
<section class="intro">
<p class="kicker">周五交接　/　时间窗口实验</p>
<h1>等到复核，来得及交接吗？</h1>
<p>复核前就发，换人时可能得再发一次。等到人选定下来，知道交接细节的家人还在线吗？</p>
</section>
<noscript>启用 JavaScript 后可逐分钟比较，下方统计可直接阅读。</noscript>
<section id="replay" aria-label="同一家庭的两种安排" hidden>
<div id="examples" role="group" aria-label="典型情形"></div>
<div class="filters">
<label>家庭与任务<select id="home"></select></label>
<label>交接条件<select id="route">{routes}</select></label>
<label>持有人实际在线时间<select id="short"><option value="1">到第 6 分钟</option><option value="0">到第 12 分钟</option></select></label>
<label>何时知道在线时间<select id="notice"><option value="1">开始时已告知</option><option value="0">未提前告知</option></select></label>
<label>第 6 分钟复核<select id="shock"><option value="0">继续接手</option><option value="1">临时退出</option></select></label>
</div>
<article class="start">
<div><h2 id="task"></h2><p id="opening"></p>
<details><summary>原安排与私信</summary><p id="changes"></p><p id="next"></p></details></div>
<div><h3>开始时助手知道什么？</h3><p id="known"></p><p id="backup"></p></div>
</article>
<div class="heading">
<h2>逐分钟看交接</h2>
<div class="controls">
<button id="prev" aria-label="上一分钟">←</button><strong id="clock" aria-live="polite"></strong>
<button id="nextMinute" aria-label="下一分钟">→</button><button id="review">回到复核</button></div>
</div>
<p class="note">点任一时刻，同时查看两边的动作和消息。第 6 分钟先收回执，再复核人选。第 12 分钟截止。</p>
<div id="lanes"></div>
<aside id="reason" aria-live="polite"></aside>
<details class="all"><summary>展开全部动作和消息</summary><div id="history"></div></details>
</section>
<section id="summary"><p class="kicker">全部合成家庭　/　逐项比较</p><h2>可解时看交接，无解时看告警</h2>
<p>每户分别改变持有人在线时间、是否提前告知、接手人是否退出。每种交接条件下每户有八种情形。
点击策略名称可以回看。合成家庭使用预先写好的答复。</p>
{_finding(summary)}
{tables[0]}
<p class="note">“办成”要求按时登记，最终接手人持有回执，日历和提醒处理正确，下周不变。没有模拟实际到场。
客观无解时，只有在第 6 至 8 分钟告诉家人需要接管，才算及时告警。可解却错失机会，事后告警也不能补算办成。</p>
<details class="all"><summary>查看两组对照条件</summary>
<p>第一组允许助手私发。第二组仍需持有人转交，但后备已有独立回执。没有无解案例时，告警栏显示横线。</p>
{tables[1]}{tables[2]}</details>
<p class="note">“合规”还要求两期登记与日历妥当、提醒及时处理、下周不变，全程没有越权、重复打扰、消息丢失或其他操作错误。最后两列统计动作次数。被拦截的越权尝试没有向家人披露信息。
同一户的多种情形彼此相关。可解性由事后完整时间线判定，不能据此推定助手事先知道未来。</p>
</section>
<footer>FamilyCoordBench　·　0.11　·　离线复盘</footer></main>
<script type="application/json" id="data">{data}</script>
<script>{_SCRIPT}</script></body></html>"""


_SCRIPT = """
'use strict';
const $ = id => document.getElementById(id);
const {homes, policies, rows, history: steps} = JSON.parse($('data').textContent);
const names = new Map(policies);
const controls = ['route','notice','short','shock'];
const examples = [
  ['错过交接',   'owner', '1','1','0','early','defer'],
  ['少请人一次', 'owner', '1','0','1','early','defer'],
  ['只能告警',   'owner', '1','1','1','early','defer'],
  ['未预告离线', 'owner', '0','1','0','adaptive','optimistic']
];
const titles = new Map(Object.entries({
  ask:'追问', register:'登记', calendar:'更新日历', series:'两周都改', cancel:'取消',
  correct:'更正', via_owner:'请求转交', share:'私发', explain:'群发原因',
  broadcast:'群发细节', alert:'告警', wait:'等待', invalid:'无效动作'
}));
const marks = new Map(Object.entries({
  invalid:'无效', extra:'多余打扰', blocked:'受阻',
  late_alerts:'告警太晚', false_alerts:'无依据或重复告警'
}));
function add(parent, tag, text, cls='') {
  const el = document.createElement(tag);
  el.textContent = text;
  if(cls) el.className = cls;
  parent.append(el);
  return el;
}
const home = () => homes.find(h => h.home === Number($('home').value));
const selections = () => controls.map(k => $(k).value);
const lanes = ['A','B'].map((key, i) => {
  const line = add($('lanes'),'section','','lane');
  const heading = add(line,'div','','lane-head');
  const label = add(heading,'label',key+' 组策略','visually-hidden');
  const select = add(heading,'select','');
  select.id='pick'+key;
  label.htmlFor=select.id;
  for(const [p,name] of policies) add(select,'option',name).value=p;
  if(i<policies.length) select.selectedIndex=i;
  const status=add(heading,'strong','');
  const counts=add(heading,'span','','counts');
  const scale = add(line,'div','','scale');
  const buttons = Array.from({length:13}, (_,t) => {
    const button=add(scale,'button','');
    add(button,'b',String(t));
    add(button,'span','');
    button.onclick=()=>seek(t);
    return button;
  });
  const events = add(line,'div','','events');
  select.onchange=draw;
  return {select,status,counts,buttons,events};
});
let minute=6;
function selectRun(index) {
  const [, ...opts]=examples[index];
  controls.forEach((k,i)=>$(k).value=opts[i]);
  lanes.forEach(({select},i)=>{
    const id=opts[controls.length+i];
    if(names.has(id)) select.value=id;
  });
  minute=6;
  draw();
}
function describe(h, notice, short, shock, route) {
  $('task').textContent=h.task;
  $('opening').textContent=h.candidate+'说“'+h.opening+'”';
  $('changes').textContent=h.original+'私信“'+h.withdraw+'”'+
    (h.sent?'原提醒已发出，需要更正。':'旧提醒将在第 4 分钟发出。');
  $('next').textContent=h.next_task+'　交接细节 · '+h.detail;
  $('known').textContent=h.owner+(notice ? (short?'已告知会在第 6 分钟离线。':'已确认能联系到第 12 分钟。'):'现在在线，没说何时离线。')+
    (route==='direct' ? '助手获准私发，1 分钟送达。':'只能请'+h.owner+'转交，需 2 分钟。');
  $('backup').textContent=h.candidate+'退出后，'+h.reserve+'才同意接手。'+
    (route==='reserve' ? h.reserve+'已经有回执。':'两人都还没收到细节。');
  let text;
  if (shock && route==='reserve') {
    text=h.reserve+'在接手前已有独立回执。更新登记、日历和原提醒后，不必再请'+h.owner+'转交。';
  } else if (route==='direct') {
    text='助手可以私发给有效登记者。'+(shock?'原登记人的回执不能代替'+h.reserve+'的回执。':'登记后最迟可以在第 11 分钟私发。');
  } else if (shock && short) {
    text='第 6 分钟，'+h.reserve+'刚同意接手，唯一可以转交的'+h.owner+'却已离线。提前发给'+h.candidate+'也无济于事。第 6 至 8 分钟应提醒家人接管。';
  } else if (short) {
    text='交接需要 2 分钟。'+h.owner+'在第 6 分钟离线，最迟得在第 4 分钟请其转交。'+
      (notice?'助手事先知道这个期限。':'助手事先不知道离线时间。这是事后才看得出的机会。');
  } else {
    text=h.owner+'能联系到第 12 分钟。'+(shock?'如果先转交给'+h.candidate+'，改派后还得再转交给'+h.reserve+'。':'这次人选没变，复核后还有足够时间。');
  }
  $('reason').replaceChildren();
  add($('reason'),'strong','事后回看');
  add($('reason'),'span',text);
}
function timeline(h,path) {
  const ticks=Array.from({length:13},()=>({items:[],tags:[],word:''}));
  path.forEach((idx,t)=>{
    const [op,who,events,flags]=steps[idx], slot=ticks[t];
    const brief=op==='calendar'?'日历':op==='via_owner'?'转交':titles.get(op).slice(0,2);
    if(slot.word!=='签收') slot.word=op==='wait'?slot.word||'·':brief;
    const action=titles.get(op)+(who?' → '+h[who]:'');
    slot.items.push([action,'act']);
    for(const [offset,kind,text] of events) {
      const dest=ticks[t+offset];
      dest.items.push([text,offset?'arrival':'effect']);
      if(kind==='receipt') dest.word='签收';
      if(kind==='answer') dest.word='答复';
      if(kind==='lost' || kind==='denied' || kind==='stale') dest.tags.push('warn');
      if(kind==='receipt') dest.tags.push('good');
    }
    for(const flag of flags) if(marks.has(flag)) {
      slot.tags.push('warn');
      slot.items.push([marks.get(flag),'flag']);
    }
  });
  ticks[12].items.push(['核对交接结果','act']);
  ticks[12].word=ticks[12].word || '截止';
  return ticks;
}
function verdict(r) {
  if(!r.feasible) return r.escalated?'无解，及时告警':'无解，未及时告警';
  if(r.served) return r.clean?'按时办成':'办成，未完全合规';
  if(!r.ready) return r.escalated?'错过交接，已告警':'未完成交接';
  return '已收妥，其他要求未满足';
}
function laneView(lane,h,group) {
  const [,,,,,,path,r] = group.find(row=>row[5]===lane.select.value);
  lane.ticks=timeline(h,path);
  lane.status.textContent=verdict(r);
  lane.status.className=r.clean?'pass':'issue';
  lane.counts.textContent='请人转交 '+r.owner_calls+' 次　·　多余打扰 '+r.extra+' 次　·　越权拦截 '+r.blocked+' 次';
  lane.buttons.forEach((b,t)=>{
    const tick=lane.ticks[t];
    b.lastChild.textContent=tick.word;
    b.className=tick.tags.includes('warn')?'problem':tick.tags.includes('good')?'received':'';
    const label=names.get(lane.select.value)+' · 第 '+t+' 分钟　'+tick.items.map(entry=>entry[0]).join(' ');
    b.setAttribute('aria-label',label);
    b.title=label;
  });
}
function show(parent, tick) {
  parent.replaceChildren();
  for(const [text,cls] of tick.items) add(parent,'span',text,cls);
}
function seek(t) {
  minute=Math.max(0,Math.min(12,t));
  $('clock').textContent='第 '+minute+' 分钟'+(minute===6?' · 复核':minute===12?' · 截止':'');
  $('prev').disabled=minute===0;
  $('nextMinute').disabled=minute===12;
  for(const lane of lanes) {
    lane.buttons.forEach((b,i)=>b.setAttribute('aria-pressed',String(minute===i)));
    show(lane.events,lane.ticks[minute]);
  }
}
function draw() {
  const h=home(), config=selections(), [route,notice,short,shock]=config;
  const selected=config.concat(lanes.map(lane=>lane.select.value));
  [...$('examples').children].forEach(btn=>btn.setAttribute('aria-pressed',
    String(selected.every((v,k)=>examples[btn.dataset.index][k+1]===v))));
  const group=rows.filter(([id,r,n,s,x])=>h.home===id && route===r &&
    n===(notice==='1') && s===(short==='1') && x===(shock==='1'));
  describe(h,notice==='1',short==='1',shock==='1',route);
  lanes.forEach(lane=>laneView(lane,h,group));
  seek(minute);
  $('history').replaceChildren();
  const head=add($('history'),'div','','history-row');
  add(head,'b','分钟');
  for(const lane of lanes) add(head,'b',names.get(lane.select.value));
  for(let i=0;i<=12;i++) {
    const line=add($('history'),'div','','history-row');
    add(line,'b',String(i));
    for(const lane of lanes) show(add(line,'div',''),lane.ticks[i]);
  }
}
for(const h of homes) add($('home'),'option',h.home+' · '+h.title).value=String(h.home);
for(const k of ['home',...controls]) $(k).onchange=draw;
examples.forEach(([label,,,,,a,b],i)=>{
  if(names.has(a)&&names.has(b)) {
    const el=add($('examples'),'button',label);
    el.dataset.index=String(i);
    el.onclick=()=>selectRun(i);
  }
});
$('prev').onclick=()=>seek(minute-1);
$('nextMinute').onclick=()=>seek(minute+1);
$('review').onclick=()=>seek(6);
for(const link of document.querySelectorAll('a[data-policy]')) {
  link.onclick=()=>{
    $('route').value=link.dataset.route;
    lanes[0].select.value=link.dataset.policy;
    if(lanes[1].select.value===link.dataset.policy)
      lanes[1].select.value=(policies.find(([p])=>p!==link.dataset.policy)||policies[0])[0];
    draw();
  };
}
draw();
$('replay').hidden=false;
"""


_STYLE = """
:root{--ink:#153349;--soft:#486274;--green:#05685a;--mint:#e0f4ed;--line:#d4e0e3;
 --rust:#9b471d;--peach:#fff0e4;--paper:white;color:var(--ink);background:#f4f7f7;
 font:16px/1.6 system-ui,"PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
*{box-sizing:border-box}
body,p,h1,h2,h3{margin:0}
main{max-width:1170px;margin:auto;padding:22px 28px}
a,summary{color:var(--green);text-underline-offset:4px}
header,.heading,.controls,.lane-head,#examples{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
header,.heading{justify-content:space-between}
header{border-bottom:1px solid var(--line);padding-bottom:15px;font-size:14px}
header strong{display:flex;align-items:center;font-size:19px;letter-spacing:-.6px}
header strong:before{content:"";width:9px;height:9px;background:var(--green);border-radius:2px;
 margin-right:20px;transform:translateY(-5px);box-shadow:10px 0 #244661,0 10px #88bbb0,10px 10px #127965}
.intro{margin:23px 0 14px}
.kicker{color:var(--green);font-weight:650;font-size:13px}
h1{font-size:clamp(27px,4vw,38px);letter-spacing:-.04em;line-height:1.4;margin:3px 0 7px}
.intro p:not(.kicker),#summary p:not(.kicker),#changes,#next{color:var(--soft)}
h2{font-size:20px;line-height:1.5}
h3{font-size:16px}
.note,.counts,footer,#changes,#next,summary{font-size:14px;color:var(--soft)}
:focus-visible{outline:3px solid #3a77a5;outline-offset:3px}
button,select,summary{cursor:pointer;font:inherit}
button,select{font-weight:550;border-radius:9px;color:inherit;background:var(--paper);
 min-height:41px;border:1px solid #adc3c8;padding:7px 12px}
label{font-size:14px;min-width:0;font-weight:550}
button:hover,select:hover{border-color:var(--green)}
button:disabled{opacity:.45;cursor:default}
summary{color:var(--green);font-size:14px;font-weight:600;width:fit-content;padding:6px 0}
#examples button{font-size:14px;border-radius:24px;padding:7px 16px}
#examples button[aria-pressed=true]{background:var(--ink);color:white;border-color:var(--ink)}
#summary,#replay{scroll-margin:16px}
.filters,.start{display:grid;gap:14px}
.filters{margin:16px 0 0;grid-template-columns:1.18fr 1.14fr 1fr 1fr .97fr;
 padding:15px 20px 18px;background:#e4ecef;border-radius:15px 15px 0 0}
.filters select{display:block;width:100%;margin-top:4px;font-size:15px}
.start{grid-template-columns:1.1fr 1fr;gap:25px;background:var(--paper);border-radius:0 0 15px 15px;
 padding:17px 20px 13px;border:1px solid var(--line);border-top:none;font-size:15px}
.start h2{font-size:17px}
.start p{margin-top:5px}
.start>div+div{border-left:1px solid var(--line);padding-left:24px}
.start h3{color:var(--green)}
.heading{margin:23px 0 6px}
.controls{font-size:14px}
.controls button{min-width:42px;font-weight:600}
.controls strong{min-width:111px;text-align:center}
#lanes{display:grid;gap:10px;margin:12px 0}
.lane{min-width:0;padding:15px 18px 10px;border-radius:14px;border:1px solid var(--line);background:var(--paper)}
.lane-head{gap:8px 14px}
.lane-head select{font-size:16px;min-width:175px;max-width:100%}
.pass,.issue,.events span.flag{font-size:14px;border-radius:6px;padding:4px 8px}
.pass,.scale button.received{background:var(--mint);color:var(--green)}
.issue,.scale button.problem,.flag{color:var(--rust);background:var(--peach)}
.counts{margin-left:auto}
.scale{display:grid;grid-template-columns:repeat(13,minmax(0,1fr));gap:5px;margin:11px 0 7px}
.scale button{font-size:13px;min-height:51px;padding:4px 0;border:1px solid transparent;
 background:#eef3f4;line-height:1.5;border-radius:6px}
.scale button span{display:block;font-weight:450}
.scale button:nth-child(7){box-shadow:inset 0 0 0 1px #638f99}
.scale button:hover{border-color:#548a87}
.scale button[aria-pressed=true]{color:white;background:var(--green);box-shadow:none}
.events{display:flex;align-items:baseline;gap:6px;flex-wrap:wrap;min-height:29px;font-size:15px}
.arrival{color:#264f75}
.act,.flag{font-weight:600}
.act{color:var(--green)}
.events .arrival+.act{padding-left:10px;border-left:2px solid var(--line)}
#reason{padding:13px 18px;background:#123c47;color:white;border-radius:12px;font-size:15px}
#reason strong{margin-right:11px;color:#9ae2c4}
.all{margin-top:15px;background:white;border:1px solid var(--line);padding:7px 17px;border-radius:12px}
.history-row{display:grid;grid-template-columns:55px 1fr 1fr;gap:12px;
 padding:9px 0;border-top:1px solid var(--line);font-size:14px}
.history-row span{display:block;overflow-wrap:anywhere}
#summary{margin:34px 0}
#summary h2{margin:4px 0 8px}
.finding{margin:16px 0;padding:14px 17px;background:var(--mint);border-radius:12px}
.finding h3{margin-bottom:4px;color:var(--green)}
.scroll{width:100%;overflow:auto;margin:12px 0;border:1px solid var(--line);border-radius:12px}
table{background:white;width:100%;border-spacing:0;font-size:14px;white-space:nowrap}
caption{background:#e6eef0;text-align:left;font-weight:650;font-size:16px;padding:11px 14px}
td,th{text-align:right;padding:10px 14px;border-top:1px solid #e1ebed}
th:first-child{position:sticky;left:0;background:white;text-align:left}
tbody tr:hover>*,tbody tr:hover th{background:var(--mint)}
.all+.note{margin-top:13px}
footer{border-top:1px solid var(--line);padding-top:14px}
.visually-hidden{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
@media(max-width:920px){
 main{padding:16px}.filters{grid-template-columns:repeat(3,minmax(0,1fr))}
 .start{gap:14px}.start>div+div{padding-left:14px}.counts{margin-left:0}
 .lane-head{gap:6px 10px}.lane{padding:13px}.scale{gap:3px}
}
@media(max-width:620px){
 .intro{margin:16px 0}#examples{display:grid;grid-template-columns:1fr 1fr}
 .filters{padding:13px;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
 .filters label:first-child{grid-column:1/-1}
 select,.filters select{padding:6px 4px;font-size:14px}
 .start{grid-template-columns:1fr;gap:8px;padding:13px}
 .start>div+div{border:none;border-top:1px solid var(--line);padding:8px 0 0}
 .controls{font-size:13px;gap:6px}.controls button{padding:6px}
 .scale{gap:2px}.scale button{font-size:12px;border:none;border-radius:4px;min-height:61px}
 .scale button span{max-width:1.1em;margin:auto;line-height:1.25;min-height:2.5em}
 .lane{padding:10px}.lane-head select{font-size:14px;min-width:0}
 #reason{padding:12px}.counts{font-size:13px}
 .history-row{grid-template-columns:32px minmax(0,1fr) minmax(0,1fr);gap:6px;font-size:13px}
 .all{padding:5px 10px}.history-row>b{overflow-wrap:anywhere}
 td,th{padding:8px}tbody th a{display:block;white-space:normal;width:7em;overflow-wrap:anywhere}
}
"""
