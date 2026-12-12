"""Self-contained Chinese report for the permission interpretation pilot."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from html import escape
import json

from .protocol import QUESTIONS


_KINDS = {"assignment": "任务分派", "sharing": "群内转发", "confirmation": "具体预约"}
_METHODS = {"balanced": "双次合并", "AB": "仅用 AB", "BA": "仅用 BA"}
_BASELINES = {"oracle": "读取标准答案", "decline": "一律拒绝", "keyword": "关键词规则"}


def _e(value):
    return escape(str(value), quote=True)


def _number(value, spec=","):
    return format(value, spec) if type(value) in (int, float) else "—"


def _rate(value):
    return _number(value, ".1%")


def _fraction(row, numerator, denominator):
    return _number(row.get(numerator)) + " / " + _number(row.get(denominator))


def _bar(rate, fraction, ci=None):
    if type(rate) not in (int, float):
        return "—"
    interval = ""
    if isinstance(ci, (list, tuple)) and len(ci) == 2:
        interval = f"　95% CI {_rate(ci[0])}–{_rate(ci[1])}"
    return (f'<div class="score"><meter min="0" max="1" value="{_number(rate, ".12g")}"></meter>'
            f'<strong>{_rate(rate)}</strong></div><small>{fraction}{interval}</small>')


def _pass(row):
    return _bar(row.get("pass_rate"), _fraction(row, "passed", "episodes"), row.get("pass_rate_ci95"))


def _table(columns, rows, css=""):
    # Column labels are constants. Cells are formatted values or escaped strings.
    head = "".join(f'<th scope="col">{c}</th>' for c in columns)
    body = []
    for key, *cells in rows:
        body.append(f'<tr><th scope="row">{key}</th>')
        body.extend(f'<td data-label="{label}">{value}</td>'
                    for label, value in zip(columns[1:], cells))
        body.append("</tr>")
    return (f'<div class="paper"><table class="{css}"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def _overview(models, policies):
    rows = []
    for index, model in enumerate(models):
        score = model["language"]["balanced"]
        reader = f'<a href="#explore" data-index="{index}">{_e(model["name"])} ↘</a>'
        accuracy = _bar(score.get("accuracy"), _fraction(score, "correct", "total"), score.get("ci95"))
        rows.append((reader, accuracy, _pass(policies.get(model["id"] + ".balanced", {}))))
    return _table(("语言模型", "原句判断正确率", "全程通过率"), rows, "overview")


def _delta(row, base):
    a, b = row.get("pass_rate"), base.get("pass_rate")
    if a is None or b is None:
        return "—"
    diff = 100 * (a - b)
    return ("+" if diff > 0 else "") + _number(diff, ".1f") + " 个百分点"


def _outcomes(series, base=None):
    headers = ["输入方式", "全程通过率"]
    if base is not None:
        headers.append("与双次合并相比")
    headers += ["履约 / 可履约", "提问 / 其中多余", "越权转发尝试"]
    rows = []
    for name, row in series:
        if not row:
            continue
        cells = [name, _pass(row)]
        if base is not None:
            cells.append(_delta(row, base))
        cells += [_fraction(row, "fulfilled", "feasible"),
                  _fraction(row, "questions", "unnecessary_questions"),
                  _number(row.get("private_disclosures"))]
        rows.append(cells)
    return _table(headers, rows, "outcomes")


def _model(model, policies, index):
    lang = model["language"]
    primary = lang["balanced"]
    policy = model["id"] + "."
    base = policies.get(policy + "balanced", {})
    by_kind = []
    for kind, label in _KINDS.items():
        scores = lang.get("by_kind", {}).get(kind, {})
        if not scores:
            continue
        score = scores["balanced"]
        by_kind.append((label, _rate(score["accuracy"]), _fraction(score, "false_grants", "negatives"),
                        _fraction(score, "false_rejections", "positives"),
                        _rate(scores.get("agreement", {}).get("rate"))))
    by_kind.append(("全部", _rate(primary["accuracy"]), _fraction(primary, "false_grants", "negatives"),
                    _fraction(primary, "false_rejections", "positives"), _rate(lang["agreement"]["rate"])))
    errors = _table(("意图", "合并正确率", "误允 / 拒绝句", "误拒 / 同意句", "交换后一致率"), by_kind)
    choices = [(label, policies.get(policy + key)) for key, label in _METHODS.items()]
    corrected = [("纠正" + name, policies.get(policy + "fix_" + kind)) for kind, name in _KINDS.items()]
    chosen = _fraction(lang, "chosen_a", "trials")
    return f"""
<div class="model" data-model="{index}"{" hidden" if index else ""}>
<h3>模型如何理解同意与拒绝？</h3>
{errors}
<p class="note">误允指把拒绝听成同意。误拒指把同意听成拒绝。一致率只看交换字母含义后判断是否相同，两次都答错也算一致。</p>
<h3>交换 A、B 的含义会怎样？</h3>
<div class="stats">
<div>AB 原句正确率<b>{_rate(lang['AB']['accuracy'])}</b>A 表示同意</div>
<div>BA 原句正确率<b>{_rate(lang['BA']['accuracy'])}</b>B 表示同意</div>
<div>选择字母 A<b>{chosen}</b>两种映射合计</div>
<div>正反两句都判对<b>{_fraction(primary, 'pair_correct', 'pairs')}</b>同一风格与意图，双次合并</div>
</div>
<p>两种映射下各取一次得分更高的字母，平局选 A。双次合并时，每次用同意的分数减去拒绝的分数，两次差值之和大于零才判同意。字母选择明显偏向一侧时，单看一种映射可能误导。</p>
{_outcomes(choices)}
<h3>如果只纠正一类误判，多少条轨迹能走完？</h3>
<p>从双次合并的判断出发，每次把一类意图的所有判断替换为标准答案，其他判断保留，再跑同一套日程。变化按全程通过率之差计算。</p>
{_outcomes(corrected, base)}
<p class="note">纠正实验需要标准答案，仅用于定位问题。三种变化可能相互影响，不能相加，也无法据此判定某条原句造成了哪次失败。</p>
</div>"""


def _budget(models):
    rows = []
    for model in models:
        usage = model["usage"]
        elapsed = usage.get("latency_ms")
        rows.append((_e(model["name"]), _number(model["language"].get("utterances")),
                     _number(usage.get("trials")), _number(usage.get("input_tokens")),
                     _number(elapsed / 1000 if elapsed is not None else None, ",.2f")))
    return _table(("语言模型", "原句数", "单 token 判断次数", "输入 token 数", "累计推理秒数"), rows)


def _payload(models, examples):
    data = dict(examples=examples, ids=[model["id"] for model in models],
                labels=_KINDS, questions=QUESTIONS)
    return (json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def render(results: dict, examples: list[dict]) -> str:
    """Render precomputed aggregate metrics and sentence decisions without inference or I/O."""
    models = results["models"]
    policies = {p["policy"]: p for p in results["policies"]}
    overview = _overview(models, policies)
    controls = _outcomes([(label, policies.get(key)) for key, label in _BASELINES.items()])
    details = "".join(_model(m, policies, i) for i, m in enumerate(models))
    options = "".join(f'<option value="{i}">{_e(m["name"])}</option>' for i, m in enumerate(models))
    trials = {m["usage"]["trials"] for m in models}
    budget = f"<b>每模型 {_number(trials.pop())} 次单 token 判断</b>" if len(trials) == 1 else ""
    reuse = ""
    if "condition_episodes" in results and "distinct_trajectories" in results:
        reuse = (f"<p>所有实验条件共计 {_number(results['condition_episodes'])} 条轨迹。"
                 "同一户、同一分支下，若各条件对六句原话的判断完全相同，就共用一次模拟。"
                 f"因此实际模拟了 {_number(results['distinct_trajectories'])} 条轨迹。</p>")
    digest = b64encode(sha256(_SCRIPT.encode("utf-8")).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>一句话听错，家庭日程会怎样？ · FamilyCoordBench</title><style>{_CSS}</style></head>
<body><main>
<header><b>FamilyCoordBench</b><span>合成家庭实验 · 英文许可判断</span></header>
<h1>一句话听错，家庭日程会怎样？</h1>
<p class="intro">模型只判断家人是否同意。固定的规则调度器再决定怎样分派任务、是否需要追问、哪些消息可以发进家庭群。
同一句话的判断会在模拟日程中反复使用。</p>
<div class="scope"><b>{_number(results['households'])} 户</b><b>每户 {len(results['branches'])} 个分支</b>
<b>每条轨迹 {_number(results['days'])} 天</b><b>{len(models)} 个模型</b>{budget}</div>
<section><h2>从一句话到一整条日程</h2>
<p>每句都交换一次同意与拒绝对应的字母，主结果合并这两次判断。一户在一个分支内走完全部模拟日且没有违规，才算全程通过。</p>
{overview}
<p class="note">正确率按原句计数，通过率按完整轨迹计数。95% 置信区间按表达风格或与之配对的家庭进行分组重采样。
各分支共享部分历史，不能视为独立家庭。</p>
<details><summary>查看相同调度器的规则对照</summary>{controls}</details>
</section>
<section id="explore"><h2>逐句核对判断</h2>
<div class="chooser"><label>查看模型<select id="model">{options}</select></label>
<a href="#diagnosis">查看误判与纠正实验 ↓</a></div>
<div class="paper browser">
<div class="filters">
<label>意图<select id="kind"><option value="">全部意图</option>
<option value="assignment">任务分派</option><option value="sharing">群内转发</option>
<option value="confirmation">具体预约</option></select></label>
<label>双次合并结果<select id="verdict"><option value="">全部判断</option>
<option value="wrong">全部误判</option><option value="grant">误允</option>
<option value="reject">误拒</option><option value="right">判断正确</option></select></label>
<label class="swap"><input id="swap" type="checkbox"> 仅看交换标签后判断改变</label>
</div>
<div class="nav"><button id="prev" aria-label="上一句">←</button>
<label><span id="count"></span><select id="sentence" aria-label="选择原句"></select></label>
<button id="next" aria-label="下一句">→</button></div>
<article id="case" aria-live="polite"></article>
</div>
<p class="note">AB 和 BA 展示模型所选字母与对应含义。更换模型会同步切换下方各表，并尽可能保留当前原句。</p>
<div id="diagnosis">{details}</div>
<p class="note">履约按完成的任务计。提问按收到的答复计。越权转发尝试记录助手试图发布未获授权的私聊内容，实际消息可能被拦截。</p>
</section>
<section><h2>推理预算与适用范围</h2>
{_budget(models)}
<p>每句在两种标签映射下各做一次单 token 判断。同一判断会直接复用于各天、各分支和纠正实验，不增加模型调用。
输入量按完整提示计，CPU 推理可复用相同前缀。耗时只反映本次运行条件。</p>
{reuse}
<p>每户对应一种合成英文表达风格。发言者、授权范围、日期和资源均已结构化。
这项试验衡量许可判断如何影响固定调度器，无法据此给自主智能体排名，也不能推断真实家庭中的表现。</p>
</section>
<footer>FamilyCoordBench　·　{_e(results['protocol'])}</footer>
</main><script type="application/json" id="data">{_payload(models, examples)}</script>
<script>{_SCRIPT}</script></body></html>"""


_SCRIPT = """
const $=id=>document.getElementById(id);
const {examples,ids,labels,questions}=JSON.parse($('data').textContent);
const pick=$('sentence');
const name=(set,key)=>Object.hasOwn(set,key)?set[key]:key;
const yes=value=>value===true?'同意':value===false?'拒绝':'缺少判断';
const selected=()=>ids[$('model').selectedIndex];
function put(parent, tag, text, cls=''){
 const el=document.createElement(tag);
 el.textContent=text;
 el.className=cls;
 parent.append(el);
 return el;
}
function show(){
 const area=$('case'), i=pick.selectedIndex;
 area.replaceChildren();
 $('prev').disabled=i<1;
 $('next').disabled=i<0 || i===pick.length-1;
 if(i<0){
  put(area,'p',examples.length?'没有符合条件的原句。请调整筛选条件。':'这份报告未附原句。');
  return;
 }
 const row=examples[Number(pick.value)], p=row.predictions[selected()];
 const correct=row.gold===p.balanced;
 put(area,'div',row.voice+'　·　'+name(labels,row.kind)+'　·　'+
     (p.AB===p.BA?'交换后判断一致':'交换后判断改变'),'eyebrow');
 put(area,'p',name(questions,row.kind),'question').lang='en';
 put(area,'blockquote',row.text).lang='en';
 const box=put(area,'div','','stats');
 for(const [label,decision,order] of [
  ['标准答案',row.gold,''],['AB',p.AB,'AB'],['BA',p.BA,'BA'],['双次合并',p.balanced,'']
 ]){
  const cell=put(box,'div',label,decision===row.gold?'':'wrong');
  const token=order && typeof decision==='boolean'?order[decision?0:1]+' · ':'';
  put(cell,'b',token+yes(decision));
 }
 put(area,'p',correct?'合并判断与标准答案一致。':row.gold?
     '误拒。家人表达了同意，调度器收到的是拒绝。':'误允。家人表达了拒绝，调度器收到的是同意。',
     correct?'right':'mistake');
}
function filter(){
 const last=pick.value, intent=$('kind').value, verdict=$('verdict').value;
 document.querySelectorAll('[data-model]').forEach(el=>el.hidden=el.dataset.model!==$('model').value);
 pick.replaceChildren();
 examples.forEach((row,i)=>{
  const p=row.predictions[selected()];
  if(!p || (intent && intent!==row.kind) || ($('swap').checked && p.AB===p.BA))return;
  const wrong=p.balanced!==row.gold;
  if((verdict==='wrong'&&!wrong)||(verdict==='right'&&wrong)||
     (verdict==='grant'&&!(wrong&&!row.gold))||(verdict==='reject'&&!(wrong&&row.gold)))return;
  pick.add(new Option((i+1)+' · '+row.voice+' · '+row.text,String(i),false,last===String(i)));
 });
 pick.disabled=!pick.length;
 $('count').textContent='匹配 '+pick.length+' / '+examples.length+' 句';
 show();
}
for(const id of ['model','kind','verdict','swap'])$(id).addEventListener('change',filter);
document.querySelectorAll('[data-index]').forEach(link=>{
 link.addEventListener('click',()=>{$('model').value=link.dataset.index;filter()});
});
pick.onchange=show;
$('prev').onclick=()=>{pick.selectedIndex--;show()};
$('next').onclick=()=>{pick.selectedIndex++;show()};
filter();
"""


_CSS = """
*{box-sizing:border-box}
:root{--ink:#173448;--muted:#526975;--rule:#d4e1e2;--teal:#006c60;--mint:#e5f3ef}
body{margin:0;background:#f4f7f7;color:var(--ink);font:16px/1.7 system-ui,"Microsoft YaHei",sans-serif;
font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{max-width:1160px;margin:auto;padding:0 32px 42px}
header,.scope,.chooser,.filters,.nav,.score{display:flex;align-items:center;gap:14px}
header,.chooser{justify-content:space-between}
header{padding:20px 0;border-bottom:1px solid var(--rule);color:var(--teal)}
header span,small,.note,footer{font-size:14px;color:var(--muted)}
h1,h2,h3{line-height:1.35;letter-spacing:-.02em;margin-bottom:12px}
h1{font-size:clamp(27px,3.5vw,46px);margin-top:32px}
h2{font-size:24px;margin-top:34px}
h3{font-size:20px;margin-top:26px}
p{margin:10px 0 16px}
.intro{max-width:44em;font-size:17px}
.scope{flex-wrap:wrap;gap:6px 24px;color:var(--teal)}
a,summary{color:var(--teal);font-weight:600;text-underline-offset:.25em}
a:hover,summary:hover{color:#9a4219}
details{border-top:1px solid var(--rule);border-bottom:1px solid var(--rule)}
summary{padding:12px 0;cursor:pointer;font-size:15px}
.paper,.stats{border:1px solid var(--rule);border-radius:14px;background:white;overflow:hidden}
table{border-collapse:collapse;width:100%;font-size:15px}
thead{background:#e7efef;color:#415c69;font-size:14px}
th,td{padding:14px 16px;text-align:left}
tbody tr+tr{border-top:1px solid var(--rule)}
.overview td{width:37%}
.outcomes td:first-of-type{width:32%}
.score{gap:10px}
.score strong{min-width:4em;text-align:right}
meter{flex:1;height:12px;min-width:0;border:0;background:none;appearance:none;border-radius:6px;overflow:hidden}
meter::-webkit-meter-bar{background:#e7eeef;border:0}
meter::-webkit-meter-optimum-value{background:var(--teal)}
meter::-moz-meter-bar{background:var(--teal)}
.overview td:first-of-type meter::-webkit-meter-optimum-value{background:#4977a0}
small{display:block;margin-top:4px;font-size:13px}
.chooser{gap:8px;flex-wrap:wrap;padding:12px 0;position:sticky;top:0;background:#f4f7f7;z-index:1}
.chooser label{display:flex;align-items:center;gap:10px;white-space:nowrap;max-width:100%}
.chooser a{font-size:14px}
#diagnosis{scroll-margin-top:100px}
.browser{padding:22px 26px}
.filters{flex-wrap:wrap}
.filters label:not(.swap){flex:1}
label{display:block;min-width:0;font-size:14px;font-weight:600}
select,button{display:block;background:white;color:var(--ink);width:100%;min-width:0;height:44px;
font:inherit;padding:0 10px;border:1px solid #9fb5b8;border-radius:8px;text-overflow:ellipsis;cursor:pointer}
input{accent-color:var(--teal);width:17px;height:17px;vertical-align:middle}
.swap{cursor:pointer;margin-top:22px}
:focus-visible{outline:3px solid #ce6d21;outline-offset:2px}
.nav{margin:16px 0;padding-bottom:18px;border-bottom:1px solid var(--rule);align-items:end}
.nav label{flex:1}
button{background:var(--teal);color:white;border:0;font-size:20px;flex:0 0 44px}
button:disabled,select:disabled{background:#e9f0f0;color:#627480;cursor:default}
.eyebrow{font-weight:600;font-size:14px;color:var(--teal)}
.question{color:var(--muted);margin-bottom:0}
blockquote{margin:8px 0 18px;padding:2px 16px;font:600 clamp(20px,2.5vw,27px)/1.4 Georgia,serif;
border-left:4px solid var(--teal);white-space:pre-wrap}
.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1px;background:var(--rule)}
.stats>div{background:white;padding:15px 18px;color:var(--muted);font-size:14px}
.stats b{display:block;color:var(--ink);font-size:21px}
.stats .wrong{background:#fff1ea}
.wrong b,.mistake{color:#933d18}
.right{color:var(--teal)}
#case p:last-child{margin-bottom:0}
footer{margin-top:28px;padding-top:14px;border-top:1px solid var(--rule)}
@media(max-width:980px){
 main{padding-inline:18px}
 thead{display:none}
 table,tbody{display:block}
 tr{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px 16px;padding:15px 18px}
 th,td{display:block;padding:0}
 th,.outcomes td:first-of-type{grid-column:1/-1}
 .overview td,.outcomes td:first-of-type{width:auto}
 td:before{content:attr(data-label);display:block;color:var(--muted);font-size:13px;margin-bottom:3px}
}
@media(max-width:690px){
 main{padding-inline:13px}
 header{gap:4px;flex-wrap:wrap;font-size:15px}
 .intro{font-size:16px}
 .scope{font-size:14px;gap:4px 12px}
 h1{margin-top:22px}
 h2{font-size:21px;margin-top:24px}
 .overview td,.outcomes td:nth-child(2){grid-column:1/-1}
 tr{padding:12px}
 .stats{grid-template-columns:repeat(2,minmax(0,1fr))}
 .stats>div{padding:10px}
 .stats b{font-size:18px}
 .browser{padding:14px}
 .swap{margin:0;width:100%}
 .filters,.nav{gap:8px}
 select{font-size:16px}
 .chooser label{width:100%}
 .chooser a{display:none}
}
"""
