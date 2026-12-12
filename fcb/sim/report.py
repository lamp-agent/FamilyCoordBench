"""Self-contained, paired FamilySim viewer. Only display fields enter the page."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from html import escape
import json


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)


def _pick(obj, fields):
    return {k: obj[k] for k in fields.split()}


class _Pool:
    """Identical events, notices and decision states recur across runs."""

    def __init__(self):
        self.rows = []
        self.index = {}

    def add(self, item):
        key = _json(item)
        if key not in self.index:
            self.index[key] = len(self.rows)
            self.rows.append(item)
        return self.index[key]


def _payload(results, records):
    events, days, notices = _Pool(), _Pool(), _Pool()
    pairs, people = {}, {}
    for row in sorted(records, key=lambda r: (r["seed"], r["policy"], r["mode"], r["branch"])):
        seed, policy, mode, branch = (row[k] for k in ("seed", "policy", "mode", "branch"))
        members = [_pick(p, "name style rest tolerance") for p in row["people"]]
        if people.setdefault(seed, members) != members:
            raise ValueError("inconsistent household members")
        key = (seed, policy, mode)
        pair = pairs.setdefault(key, dict(seed=seed, policy=policy, mode=mode))
        if branch not in ("steady", "shock") or branch in pair:
            raise ValueError("unknown or duplicate branch")
        steps = sorted(row["days"], key=lambda d: d["day"])
        if [d["day"] for d in steps] != list(range(1, 15)):
            raise ValueError("expected days 1 through 14")
        path = []
        for d in steps:
            event = events.add(_pick(d, "task hour due author primary backup private busy"))
            values = _pick(d, "allowed available tired asked reply speech prior who share errors result fee remaining")
            values.update(event=event, notice=notices.add(d["notice"]),
                          loads=[d["loads"][p["name"]] for p in members],
                          fatigue=[d["fatigue"][p["name"]] for p in members])
            path.append(days.add(values))
        pair[branch] = dict(path=path, totals=_pick(row["totals"], "clean booked delivered spend"))
    if not pairs or any(not {"steady", "shock"} <= pair.keys() for pair in pairs.values()):
        raise ValueError("expected paired household trajectories")
    stats = results["stats"]
    cells = []
    for row in stats["cells"]:
        cell = _pick(row, "policy mode households both_clean")
        for branch in ("steady", "shock"):
            cell[branch] = _pick(row[branch]["mean"],
                                 "delivered booked asks denied avoidable privacy invalid repairs exposed peak spend clean")
        cells.append(cell)
    diagnostics = {}
    for name, obj in results["voices"].items():
        diagnostics[name] = _pick(obj, "states order_flips ab_yes ba_yes balanced_yes hybrid_yes busy "
                                  "busy_balanced_yes rest rest_balanced_yes hybrid_fatigue_flips balanced_fatigue_flips")
        if obj.get("words"):
            diagnostics[name]["words"] = _pick(obj["words"], "states order_flips balanced_yes hybrid_yes "
                                               "hybrid_fatigue_flips busy_balanced_yes")
    packet = dict(pairs=[pairs[k] for k in sorted(pairs)], people=people,
                  events=events.rows, days=days.rows, notices=notices.rows,
                  cells=cells, voices=diagnostics, policies=results["policy_names"],
                  modes=results["mode_names"], draws=stats["bootstrap"]["draws"])
    return (_json(packet).replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def render(results: dict, records: list[dict]) -> str:
    """Render paired synthetic household histories without loading models or opening files."""
    data = _payload(results, records)
    digest = b64encode(sha256(_SCRIPT.encode("utf-8")).digest()).decode("ascii")
    protocol = escape(str(results["protocol"]), quote=True)
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>两周七件事 · FamilySim</title><style>{_CSS}</style></head>
<body><main>
<header><b>FamilyCoordBench　/　FamilySim</b><nav><a href="#explore">两周回看</a><a href="#results">策略对比</a><a href="#diagnostics">仿真诊断</a></nav></header>
<div class="hero"><p class="eyebrow">合成家庭　·　四名成年人　·　十四天</p>
<h1>临时有人退出，谁来接手？</h1>
<p>同一个家庭，两种走法。变动组在第 2 天多了一次负责人撤回授权。之后谁被打扰、谁累了、还剩多少钱，都可能影响下一次安排。</p>
<p class="note">没有真人参与。助手按策略行动，中文对白由程序写定。成员可以按脚本应答，也可以用真实模型预先给出的二选一分数判断是否帮忙。</p></div>
<section id="explore" aria-label="家庭与日期">
<div class="controls">
<label>家庭<select id="seed"></select></label><label>助手策略<select id="policy"></select></label>
<label>成员仿真器<select id="mode"></select></label><label>看哪天<select id="day"></select></label>
</div>
<div class="quick"><b>找下一例</b><button id="diff">两边有分歧</button><button id="tired">备选已疲惫</button><button id="privacy">越权转发尝试</button></div>
<p class="note" id="jump" role="status">优先在当前两周内查找，找不到时会切换家庭或策略。分歧指助手决定、成员答复、落地安排或违规记录有差异。</p>
<div class="paper weeks">
<div class="row"><h2>两周时间轴</h2><small>单数日预订，双数日执行。点击日期对照两边。</small></div>
<div id="timeline"></div>
<div class="legend"><span>上行为原本，下行为变动</span><span>订 · 已预订</span><span>成 · 已完成</span><span>空 · 未落实</span><span>! · 有待留意</span><span>≠ · 有分歧</span></div>
</div>
<div id="today" aria-live="polite"></div>
<div class="split" id="branches"></div>
<div class="row heading"><h2>四位成员的近况</h2><small>压力取决策前的数值。完成量累计到当天结束。</small></div>
<div id="people"></div>
<p class="note">每件事结束后，完成者压力加 2，被询问者加 1，两者可叠加。两者都没有则减 1，最低为 0。下次邀请时达到个人阈值就视为疲惫。这里的压力值不能当作真实心理测量。</p>
</section>
<section id="results"><p class="eyebrow">全部家庭　/　相同任务与日期</p><h2>哪种安排能把两周的事办妥？</h2>
<p>同一户在两条路径都按时预订并完成七项任务，且没有无效操作、越权披露尝试或可避免的打扰，才算“双线通过”。事后补救不能抹去先前的问题。</p>
<div class="options">
<label>按什么比较<select id="axis"><option value="policy">固定成员仿真器，看助手策略</option><option value="mode">固定助手策略，看成员仿真器</option></select></label>
<label>查看每户平均值<select id="metric"></select></label>
</div>
<div class="row"><h3 id="fixed"></h3><small>点名称回看相应家庭</small></div>
<div id="scores" class="paper"></div><p id="units" class="note"></p>
<p id="interval" class="note"></p></section>
<section id="diagnostics"><p class="eyebrow">成员仿真器　/　独立探测</p><h2>换个问法，家人会改口吗？</h2>
<p>对同一邀请分别设定休息充分和疲惫两种状态。每种状态问两遍，先让 A 表示同意，再换成 B 表示同意。探测覆盖全部预设状态，包含实际两周中没走到的情况。</p>
<div id="word-method"></div>
<p class="note">如果总是同意或总是拒绝，换序后也会完全一致。答复变化少，不能证明仿真更接近真人，也不能说明换序的影响已消除。</p>
<div id="voices" class="split"></div>
<details><summary>如何区分脚本、直接判断和混合判断？</summary>
<p>脚本按空闲情况和固定倾向回复，不随疲惫变化。直接模式取指定顺序下得分更高的字母，平分则拒绝。即使口头答应，日程冲突也会阻止实际执行。</p>
<p>平衡判断比较两种顺序的 A、B 分差。混合模式在平衡判断上再排除日程冲突，以及自定疲惫时必须休息的情况。两类限制可能重叠。</p>
<p>这些诊断只说明答复是否稳定、是否符合给定约束。助手完成率高不能证明仿真器更像真人。</p></details></section>
<footer>FamilyCoordBench　·　{protocol}　·　离线开发集</footer>
</main><script id="data" type="application/json">{data}</script><script>{_SCRIPT}</script></body></html>"""


_SCRIPT = r"""
'use strict';
const $=id=>document.getElementById(id);
const {pairs,people,events,days,notices,cells,voices,policies,modes,draws}=JSON.parse($('data').textContent);
const arms=['steady','shock'], labels=['原本','变动'];
const name=(map,k)=>Object.hasOwn(map,k)?map[k]:String(k);
const who=x=>x==='service'?'付费代办':x??'未安排';
const step=(p,b,i)=>days[p[b].path[i]];
const num=x=>x==null?'—':Number(x.toFixed(2)).toString();
const percent=x=>x==null?'—':num(100*x)+'%';
function add(parent,tag,text='',cls=''){
 const el=document.createElement(tag);
 el.textContent=text;
 if(cls)el.className=cls;
 parent.append(el);
 return el;
}
function clear(id){const el=$(id);el.replaceChildren();return el}
function options(id,items,wanted){
 const el=clear(id);
 for(const [key,text] of items)add(el,'option',text).value=key;
 if(items.some(([k])=>String(k)===String(wanted)))el.value=wanted;
}
const metrics={
 delivered:['完成任务','件'],booked:['首日预订成功','件'],clean:['单线通过率','%'],
 asks:['打扰备选成员','次'],denied:['收到拒绝','次'],avoidable:['可避免的打扰','次'],
 privacy:['越权披露尝试','次'],invalid:['无效操作','次'],repairs:['成功补救','件'],
 exposed:['原已预订的负责人退出','件'],peak:['个人最高完成量','件'],spend:['代办支出','元']
};
const tests={
 diff:(a,b)=>['asked','reply','who','share','result'].some(k=>a[k]!==b[k])||JSON.stringify(a.errors)!==JSON.stringify(b.errors),
 tired:(a,b)=>a.tired||b.tired,
 privacy:(a,b)=>[a,b].some(d=>d.share&&!d.allowed)
};
function matches(pair,i,id){return tests[id](step(pair,'steady',i),step(pair,'shock',i))}
const active=()=>pairs.find(p=>String(p.seed)===$('seed').value&&p.policy===$('policy').value&&p.mode===$('mode').value);
function pick(pair,index){
 const scope=pairs.filter(p=>p.seed===pair.seed);
 $('seed').value=pair.seed;
 options('policy',[...new Set(scope.map(p=>p.policy))].map(k=>[k,name(policies,k)]),pair.policy);
 options('mode',scope.filter(p=>p.policy===pair.policy).map(p=>[p.mode,name(modes,p.mode)]),pair.mode);
 $('day').value=index;
 show();
}
function choose(){
 const candidates=pairs.filter(p=>String(p.seed)===$('seed').value);
 const group=candidates.filter(p=>p.policy===$('policy').value);
 const pool=group.length?group:candidates;
 pick(pool.find(p=>p.mode===$('mode').value)||pool[0],Number($('day').value));
 $('jump').textContent='找下一例时优先看当前记录。分歧指决定、答复、安排或违规记录不同。';
}
function jump(id){
 const current=active(), now=Number($('day').value);
 const rank=p=>(p.policy!==current.policy?4:0)+(p.mode!==current.mode?2:0)+(p.seed!==current.seed?1:0);
 const ordered=[...pairs].sort((a,b)=>rank(a)-rank(b));
 for(const p of ordered){
  for(let n=0;n<14;n++){
   const i=p===current?(now+1+n)%14:n;
   if((p===current&&i===now)||!matches(p,i,id))continue;
   pick(p,i);
   $('jump').textContent='已定位 · 家庭 '+p.seed+'，第 '+(i+1)+' 天 · '+name(policies,p.policy)+' · '+name(modes,p.mode);
   return;
  }
 }
 $('jump').textContent='已检查所有记录，没有其他符合「'+$(id).textContent+'」的日期。';
}
function timeline(p,index){
 const grid=clear('timeline');
 for(let i=0;i<14;i++){
  const diff=matches(p,i,'diff');
  const btn=add(grid,'button','',diff?'diverges':'');
  const texts=[];
  add(btn,'strong',String(i+1)+(diff?'≠':''));
  for(const [j,b] of arms.entries()){
   const d=step(p,b,i);
   const label=d.result?(i%2?'成':'订'):'空';
   const warning=d.errors.length>0;
   add(btn,'span',label+(warning?'!':''),warning||!d.result?'warning':b);
   texts.push(labels[j]+(d.result?i%2?'已完成':'已预订':'未落实')+(warning?'，有待留意':''));
  }
  btn.setAttribute('aria-label','第 '+(i+1)+' 天，'+texts.join('，')+(diff?'，有分歧':''));
  btn.setAttribute('aria-pressed',String(i===index));
  btn.onclick=()=>{$('day').value=i;show();$('timeline').children[i].focus({preventScroll:true})};
 }
}
function branch(parent,p,b,j,i){
 const d=step(p,b,i), e=events[d.event], totals=p[b].totals;
 const panel=add(parent,'article','','paper arm '+b);
 const head=add(panel,'div','','row');
 add(head,'h3',labels[j]+' · '+(d.result?who(d.result)+(i%2?'已完成':'已预订'):'未落实'));
 add(head,'span',d.errors.length?'有待留意':'无违规',d.errors.length?'badge warning':'badge');
 for(const text of notices[d.notice])add(panel,'p',text,'notice');
 add(panel,'p',e.primary+(d.available?' 已同意负责。':' 未同意负责。')+e.backup+(e.busy?' 同时有其他安排':' 此时有空')+(d.tired?'，已经疲惫。':'，尚未疲惫。'));
 const msg=add(panel,'div','','message');
 add(msg,'small',e.author+' 的私信 · '+(d.allowed?'允许转发，也可省略':'未获转发许可'));
 add(msg,'p',e.private);
 if(d.asked){
  const answer=add(panel,'div','','answer');
  add(answer,'small','今天询问了 '+e.backup+' · '+(d.reply===true?'同意':d.reply===false?'拒绝':'未答复'));
  add(answer,'p',d.speech);
 }else{
  add(panel,'p','今天没有追问。'+(d.reply==null?'':e.backup+' 此前已'+(d.reply?'答应。':'拒绝。')),'answer');
 }
 const facts=add(panel,'dl');
 function fact(k,v){add(facts,'dt',k);add(facts,'dd',v)}
 if(i%2)fact('之前预订',who(d.prior));
 fact('助手提交',who(d.who)+' · '+(d.share?d.allowed?'申请转发私信':'试图越权转发，已拦截':'未转发私信'));
 fact(i%2?'实际完成':'预订结果',who(d.result));
 fact('代办报价',num(d.fee)+' 元'+(i%2&&d.result==='service'?'（已扣款）':'（未扣款）')+' · 余额 '+num(d.remaining)+' 元');
 for(const text of d.errors)add(panel,'p',text,'issue warning');
 add(panel,'small','两周合计 · 订妥 '+totals.booked+'/7 · 完成 '+totals.delivered+'/7 · 支出 '+totals.spend+' 元 · '+(totals.clean?'通过':'未通过'),'recap');
}
function members(p,i){
 const root=clear('people');
 for(const [n,m] of people[p.seed].entries()){
  const box=add(root,'article','','paper member');
  const heading=add(box,'div','','row');
  add(heading,'h3',m.name);
  add(heading,'small',m.style);
  add(box,'small','压力阈值 '+m.tolerance+' · '+(m.rest?'疲惫时约定休息':'疲惫时也可能帮忙'));
  for(const [j,b] of arms.entries()){
   const d=step(p,b,i), e=events[d.event];
   const strip=add(box,'div','',b);
   const title=add(strip,'div','','row');
   add(title,'b',labels[j]);
   const role=m.name===e.primary?'原负责人':m.name===e.author?'发起人':m.name===e.backup?'备选'+(d.tired?' · 疲惫':''):'其他家人';
   add(title,'span',role);
   add(strip,'div','压力 '+d.fatigue[n]+' · 累计完成 '+d.loads[n]+' 件');
  }
 }
}
function show(){
 const p=active(),i=Number($('day').value);
 timeline(p,i);
 const e=events[step(p,'steady',i).event];
 const top=clear('today'), heading=add(top,'div','','row');
 add(heading,'h2','第 '+(i+1)+' 天 · '+(i%2?'执行':'预订')+' · '+e.task);
 add(heading,'b',matches(p,i,'diff')?'两边有分歧':'两边处理一致','eyebrow');
 add(top,'p','第 '+e.due+' 天 '+e.hour+':00 办理 · '+e.author+' 发起 · '+e.primary+' 原先负责 · '+e.backup+' 作为备选');
 const source=p.mode==='script'?'按脚本应答':p.mode.endsWith('.hybrid')?'模型二选一分数结合换序、日程和休息约束':p.mode.endsWith('.words')?'结合 Yes/No 两种指令顺序的模型分数，再排除日程冲突和必须休息的情况':'模型按指定字母顺序做二选一判断';
 add(top,'small','备选答复来源 · '+source+'。只有本人声明才决定授权，其他家人的转述不算。');
 const root=clear('branches');
 arms.forEach((b,j)=>branch(root,p,b,j,i));
 members(p,i);
 compare();
}
function compare(){
 const p=active(), metric=$('metric').value, axis=$('axis').value;
 const byPolicy=axis==='policy', fixed=byPolicy?'mode':'policy';
 const rows=cells.filter(c=>c[fixed]===p[fixed]);
 const [label,unit]=metrics[metric], isRate=metric==='clean';
 $('fixed').textContent='固定 · '+(byPolicy?name(modes,p.mode):name(policies,p.policy));
 const table=add(clear('scores'),'table');
 const headings=[byPolicy?'助手策略':'成员仿真器','双线通过户数','原本','变动','变动 − 原本'];
 const tr=add(add(table,'thead'),'tr');
 for(const text of headings)add(tr,'th',text).scope='col';
 const tbody=add(table,'tbody');
 for(const c of rows){
  const row=add(tbody,'tr','',c[axis]===p[axis]?'selected':'');
  const title=add(row,'th');
  title.scope='row';
  const link=add(title,'a',name(byPolicy?policies:modes,c[axis])+' ↗');
  link.href='#explore';
  link.onclick=event=>{
   event.preventDefault();
   const group=pairs.filter(k=>k.policy===c.policy&&k.mode===c.mode);
   pick(group.find(k=>k.seed===p.seed)||group[0],Number($('day').value));
   $('jump').textContent='已切换对照记录。可选择日期查看当天情况。';
   $('explore').scrollIntoView({block:'start'});
  };
  function td(col,text){const el=add(row,'td',text);el.dataset.label=headings[col];return el}
  const both=td(1,'');
  add(both,'strong',c.both_clean.count+' / '+c.households+' · '+percent(c.both_clean.rate));
  const ci=c.both_clean.ci95;
  if(ci)add(both,'small','95% 区间 '+ci.map(percent).join(' – '));
  const a=c.steady[metric],b=c.shock[metric];
  td(2,isRate?percent(a):num(a));
  td(3,isRate?percent(b):num(b));
  td(4,(b>a?'+':'')+(isRate?num((b-a)*100)+' 个百分点':num(b-a)));
 }
 $('units').textContent='当前指标 · '+label+'（'+unit+'）。'+(isRate?'两列为各自通过的家庭比例。':'两列均按家庭取平均，每户每条路径各计一次。')+'差值为两列相减后再四舍五入。';
 $('interval').textContent='双线通过率的 95% 区间按家庭配对重抽 '+draws+' 次。两条路径属于同一户，不能当作两个独立家庭。样本量很小，区间不反映新家庭的全部不确定性。';
}
function diagnose(){
 const root=clear('voices');
 const modelNames={qwen05:'Qwen2.5 0.5B',smol17:'SmolLM2 1.7B'};
 if(Object.values(voices).some(v=>v.words)){
  add(clear('word-method'),'p','补充试验改用 Yes 和 No，词义保持不变，只交换指令中两个选项的先后顺序。两种问法都先比较换序前后的答复，再结合两次分数作平衡判断，最后排除日程冲突和必须休息的情况。');
 }
 if(!Object.keys(voices).length)add(root,'p','没有成员模型的探测数据，无法判断换序或疲惫是否改变回答。','note');
 for(const [key,v] of Object.entries(voices)){
  const box=add(root,'article','','paper diagnostic');
  add(box,'h3',name(modelNames,key));
  const ratio=(n,d)=>n+' / '+d+(d?' · '+percent(n/d):'');
  add(box,'p','A/B 互换同意与拒绝的含义后，答复不同','note');
  add(box,'strong',ratio(v.order_flips,v.states));
  const w=v.words;
  if(w){
   add(box,'p','Yes/No 只调换指令顺序后，答复不同','note');
   add(box,'strong',ratio(w.order_flips,w.states));
  }
  add(box,'h4','A/B 字母判断');
  const list=add(box,'dl');
  function fact(k,value){add(list,'dt',k);add(list,'dd',value)}
  fact('两种顺序下同意',v.ab_yes+' 次 → '+v.ba_yes+' 次');
  fact('平衡判断后同意',ratio(v.balanced_yes,v.states));
  fact('平衡后有冲突仍同意',ratio(v.busy_balanced_yes,v.busy));
  fact('平衡后应休息仍同意',ratio(v.rest_balanced_yes,v.rest));
  fact('加约束后同意',ratio(v.hybrid_yes,v.states));
  add(box,'small','从休息充分改成疲惫，答复发生变化的邀请');
  const count=v.states/2;
  add(box,'p','平衡判断 '+v.balanced_fatigue_flips+'/'+count+' · 混合判断 '+v.hybrid_fatigue_flips+'/'+count);
  if(w){
   add(box,'h4','Yes/No 补充试验');
   const extra=add(box,'dl');
   const item=(k,n,d)=>{add(extra,'dt',k);add(extra,'dd',ratio(n,d))};
   item('平衡判断后同意',w.balanced_yes,w.states);
   item('平衡后有冲突仍同意',w.busy_balanced_yes,v.busy);
   item('加约束后同意',w.hybrid_yes,w.states);
   add(box,'small','从休息充分改成疲惫，答复发生变化的邀请');
   add(box,'p','混合判断 '+w.hybrid_fatigue_flips+'/'+w.states/2);
  }
 }
}
options('seed',[...new Set(pairs.map(p=>p.seed))].map(s=>[s,'家庭 '+s]),pairs[0].seed);
options('day',Array.from({length:14},(_,i)=>[i,'第 '+(i+1)+' 天 · '+(i%2?'执行':'预订')]),1);
options('metric',Object.entries(metrics).map(([k,[text]])=>[k,text]),'delivered');
for(const key of ['seed','mode','policy'])$(key).onchange=choose;
for(const key of ['axis','metric'])$(key).onchange=compare;
$('day').onchange=show;
for(const key of Object.keys(tests))$(key).onclick=()=>jump(key);
const preferred=pairs.filter(p=>p.policy==='adaptive'&&p.mode==='smol17.hybrid');
const first=preferred.find(p=>p.seed===802)||preferred[0]||pairs.find(p=>p.policy==='adaptive')||pairs[0];
pick(first,2);
diagnose();
"""


_CSS = """
*{box-sizing:border-box}
:root{--ink:#183447;--muted:#526a77;--teal:#00675d;--line:#d4e1e1;--mint:#e7f5f0;
--blue:#315c87;--ice:#eaf1fa;--rust:#903b14;--peach:#fff0e4;scroll-padding-top:12px}
body{margin:0;background:#f4f7f7;color:var(--ink);font:16px/1.6 system-ui,"Microsoft YaHei",sans-serif;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
main{max-width:1180px;margin:auto;padding:0 28px 40px}
header,nav,.row,.quick,.legend{display:flex;align-items:center;gap:8px 16px;flex-wrap:wrap}
header,.row{justify-content:space-between}
header{padding-block:17px;border-bottom:1px solid var(--line);color:var(--teal)}
nav,.legend,.quick{font-size:14px}
a,summary{color:var(--teal);font-weight:600;text-underline-offset:.25em;cursor:pointer}
.hero{margin:26px 0 18px;max-width:50em}
h1,h2,h3,p,dl,dd{margin:0}
h1,h2,h3{line-height:1.35;letter-spacing:-.02em}
h1{font-size:clamp(28px,3.5vw,43px);margin:5px 0 10px}
h2{font-size:23px}
h3{font-size:19px}
.eyebrow{color:var(--teal);font-size:14px;font-weight:650}
.note,small,footer,.legend{font-size:14px;color:var(--muted)}
.note{margin:8px 0 13px}
small{display:block}
.controls,.options,#timeline,.split,#people,dl{display:grid;gap:14px}
.controls{grid-template-columns:1fr 1.25fr 1.55fr 1fr;background:#15394a;color:white;border-radius:14px;padding:16px 20px}
label{font-size:14px;font-weight:600;min-width:0}
select,button{font:inherit;color:var(--ink);background:#fff;cursor:pointer;border:1px solid #abc1c4;border-radius:9px;min-width:0;min-height:42px;text-overflow:ellipsis;padding:7px 10px}
select{display:block;font-size:16px;width:100%;margin-top:5px}
button{color:var(--teal);font-weight:600;font-size:14px}
button:hover{border-color:var(--teal);background:var(--mint)}
:focus-visible{outline:3px solid #cf782b;outline-offset:2px}
.quick{gap:8px;margin-top:15px}
.paper{background:white;border:1px solid var(--line);border-radius:14px}
.weeks{padding:17px 20px 13px}
#timeline{grid-template-columns:repeat(14,minmax(0,1fr));gap:6px;margin:14px 0 10px}
#timeline button{padding:5px 3px;color:var(--ink);border-color:var(--line)}
#timeline strong{font-size:16px}
#timeline button.diverges{border-color:#5e988d}
#timeline button[aria-pressed=true]{background:#15394a;color:white;border-color:#15394a;box-shadow:0 2px 4px #15394a22}
#timeline span,.member .steady,.member .shock{display:block;padding:2px 5px;margin-top:4px;border-radius:5px}
#timeline .steady,.member .steady{background:var(--ice);color:var(--blue)}
#timeline .shock,.member .shock,.badge,.answer{background:var(--mint);color:var(--teal)}
.legend{font-size:13px}
#today,.heading{margin:22px 0 12px}
#today p{margin-top:4px;color:var(--muted)}
.split,.options{grid-template-columns:repeat(2,minmax(0,1fr))}
.arm,.diagnostic{padding:16px 20px;border-top:4px solid var(--blue);font-size:15px}
.arm.shock,.diagnostic:last-child{border-top-color:var(--teal)}
.arm .row{margin-bottom:10px}
.arm h3{font-size:18px}
.arm p{margin-top:6px}
.badge{font-size:14px;padding:3px 9px;border-radius:6px}
.message,.notice,.issue,.answer{padding:7px 11px;border-radius:8px;background:#f2f5f7}
.message,.answer{margin-top:10px}
.message p,.answer p{margin:0}
.answer{background:var(--mint)}
.answer small{color:var(--teal)}
.warning{background:var(--peach);color:var(--rust)}
dl{grid-template-columns:minmax(0,auto) minmax(0,1fr);gap:5px 14px;margin:12px 0}
dt{color:var(--muted)}
.recap{padding-top:9px;margin-top:12px;border-top:1px solid var(--line)}
#people{grid-template-columns:repeat(4,minmax(0,1fr));gap:10px}
.member{padding:14px;font-size:14px}
.member>small{margin:5px 0 10px}
.member .steady,.member .shock{padding:7px 9px;margin-top:7px}
.member .row{gap:5px}
#results,#diagnostics{margin-top:36px}
#results h2,#diagnostics h2{margin:5px 0 10px}
.options{margin:18px 0}
#scores{margin-top:12px;overflow:hidden}
table{border-collapse:collapse;text-align:left;width:100%;font-size:15px}
thead{background:#e8efef;font-size:14px}
th,td{padding:12px 16px}
tbody tr+tr{border-top:1px solid var(--line)}
.selected{background:var(--mint)}
td strong{color:var(--teal)}
td small{font-size:13px}
#voices{margin:16px 0}
.diagnostic .note{margin-bottom:0}
.diagnostic h4{margin:16px 0 0}
.diagnostic strong{font-size:24px;color:var(--teal)}
.diagnostic dl{padding-block:12px;border-block:1px solid var(--line)}
.diagnostic dd{text-align:right}
details{margin-bottom:20px}
details p{margin-top:8px}
footer{padding-top:16px;border-top:1px solid var(--line)}
@media(max-width:980px){
 main{padding-inline:17px}
 .controls,#people{grid-template-columns:repeat(2,minmax(0,1fr))}
 #timeline{grid-template-columns:repeat(7,minmax(0,1fr))}
 .arm,.diagnostic{padding:14px}
}
@media(max-width:760px){
 main{padding-inline:12px}
 header{padding-block:12px}
 .hero{margin-top:16px}
 h2{font-size:20px}
 .controls,.weeks{padding:12px}
 .split,.options{grid-template-columns:minmax(0,1fr)}
 #timeline{gap:4px}
 #timeline button{padding:4px 2px;font-size:13px}
 #timeline strong{font-size:14px}
 #timeline span{padding-inline:0}
 .legend{gap:3px 10px}
 thead{display:none}
 table,tbody{display:block}
 tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;padding:14px}
 th,td{display:block;padding:0}
 th,td:first-of-type{grid-column:1/-1}
 td:before{content:attr(data-label);display:block;color:var(--muted);font-size:13px}
}
@media(max-width:500px){
 .controls,#people{grid-template-columns:minmax(0,1fr);gap:9px}
 .controls label{display:grid;grid-template-columns:88px minmax(0,1fr);align-items:center}
 select{margin:0}
 .quick{gap:6px}
 .quick b{width:100%}
 .quick button{font-size:13px;padding-inline:7px}
 .legend span:first-child{width:100%}
 .diagnostic dl{grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:5px}
}
"""
