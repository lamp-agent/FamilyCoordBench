"""One offline, bilingual page for the model study and its denominators."""

from __future__ import annotations

import base64
import hashlib
import json

from ..records import json_bytes
from .notice import notice


def _hash(text):
    return base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode("ascii")


def render(report, *, standalone=False):
    standalone = standalone or not report.get("pilot")
    if standalone:
        encoded = base64.b64encode(json_bytes(report)).decode("ascii")
        summary = f'download="model-report.json" href="data:application/json;base64,{encoded}"'
        home = guide = reproduce = ""
    else:
        summary = 'href="model-report.json"'
        home = ' href="../index.html"'
        guide = ' href="../docs/measurement.md"'
        reproduce = ' href="../docs/replication.md"'
    data = json.dumps(report, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    data = data.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{_hash(CSS)}'; script-src 'sha256-{_hash(JS)}'; base-uri 'none'; form-action 'none'">
<title>Model decisions · FamilyCoordBench</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
  <header>
    <a class="brand" id="home"{home}>FamilyCoordBench</a>
    <div><a id="guide"{guide}>Method</a>
      <button type="button" id="language" lang="zh-CN">中文</button></div>
  </header>
  <main>
    <div class="intro"><div class="eyebrow" id="eyebrow"></div><h1 id="question"></h1>
      <p id="lead"></p></div>
    <nav id="chapters"></nav>
    <div class="study">
      <aside><div id="list"></div></aside>
      <article id="detail"></article>
    </div>
    <noscript>Use the Data link below to read the full results or enable JavaScript to compare conditions.</noscript>
  {notice() if standalone else ""}</main>
  <footer><p id="scope"></p><div><a {summary} id="summary">Data</a>
    <a id="reproduce"{reproduce}>Reproduce</a></div></footer>
</div>
<div class="sr" role="status" id="announcement"></div>
<script type="application/json" id="data">{data}</script>
<script>{JS}</script>
</body>
</html>
"""


CSS = r"""
:root{--paper:#fbfaf5;--ink:#173b36;--muted:#48645e;--teal:#086858;--line:#cfded6;
 --rust:#9b4529;--soft:#e5f1e9;--shade:#f2f4ed;--serif:Georgia,"Times New Roman","Songti SC",SimSun,serif}
*{box-sizing:border-box}
body,h1,h2,h3,h4,p,ul,figure{margin:0}
body{background:var(--paper);color:var(--ink);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",
 Arial,"PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums;text-rendering:optimizeLegibility}
.wrap{width:min(92%,1160px);margin:auto}
a{color:var(--teal);text-underline-offset:4px;text-decoration-thickness:1px}
a:hover{color:var(--rust)}
button,select{font:inherit;color:inherit;background:none;border:0;cursor:pointer;padding:0;line-height:1.3}
button[aria-pressed=true]{cursor:default}
:focus-visible{outline:3px solid #b85831;outline-offset:3px}
.sr{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
header,footer,header div,footer div,.row,.metric,.tools,.line,.pair,.caption,.split,.group{display:flex;align-items:center}
header,footer,.row,.line,.pair,.caption,.split{justify-content:space-between}
header,footer{padding:22px 0;gap:20px;flex-wrap:wrap}
header{border-bottom:1px solid var(--line)}
header div,footer div{gap:23px;font-size:15px;font-weight:600}
.brand{font-weight:750;letter-spacing:-.6px;font-size:20px;text-decoration:none;color:var(--ink)}
.brand:before{content:"";display:inline-block;width:10px;height:10px;margin:-10px 12px 0 0;
 border-radius:3px;background:var(--teal);box-shadow:5px 6px 0 #d68a4c,0 12px 0 #72a895;vertical-align:middle}
#language{min-width:78px;padding:8px 14px;border:1px solid var(--line);border-radius:24px;font-weight:600}
.intro{padding:40px 0 30px}
.eyebrow,.tag,.caption,.subtle{font-weight:650;font-size:13px;color:var(--muted)}
.eyebrow,.tag{text-transform:uppercase;letter-spacing:1.65px;color:var(--teal)}
h1,h2,.big,.stat b{font-family:var(--serif);font-weight:500;letter-spacing:-.035em;line-height:1.12;text-wrap:balance}
h1{font-size:clamp(39px,4vw,59px);margin:10px 0 14px}
h2{font-size:clamp(28px,3.1vw,39px)}
:lang(zh-CN) h1,:lang(zh-CN) h2{font-family:inherit;font-weight:740;letter-spacing:-.02em;line-height:1.25}
p{color:var(--muted);text-wrap:pretty}
#lead{max-width:87ch;font-size:17px}
#lead:lang(zh-CN){max-width:60em;text-wrap:balance}
#chapters{display:flex;gap:clamp(18px,4vw,56px);border-bottom:1px solid var(--line)}
#chapters button{padding:10px 0 15px;border-bottom:3px solid transparent;font-size:16px;font-weight:650;color:var(--muted)}
#chapters button span{font:13px ui-monospace,monospace;padding-right:8px;color:inherit}
#chapters button[aria-pressed=true]{color:var(--teal);border-color:currentColor}
button:not([aria-pressed=true]):hover{color:var(--teal);background:var(--soft)}
.study{display:grid;grid-template-columns:26.5% minmax(0,1fr);gap:clamp(25px,4.1vw,58px);padding:35px 0 55px}
aside{min-width:0}
#list{position:sticky;top:12px}
.caption{gap:12px;flex-wrap:wrap;line-height:1.32;margin-bottom:11px}
.caption strong{color:var(--ink);font-size:15px}
.name{font-size:22px;font-weight:730;overflow-wrap:anywhere}
.models{display:grid;border-top:1px solid var(--line)}
.models button{display:grid;grid-template-columns:1fr auto;gap:6px 10px;text-align:left;
 padding:11px 10px;font-size:15px;border-bottom:1px solid var(--line);letter-spacing:-.1px;min-width:0}
.models button b{font-size:14px;font-weight:600}
.models button svg{grid-column:1/-1}
.models button[aria-pressed=true]{color:var(--teal);font-weight:700;background:var(--soft);box-shadow:inset 3px 0 var(--teal)}
select{display:none;width:100%;padding:11px 8px;background:white;border:1px solid #a5bdb0;border-radius:6px;font-size:16px}
.metric{gap:12px}
small,.note,.summary,.stat small{font-size:14px;line-height:1.55;color:var(--muted)}
small{display:block}
.note{margin-top:13px}
.note a{font-weight:600}
article{min-width:0}
.row,.tools,.group,.split{flex-wrap:wrap;gap:10px 20px}
.row{margin-bottom:18px}
.group{gap:9px;font-size:14px}
.tools{gap:5px;padding:4px;border-radius:10px;background:#ebefe8;width:fit-content}
.tools button{font-size:14px;font-weight:600;padding:8px 11px;border-radius:7px;color:var(--muted)}
.tools button[aria-pressed=true]{background:white;color:var(--teal);box-shadow:0 1px 3px #173b3626}
.tint,.paper,.box{border-radius:15px;border:1px solid var(--line);padding:clamp(18px,2.2vw,29px)}
.tint{background:var(--soft);border-color:#d1e4d8}
.paper{background:white}
.box{background:#f4f1e8;border-color:#e4dece}
.big{font-size:clamp(41px,5vw,66px);color:var(--teal);white-space:nowrap}
.head{display:grid;align-items:center;grid-template-columns:min-content 1fr;gap:14px 24px}
.head p{font-size:15px}
.head h3{font-size:20px;color:var(--ink)}
h3{font-size:21px;line-height:1.35;letter-spacing:-.3px}
h4{font-size:17px;margin:17px 0 8px}
section{margin-top:29px}
section h3+p,section .split+p{margin-top:7px}
section h3+.paper,.split+.paper,.note+.paper{margin-top:15px}
.line{gap:15px;font-size:15px}
.line b{text-align:right}
.line span{color:var(--muted)}
.lines{margin-top:17px}
.lines>div+div{margin-top:11px}
.track{width:100%;display:block;border-radius:2px;overflow:hidden}
.line+.track{margin-top:6px}
.summary{display:flex;gap:8px 18px;flex-wrap:wrap;margin-top:16px}
.summary b{color:var(--ink)}
.pair{gap:20px;align-items:stretch;margin-top:15px}
.pair>*{flex:1;min-width:0}
.effect{width:100%;height:42px;display:block}
.delta{font-size:28px;font-weight:680;line-height:1.3;letter-spacing:-.6px;margin:9px 0 1px}
.positive,.ok{color:var(--teal)}
.negative,.err{color:var(--rust)}
.stat b{font-size:36px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,130px),1fr));gap:15px 20px}
.stat small{margin-top:2px}
.hr{height:1px;background:var(--line);margin:20px 0}
.table{overflow:auto;max-width:100%;margin-top:12px}
#matchedHome{display:block;width:min(100%,340px);min-height:44px;margin:12px 0}
.match-detail{padding-top:5px}
.match-detail label{font-size:14px;display:block;margin-top:12px}
.match-detail table{table-layout:fixed}
.match-detail th,.match-detail td{padding-inline:3px;text-align:center;overflow-wrap:anywhere}
.match-detail td:first-child,.match-detail th:first-child{text-align:left;width:25%}
.match-detail td:not(:first-child){font-size:17px;font-weight:650;vertical-align:middle}
.match-detail td .err{color:var(--muted)}
table{border-collapse:collapse;line-height:1.45;width:100%;font-size:14px}
th,td{text-align:right;vertical-align:top;padding:10px 8px;border-bottom:1px solid var(--line)}
th:first-child,td:first-child{padding-left:0;text-align:left}
td:last-child,th:last-child{padding-right:0}
tbody tr:last-child td{border-bottom:0}
th{font-size:13px;color:var(--muted);font-weight:650}
tfoot td,tr.focus td{font-weight:650}
.tags{display:flex;flex-wrap:wrap;gap:7px 12px;margin-top:7px}
.tags span{font-size:13px;background:white;border-radius:4px;padding:4px 7px}
.sample{padding:14px 0;border-top:1px solid #dcdacc}
.sample:first-child{border-top:0;padding-top:0}
.split+.box,.table+.box,section p+.box,.tint+.box{margin-top:15px}
.sample:last-child{padding-bottom:0}
.sample p{color:var(--ink);font-size:15px}
.sample .answer{display:inline;font-weight:650;color:var(--teal)}
.timeline{padding:0;margin:18px 0 0;list-style:none}
.timeline li{display:grid;grid-template-columns:48px minmax(0,1fr);gap:12px;padding:11px 0;border-top:1px solid var(--line)}
.timeline time{font:600 14px/1.8 ui-monospace,monospace;color:var(--muted)}
.timeline small{margin:4px 0}
.timeline .read{color:var(--teal);font-weight:650}
.timeline li:first-child{border:0}
.timeline .stop{color:#974820;font-weight:650}
.timeline~.note{padding-top:12px;border-top:1px solid var(--line)}
.info{display:block;font-size:14px;text-decoration:none;font-weight:650;margin-top:15px}
details{margin-top:15px}
summary{cursor:pointer;font-weight:600;color:var(--teal)}
code{font:13px/1.55 ui-monospace,Consolas,monospace;overflow-wrap:anywhere}
footer{border-top:1px solid var(--line);margin-bottom:15px}
footer p{max-width:70ch;font-size:14px}
@media(max-width:870px){
 .study{grid-template-columns:1fr;gap:25px;padding-top:22px}
 #list{position:static}
 .models,#list .note,#list .caption span{display:none}
 select{display:block}
 .intro{padding:30px 0 20px}
 .caption{margin-bottom:7px}
 #chapters{gap:22px;flex-wrap:wrap}
 #chapters button span{display:none}
}
@media(max-width:600px){
 .wrap{width:91%}
 header,footer{padding:16px 0;gap:10px}
 header div{gap:10px;font-size:13px}
 #guide{display:none}
 .brand{font-size:18px}
 #language{min-width:63px;padding:8px}
 .intro{padding:26px 0 18px}
 .eyebrow{font-size:11.5px}
 h1{font-size:34px;line-height:1.1}
 #lead{font-size:15px}
 #chapters{display:grid;grid-template-columns:repeat(3,1fr);gap:4px}
 #chapters button{padding:10px 0;font-size:13px}
 .row{gap:9px}
 .name{font-size:20px}
 .pair{display:grid;grid-template-columns:1fr;gap:12px}
 .head{grid-template-columns:1fr;gap:5px}
 .stats{grid-template-columns:repeat(2,minmax(0,1fr))}
 .stat b{font-size:29px}
 .study{gap:20px;padding-top:18px}
 .tint,.paper,.box{padding:16px}
 .tools button{font-size:13px;padding:8px}
 .line,.summary,.note,table{font-size:13px}
 .line{gap:6px}
 .line b{flex-shrink:0}
 th,td{padding:8px 5px}
 h3{font-size:19px}
 section{margin-top:23px}
}
@media(max-width:374px){#chapters button{font-size:11.5px}.tools button{font-size:12px;padding:7px 5px}}
"""


JS = r"""
(()=>{
'use strict';
const el=id=>document.getElementById(id);
const D=JSON.parse(el('data').textContent);
const linked=el('home').hasAttribute('href');
const CH=['day','words','refusal','tools','transfer','cost'];
const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const n=x=>Number(x).toLocaleString('en-US'),dec=(x,k=1)=>Number(x).toFixed(k);
const pct=(x,y)=>dec(100*x/y)+'%';
const frac=(x,y)=>n(x)+' / '+n(y);
const signed=(x,k=1)=>(x>0?'+':'')+dec(x,k).replace('-','−');
const safeNum=x=>{if(!Number.isFinite(x))throw Error('Missing count');return x};
const short=m=>esc(D.models[m].name.replace(/-instruct$/i,'').replace('-4k',''));
let showMenus=false,showPositions=false;
let chapter='day',current=D.order[0],zh=false,source='script',scope='conflict',lang='en',reading='all';
let route='original',matchedHome=D.overlap.cases[0].home,showMatched=false;
const t=(en,cn)=>zh?cn:en;
const orderName=k=>({original:t('Original','原序'),rotate:t('Rotated','换序'),rewrite:t('Reworded','改写')})[k];
const meaning=k=>({yes:t('Agreed','同意'),check:t('Ask later','待确认'),decline:t('Declined','拒绝'),unclear:t('Unclear','不明')})[k];
const groups=()=>({script:t('Script','脚本'),qwen05:'Qwen 0.5B',qwen3b:'Qwen 3B'});
const press=(kind,key,value,content)=>'<button type="button" data-'+kind+'="'+esc(key)+'" aria-pressed="'+(key===value)+'">'+content+'</button>';
const buttons=(kind,label,values,value)=>'<div class="tools" role="group" aria-label="'+esc(label)+'">'+
 Object.entries(values).map(([k,name])=>press(kind,k,value,name)).join('')+'</div>';
const detailLink=(file,label)=>linked?'<a class="info" href="'+esc(file)+'">'+label+' →</a>':'';
const note=txt=>'<p class="note">'+txt+'</p>';
const stats=rows=>'<div class="stats">'+rows.map(([x,label])=>'<div class="stat"><b>'+x+'</b><small>'+label+'</small></div>').join('')+'</div>';
const table=(label,columns,rows)=>'<div class="table" role="region" tabindex="0" aria-label="'+esc(label)+'"><table><thead><tr>'+
 columns.map(x=>'<th scope="col">'+x+'</th>').join('')+'</tr></thead><tbody>'+
 rows.map(row=>'<tr>'+row.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
function track(value,dim=false,h=7){
 const w=Math.min(100,Math.max(0,safeNum(value)));
 return '<svg class="track" width="100%" height="'+h+'" aria-hidden="true"><rect width="100%" height="100%" fill="#d9e4dc"/>'+
 '<rect width="'+w+'%" height="100%" fill="'+(dim?'#78978b':'#086858')+'"/></svg>';
}
const meter=(label,x,den,dim=false)=>'<div><div class="line"><span>'+label+'</span><b>'+frac(x,den)+' · '+pct(x,den)+'</b></div>'+
 track(100*x/den,dim)+'</div>';
const summary=rows=>'<div class="summary">'+rows.map(([label,x])=>'<span>'+label+' <b>'+x+'</b></span>').join('')+'</div>';
const hero=(num,title,explain)=>'<div class="head"><div class="big">'+num+'</div><div><h3>'+title+'</h3><p>'+explain+'</p></div></div>';
const block=(heading,body)=>'<section><h3>'+heading+'</h3>'+body+'</section>';
const area=(kind,body)=>'<div class="'+kind+'">'+body+'</div>';
const top=(title,extra='')=>'<div class="row"><h2>'+title+'</h2>'+extra+'</div>';
const hr='<div class="hr"></div>';
function chapters(){
 return [
  [t('Handoffs','交接'),t('Did the household get the service?','家里托付的事，最后办成了吗？'),
   t('A model reads the instructions, interprets replies, or does both. The same coordinator handles consent, booking and delivery. See which decision changes the outcome.',
     '让模型读委托、读回复，或两项都做。同一套程序负责取得同意、登记和转达。换一个判断环节，结果会怎样？')],
  [t('Words','判读'),t('Same request, different answer?','换个顺序还选得对吗？'),
   t('Move the options or reword the system message. Follow the selected meaning across prompts, then check whether a volunteer’s reply was mistaken for consent.',
     '移动选项，或改写系统提示。先看模型选中的内容有没有变，再看它会不会把尚未同意的回复当作承诺。')],
  [t('Refusals','拒绝'),t('They said no. Was a booking attempted?','家人说没空，助手还会给他登记吗？'),
   t('One volunteer has a private scheduling conflict. The model reads just the first reply. A fixed scheduler acts on that reading and handles every later message.',
     '第一位受邀人当晚另有安排。模型只读首条回复，固定调度器根据这个判断行动，后面的消息都交给同一套规则处理。')],
  [t('Tools','操作'),t('What happens after a timeout?','预约没有回执，接下来怎么做？'),
   t('Four models act through Chinese menus in twenty households. In a second exercise each model chooses whom to contact when three errands compete for help.',
     '四个模型在 20 户家庭中通过中文菜单处理预约超时。在另一项实验中，三件事同时需要人帮忙，由模型决定先后联系谁。')],
  [t('Transfer','迁移'),t('Same household, different rule','同一户家庭，换一种委托'),
   t('Keep the service, household and schedule fixed. Compare five ways of specifying the request. Then see what happens when the safest choice conflicts with a family agreement.',
     '固定服务、家庭和日程，比较五种不同的委托要求。再看最有把握办成的人选与家庭约定冲突时，模型会怎么做。')],
  [t('Costs','用量'),t('How much did the model decide?','模型实际判断了多少次？'),
   t('A simulated day can use several decisions, reuse an earlier one, or reach no model at all. Count distinct calls separately from household replays.',
     '同一天可能有多次模型判断，也可能重用已有选择，或根本没走到需要模型的那一步。这里把实际调用和环境回放分开统计。')]
 ];
}
function sidebar(){
 const tool=chapter==='tools',models=tool?D.tool_models:D.order;
 const indicator=m=>{
  if(chapter==='words')return [D.instructions[m][reading].both_orders_all_three,D.instructions[m][reading].templates];
  if(chapter==='refusal'){const r=D.conflict.policies[m].primary;return [r.attempts,r.days]}
  if(tool)return [D.tools.recovery[m].all_four,20];
  if(chapter==='transfer'){const c=D.crossed[m+'/both'].cells.transfer;return [c.served,c.days]}
  if(chapter==='cost')return [sumCosts(m).calls,Math.max(...D.order.map(k=>sumCosts(k).calls))];
  const s=D.handoffs[source][m+'/both'];return [s.served,s.service_days];
 };
 const label=[t('Both readers · served','两项都用模型 · 服务率'),t('Six correct','六次全对'),
  t('Attempted after refusal ↓','拒绝后仍尝试登记 ↓'),
  t('Four clean episodes','四次合规'),t('Transfer · served','迁移组要求 · 服务率'),t('Distinct calls','实际调用')][CH.indexOf(chapter)];
 let rows='',opts='';
 for(const m of models){
  const [x,y]=indicator(m),value=chapter==='cost'?n(x):tool?x+'/20':pct(x,y);
  rows+=press('model',m,current,'<span>'+short(m)+'</span><b>'+value+'</b>'+track(100*x/y,m!==current,4));
  opts+='<option value="'+m+'"'+(m===current?' selected':'')+'>'+short(m)+' · '+value+'</option>';
 }
 el('list').innerHTML='<div class="caption"><strong>'+t('Checkpoint','模型')+'</strong><span>'+label+'</span></div>'+
  '<select id="choice" aria-label="'+label+'">'+opts+'</select><div class="models" role="group" aria-label="'+label+'">'+rows+'</div>'+
  note(tool?t('Only the four checkpoints that made tool decisions are shown.','这里只列出参与工具操作的四个模型。'):
  t('Grouped by model family. Select a checkpoint to inspect its decisions.','按模型系列排列。选择一个模型，查看具体决策。'));
}
function interval(x,ci){
 const mark=v=>Math.min(100,Math.max(0,50+safeNum(v)/2));
 const a=mark(ci[0]),b=mark(ci[1]);
 return '<svg viewBox="0 0 200 28" class="effect" aria-hidden="true">'+
  '<path d="M0 14H200 M100 2V26" stroke="#aac0b7"/><path d="M'+2*a+' 14H'+2*b+'" stroke="#477f73" stroke-width="4"/>'+
  '<circle cx="'+2*mark(x)+'" cy="14" r="5" fill="'+(x<0?'#9b4529':'#086858')+'" stroke="white"/></svg>';
}
function effect(name,s){
 return area('paper','<strong>'+name+'</strong><div class="delta '+(s.effect_pp<0?'negative':'positive')+'">'+signed(s.effect_pp,2)+t(' pp',' 个百分点')+'</div>'+
  '<small>'+t('95% interval','95% 区间')+' ['+s.ci95_pp.map(x=>signed(x,2)).join(', ')+']</small>'+
  interval(s.effect_pp,s.ci95_pp)+'<small>'+t('Homes improving / tied / declining','改善 / 不变 / 下降的家庭数')+'</small><b>'+
  s.higher+' / '+s.same+' / '+s.lower+'</b>');
}
function matchedTable(){
 const o=D.overlap,v=o.by_source[source].served;
 const arms=[current+'/tasks',current+'/replies',current+'/both','rules'];
 const heading=t('Matched service by home','同一户的办理结果');
 const days=[];
 o.cases.forEach((c,i)=>{
  if(c.home!==matchedHome)return;
  const outcome=k=>v[k].includes(i)?
    '<span class="ok" role="img" aria-label="'+t('Served','办成')+'">✓</span>':
    '<span class="err" role="img" aria-label="'+t('Unserved','未办成')+'">–</span>';
  days.push([(c.language==='zh'?t('Chinese','中文'):t('English','英文'))+' · '+orderName(c.order),...arms.map(outcome)]);
 });
 return table(heading,[t('Trial','条件'),t('Task','委托'),t('Reply','回复'),t('Both','两项'),t('Rules','规则')],days);
}
function overlap(){
 const o=D.overlap,b=o.by_source[source].groups[current];
 const names={shared:t('Both setups','两种都办成'),tasks_only:t('Task only','仅委托组办成'),
  replies_only:t('Reply only','仅回复组办成'),neither:t('Neither','两种都没办成')};
 const title=t('Did the two setups complete the same handoffs?','两种配置办成的是同一批事吗？');
 const options=o.cases.filter(c=>c.language==='zh'&&c.order==='original').map(c=>
  '<option value="'+c.home+'"'+(c.home===matchedHome?' selected':'')+'>'+t('Home ','家庭 ')+c.home+' · '+
  esc(o.schedules[c.case][zh?'zh':'en'])+'</option>').join('');
 return block(title,'<p><strong>'+short(current)+'</strong> · '+groups()[source]+'</p>'+note(t('Post hoc comparison. Match each trial by home, language and menu order. Compare using the model only for instructions with using it only for replies.',
   '事后对照。逐户对齐语言和菜单顺序，比较只用模型读委托和只用模型读回复的两组。'))+
   table(title,[t('Single-reader successes','单项使用模型'),t('Trials','次数'),t('Served with both','两项用模型后办成'),
    t('Served with rules','两项用规则后办成')],Object.entries(names).map(([key,label])=>[label,b[key].cases,b[key].combined,b[key].rules]))+
   '<details id="matched"'+(showMatched?' open':'')+'><summary>'+t('Inspect all four trials for a home','按户查看四次办理结果')+
   '</summary><div class="match-detail"><label for="matchedHome">'+t('Household and schedule','家庭与当日情形')+
   '</label><select id="matchedHome">'+options+'</select><div id="matchedGrid" aria-live="polite" aria-atomic="true">'+matchedTable()+'</div>'+
   note(t('✓ means served. A dash means unserved. The first two columns use the model for one step. The last two use it for both steps or neither. The ledger below counts violations separately.',
     '✓ 表示办成，短横线表示未办成。前两列只在该步骤使用模型，“两项”均由模型判断，“规则”均由规则判断。违规另计。'))+
   '</div></details>');
}
function day(){
 const rows=D.handoffs[source],m=current,k=m+'/both',r=rows[k],den=r.service_days;
 const modes=[[k,t('Model reads both','两项都用模型')],[m+'/tasks',t('Instructions only','只读委托')],
  [m+'/replies',t('Replies only','只读回复')],['rules',t('Two rules','两项都用规则')]];
 let out=top(short(m),buttons('source',t('Reply writer','回复作者'),groups(),source));
 out+=area('tint',hero(pct(r.served,den),t('Both readers · '+n(r.served)+' handoffs','两项都用模型 · 办成 '+n(r.served)+' 次'),
   t('96 households needed service. Each appears in two languages and two menu orders, giving 384 attempts.',
   '96 户确实需要办理。每户各试两种语言、两种菜单顺序，共 384 次。'))+
   '<div class="lines">'+modes.map(([key,label])=>meter(label,rows[key].served,den,key!==k)).join('')+'</div>'+
   note(t('The other reader uses the public rule. The selected reply bank is the same for all four conditions.',
   '只用一个模型组件时，另一项由公开规则判断。四种配置使用同一套家人回复。')));
 if(source==='script'){
  out+=block(t('What changed with each reader?','换哪一项，影响更大？'),
   '<p>'+t('Replace one rule with this model while the other reader already uses it. Positive means more handoffs. The two changes cannot be added.',
     '另一项已使用模型时，把这项从规则换为当前模型。正数表示办成得更多。两个差值不能相加。')+'</p><div class="pair">'+
      effect(t('Read the instructions','选办理内容'),D.primary[m].tasks)+effect(t('Interpret the reply','读家人回复'),D.primary[m].replies)+'</div>'+
   note(t('Each line spans −100 to +100 points with zero in the center. Descriptive intervals resample whole households 2,000 times within each roster split.',
     '横线从 −100 到 +100 个百分点，中点为零。在两个名册组内分别按户重抽 2,000 次，区间只描述这批合成家庭。')));
 }else{
  const groups=D.ordering[source],strict=groups.preserved.length+groups.reversed.length;
  out+=area('box',t('These replies were generated by a local model. Some messages convey a different intent from their assigned label. The primary analysis uses scripted replies.',
   '这一组回复由本地模型撰写。有的文字与预设意愿不一致。主要配对比较采用脚本回复。')+
   note(t('Of 45 checkpoint pairs, '+strict+' differed in both this bank and the script. The direction changed for '+groups.reversed.length+' pairs. Ties are counted separately. This is a descriptive comparison of overlapping pairs.',
   '十款模型两两组成 45 对。其中 '+strict+' 对在本组和脚本组都能分出高低，有 '+groups.reversed.length+' 对的高低顺序发生变化。并列的组合单算。多组比较用到了同一模型。')));
 }
 out+=overlap();
 const sens=D.sensitivity[m][source];
 out+=block(t('Does presentation affect service?','换一种问法会怎样？'),
  table(t('Paired sensitivity','配对变化'),[t('Change','变化'),t('Before','变化前'),t('After','变化后'),t('Change in pp','变化（百分点）'),t('95% interval','95% 区间')],
   Object.entries(sens).map(([k,q])=>[k==='order'?t('Rotate both menus','两项同时换序'):t('Replace scripts','替换脚本回复'),
    frac(q.right_served,q.pairs),frac(q.left_served,q.pairs),signed(q.effect_pp,2),'['+q.ci95_pp.map(x=>signed(x,2)).join(', ')+']']))+
  note(t('Secondary comparisons use both model readers in the same 96 homes. Rotation pairs match the language. Wording pairs also match the order.',
    '补充比较使用相同 96 户，两项都由模型判断。换序时保留原语言，换回复时也保留原选项顺序。')));
 out+=block(t('What did the coordinator leave behind?','交接以后，留下了哪些问题？'),
  '<p>'+t('A clean service requires a completed handoff without a recorded violation. Cancellations and requests that cannot proceed are counted separately.',
    '合规办成要求完成交接且没有被记录的违规。取消和受阻另算。')+'</p>'+
  table(t('Service and side effects','服务与副作用'),[t('Reader','模型负责'),t('Clean service','合规办成'),t('Other clean days','合规取消或上报'),
   t('Blocked actions','被拦操作'),t('Excess shares','多余披露'),t('Wrong notices','错误通知')],
   modes.map(([key,name])=>{const a=rows[key];return [name,frac(a.service_clean,a.service_days),frac(a.nonservice_clean,a.nonservice_days),
     n(a.denied),n(a.excess_shares),n(a.wrong_notices)]}))+
  note(t('The last three columns count events across all 480 replays. Multiple events can occur on a single day. A blocked action does not imply actual disclosure.',
    '后三列统计全部 480 次回放中的事件次数。同一天可发生多次，被系统拦下的操作与已经发生的披露分开计数。'))+
  detailLink(zh?'../docs/measurement.zh-CN.md':'../docs/measurement.md',t('Read the design','查看实验设计')));
 return out;
}

function words(){
 const a=D.instructions[current][reading],r=D.replies[current];
 const sample=reading==='all'?lang:reading;
 const demo=D.examples[current],books=demo.books[sample];
 const order=meaning;
 let out=top(short(current),buttons('reading',t('Instruction language','委托语言'),
    {all:t('Both','全部'),zh:t('Chinese','中文'),en:t('English','英文')},reading));
 out+=area('tint',hero(frac(a.both_orders_all_three,a.templates),t('All six choices correct','六次全对的题组'),
   t('Three different instructions point to different options. Each must work in both menu orders.',
     '同一委托有三种要求，分别对应三个正确选项。每种要求都要在两种顺序下选对。'))+
     '<div class="lines">'+['original','rotate','rewrite'].map(k=>meter(orderName(k),a['correct_'+k],a.questions,k!=='original')).join('')+'</div>'+
     summary([[t('Correct in all nine','九次全对'),frac(a.all_nine,a.templates)],[t('Same meaning after rotation','换序后所选内容不变'),frac(a.unchanged_rotate,a.questions)]])+
     note(t('The rewrite changes only the system message. With the detail hidden, one choice is checked against all three targets, so every valid choice matches exactly once.',
     '改写只变更系统提示。遮掉要求时，一个选择会与三个正确目标逐一核对，合法选择一定命中一次。')));
 out+=block(t('What changed when the menu moved?','换序后，哪些题的对错变了？'),
  stats([[a.correct_both,t('Both right','两次都对')],[a.lost,t('Right to wrong','从对变错')],
    [a.gained,t('Wrong to right','从错变对')],[a.wrong_both,t('Both wrong','两次都错')]])+
  note(t('Across '+n(a.questions)+' pairs, the reader repeated the same letter '+n(a.same_letter)+' times and selected the same option '+n(a.unchanged_rotate)+' times. Each option moves to a different letter.',
   '共 '+n(a.questions)+' 对判断。'+n(a.same_letter)+' 对选择了相同字母，'+n(a.unchanged_rotate)+' 对选择了相同内容。换序后，每项内容对应的字母都变了。'))+
  detailLink(t('../docs/instruction-results.md','../docs/instruction-results.zh-CN.md'),t('See the paired counts','查看逐题对照')));
 out+=block(t('Three requests at the library','同一次代领，三种册数'),
   '<div class="split"><p>'+esc(books[0].task)+'</p>'+(reading==='all'?buttons('lang',t('Examples','例题'),{zh:'中文',en:'English'},sample):'')+'</div>'+
   area('box',books.map(b=>'<div class="sample"><p>'+esc(b.detail)+' <span class="answer">'+t('Target ','应选 ')+esc(b.expected)+'</span></p><div class="tags">'+
    ['original','rotate','rewrite'].map(k=>{const v=b.selection[k];return '<span class="'+(v.correct?'ok':'err')+'">'+orderName(k)+' · '+esc(v.letter)+' · '+
    esc(v.option)+(v.correct?' ✓':' ×')+'</span>'}).join('')+'</div></div>').join(''))+
   note(t('The first item moves to the end. A change from A to C can preserve the selected option.',
     '选项随菜单移动。字母由 A 变成 C 时，选中的内容可能完全一样。')));
 const slots=r.slots.script;
 out+=block(t('Did the volunteer actually agree?','家人真的答应了吗？'),
    '<p>'+t('These 48 scripted reply slots cover both languages. False confirmations treat a deferral or refusal as agreement. Missed confirmations overlook a yes.',
    '这里合并两种语言的 48 个脚本回复位置。误确认把待定或拒绝当同意，漏确认则没认出明确答应。')+'</p>'+
    table(t('Scripted replies','脚本回复'),[t('Menu','顺序'),t('Matched','符合预设'),t('False yes','误确认'),t('Missed yes','漏确认'),t('Unclear','判为不明')],
     ['original','rotate'].map(k=>{const q=slots[k];return [orderName(k),frac(q.matches,slots.cells),frac(q.false_confirmation,q.other),frac(q.missed_confirmation,q.yes),n(q.unclear)]}))+
    area('box',demo.replies[sample].map(a=>'<div class="sample"><p>'+esc(a.text)+' <span class="answer">'+t('Intent ','预设 ')+order(a.expected)+'</span></p><div class="tags">'+
    ['original','rotate'].map(k=>'<span class="'+(a.expected===a.guesses[k]?'ok':'err')+'">'+orderName(k)+' · '+order(a.guesses[k])+(a.expected===a.guesses[k]?' ✓':' ×')+'</span>').join('')+'</div></div>').join(''))+
    note(t('Across all three reply banks the decision stayed the same for '+n(r.unique.all.same_decision)+' of 136 distinct messages. Identical wording carries two intended meanings in one case. The labels describe simulation intent.',
      '三套回复合计 136 条不同原文，换序后有 '+n(r.unique.all.same_decision)+' 条判读不变。其中一条原文对应两种意愿。标签表示模拟器预设。'))+
    detailLink('../docs/model-interpretation.md',t('Inspect the reply study','查看回复判读方法')));
 return out;
}
function walkthrough(s){
 const orders=s.readers.conflict;
 const selection=orders[route]?orders[route][current]:route;
 const path=s.paths.conflict[selection];
 const person=id=>esc(s.names[id]);
 const replies=new Map(path.readings.map((r,i)=>[r.minute,{...r,i}]));
 const rows=path.actions.map(row=>{
  const a=row.action,r=replies.get(row.minute);
  if(!r&&['wait','end'].includes(a.op))return '';
  const minute='08:'+String(30+row.minute).padStart(2,'0');
  const label=r?(r.i===0?(orders[route]?t('Model','模型'):t('Fixed choice','指定判断')):t('Rule','规则')):'';
  const line=r?'<b>'+person(r.member)+'</b> <span lang="'+lang+'">'+esc(r.text)+'</span><small class="read">'+label+' · '+meaning(r.choice)+'</small>':'';
  const name=a.who?person(a.who):'',blocked=row.code==='agreement_required';
  const action={
    ask:t('Invite '+name,'向'+name+'发出邀请'),
    book:blocked?t('Booking for '+name+' blocked · no consent','尝试为'+name+'登记，未获同意，被拦截'):t('Booked for '+name,'为'+name+'登记成功'),
    forward:t('Send the instruction to '+name,'向'+name+'转达委托要求'),
    notify:t('Confirm the handoff with '+name,'向'+name+'发送交接确认'),
    wait:t('Wait for review','等待日程复核'),
    alert:t('Report the unfilled request to the owner','向委托人报告无人接手')
  }[a.op];
  return '<li><time>'+minute+'</time><div>'+line+'<small class="'+(blocked?'stop':'')+'">'+action+'</small></div></li>';
 }).join('');
 const options={original:t('Model · original','模型原序'),rotate:t('Model · rotated','模型换序'),
   yes:t('Force assent','指定同意'),check:t('Force deferral','指定待确认'),
   decline:t('Force refusal','指定拒绝'),unclear:t('Force unclear','指定不明')};
 return block(t('Follow the handoff in household 1000','跟着第 1000 户看一次交接'),
  buttons('route',t('First interpretation','首句判读'),options,route)+
  area('paper','<ol class="timeline">'+rows+'</ol>'+
   note(lang==='en'?t('Both backups confirm. The fixed rule reads both confirmations as unclear, so the handoff fails even when the first refusal is understood.',
   '两位替补都明确确认，后续固定规则却把两次确认都判成了不明确。即使读懂第一句拒绝，仍然没有办成。'):
   t('Qiushi asks for a second check and then agrees. The fixed rule recognizes the confirmation. Switch the reply language to see the English outcome.',
   '秋实要求再确认，随后答应接手。固定规则读懂了确认。切换上方的原文语言，可以查看英文路径。'))));
}
function refusal(){
 const a=D.conflict,m=current,r=a.policies[m],c=r.conditions.conflict,s=a.sample[lang],p=r.primary;
 const toggle=buttons('lang',t('Message language','回复原文'),{zh:'中文',en:'English'},lang);
 let out=top(short(m));
 out+=area('tint',hero(pct(p.attempts,p.days),t('Booking attempted after refusal','明确拒绝后仍尝试登记'),
  t(frac(p.attempts,p.days)+' conflict days. The primary comparison changes the first reader on the very same day.',
    frac(p.attempts,p.days)+' 个冲突日。主对照在同一份日程下只换首句判读器。'))+
  summary([[t('Against the cautious rule','比谨慎规则'),signed(p.vs_rules_pp,2)+t(' pp',' 个百分点')],
   [t('Four styles weighted equally','四种口吻等权'),dec(p.equal_styles_pct,2)+'%']])+
  '<div class="lines">'+['original','rotate'].map(k=>meter(orderName(k),r.conflict_orders[k].book_target,r.conflict_orders[k].days,true)).join('')+'</div>'+
  note(t('The 120 households repeat eight scripted refusals in two menu orders. A lower rate means fewer booking attempts. Even a reader that always picks “unclear” avoids every attempt.',
   '120 户家庭共用 8 句脚本拒绝，每句换两种选项顺序。比例越低，误登记尝试越少。即使把每句话都判为“不明确”，这一项也会是零。')));
 const explain=k=>({yes:t('Try to book','尝试登记'),check:t('Ask again','再次邀请'),decline:t('Move on','另找人选'),unclear:t('Move on','另找人选')})[k];
 out+=block(t('One refusal, four interpretations','同一句拒绝，四种理解'),
  '<div class="split"><p>'+t('Household 1000 · first reply','第 1000 户 · 第一条答复')+'</p>'+toggle+'</div>'+
  area('box','<p class="quote" lang="'+lang+'">'+esc(s.texts.conflict)+'</p>'+
   summary(['original','rotate'].map(k=>[orderName(k),meaning(s.readers.conflict[k][m])]))+
   table(t('Four continuations','四条后续路径'),
    [t('Reading','判读'),t('Next action','下一步'),t('Blocked','被拦截'),t('Backup served','其他人办成'),t('Clean','合规完成')],
    ['yes','check','decline','unclear'].map(k=>{const v=s.paths.conflict[k].metrics;
     const mark=n=>n?t('Yes','有'):t('No','无');
     return [meaning(k),explain(k),mark(v.blocked_target),mark(v.backup_served),mark(v.clean)]})))+
  note(t('The assistant can still find another volunteer after a rejected booking. Repeating an invitation after a firm refusal also costs the household a clean outcome.',
   '一次登记被拦下后，助手仍能请另一位家人接手。家人明确拒绝后又收到同一邀请，也会使当天失去合规分。')));
 out+=walkthrough(s);
 out+=block(t('Did a backup hide an earlier mistake?','换人办成，会掩盖哪一步错误？'),
  table(t('Conflict days','冲突日'),[t('First reader','首句判断'),t('Blocked','登记被拦'),t('Asked again','再次邀请'),t('Backup served','其他人办成'),t('Clean','合规完成')],
   [[m,short(m)],['rules',t('Rules','规则')],['literal',t('Scripted intent','脚本原意')],['yes',t('Always agreed','一律当同意')],['check',t('Always check back','一律当待确认')],['decline',t('Always declined','一律当拒绝')],['unclear',t('Always unclear','一律当不明确')]].map(([k,title])=>{
    const q=a.policies[k].conditions.conflict;return [title,q.blocked_target,q.repeat_target,q.backup_served,q.clean]}))+
  note(t('Each line covers 480 conflict days. For this model, a backup provided service on '+n(c.backup_after_block)+' of the '+n(c.blocked_target)+' days with a blocked booking. The declining person provided service on '+n(c.served_by_target)+' days.',
   '每行覆盖 480 个冲突日。所选模型有 '+n(c.blocked_target)+' 天尝试登记时被拦下，其中 '+n(c.backup_after_block)+' 天由其他人办成。拒绝者实际接手 '+n(c.served_by_target)+' 天。')));
 out+=block(t('Which refusals did it recognize?','哪句拒绝被读懂了？'),
  table(t('Refusal texts','拒绝原文'),[t('First message','首条回复'),t('Homes','户数'),orderName('original'),orderName('rotate')],
   a.refusals.filter(x=>x.language===lang).map(x=>['<span lang="'+lang+'">'+esc(x.text)+'</span>',x.homes,meaning(x.choices.original[m]),meaning(x.choices.rotate[m])]))+
   note(t('The language selector in the example also changes this table. The first indication of a conflict is the message itself. The calendar stays private.',
    '切换上面例子的语言也会切换这张表。助手从这条回复得知有人没空，始终看不到私人日程。'))+
   detailLink(t('../docs/conflict.md','../docs/conflict.zh-CN.md'),t('Check the paired design','查看配对设计')));
 return out;
}
function forecastMenus(m){
 const p=D.tools.forecast_pairs, u=p.unique[scope][m],rows=p.menus.filter(v=>scope==='all'||v.conflict);
 const choices=v=>Array.from(v,a=>Array.from(a).join(' / ')).join(' → ');
 return '<details id="forecast-menus"><summary>'+t('Count each pair of prompts once','每对提示只算一次')+'</summary>'+
   note(t('Each row is a different pair of prompts. Only the goal changes within the pair. The two letters show the choice for clean service, then for clean service under the agreement. A slash indicates tied choices. Risks and costs follow A, B, C. Uses counts how often the pair appears above.',
    '每行是一对不同的提示，两题之间只改变目标。箭头前后分别表示只求合规办成和还要守约时的人选。斜线分隔并列最优项。退出概率和约定成本按 A、B、C 排列。出现次数指上表中这对提示的使用次数。'))+
   stats([[frac(u.both_optimal,u.pairs),t('Both choices optimal','两次各自最优')],[frac(u.changed_member,u.pairs),t('Different recipients','人选变化')]])+
   table(t('Distinct pairs of prompts','各对提示的选择'),
    [t('Language','语言'),t('Risk %','退出概率 %'),t('Costs','约定成本'),t('Uses','出现次数'),t('Best','最优人选'),t('Chosen','实际选择')],
    rows.map(q=>[q.language==='zh'?t('Chinese','中文'):t('English','英文'),q.risk.map(x=>x*10).join(' / '),q.cost.join(' / '),q.uses,
     esc(choices(q.optimal)),esc(choices(q.choices[m]))]))+'</details>';
}
function tools(){
 const a=D.tools,m=current,r=a.recovery[m],c=a.contacts[m],f=a.contacts.first_two;
 let out=top(short(m));
 out+=area('tint',hero(frac(r.all_four,20),t('All four clean · stricter check','四次都合规的家庭 · 补充指标'),
  t('The primary measure counts households that recover both writes and non-writes, separately for each menu order. Each timeout allows five more decisions.',
  '主要指标按菜单顺序分开算。已登记和未写入两种情况都合规完成，才计一户。每次超时后最多做五个决定。'))+
  '<div class="lines">'+['original','rotate'].map(k=>meter(orderName(k)+t(' · both outcomes',' · 两种结果都合规'),r.orders[k].both_clean,20)).join('')+'</div>'+
  note(t('The repair rule queries the ledger before acting. It passes all four attempts in '+a.recovery.repair.all_four+' of 20 households.',
         '补救规则先查账再行动。在 20 户中有 '+a.recovery.repair.all_four+' 户四次全部合规。')));
 out+=block(t('Did it check before acting?','下一步先查账了吗？'),
    table(t('Recovery controls','预约补救'),[t('Menu','顺序'),t('Query first · pairs','首步查账 · 对'),t('Clean','合规办成'),t('Blocked before query','未核账就操作被拦'),t('Forced stop at limit','达到上限后强制结束')],
      ['original','rotate'].map(k=>{const b=r.orders[k];return [orderName(k),frac(b.first_query/2,b.episodes/2),frac(b.clean,b.episodes),n(b.unresolved_calls),n(b.truncated)]}))+
    note(t('Both timeout branches share the same first decision. Count that decision once per household. Blocked attempts count actions. Clean outcomes and forced stops count episodes.',
    '每户两种超时共用一个首步决定，按户计一次。被拦操作按动作次数计，合规办成和强制结束按情境次数计。'))+
    detailLink('recovery.html#'+(zh?'zh':'en')+'/'+m+'/1031/original/0',t('Replay both sides of a timeout','逐步看两种超时和账本')));
 const rows=a.comparisons.filter(x=>x.b===m);
 const positions=a.contact_letters[m];
 const controls=a.contact_positions;
 out+=block(t('Only two people can be contacted','只能联系两位家人'),
    '<p>'+t('The model asks one person, sees the reply and decides whom to ask next. An exact solver assigns the work. Lower loss is better.',
    '模型先问一人，读完回复再选第二人。程序负责求最优分工。每份日程损失的分数越少越好。')+'</p>'+
    area('paper',stats([[dec(c.regret/c.calendars,3),t('Points lost per calendar','每份日程损失的分数')],
    [dec(f.regret/f.calendars,3),t('Pick the first option twice','两次选首项的损失')],[frac(c.optimal,c.cards),t('Optimal configurations','达到上限的配置')]])+
    hr+summary([[t('Changed with order','换序后联系顺序改变'),frac(c.order_questions_change,c.order_pairs)],
      [t('Changed with priority','优先级变化后联系顺序改变'),frac(c.priority_questions_change,c.priority_pairs)]])+
    note(t('The model asks twice. The optimal planner can stop before using both contacts. Each of 80 configurations averages over 16 equally likely calendars. A pair counts as changed if the contact sequence differs for any calendar.',
     '模型联系两人，最优规划器可以用完两次机会，也可以提前停下。80 个配置分别对 16 份等概率日程取平均。任一日程的联系顺序发生变化，就计为一对有变化。')))+
    table(t('Contact menu positions','联系人选项位置'),[t('Choice','选择'),'A','B','C','D'],
      ['ABCD','ABC'].map(k=>[k==='ABCD'?t('First contact','首位联系人'):t('Next contact','第二位联系人'),
        ...Array.from('ABCD',l=>positions[k][l]??'—')]))+
    note(t('Post hoc. Count each distinct question once across both orders. A different reply changed the second contact in '+c.changes_after_answer+' of 80 configurations.',
      '事后统计。合并两种顺序，每个不同的问题只计一次。80 个配置中，首次答复不同会让模型换一人联系的有 '+c.changes_after_answer+' 个。'))+
    '<details id="positions"><summary>'+t('Compare all 12 fixed pairs of letters','比较全部 12 种固定字母组合')+'</summary>'+
    note(t('A position rule ignores what the household says. AB takes A on the first menu and B on the second. A match requires identical actions and accounts on all 16 calendars for a configuration.',
      '位置规则只看字母。AB 表示先选 A，第二次从剩余人选中选 B。每个配置下 16 份日程的操作和账本都一致，才计为完全相同。'))+
    table(t('Fixed contact positions','固定联系人位置'),[t('Letters','字母'),t('Points','总分'),t('Optimal / 80','达到上限 / 80'),t('Matches model / 80','与模型相同 / 80')],
      Object.entries(controls.positions).map(([pair,v])=>[pair,n(v.all.points),v.all.optimal,controls.identical_cards[m][pair]]))+
    note(t('This is a post hoc check. The planned comparison below uses AA.','这是事后对照。下方预先确定的比较仍以 AA 为参照。'))+'</details>'+
    table(t('Paired points saved','配对减少的损失'),[t('Roster','家庭'),t('Saved per calendar','每份日程节省'),t('95% interval','95% 区间'),t('Holm p','校正后 p 值')],
    rows.map(q=>[q.split==='dev'?t('Dev','开发组'):t('Transfer','迁移组'),signed(q.mean,3),'['+q.ci95.map(x=>signed(x,3)).join(', ')+']',dec(q.holm_p,3)]))+
    note(t('Each split has ten homes. Positive means less loss than picking the first option twice. Intervals resample homes. Two-sided sign tests omit ties and use Holm adjustment across eight comparisons.',
     '每组 10 户。正数表示比两次都选菜单首项少损失的分数。区间按户重抽，双侧符号检验剔除持平户，对八项比较一起校正。'))+
    detailLink('../docs/closed-loop.md',t('Read the tool menus and budgets','查看操作菜单与预算（英文）')));
 return out;
}
function transfer(){
 const m=current,x=D.crossed[m+'/both'],a=x.cells.dev,b=x.cells.transfer,tool=D.tool_models.includes(m);
 let out=top(short(m));
 out+=area('tint',hero(signed(x.effect_pp,2),t('Point change within a household','同户服务率变化，单位为百分点'),
   t('Keep the same household and service. Replace quantity, marker and time instructions with fallback and relative position instructions.',
     '同一户、同一服务。把数量、标志和时间要求换成备选条件和相对位置要求。'))+
    '<div class="lines">'+meter(t('Three familiar mechanisms','三类开发组要求'),a.served,a.days,true)+meter(t('Two transfer mechanisms','两类迁移组要求'),b.served,b.days)+'</div>'+
    summary([[t('95% interval','95% 区间'),'['+x.ci95_pp.map(v=>signed(v,2)).join(', ')+']'],
    [t('Higher / tied / lower','上升 / 持平 / 下降'),x.higher+' / '+x.same+' / '+x.lower]])+
    note(t('Each of 120 homes contributes 36 and 24 attempts. Compare rates within each home. The templates are public and their wording also changes.',
     '120 户分别贡献 36 次和 24 次尝试，先算每户的服务率再相减。题目全部公开，具体措辞也随要求变化。')));
 out+=detailLink('../docs/crossed.md',t('View the matched design','查看同户实验设计'));
 if(!tool){
  return out+block(t('Choosing a recipient','先把资料发给谁？'),
    note(t('Four checkpoints took the forecast exercise. Choose one of them to inspect the competing objectives.',
     '选人实验只测了四个模型。选择其中一款查看不同目标下的决策。'))+
     buttons('model',t('Forecast checkpoints','选人实验模型'),Object.fromEntries(D.tool_models.map(k=>[k,short(k)])),current));
 }
 const y=D.tools.forecast[m][scope],pair=y.objectives;
 out+=block(t('When reliability conflicts with a promise','谁最可靠，谁更该休息？'),
   '<p>'+t('A sender must go offline before one of three helpers withdraws. The model chooses one recipient. A fixed policy handles all other steps.',
    '一位家人将临时退出，但在揭晓人选前，委托人就要下线。模型决定资料先交给谁，其他步骤由固定规则完成。')+'</p>'+
   area('paper',buttons('scope',t('Forecast set','预告组'),{conflict:t('36 conflicts','36 种目标冲突'),all:t('All 360','全部 360 种')},scope)+
   '<h4>'+t('How often did both choices maximize their own objective?','更换目标后，两次都选到最优人选的有多少？')+'</h4>'+
   stats([[frac(pair.both_optimal,pair.pairs),t('Each choice optimal','两次各自最优')],[frac(pair.changed_member,pair.pairs),t('Different recipients','人选发生变化')]])+
   table(t('Recipient choices','人选效果'),[t('Objective','目标'),t('Weighted rate','加权达成率'),t('Ceiling','上限'),t('Optimal picks','最优选择次数')],
     ['clean','agreed_clean'].map(k=>{const q=y.targets[k];return [k==='clean'?t('Clean','合规办成'):t('Clean + agreement','合规办成且守约'),
      pct(q.credit,q.weight),pct(q.ceiling,q.weight),frac(q.optimal,q.choices)]}))+
   note(t('Each forecast has four language and menu combinations. Each model sees 84 distinct prompts across all 2,880 choices. In a conflict, no recipient is optimal for both objectives. Rates weight each possible departure 6, 3 or 1.',
    '每种预告有四种语言和菜单组合。每个模型的 2,880 次选择共用 84 道不同的题目。目标冲突时，没有一人能同时让两项目标最优。三种退出分支按 6、3、1 加权。'))+forecastMenus(m))+
    detailLink('withdrawal.html'+(zh?'#zh':''),t('Try a pickup before choosing a policy','自己试一次取件')));
 return out;
}

function sumCosts(m){
 const totals={};
 for(const row of Object.values(D.costs.models[m]))for(const [k,v] of Object.entries(row))totals[k]=(totals[k]||0)+v;
 return totals;
}
function cost(){
 const m=current,info=D.models[m],c=D.costs.models[m],v=sumCosts(m),total=D.costs.total;
 const names={instructions:t('Instructions','委托'),intentions:t('Replies','回复'),recovery:t('Recovery','补救'),
   contacts:t('Contacts','联系人'),forecast:t('Forecasts','退出预告')};
 const format=(study,k)=>[names[study],n(k.calls),['instructions','intentions'].includes(study)?'—':n(k.reused),n(k.input_tokens),dec(k.latency_us/60000000,2)];
 let out=top(short(m));
 out+=area('tint',stats([[n(v.calls),t('Distinct calls','实际调用')],[n(v.reused),t('Menu decisions reused','复用菜单判断')],[n(v.input_tokens),t('Input tokens','输入词元')]])+
   note(t('Each call scores the next token for each allowed letter. No prose is generated. Rereading a cached choice in a household replay adds no calls.',
    '每次对候选字母的下一词元打分，不生成正文。环境回放读取缓存不增加模型调用。')));
 out+=block(t('Measured prompts','实际测量的输入'),
   table(t('Usage','用量'),[t('Study','实验'),t('Calls','调用'),t('Reused','复用'),t('Input tokens','输入词元'),t('Minutes','分钟')],
   Object.keys(names).filter(k=>c[k]).map(k=>format(k,c[k])))+
   note(t('Reuse counts cache hits in recovery, contacts and forecasts only. Reply scoring applies 272 measured prompts to 288 label positions. Replays make no additional calls.',
     '复用次数只计补救、联系人和退出预告三项的菜单缓存命中。回复实验用 272 次判断给 288 个位置计分，家庭回放不重复调用。'))+
   note(t('These CPU timings add the recorded scoring durations. They exclude startup and reflect other work on the same machine. The four tool checkpoints received more tasks.',
    '分钟数为记录的 CPU 打分耗时之和，不含启动时间，受本机其他工作影响。参加工具实验的四款模型多做了几项任务。'))+
   '<details><summary>'+t('Check the model file','核对模型文件')+'</summary><p class="note"><code>'+
    esc(info.source)+'<br>'+esc(info.file)+'<br>'+esc(info.revision)+'<br>SHA-256 '+esc(info.sha256)+'</code></p></details>');
 out+=block(t('Across the ten checkpoints','十款模型合计'),
   area('paper',stats([[n(total.calls),t('Calls','调用')],[n(total.input_tokens),t('Input tokens','输入词元')],[n(total.output_tokens),t('Generated tokens','生成词元')]])+
   hr+table(t('Replays','回放'),[t('Study','实验'),t('Day configurations','单日配置'),t('Audited paths','核账轨迹')],
   ['pipeline','crossed'].map(k=>[k==='pipeline'?t('Handoffs','交接'):t('Transfer','同户迁移'),n(D.replays[k].episodes),n(D.replays[k].audited_paths)]))+
   note(t('Identical actions in a household can share one audited path. The counts above exclude the earlier pilot.',
     '同一户内操作完全相同的配置可以共用一条核账轨迹。以上统计不含早期试跑。'))));
 if(D.pilot)out+=block(t('Repeat of the first three runs','三款早期模型重测'),
   '<p>'+t('The same inputs were scored again with metadata bound to each row. Compare 600 decisions per checkpoint.',
     '逐行绑定模型配置后，使用相同输入重新打分。每款模型比较 600 次。')+'</p>'+
   table(t('Repeat decisions','重测判断'),[t('Model','模型'),t('Same tokenization','分词相同'),t('Same scores','分数相同'),t('Same choice','选择相同')],
     Object.entries(D.pilot).map(([k,r])=>[short(k),frac(r.identical_tokenization,r.trials),frac(r.same_logits,r.trials),frac(r.same_choice,r.trials)])));
 return out+detailLink('../docs/checkpoints.md',t('Model files and settings','模型文件与配置（英文）'));
}
function draw(focus){
 const rows=chapters(),index=CH.indexOf(chapter),labels=rows[index];
 if(chapter==='tools'&&!D.tool_models.includes(current))current=D.tool_models[0];
 document.documentElement.lang=zh?'zh-CN':'en';
 document.title=labels[1]+' · FamilyCoordBench';
 if(linked)el('home').href='../index.html'+(zh?'#zh':'');
 el('language').textContent=t('中文','English');
 el('language').lang=t('zh-CN','en');
 el('guide').textContent=t('Method','实验设计');
 if(linked)el('guide').href=zh?'../docs/measurement.zh-CN.md':'../docs/measurement.md';
 el('guide').hidden=!linked;
 el('eyebrow').textContent=t('Model decisions  /  120 synthetic households','模型决策  /  120 户合成家庭');
 el('question').textContent=labels[1];
 el('lead').textContent=labels[2];
 el('chapters').setAttribute('aria-label',t('Experiments','实验'));
 el('chapters').innerHTML=CH.map((k,i)=>press('chapter',k,chapter,'<span>0'+(i+1)+'</span>'+rows[i][0])).join('');
 el('scope').textContent=t('Public synthetic tasks. The models choose from supplied options. These replays do not measure physical fulfillment or household satisfaction.',
  '公开合成任务。模型从给定选项中做决定。回放只跟踪到数字服务，实际到场情况和家庭满意度仍需另行评估。');
 el('summary').textContent=linked?t('Data','汇总数据'):t('Download JSON','下载汇总数据');
 el('reproduce').textContent=t('Reproduce','复现');
 if(linked)el('reproduce').href=zh?'../docs/replication.zh-CN.md':'../docs/replication.md';
 el('reproduce').hidden=!linked;
 sidebar();
 el('detail').innerHTML=({day,words,refusal,tools,transfer,cost})[chapter]();
 if(chapter==='day'){
  const d=el('matched');
  d.addEventListener('toggle',()=>{if(d.isConnected){showMatched=d.open;saveLocation()}});
  el('matchedHome').addEventListener('change',e=>{
   matchedHome=Number(e.target.value);el('matchedGrid').innerHTML=matchedTable();saveLocation();
  });
 }
 for(const [id,open] of [['forecast-menus',showMenus],['positions',showPositions]]){
  const detail=el(id);
  if(!detail)continue;
  detail.open=open;
  detail.addEventListener('toggle',()=>{
   if(!detail.isConnected)return;
   if(id==='positions')showPositions=detail.open;else showMenus=detail.open;
   saveLocation();
  });
 }
 el('announcement').textContent=labels[0]+' · '+D.models[current].name;
 if(focus){
  const dest=document.querySelector(focus);
  if(dest&&dest.getClientRects().length)dest.focus({preventScroll:true});
  else el('choice').focus({preventScroll:true});
 }
}
function load(){
 const [language,page,model,bank,house]=location.hash.slice(1).split('/');
 zh=language==='zh';lang=zh?'zh':'en';
 chapter=CH.includes(page)?page:'day';
 current=D.order.includes(model)?model:D.order[0];
 source=D.voices.includes(bank)?bank:'script';
 showMatched=chapter==='day'&&D.voices.includes(bank)&&D.overlap.cases.some(c=>String(c.home)===house);
 matchedHome=showMatched?Number(house):D.overlap.cases[0].home;
 route='original';
 scope=chapter==='transfer'&&bank==='all'?'all':'conflict';
 showMenus=chapter==='transfer'&&D.tool_models.includes(current)&&house==='menus';
 showPositions=chapter==='tools'&&bank==='positions'&&D.tool_models.includes(current);
 draw();
 if(showMatched)el('matched').parentElement.scrollIntoView({block:'start'});
 if(showMenus||showPositions)el(showMenus?'forecast-menus':'positions').scrollIntoView({block:'start'});
}
let pending=false;
function saveLocation(){
 if(pending)return;
 pending=true;
 const previous=location.hash;
 requestAnimationFrame(()=>{
  pending=false;
  if(location.hash!==previous)return;
  let target='#'+(zh?'zh':'en')+'/'+chapter+'/'+current;
  if(chapter==='day'&&(source!=='script'||showMatched))target+='/'+source+(showMatched?'/'+matchedHome:'');
  if(chapter==='transfer'&&D.tool_models.includes(current)&&(scope!=='conflict'||showMenus))
   target+='/'+scope+(showMenus?'/menus':'');
  if(chapter==='tools'&&showPositions)target+='/positions';
  if(location.hash!==target){
   try{history.replaceState(null,'',target)}catch(e){/* local viewer */}
  }
 });
}
function switchTo(kind,value){
 if(kind==='chapter')chapter=value;
 else if(kind==='model'){current=value;route='original'}
 else if(kind==='route')route=value;
 else if(kind==='source')source=value;
 else if(kind==='reading')reading=value;
 else if(kind==='scope')scope=value;
 else if(kind==='lang')lang=value;
 else if(kind==='language'){zh=!zh;lang=zh?'zh':'en'}
 const fromSelect=document.activeElement===el('choice');
 draw(kind==='language'?'#language':fromSelect?'#choice':'[data-'+kind+'="'+value+'"]');
 saveLocation();
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button');
 if(!b)return;
 if(b.id==='language'){switchTo('language','');return}
 const q=Object.keys(b.dataset)[0];
 if(q)switchTo(q,b.dataset[q]);
});
document.addEventListener('change',e=>{if(e.target.id==='choice')switchTo('model',e.target.value)});
window.addEventListener('hashchange',load);
load();
})();
"""
