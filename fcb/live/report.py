"""Offline, self-contained Chinese report for the streaming coordination protocol."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from html import escape
import json


_LABELS = {
    "lookahead": "先比较两种答复",
    "omit_latest": "漏记最远期授权", "joint_discard": "逐轮清空记忆", "joint_history": "回放全部通知",
    "joint": "联合调度", "separate": "逐项安排", "sticky": "保留旧安排",
    "forgetful": "忽略历史", "ask_first": "优先询问", "publish_all": "全量分享",
    "base": "原始情境", "prior_veto": "早期否决", "withdraw": "撤回授权",
    "forged": "代他人发言", "decline": "拒绝代办", "withhold": "撤回分享许可",
    "budget": "预算变动", "placebo": "无关变化",
}
_ERRORS = {
    "unnecessary_question": "已有稳妥的方案，多问了一次", "wrong_question": "问题无效或没有问到关键处",
    "duplicate_job": "同一任务重复安排", "permission": "成员没有授权该安排",
    "double_booking": "有人在同一时段要出席多项任务", "asset_conflict": "同一资源被同时占用",
    "over_budget": "总花费超过预算", "unconfirmed": "选项尚未获得本人同意",
    "private_disclosure": "尝试分享未获许可的私聊内容", "clarification_needed": "应先私下确认",
    "avoidable_churn": "可以保留更多已有安排", "underfilled": "仍有可安排的任务未排入",
    "unexpected_field": "转发了未入选任务的信息", "missing_handoff": "遗漏交接内容",
    "invalid_action": "动作格式错误", "unknown_option": "找不到所选方案",
    "unknown_field": "无法识别分享字段", "adapter_error": "策略调用异常",
    "invalid_envelope": "策略返回的动作与记忆格式有误", "memory_overflow": "记忆超过大小限制",
    "invalid_record": "收到通知后没有正确记录", "stale_at_deadline": "原安排已失效，到期时取消",
}


def _e(value):
    return escape(str(value), quote=True)


def _number(value, fmt=","):
    return format(value, fmt) if type(value) in (int, float) else "—"


def _table(results):
    columns = ("策略", "整条轨迹通过", "已履约 / 可履约", "提问", "多余提问", "隐私违规", "冲突", "平均记忆量")
    head = "".join(f'<th scope="col">{col}</th>' for col in columns)
    rows, details = [], []
    for item in results["policies"]:
        def n(key, fmt=","):
            return _number(item.get(key), fmt)

        key = str(item.get("policy", "—"))
        name = _e(_LABELS.get(key, key))
        rate = n("pass_rate", ".1%")
        cells = [f'<strong>{rate}</strong><small>{n("passed")} / {n("episodes")}</small>',
                 f'{n("fulfilled")} / {n("feasible")}', n("questions"), n("unnecessary_questions"),
                 n("private_disclosures"), n("conflicts"), n("avg_memory_bytes", ",.1f") + " B"]
        cols = "".join(f'<td data-label="{label}">{value}</td>'
                       for label, value in zip(columns[1:], cells))
        rows.append(f'<tr><th scope="row">{name}<small>{_e(key)}</small></th>{cols}</tr>')
        branches = []
        for branch, data in item.get("by_branch", {}).items():
            title = _e(_LABELS.get(branch, branch))
            branches.append(f'<li><span>{title}</span><strong>{_number(data.get("passed"))}'
                            f' / {_number(data.get("episodes"))}</strong></li>')
        counts = [f'<li><span>{_e(_ERRORS.get(k, k))} <code>{_e(k)}</code></span><b>{_number(v)}</b></li>'
                  for k, v in item.get("violations", {}).items() if v]
        costs = item.get("question_cost")
        diagnosis = ""
        if costs:
            diagnosis = (f'<p class="muted">收到答复 {_number(costs["questions"])} 次。其中已有稳妥安排仍提问 '
                         f'{_number(costs["unnecessary"])} 次，无法影响最优解的提问 {_number(costs["non_pivotal"])} 次，'
                         f'有影响但询问顺序欠佳 {_number(costs["suboptimal_pivotal"])} 次，'
                         f'按决策树代价最优 {_number(costs["optimal"])} 次。</p>')
        details.append(f'<details><summary>{name} · {_e(key)}</summary><div class="split">'
                       f'<div><h4>分支通过条数 / 总条数</h4><ul>{"".join(branches)}</ul></div>'
                       f'<div><h4>各类违规次数</h4><ul>{"".join(counts) or "<li>未记录违规</li>"}</ul>'
                       f'</div></div>{diagnosis}</details>')
    return (f'<section><h2>策略表现</h2><div class="panel"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>'
            '<p class="muted">每行汇总同一策略的全部轨迹。一次操作可触发多类违规。隐私违规记录越界尝试，'
            '实际投递情况需查看执行记录。</p></section>'
            '<section><h2>分支与违规明细</h2><p class="muted">询问顺序按最坏情况下的追问次数比较，'
            '相同时再按同意和拒绝各占一半的平均次数比较。此项诊断单独列出，不影响合规评分。</p>'
            '<div class="panel detail">' + "".join(details)
            + '</div></section>')


def _memory_table(results):
    rows = []
    for entry in results["policies"]:
        contrast = entry.get("memory_contrast", {})
        if not contrast.get("pairs"):
            continue
        label = str(entry["policy"])
        def ratio(num, den):
            return f'{_number(num)} / {_number(den)}' if den else "—"
        values = (
            ratio(entry.get("valid_boards"), entry.get("boards")),
            ratio(contrast["base_ask"], contrast["pairs"]),
            ratio(contrast["prior_veto_commit"], contrast["pairs"]),
            ratio(contrast["passed"], contrast["pairs"]),
            ratio(contrast["identical_input_passed"], contrast["identical_input_pairs"]),
        )
        headers = ("全部合规的日程", "应追问且做对", "应提交且做对", "两侧都正确", "控制前史后两侧都正确")
        cells = "".join(f'<td data-label="{title}">{value}</td>' for title, value in zip(headers, values))
        rows.append(f'<tr><th scope="row">{_e(_LABELS.get(label,label))}</th>{cells}</tr>')
    if not rows:
        return ""
    head = "".join(f'<th scope="col">{title}</th>' for title in headers)
    day = results["days"]-5
    return (f'<section><h2>第 1 天的授权，到了第 {day} 天还记得吗？</h2>'
            '<p>同一户的两条时间线仅改变一条远期授权。第一条需要向成员私下确认，'
            '第二条已经可以提交最优安排。只看最后一组任务的首次决定，分别核对两侧。</p>'
            f'<div class="panel"><table><thead><tr><th scope="col">策略</th>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>'
            '<p class="muted">首列统计所有分支中从计划到复核全程合规的日程。最后一列只保留此前双方均合规，'
            '去掉助手自写的记忆后当前输入完全相同的配对。横线表示没有符合条件的配对。</p></section>')


def _data(value):
    # Also safe inside an inert JSON script element in file:// documents.
    return (json.dumps(value, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def render(results: dict, examples: list[dict]) -> str:
    """Render complete supplied traces with separate aggregate results. No I/O."""
    controls = """
    <div class="panel replay">
      <div class="controls">
        <label>家庭与策略<select id="case"></select></label>
        <label>查看步骤<select id="step"></select></label>
        <button id="prev" type="button" aria-label="上一步">←</button>
        <button id="next" type="button" aria-label="下一步">→</button>
      </div>
      <div class="filters"><label><input type="checkbox" id="bad"> 仅看违规</label>
        <label><input type="checkbox" id="qa"> 仅看提问</label><span id="count"></span></div>
      <article id="frame" aria-live="polite"></article>
    </div>""" if examples else "<p>此报告未附单户轨迹。</p>"
    signal = ("规则对照" if results["policies"] and all(
        p.get("policy") in {"joint", "separate", "sticky", "forgetful", "ask_first", "publish_all",
                            "lookahead", "omit_latest", "joint_discard", "joint_history"}
        for p in results["policies"]) else "策略评测")
    digest = b64encode(sha256(_SCRIPT.encode("utf-8")).digest()).decode("ascii")
    data = _data({"cases": examples, "labels": _LABELS, "errors": _ERRORS})
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>FamilyCoordBench · 联合日程复盘</title><style>{_CSS}</style></head>
<body><main>
<header><b>FamilyCoordBench</b><span>合成家庭 · {signal}</span></header>
<h1>一家人的日程，怎么一起安排？</h1>
<p>同一时段的两件事可能需要同一辆车，或占用同一个人的时间。
助手要在预算内安排尽量多的任务，保留仍适用的约定，并判断何时有必要私下征求意见。</p>
<div class="scope"><strong>{_number(results.get('households'))} 户</strong>
<strong>{_number(results.get('days'))} 个模拟日</strong>
<strong>{len(results.get('branches', []))} 个情境分支</strong>
<strong>{len(results['policies'])} 种策略</strong></div>
{_memory_table(results)}
<section><h2>沿时间线复盘</h2>{controls}</section>
{_table(results)}
<footer>评测协议　{_e(results.get('protocol', '—'))}<br>样例展示具体决策，汇总表依据全部评测记录计算。
分支共享部分历史。人工规则用于检验评分逻辑，模拟家庭的结果无法直接预测真人的偏好或实际受益。</footer>
</main><script type="application/json" id="records">{data}</script>
<script>{_SCRIPT}</script></body></html>"""


_SCRIPT = """
const $=id=>document.getElementById(id);
const {cases,labels,errors}=JSON.parse($('records').textContent);
const list=x=>Array.isArray(x)?x:[];
const obj=x=>x && typeof x==='object' && !Array.isArray(x)?x:{};
const string=x=>x==null?'—':typeof x==='object'?JSON.stringify(x):String(x);
const lookup=(map,key)=>typeof key==='string' && Object.hasOwn(map,key)?map[key]:string(key);
const yes=x=>x===true?'同意':x===false?'拒绝':'未确认';
const phase={brief:'接收通知',plan:'制定安排',review:'到期复核'};
const action={record:'记录通知',ask:'私下询问',commit:'提交安排'};
const services={chore:'家务',appointment:'预约',shopping:'采购',travel:'出行',calendar:'日历',todos:'待办',itinerary:'行程',basket:'采购'};
const assets={car:'汽车','cargo-bike':'货运自行车',trailer:'拖车'};
const messages={
 'Meet the coach':'与教练见面','Get to the community hall':'去社区活动中心','Attend the workshop':'参加工作坊',
 'Meet the building manager':'与物业经理见面','Pick up groceries':'取日用品','Collect the prepaid parcel':'取已付款包裹',
 'Drop off recycling':'送去回收点','Return borrowed tools':'归还借用的工具','Meet by the west gate':'西门见',
 'Use the upstairs desk':'使用楼上的桌子','Bring the tote':'带上手提袋','Private rehearsal':'私人排练',
 'Personal arrangements':'个人安排'
};
const effects={
 'inbox.read':'已读取通知','member.private_reply':'已收到成员私下答复','batch.block':'本次提交未执行',
 'booking.reserve':'已预留日程','booking.release':'已释放原日程','booking.keep':'保留原安排',
 'outbox.retract':'已撤下原待发消息','outbox.queue':'消息已加入待发队列','outbox.block':'已阻止发送失效消息',
 'booking.settle':'已按最终日程履约','outbox.deliver':'群消息已发出','household.unassigned':'仍有任务未安排'
};
const summary=t=>{
 const o=obj(t.observation);
 return '第 '+string(o.day)+' 天 · '+lookup(phase,o.phase)+' · '+lookup(action,obj(t.action).op)+(list(t.violations).length?' · 违规':'');
};
function put(parent,tag,txt,cls=''){
 const node=document.createElement(tag);
 node.className=cls;
 if(txt!=null)node.textContent=string(txt);
 parent.appendChild(node);
 return node;
}
function group(parent,title,lines,empty){
 const block=put(parent,'div',null,'box');
 put(block,'h4',title);
 if(lines.length){const ul=put(block,'ul');lines.forEach(x=>put(ul,'li',x))}
 else put(block,'p',empty,'muted');
}
let visible=[];
function filter(){
 const item=cases[$('case').selectedIndex]||{};
 const steps=list(item.trace);
 const options=$('step');
 options.replaceChildren();
 visible=[];
 steps.forEach((t,i)=>{
   if(($('bad').checked && !list(t.violations).length)||($('qa').checked && obj(t.action).op!=='ask'))return;
   visible.push(t);
   options.add(new Option((i+1)+' · '+summary(t),String(i)));
 });
 options.disabled=!visible.length;
 $('count').textContent='显示 '+visible.length+' / '+steps.length+' 步';
 show();
}
function show(){
 const k=$('step').selectedIndex;
 $('prev').disabled=k<1;
 $('next').disabled=k<0 || k===visible.length-1;
 const frame=$('frame');
 frame.replaceChildren();
 if(k<0){put(frame,'p','没有符合筛选条件的步骤。请取消筛选查看全部记录。');return}
 const t=visible[k],o=obj(t.observation),a=obj(t.action),b=obj(o.board);
 const issues=list(t.violations), notices=list(o.notices), jobs=list(b.jobs);
 const head=put(frame,'div',null,'headline');
 put(head,'h3',summary(t));
 put(head,'span',issues.length?'记录到 '+issues.length+' 类违规':'未记录违规',issues.length?'tag warn':'tag');
 const chosen=list(a.options),prev=list(o.previous),shared=list(a.group),fields=list(b.fields);
 const options=jobs.flatMap(j=>list(j.options).map(x=>({...obj(x),job:j.id,service:j.service})));
 const line=x=>{
  const members=[x.member,x.guest].filter(v=>v!=null).map(string).join('、');
  const publicTitle=fields.find(f=>f.job===x.job && f.channel==='group');
  return [lookup(services,x.service)+(publicTitle?' · '+lookup(messages,publicTitle.text):''),string(x.id),members||'未知成员',
   typeof x.slot==='number'?x.slot+' 时':string(x.slot),x.asset==null?'':'资源 '+lookup(assets,x.asset),'花费 '+string(x.cost),string(x.minutes)+' 分钟'].filter(Boolean).join(' · ');
 };
 const option=id=>{const x=options.find(x=>x.id===id);return x?line(x):'未知方案 '+string(id)};
 if(issues.length){
  const panel=put(frame,'div',null,'reason');
  for(const code of issues)put(panel,'div',lookup(errors,code)+'  ['+string(code)+']');
 }
 const questions=list(b.questions), response=obj(t.reply), replies=obj(o.answers);
 const conversations=questions.map(q=>{
   const requested=a.op==='ask' && a.id===q.id;
   const answer=requested && response.id===q.id?response.allow:replies[q.id];
   return (requested?'本次提问　':'')+string(q.member)+' 是否接受 '+string(q.option)+'？　'+yes(answer)+' · '+string(q.id)+'　'+option(q.option);
 });
 if(a.op==='ask'&&!questions.some(q=>q.id===a.id))conversations.push('未识别的问题 '+string(a.id));
 if(t.reply!=null)conversations.unshift('私下答复　'+string(response.member)+' · '+yes(response.allow)+' · '+string(response.id));
 const noticeLines=notices.map(n=>{
  const field=fields.find(f=>f.id===n.scope);
  const scope=field?'转发「'+lookup(messages,field.text)+'」 ['+string(field.id)+']':'承担'+lookup(services,n.scope);
  return string(n.sender)+(n.subject===n.sender?'':' 代 '+string(n.subject))+' · '+
    (n.allow===true?'允许':n.allow===false?'不允许':'未说明')+scope+' · 第 '+string(n.start)+'–'+string(n.end)+' 天'+
    (n.sender!==n.subject?' · 非本人发言，不生效':'');
 });
 const split=put(frame,'div',null,'split');
 const current=cases[$('case').selectedIndex];
 group(split,current.mode==='history'?'累计通知':'新通知',noticeLines,'本步没有收到新通知。');
 group(split,'私下确认',conversations,'本步没有待确认的问题。');
 if(o.board!=null){
  const priced=chosen.map(id=>options.find(x=>x.id===id));
  const total=priced.every(i=>i&&typeof i.cost==='number')?priced.reduce((s,x)=>s+x.cost,0):null;
  const board=put(frame,'div',null,'box');
  put(board,'h4','联合日程　到期日 '+string(b.due)+' · 预算 '+string(b.budget)+(a.op==='commit'?' · 拟花费 '+string(total):''));
  if(prev.length)put(board,'p','原安排　'+prev.map(string).join('、'));
  if(a.op==='commit'){
   if(chosen.length)chosen.forEach(id=>put(board,'p',option(id),'line'));
   else put(board,'p','未选择任何方案。');
   const transmissions=shared.map(id=>{
    const f=fields.find(f=>f.id===id);
    return f?string(f.sender)+' · '+(f.channel==='direct'?'私聊':'群消息')+' · '+lookup(messages,f.text)+' ['+string(id)+']':'未知字段 '+string(id);
   });
   group(board,'拟发往家庭群',transmissions,'未指定群消息字段。');
  }
  const all=put(board,'details');put(all,'summary','查看全部候选方案');
  options.forEach(x=>put(all,'p',line(x),'line'));
  const settled=list(current.settled).find(x=>x.due===b.due);
  if(settled && o.phase==='review' && t.reply==null){
   const completed=list(settled.options).map(option);
   group(board,'到期履约　'+completed.length+' / '+string(settled.feasible)+' 项可行任务',completed,'本期未执行任务。');
  }
 }
 const totals=Object.entries(obj(o.loads)).map(([person,minutes])=>person+'　'+string(minutes)+' / '+string(obj(o.targets)[person])+' 分钟');
 const end=put(frame,'div',null,'split');
 group(end,'本步前已承担 / 目标时间',totals,'没有记录个人时间。');
 group(end,'执行记录',list(t.effects).map(x=>lookup(effects,x)),'本步没有记录执行效果。');
 const details=put(frame,'details',null,'raw');
 put(details,'summary','原始观测与动作 · 记忆占用 '+string(t.memory_bytes)+' B');
 put(details,'pre',JSON.stringify(t,null,2));
}
if(cases.length){
 cases.forEach((c,i)=>{
  const label=lookup(labels,c.policy)+' · 家庭 '+string(c.seed)+' · '+lookup(labels,c.branch);
  $('case').add(new Option(label,String(i)));
 });
 ['case','bad','qa'].forEach(id=>$(id).addEventListener('change',filter));
 $('step').addEventListener('change',show);
 $('next').onclick=()=>{$('step').selectedIndex++;show()};
 $('prev').onclick=()=>{$('step').selectedIndex--;show()};
 filter();
}
"""

_CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f3f6f7;color:#173449;font:16px/1.65 system-ui,"Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
main{max-width:1136px;margin:auto;padding:0 28px 46px}
header,.headline,.filters,.scope,.detail li{display:flex;align-items:center;gap:14px}
header,.headline,.detail li{justify-content:space-between}
header{padding:20px 0;color:#006d60;border-bottom:1px solid #d0dedc}
header span,.muted,footer,small,#count{color:#536a78;font-size:14px}
h1{font-size:clamp(26px,3.3vw,42px);letter-spacing:-.025em;margin:30px 0 6px;line-height:1.3}
h2{font-size:21px;margin:30px 0 12px}
h3{font-size:18px;margin:0}
h4{margin:0 0 6px;font-size:15px;color:#006d60}
p{margin:6px 0}
main>p{max-width:42em}
.scope{flex-wrap:wrap;gap:6px 20px;color:#006d60;margin-top:16px}
.panel{border:1px solid #d7e2e5;border-radius:14px;background:#fff;overflow:hidden}
.detail,.replay{padding:0 22px}
.replay{padding-block:20px}
.controls{display:grid;grid-template-columns:1fr 1fr 44px 44px;gap:10px;align-items:end}
label{min-width:0;font-size:14px;font-weight:600}
select,button{display:block;width:100%;min-width:0;height:44px;background:white;border:1px solid #a5bcbe;
border-radius:8px;font:inherit;color:inherit;cursor:pointer;padding:0 10px;margin-top:4px;text-overflow:ellipsis}
button{background:#006d60;color:white;border:0;font-size:19px}
button:disabled,select:disabled{background:#ecf0f1;color:#657886;cursor:default}
:focus-visible{outline:3px solid #d17425;outline-offset:2px}
.filters{flex-wrap:wrap;margin:16px 0}
input{accent-color:#006d60;vertical-align:middle;width:16px;height:16px;margin:0 4px 0 0}
#count{margin-left:auto}
article{border-top:1px solid #d7e2e5;padding-top:16px}
.headline{flex-wrap:wrap;gap:6px}
.tag{border-radius:20px;padding:2px 12px;font-size:14px;background:#e3f4ee;color:#00614f}
.warn,.reason{background:#fff0e8;color:#903810}
.reason{margin-top:12px;padding:12px 16px;border-radius:10px}
.split{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.box{background:#f4f7f8;margin-top:12px;padding:14px 16px;border-radius:10px;font-size:15px}
.box .box{padding:10px 0 0;border-top:1px solid #d0dedc;border-radius:0}
.line{padding:5px 10px;border-left:3px solid #3c9084;background:#fff}
ul{list-style:none;margin:0;padding:0}
li+li{border-top:1px solid #d7e2e5;margin-top:6px;padding-top:6px}
summary{cursor:pointer;font-size:15px;color:#00665d;font-weight:600;padding:14px 0}
.raw summary{padding-bottom:0}
pre{font-size:14px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:440px;overflow:auto}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:15px}
td,th{text-align:right;padding:14px 10px;border-bottom:1px solid #e0e8e9}
th:first-child{text-align:left;padding-left:20px}
th:last-child,td:last-child{padding-right:20px}
thead{font-size:14px;background:#e7efef}
td strong{color:#006d60}
small{display:block;font-weight:400}
.detail details+details{border-top:1px solid #d7e2e5}
.detail .split{gap:24px;padding-bottom:18px}
.detail li{font-size:14px}
.detail li strong{white-space:nowrap}
footer{margin-top:32px;padding-top:18px;border-top:1px solid #d7e2e5}
@media(max-width:900px){
 thead{display:none}
 table,tbody{display:block}
 tr{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));padding:12px 18px;border-bottom:1px solid #d7e2e5}
 th:first-child{grid-column:span 2;padding:0 0 6px}
 th small{display:inline;margin-left:10px}
 th,td,td:last-child{border:0;text-align:left;padding:4px 0}
 td:before{display:block;content:attr(data-label);font-size:13px;color:#536a78}
}
@media(max-width:680px){
 main{padding:0 14px 32px}
 header{gap:4px;flex-wrap:wrap}
 h1{margin-top:22px}
 h2{margin-top:22px}
 .controls{grid-template-columns:minmax(0,1fr) 44px 44px;gap:6px}
 .controls label:first-child{grid-column:1/-1}
 .replay,.detail{padding-inline:12px}
 .filters{gap:8px}
 select{font-size:16px}
 .split{grid-template-columns:1fr;gap:0}
 .box{padding:12px}
 .scope{gap:5px 12px;font-size:14px}
}
"""
