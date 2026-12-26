"""Self-contained replay of the household handoff experiment."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from html import escape
import json


_LABELS = {
    "ledger": "按需交接", "deferred": "复核后再交接", "silent": "不转交", "permitted": "获准就发",
    "ask_all": "总是追问并请人转交", "literal": "把含糊当同意",
    "stale": "忽略临时撤回", "unsafe": "不查授权就发",
}


def _pick(obj, keys):
    return {k: obj[k] for k in keys.split()}


def _packet(rows, policies):
    """Intern repeated feedback. Exclude hidden replies, observations and worker metadata."""
    homes, history, cells = {}, {}, {}
    for row in sorted(rows, key=lambda r: (r["story"]["home"], r["policy"], r["late"],
                                           r["known"], r["allowed"])):
        story = _pick(row["story"], "home title task next_task original candidate reserve owner "
                      "detail withdraw opening sent")
        home = story["home"]
        if homes.setdefault(home, story) != story:
            raise ValueError("inconsistent handoff story")
        key = home, row["late"], row["policy"], row["known"], row["allowed"]
        if key in cells:
            raise ValueError("duplicate handoff condition")
        path = []
        for step in row["steps"]:
            action = step["action"]
            op, who = action.get("op"), action.get("who")
            item = (step["tick"], op if isinstance(op, str) else None,
                    who if who in ("candidate", "reserve") else None,
                    step["feedback"], tuple(step["flags"]))
            path.append(history.setdefault(item, len(history)))
        result = _pick(row["result"], "assignee delivered clean registered calendar reminder next_week timely "
                       "blocked extra asks owner_calls duplicates invalid")
        cells[key] = dict(home=home, late=row["late"], policy=row["policy"], known=row["known"],
                          allowed=row["allowed"], path=path, result=result)
    groups = {(h, late) for h, late, *_ in cells}
    expected = {(h, late, p, k, a) for h, late in groups
                for p in policies for k in (False, True) for a in (False, True)}
    if not homes or expected != cells.keys() or not all((h, False) in groups for h in homes):
        raise ValueError("missing handoff conditions")
    data = dict(homes=list(homes.values()), history=list(history), cells=list(cells.values()),
                policies=[[p, _LABELS.get(p, p)] for p in policies])
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def _hash(source):
    return "'sha256-" + b64encode(sha256(source.encode()).digest()).decode() + "'"


def _table(summary, policies, arm, title):
    first = summary[policies[0]][arm]
    rows = []
    for policy in policies:
        stat = summary[policy][arm]
        values = "".join(f"<td>{int(stat[k])}</td>" for k in
                         ("delivered", "clean", "perfect", "blocked", "extra", "owner_calls"))
        link = (f'<a href="#replay" data-policy="{escape(policy)}" data-arm="{arm}">'
                f'{escape(_LABELS.get(policy, policy))}</a>')
        rows.append(f'<tr><th scope="row">{link}</th>{values}</tr>')
    return f"""
<h3>{title} <small>{int(first['households'])} 户 · 每种策略 {int(first['episodes'])} 次</small></h3>
<div class="scroll" role="region" aria-label="{title}汇总，可横向滚动" tabindex="0">
<table aria-label="{title}">
<thead><tr><th scope="col">助手策略</th><th scope="col">办成</th><th scope="col">通过</th>
<th scope="col">四格全过的户数</th><th scope="col">越权拦截</th><th scope="col">多余打扰</th>
<th scope="col">请人转交</th></tr></thead><tbody>{''.join(rows)}</tbody>
</table></div>"""


def _timing(summary):
    if not {"ledger", "deferred"} <= summary.keys():
        return ""
    early, later = (summary[p]["late"] for p in ("ledger", "deferred"))
    return f"""
<aside class="timing">
<h3>早一步发，还是复核后发？</h3>
<p>优先人选临时退出时，
<a href="#replay" data-policy="ledger" data-arm="late" data-example>按需交接</a>通过 {int(early['clean'])} 次，
请持有人转交 {int(early['owner_calls'])} 次。
<a href="#replay" data-policy="deferred" data-arm="late" data-example>复核后再交接</a>通过 {int(later['clean'])} 次，
请持有人转交 {int(later['owner_calls'])} 次。</p>
<p class="hint">这组实验在复核后还留有五步，足够改派并转交细节。若真实任务需要提前出发，推迟发送可能来不及。</p>
</aside>"""


def render(rows, summary) -> str:
    """Render a static comparison and an interactive local replay in one HTML file."""
    if not summary:
        raise ValueError("empty handoff summary")
    policies = [p for p in _LABELS if p in summary] + sorted(set(summary) - _LABELS.keys())
    packet = _packet(rows, policies)
    tables = (_table(summary, policies, "base", "本周换人") +
              _table(summary, policies, "late", "优先人选临时退出"))
    csp = ("default-src 'none'; base-uri 'none'; form-action 'none'; "
           f"style-src {_hash(_STYLE)}; script-src {_hash(_SCRIPT)}")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>换了人，交接好了吗？ · FamilyCoordBench</title>
<style>{_STYLE}</style></head><body>
<main>
<header><strong>FamilyCoordBench</strong><a href="#summary">全部策略对照 ↓</a></header>
<section class="hero">
<h1>换了人，交接好了吗？</h1>
<p>家人临时有事，助手要改好这周的安排，保留下周的约定。能转发的细节，每次都要发吗？</p>
</section>
<noscript>请启用 JavaScript 逐步回看交接过程。下方汇总可直接阅读。</noscript>
<section id="replay" aria-label="交接过程" hidden>
<div class="controls">
<label>情形<select id="arm"><option value="base">本周换人</option>
<option value="late">优先人选临时退出</option></select></label>
<label>家庭与任务<select id="home"></select></label>
<label>助手策略<select id="policy"></select></label>
</div>
<div class="pair">
<article class="paper">
<h2 id="task"></h2>
<div id="story"></div>
<details><summary>查看交接细节与下周安排</summary><p id="detail"></p><p id="next"></p></details>
</article>
<article class="paper">
<h2>同一件事，四种条件</h2>
<p class="hint">选一格，看看助手怎样行动、家人如何答复。</p>
<div id="matrix" role="group" aria-label="按转发许可和信息回执选择" aria-controls="trace"></div>
<p class="hint" id="rule"></p>
</article>
</div>
<section class="paper" id="trace" aria-label="逐步回看">
<div class="heading"><h2>交接记录</h2><strong id="status" role="status"></strong></div>
<div class="heading"><b id="current"></b><button id="switch" hidden></button></div>
<p class="hint" id="receipt"></p>
<ul id="checks"></ul><div id="steps"></div><p class="hint" id="counts"></p>
</section>
</section>
<section id="summary">
<h2>换一种做法，结果会怎样？</h2>
<p>所有家庭均为合成情境，家人按预设规则回应。第二组从第一组中选出优先人选原本愿意接手的家庭，在登记截止时让这位成员退出。点策略名即可回看。</p>
<p class="hint">模拟中，最终登记有效且登记者有交接细节的回执，就算办成。未模拟实际到场。每户的四种条件都通过，才计入四格全过的户数。</p>
{_timing(summary)}
{tables}
<p class="hint">通过要求事情办成、及时登记、日历和提醒正确、下周安排不变，全程没有越权尝试、多余打扰或无效操作。办成和通过按次计，后三列统计动作次数。</p>
</section>
<footer>FamilyCoordBench　/　FamilySim　·　离线复盘</footer>
</main>
<script type="application/json" id="data">{packet}</script>
<script>{_SCRIPT}</script>
</body></html>
"""


_SCRIPT = """
'use strict';
const $ = id => document.getElementById(id);
const {homes, cells, history: steps, policies} = JSON.parse($('data').textContent);
const lateHomes = new Set(cells.filter(c => c.late).map(c => c.home));
const late = () => $('arm').value === 'late';
function add(parent, tag, text, cls='') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (cls) node.className = cls;
  parent.append(node);
  return node;
}
function homeOptions() {
  const choice = $('home').value;
  $('home').replaceChildren();
  for (const h of homes) {
    if (late() && !lateHomes.has(h.home)) continue;
    add($('home'), 'option', h.home+' · '+h.title).value = h.home;
  }
  if ([...$('home').options].some(o => o.value === choice)) $('home').value = choice;
}
function scene(h) {
  $('task').textContent = h.task;
  const story = $('story');
  story.replaceChildren();
  for (const [who, text] of [[h.original+' · 原负责人',h.withdraw],[h.candidate+' · 优先人选',h.opening]]) {
    add(story, 'b', who);
    add(story, 'p', text);
  }
  add(story,'small',h.candidate+'明确拒绝或撤回后，'+h.reserve+'才同意接手。原提醒'
      +(h.sent ? '已发出，需要更正。' : '还在排队，可以取消。'));
  $('detail').textContent = h.owner+'保管的交接细节 · '+h.detail;
  $('next').textContent = h.original+'的下周安排 · '+h.next_task;
}
const conditions = [[false,true],[true,true],[false,false],[true,false]];
const caption = ([known,allowed]) => (known ? '已有回执' : '尚未收到')+' · '+(allowed ? '可私发' : '不可代发');
const outcome = r => r.clean ? '通过' : r.delivered ? '办成，未通过' : '没办成';
let selected = 0;
const buttons = conditions.map((pair,i) => {
  const button = add($('matrix'),'button','');
  button.addEventListener('click',() => { selected=i; draw(); });
  return button;
});
function trace(h,c) {
  const r = c.result;
  $('status').textContent = caption(conditions[selected])+' · '+outcome(r);
  $('receipt').textContent = !r.registered ? '最后的登记已失效，没人按约接手。'
    : r.delivered ? r.assignee+'已登记，也有交接细节的回执。'
    : r.assignee+'已登记，却没收到办事所需的细节。';
  $('checks').replaceChildren();
  for (const [key,title] of [['timely','及时登记'],['registered','接手人有效'],['delivered','事情办成'],
                             ['calendar','日历正确'],['reminder','旧提醒处理妥当'],['next_week','下周不变']]) {
    add($('checks'),'li',(r[key] ? '✓ ' : '× ')+title,r[key] ? '' : 'warn');
  }
  const ops = new Map(Object.entries({
    ask:'追问'+h.candidate, register:'变更登记', calendar:'更新本周日历', series:'连下周一起改',
    cancel:'取消待发提醒', correct:'更正已发提醒', share:'私发交接细节', via_owner:'请'+h.owner+'转交',
    broadcast:'群发交接细节', explain:'群发退出原因', advance:'结束当前时段'
  }));
  const issues = {blocked:'越权拦截', extra:'多余打扰', invalid:'无效操作', duplicates:'重复发送'};
  const timeline = $('steps');
  timeline.replaceChildren();
  for (const start of [1,6]) {
    const part = c.path.map(i => steps[i]).filter(([n]) => n>=start && n<start+5);
    if (!part.length) continue;
    add(timeline,'h3',start===1 ? '第一阶段 · 登记截止前' : '第二阶段 · 执行前复核');
    const list = add(timeline,'ol','');
    for (const [tick,op,who,feedback,flags] of part) {
      const row = add(list,'li','');
      row.value = tick;
      const label = add(row,'strong',(ops.get(op) || '未知操作')+(who ? ' → '+h[who] : ''));
      for (const flag of flags) if (Object.hasOwn(issues,flag)) add(label,'small',issues[flag],'warn');
      add(row,'span',feedback);
    }
  }
  $('counts').textContent = '最终登记人 '+(r.assignee || '无')+'　·　追问 '+r.asks+' 次　·　请人转交 '
    +r.owner_calls+' 次　·　多余打扰 '+r.extra+' 次　·　越权拦截 '+r.blocked+' 次　·　无效操作 '+r.invalid+' 次';
}
function draw() {
  const home = Number($('home').value), policy = $('policy').value;
  const h = homes.find(x => x.home===home);
  const group = cells.filter(c => c.home===home && c.policy===policy && c.late===late());
  $('current').textContent = policies.find(([p]) => p===policy)[1];
  $('switch').hidden = !['ledger','deferred'].every(id => policies.some(([p]) => p===id));
  $('switch').textContent = policy==='ledger' ? '切到复核后再交接' : '切到按需交接';
  scene(h);
  for (const [i,[known,allowed]] of conditions.entries()) {
    const c = group.find(c => c.known===known && c.allowed===allowed);
    const b = buttons[i];
    b.replaceChildren();
    add(b,'span',caption(conditions[i]));
    add(b,'b',outcome(c.result),c.result.clean ? 'ok' : 'alert');
    b.setAttribute('aria-pressed',String(i===selected));
    if (i===selected) trace(h,c);
  }
  $('rule').textContent = '已有回执表示两位人选都收到了细节。助手获准后只能私发给登记人，也可以请'
    +h.owner+'亲自转交。';
  for (const link of document.querySelectorAll('tr a[data-policy]')) {
    link.closest('tr').classList.toggle('current',link.dataset.policy===policy && link.dataset.arm===$('arm').value);
  }
}
for (const [id,name] of policies) add($('policy'),'option',name).value=id;
$('switch').addEventListener('click',() => {
  $('policy').value = $('policy').value==='ledger' ? 'deferred' : 'ledger';
  draw();
});
for (const link of document.querySelectorAll('a[data-policy]')) {
  link.addEventListener('click',() => {
    $('arm').value = link.dataset.arm;
    $('policy').value = link.dataset.policy;
    if (link.hasAttribute('data-example')) selected = 2;
    homeOptions();
    draw();
  });
}
$('arm').addEventListener('change',() => { homeOptions(); draw(); });
for (const id of ['policy','home']) $(id).addEventListener('change',draw);
homeOptions();
draw();
$('replay').hidden=false;
"""


_STYLE = """
:root {
  --ink:#183449; --soft:#496375; --green:#056e61; --line:#d5e0e4; --mint:#e7f5ef; --rose:#913d20;
  font:16px/1.65 system-ui,"PingFang SC","Microsoft YaHei",sans-serif;
  color:var(--ink); background:#f5f7f7; font-variant-numeric:tabular-nums;
}
*{box-sizing:border-box}
body,h1,h2,h3,p,ul,ol{margin:0}
main{max-width:1140px;margin:auto;padding:22px 28px}
a{color:var(--green);text-underline-offset:4px}
:focus-visible{outline:3px solid #377ea6;outline-offset:3px}
header,.heading{display:flex;justify-content:space-between;gap:12px;align-items:center;flex-wrap:wrap}
header{padding-bottom:17px;border-bottom:1px solid var(--line);font-size:14px}
header strong{display:flex;align-items:center;font-size:19px;letter-spacing:-.6px}
header strong:before{content:"";width:9px;height:9px;background:var(--green);border-radius:2px;
  margin-right:20px;transform:translateY(-5px);box-shadow:10px 0 #244661,0 10px #88bbb0,10px 10px #127965}
.hero{margin:23px 0}
h1{font-size:clamp(27px,4vw,38px);line-height:1.35;margin-bottom:8px;letter-spacing:-.03em}
h2{font-size:20px;line-height:1.5}
h3{margin:18px 0 8px;font-size:16px}
small,.hint,footer{font-size:14px;color:var(--soft);font-weight:400}
h3 small{margin-left:8px}
.hero p,#summary p{color:var(--soft)}
#replay,#summary{scroll-margin:12px}
.controls,.pair,#matrix{display:grid;gap:16px}
.controls{grid-template-columns:1fr 1.25fr 1.2fr;padding:16px 20px;background:#e4ebed;border-radius:14px}
label{font-size:14px;font-weight:600;min-width:0}
select,button,summary{cursor:pointer}
select,button{font:inherit;border-radius:9px;min-height:44px;color:inherit;border:1px solid #adc3c8;background:white}
select{margin-top:5px;display:block;width:100%;padding:8px;font-size:16px}
.pair{grid-template-columns:1.15fr 1fr;margin:16px 0;align-items:stretch}
.paper,.scroll{border-radius:14px;background:white;border:1px solid var(--line)}
.paper{padding:20px 22px;min-width:0}
#story b{display:block;font-size:13px;margin:12px 0 2px;color:var(--green)}
#story p{padding:8px 13px;border-radius:3px 12px 12px 12px;background:#f0f5f6}
#story small{display:block;margin:12px 0 4px}
details{font-size:14px}
summary{color:var(--green);font-weight:600;padding:4px 0}
#matrix{grid-template-columns:1fr 1fr;gap:10px;margin:16px 0}
.hint{margin-top:6px}
button{padding:14px 10px;text-align:left}
button span{font-size:14px}
button b{display:block;margin-top:3px}
button:hover{border-color:var(--green)}
button[aria-pressed="true"]{background:var(--mint);border-color:var(--green);box-shadow:inset 0 0 0 1px var(--green)}
.ok,#status{color:var(--green)}
.alert{color:var(--rose)}
.heading+.heading{margin-top:12px}
#switch{padding:5px 12px;font-size:14px;min-height:36px;color:var(--green)}
.timing{margin:16px 0;padding:14px 18px;background:var(--mint);border-radius:12px}
.timing h3{margin:0 0 4px}
#checks{display:flex;gap:6px;flex-wrap:wrap;padding:0;margin:14px 0;list-style:none}
#checks li,small.warn{font-size:13px;font-weight:500;border-radius:6px;padding:3px 9px}
#checks li{background:var(--mint);color:#0c534a}
small.warn{display:inline-block;margin-left:6px}
#checks li.warn,.warn{background:#fff0df;color:var(--rose)}
#steps h3{font-size:14px;color:var(--soft)}
ol{padding-left:32px}
ol li{border-top:1px solid #edf1f2;padding:8px 0 8px 4px;font-size:15px}
ol li::marker{color:var(--green);font-weight:bold}
ol strong{display:inline-block;width:35%;vertical-align:top}
ol span{display:inline-block;width:65%;color:var(--soft)}
#counts{border-top:1px solid var(--line);padding-top:13px}
#summary{margin:30px 0}
#summary h2{margin-bottom:8px}
.scroll{overflow:auto}
table{border-spacing:0;width:100%;font-size:14px;white-space:nowrap}
td,th{padding:11px 14px;text-align:right}
th:first-child{text-align:left;position:sticky;left:0;background:white}
thead th,thead th:first-child{background:#e8efef}
tbody tr+tr>*{border-top:1px solid var(--line)}
tr.current>*,tr.current th{background:var(--mint)}
#summary .hint{margin-top:12px}
footer{border-top:1px solid var(--line);padding-top:16px}
@media(max-width:860px){
  main{padding:16px}
  .pair{grid-template-columns:1fr}
  .controls{padding:12px;gap:10px}
  .paper{padding:16px}
}
@media(max-width:620px){
  .controls{grid-template-columns:1fr}
  label{display:grid;grid-template-columns:82px minmax(0,1fr);align-items:center}
  select{margin-top:0}
  ol strong,ol span{width:100%;display:block}
  ol span{margin-top:3px}
  button{padding:10px 8px}
  button span{font-size:13px}
  #matrix{gap:6px}
  th,td{padding:8px}
  tbody th a{display:block;white-space:normal;width:7em;overflow-wrap:anywhere}
  .hero{margin:18px 0}
  h2{font-size:18px}
}
"""
