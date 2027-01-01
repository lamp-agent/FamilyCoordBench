"""An offline, bilingual day-by-day comparison of paired 30-day household histories."""

from __future__ import annotations

import argparse
import base64
from hashlib import sha256
from pathlib import Path

from ..records import check, create, encode
from ..world.agreements import NOTES
from ..world.view import _CASES
from .notice import notice


def _hash(text):
    return base64.b64encode(sha256(text.encode()).digest()).decode("ascii")


def render(data, *, standalone=False):
    page = dict(data, cases=_CASES, agreements=NOTES, standalone=standalone)
    payload = encode(page).decode().replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{_hash(CSS)}'; script-src 'sha256-{_hash(JS)}'; base-uri 'none'; form-action 'none'">
<title>One month, two assignments · FamilyCoordBench</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header>
<a id="home" class="brand">FamilyCoordBench</a>
<nav><a id="guide"></a><button id="language" type="button">中文</button></nav>
</header>
<main>
<noscript>Enable JavaScript to compare the recorded days. 请启用 JavaScript 查看每日记录。</noscript>
<div class="intro">
<div><p id="eyebrow" class="eyebrow"></p><h1 id="question"></h1><p id="lead"></p></div>
<aside aria-labelledby="estimate-label" id="estimate"></aside>
</div>
<div class="controls" id="settings">
<label><span id="model-label"></span><select id="model"></select></label>
<label><span id="house-label"></span><select id="house"></select></label>
<label><span id="input-label"></span><select id="input"></select></label>
<label><span id="order-label"></span><select id="order"></select></label>
</div>
<section class="month" aria-labelledby="family-name">
<div class="heading"><h2 id="family-name"></h2><button id="jump" type="button"></button></div>
<p class="meta" id="family-description"></p>
<div id="calendar"></div>
<div id="legend"></div>
</section>
<section id="focus" aria-labelledby="focus-title"></section>
<section id="period" aria-labelledby="period-title"></section>
<details><summary id="methods-label"></summary><div id="methods"></div></details>
<p class="sr" aria-live="polite" id="announce"></p>
{notice() if standalone else ""}</main>
<footer><p id="footnote"></p><a id="source"></a></footer>
</div>
<script type="application/json" id="archive">{payload}</script>
<script>{JS}</script>
</body>
</html>
"""


CSS = r"""
:root{--ink:#173b36;--teal:#096555;--paper:#fbfaf5;--white:#fffefa;--sub:#48645e;--rule:#d0ded6;
 --pale:#e1eee6;--accent:#9e4324;--coral:#ffddc7;--heading:Georgia,"Songti SC",SimSun,serif}
*{box-sizing:border-box}
html{color-scheme:light}
body,p,h1,h2,h3,figure,ul{margin:0}
body{background:var(--paper);color:var(--ink);font:16px/1.54 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,"PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
a{color:var(--teal);text-decoration-thickness:1px;text-underline-offset:4px}
a[href]:hover{color:var(--accent)}
button,select{font:inherit;cursor:pointer;background:transparent;color:inherit;border:none;padding:0}
button:disabled,select:disabled{cursor:default;color:var(--sub);opacity:.82}
button:not(:disabled):hover{text-decoration:underline;text-underline-offset:3px}
:focus-visible{outline:3px solid #b3522b;outline-offset:3px}
.sr{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
.wrap{width:min(92%,1160px);margin:auto}
header,nav,footer,.heading,.row,.keys,.roles,.tabline{display:flex;align-items:center;gap:16px;flex-wrap:wrap}
header,footer,.heading,.row,.tabline{justify-content:space-between}
header,footer{padding:21px 0;border-bottom:1px solid var(--rule)}
header nav{gap:24px;font-size:15px;font-weight:600}
.brand{font-size:20px;font-weight:750;letter-spacing:-.6px;color:var(--ink);text-decoration:none}
.brand:before{content:"";display:inline-block;width:10px;height:10px;border-radius:50%;box-shadow:7px -3px var(--teal);background:#dc824c;margin-right:14px}
#language,.round,.tabs,.tabs button{border:1px solid var(--rule);border-radius:28px}
#language{min-width:84px;padding:7px 14px}
.intro{display:grid;grid-template-columns:minmax(0,1.9fr) minmax(280px,1fr);gap:5%;margin:37px 0;align-items:center}
.eyebrow,label>span{display:block;color:var(--teal);font-size:12px;font-weight:750;letter-spacing:1px;text-transform:uppercase}
h1,h2,#big,.number{font-family:var(--heading);font-weight:500;letter-spacing:-.025em;text-wrap:balance}
h1{font-size:clamp(38px,4.5vw,62px);line-height:1.03;margin:12px 0 16px}
:lang(zh-CN) h1{font-size:clamp(34px,3.55vw,50px);line-height:1.2}
p{max-width:80ch}
#lead,.meta,.desc,.key,small,footer{color:var(--sub)}
#lead{font-size:17px;line-height:1.6;max-width:65ch}
aside{border-left:2px solid var(--teal);padding-left:26px}
#big{font-size:56px;color:var(--teal);line-height:1.06;margin-bottom:7px}
#estimate-label{font-weight:650;line-height:1.35}
#estimate p.meta{font-size:14px;margin-top:9px}
.controls{display:grid;grid-template-columns:1.2fr 1.55fr 1fr 1fr;gap:18px;padding:18px 22px 19px;background:var(--pale);border-radius:15px}
label{min-width:0}
label>span{letter-spacing:.4px;margin-bottom:6px}
select{background:var(--white);width:100%;height:43px;min-width:0;border:1px solid #b5cfc1;border-radius:7px;padding:0 26px 0 10px;text-overflow:ellipsis}
section{margin:32px 0 0}
h2{font-size:32px;line-height:1.15}
h3{font-size:19px;line-height:1.3}
.heading{gap:12px}
#jump{color:var(--teal);font-size:15px;font-weight:650}
.meta,.desc{font-size:15px;line-height:1.5;margin-top:6px}
#family-description,#focus>p,#period>p{max-width:none}
#calendar{margin:14px 0 10px;display:grid;gap:12px}
.band{display:grid;grid-template-columns:82px repeat(30,minmax(0,1fr));gap:3px}
.bandhead,.tile{display:grid;grid-template-rows:28px 34px 34px;gap:3px;border-radius:6px}
.bandhead{font-size:13px;align-items:center;color:var(--sub);font-weight:650}
.tile{position:relative;min-width:0}
.tile span,.tile b{display:grid;place-items:center;line-height:1.1;text-decoration:none}
.tile b{font-size:13px;font-weight:600;color:var(--sub)}
.tile.week b{background:#e8ece2;border-radius:5px}
.tile.switch{border-left:2px solid var(--accent)}
.tile.diff b{background:var(--coral);color:#783217;border-radius:5px;font-weight:750}
.tile.diff b:after{content:"";position:absolute;top:-5px;width:6px;height:6px;border-radius:100%;background:var(--accent)}
.tile[aria-pressed=true]{outline:2px solid var(--ink);outline-offset:0}
.tile[aria-pressed=true] b{background:var(--ink);color:#fff;border-radius:4px}
.tile:hover{outline:2px solid #729087}
.tile span,.keys i{border-radius:5px;font-size:15px;font-weight:650}
.m0{background:#b2dfcf;color:#16483d}
.m1{background:#ccddf1;color:#284661}
.m2{background:#f5d9a1;color:#633e06}
.m3{background:#e7d5e8;color:#59385e}
.none{background:#efefe7;color:#5d6a5e}
.miss{background:#f9e5d9;color:#832f16}
.keys{gap:10px 20px}
.keys i{display:inline-grid;place-items:center;width:24px;height:24px;font-size:13px;font-style:normal;margin-right:6px}
.key{font-size:13px}
.key.mark:before{content:"";display:inline-block;background:var(--accent);width:7px;height:7px;margin:0 7px 2px 0;border-radius:50%}
#focus{border-top:1px solid var(--rule);padding-top:24px}
.step{display:flex;gap:7px}
.round{font-size:19px;width:40px;height:40px;line-height:1;background:var(--white)}
.split{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px;margin-top:17px}
.card{background:var(--white);border:1px solid var(--rule);border-radius:15px;padding:20px 22px;min-width:0}
.card.alt{background:#f0f6f1}
.card h3{font-size:21px}
.card small{font-size:14px}
.result{margin:10px 0 3px;font-size:21px;font-weight:650;line-height:1.35}
.chip{display:inline-block;color:var(--teal);font-size:13px;font-weight:700}
.compact{font-size:14px;line-height:1.5;display:flex;flex-wrap:wrap;gap:2px 17px;color:var(--sub)}
.well{margin:15px 0}
.noted{font-weight:700;color:var(--accent)}
.roles{align-items:start;gap:12px;margin:16px 0 2px}
.person{display:block;padding:10px 12px;border-radius:9px;background:var(--white);border:1px solid var(--rule);flex:1;min-width:105px}
.person .key{display:block;font-size:14px;color:var(--ink);font-weight:650}
.person small{display:block;font-size:12px;margin-top:4px}
.dash{display:flex;align-items:center;gap:8px;height:25px}
.dash span{font-weight:650;font-size:14px}
progress{appearance:none;border:0;border-radius:5px;overflow:hidden;min-width:0;width:100%;flex:1;height:7px;background:#dce7de;color:var(--teal)}
progress::-webkit-progress-bar{background:#dce7de}
progress::-webkit-progress-value{background:var(--teal)}
progress::-moz-progress-bar{background:var(--teal)}
#period{padding:25px 0 4px;border-top:1px solid var(--rule)}
.tabs,.tabs button{display:inline-flex;align-items:center}
.tabs{padding:3px;gap:4px}
.tabs button{padding:7px 13px;line-height:1.4;border-color:transparent;font-size:14px}
.tabs button[aria-pressed=true]{background:var(--teal);color:#fff}
.totals{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:18px;border-top:1px solid var(--rule);margin:20px 0 18px;padding-top:16px}
.number{font-size:34px;line-height:1.2;color:var(--teal)}
.totals p{font-size:14px}
table{width:100%;border-collapse:collapse;margin:15px 0;text-align:right;font-size:15px}
th,td{border-bottom:1px solid var(--rule);padding:10px 10px;font-weight:400}
th:first-child,td:first-child{text-align:left;padding-left:0}
thead th{color:var(--sub);font-weight:650;font-size:14px}
tbody th{font-weight:600}
details{padding:18px 0 28px}
summary{font-size:17px;font-weight:650;cursor:pointer}
details p{margin-top:9px;font-size:15px;color:var(--sub)}
footer{font-size:14px;border-top:1px solid var(--rule);border-bottom:0}
@media(max-width:980px){
 .band{grid-template-columns:78px repeat(15,minmax(0,1fr))}
 .controls{grid-template-columns:1fr 1fr}
 .intro{gap:4%;grid-template-columns:minmax(0,1.65fr) minmax(260px,1fr)}
 .totals{gap:10px}
 .card{padding:17px}
}
@media(max-width:760px){
 .intro,.split{grid-template-columns:minmax(0,1fr);gap:16px}
 .intro{margin:24px 0}
 aside{padding-left:16px}
 #big{font-size:40px}
 h1{font-size:39px}
 #lead{font-size:16px}
 .band{grid-template-columns:72px repeat(15,minmax(0,1fr))}
 .totals{grid-template-columns:repeat(2,minmax(0,1fr))}
 h2{font-size:26px}
 .heading{align-items:flex-start}
 .heading .title{flex:1}
 .tabline{gap:10px}
}
@media(max-width:565px){
 .wrap{width:92%}
 header,footer{gap:10px;padding:14px 0}
 .brand{font-size:18px}
 #guide{display:none}
 #language{min-width:60px;padding:7px 10px}
 .band{grid-template-columns:59px repeat(10,minmax(0,1fr));gap:3px}
 .bandhead,.tile{grid-template-rows:23px 28px 28px;gap:2px}
 .tile span{font-size:13px}
 .bandhead,.tile b{font-size:12px}
 .controls{padding:12px;gap:12px 10px}
 label>span{font-size:11px;letter-spacing:0}
 select{font-size:14px;padding-left:6px;padding-right:2px}
 .keys{gap:7px 12px}
 .key{font-size:12px}
 section{margin-top:24px}
 .step{gap:4px}
 .round{width:34px;height:34px}
 .tabs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));width:100%;gap:0;text-align:center}
 .tabs button{padding:7px 1px;justify-content:center;font-size:12px}
 .meta,.desc,table{font-size:14px}
 th,td{padding:9px 4px}
 thead th{font-size:12px}
 .totals p{font-size:13px}
}
@media(prefers-reduced-motion:reduce){*{scroll-behavior:auto}}
"""


JS = r"""
(()=>{
'use strict';
const el=id=>document.getElementById(id), D=JSON.parse(el('archive').textContent);
const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const n=x=>x.toLocaleString('en-US'), dec=x=>x.toFixed(2), pct=(x,y)=>dec(100*x/y)+'%';
const t=(en,cn)=>zh?cn:en, pick=pair=>pair[zh?1:0], fromWorld=pair=>pair[zh?0:1];
const control='first', list=[...D.models,control], windows=['week','next','later','follow'];
const valid=(seq,key)=>seq.includes(key)?key:seq[0];
const dayText=d=>t('Day '+d,'第 '+d+' 天');
const member=(home,id)=>id?pick(home.names[Number(id.slice(1))]):'–';
const mName=k=>k===control?t('First option · control','固定选第一项 · 对照'):D.model_names[k];
const status=(home,row)=>row.served?member(home,row.who):row.complete?
 (row.need==='cancelled'?t('Cancelled','已取消'):t('Escalated','已上报')):t('Unfinished','未完成');
let zh=false,house=0,model=D.models[0],input='zh',order='original',day=8,period='follow';
const runKey=()=>model===control?control:model+'/'+order;
function read(home,arm){
 const path=home.runs[input][arm].path;
 return D.paths[path].map(id=>{
  const vals=D.days[id];return Object.fromEntries(D.fields.map((field,i)=>[field,vals[i]]));
 });
}
function pair(home){return [read(home,'rules'),read(home,runKey())]}
function moved(a,b){return a.served&&b.served&&a.who!==b.who}
function findChange(start=0,all=false){
 for(let step=0;step<(all?D.homes.length:1);step++){
  const pos=(step+start)%D.homes.length,[a,b]=pair(D.homes[pos]);
  const k=a.findIndex((r,i)=>i>=7&&moved(r,b[i]));
  if(k!==-1)return [pos,k+1];
 }
 return null;
}
function options(id,items,value){
 const field=el(id);
 field.innerHTML=items.map(([v,name])=>'<option value="'+esc(v)+'">'+esc(name)+'</option>').join('');
 field.value=String(value);
}
function settings(){
 el('model-label').textContent=t('Week one','第一周设置');
 el('house-label').textContent=t('Household','模拟家庭');
 el('input-label').textContent=t('Reply language','回复语言');
 el('order-label').textContent=t('Reply label order','回复标签顺序');
 options('model',list.map(id=>[id,mName(id)]),model);
 options('house',D.homes.map((h,i)=>[i,h.home+' · '+pick(h.title)]),house);
 options('input',[['zh',t('Chinese','中文')],['en',t('English','英文')]],input);
 options('order',model===control?[['original',t('Not applicable','不适用')]]:
  [['original',t('Original','原顺序')],['rotate',t('Rotated','轮换顺序')]],order);
 el('order').disabled=model===control;
}
function aggregate(){
 const q=D.totals[model].follow, k=q.pair.different_person,den=q.rules.days;
 const extra=model===control?t('Two languages. The service choice changes only in week one.','两种语言，仅在首周改选服务的方式。'):
  t('Across both languages and both label orders. Household 95% interval ',
    '合并两种语言和两种顺序。按户重抽的 95% 区间为 ')+D.primary[model].interval.map(dec).join('–')+t('%.','%。');
 el('estimate').innerHTML='<p id="big">'+pct(k,den)+'</p><p id="estimate-label">'+
  t('Both served, different people','都办成了，接手人不同')+'</p><p class="meta">'+
  t('Days 8–30 · all 120 households','第 8–30 天 · 全部 120 户')+'<br>'+n(k)+' / '+n(den)+
  t(' paired days. ',' 个配对日。')+extra+'</p>';
}
function box(row){
 const id=row.served?Number(row.who.slice(1))+1:null;
 const cls=id?row.who:row.complete?'none':'miss';
 return '<span class="'+cls+'">'+(id|| (row.complete?'–':'×'))+'</span>';
}
const width=()=>window.matchMedia('(max-width:565px)').matches?10:window.matchMedia('(max-width:980px)').matches?15:30;
function calendar(home,a,b){
 const count=width();
 const alt=model===control?t('Control','选项对照'):t('Test','首周模型');
 const diff=a.filter((v,i)=>i>=7&&moved(v,b[i])).length;
 el('family-name').textContent=home.home+' · '+pick(home.title);
 el('family-description').textContent=(home.split==='dev'?t('Development','开发组'):t('Transfer','迁移组'))+
   t(' · The first seven dates are shaded. Day 8 begins the common policy. ',' · 前七天的日期带底色。第八天起统一规则。')+
   t('Both served with different people on '+diff+' of the 23 later days.','随后 23 天里，有 '+diff+' 天双方都办成但接手人不同。');
 el('jump').textContent=t('Next changed assignment →','看下一户的人员变化 →');
 const changed=model!==control&&findChange(house+1,true);
 el('jump').hidden=!changed||changed[0]===house;
 let markup='';
 for(let start=0;start<30;start+=count){
  markup+='<div class="band"><div class="bandhead"><span>'+t('Day','日期')+'</span><span>'+
   t('Rules','全程规则')+'</span><span>'+alt+'</span></div>';
  for(let i=start;i<start+count;i++){
   const change=i>=7&&moved(a[i],b[i]);
   const note=dayText(i+1)+' · '+t('Rules','全程规则')+' '+status(home,a[i])+' · '+alt+' '+status(home,b[i]);
   markup+='<button type="button" class="tile'+(change?' diff':'')+(i<7?' week':'')+(i===7?' switch':'')+
      '" aria-label="'+esc(note)+'" title="'+esc(note)+'" aria-pressed="'+(i+1===day)+'" data-day="'+(i+1)+
      '"><b>'+(i+1)+'</b>'+box(a[i])+box(b[i])+'</button>';
  }
  markup+='</div>';
 }
 el('calendar').innerHTML=markup;
 const people=home.names.map((name,i)=>'<span class="key"><i class="m'+i+'">'+(i+1)+'</i>'+esc(pick(name))+'</span>');
 el('legend').innerHTML='<div class="keys">'+people.join('')+
  '<span class="key"><i class="none">–</i>'+t('Cancelled or escalated','取消或上报')+'</span>'+
  '<span class="key"><i class="miss">×</i>'+t('Unfinished','未完成')+'</span><span class="key mark">'+
  t('Later handoff changed','跟踪期更换接手人')+'</span></div>';
}
const reason=row=>({service:t('Needs service','需办理'),blocked:t('No delivery route','无法转交'),
 capacity:t('No eligible helper','无人能接'),cancelled:t('Cancelled','已取消')})[row.need];
function result(home,v,alt,max){
 const title=alt?(model===control?t('First option in week one','首周固定选第一项'):t('Week one · ','首周 · ')+mName(model)):t('Public rules throughout','全程使用公开规则');
 const label=status(home,v);
 const extra=v.served?t('Handled by '+label,label+' 接手'):label;
 const clean=v.clean&&v.need!=='service'?t('Clean, no assignment needed','合规完成，无需分工'):
   v.agreed_clean?t('Clean and in agreement','合规完成且守约'):v.clean?
   t('Clean, agreement missed','合规完成，未满足约定'):t('Not clean','未合规完成');
 const side=v.who&&!v.served?t(' · Booked to '+member(home,v.who),' · 已登记给'+member(home,v.who)):'';
 return '<article class="card'+(alt?' alt':'')+'"><h3>'+esc(title)+'</h3>'+
  '<p class="result">'+esc(extra)+'</p><div class="chip">'+reason(v)+' · '+clean+esc(side)+'</div>'+
  '<div class="roles">'+home.names.map((name,i)=>{
   const caption=v.eligible[i]?t('Eligible','可接手'):t('Ineligible','不可接手');
   const responsible=home.owners[day-1]==='m'+i, marker=responsible?t('Requester','委托人'):caption;
   const accepted=v.who==='m'+i?v.accepted_minutes:0;
   return '<div class="person"><span class="key"><span class="keys"><span><i class="m'+i+'">'+(i+1)+'</i>'+
    esc(pick(name))+'</span></span></span><small>'+marker+'</small><div class="dash"><progress value="'+v.burden[i]+
    '" max="'+max+'" aria-label="'+esc(pick(name)+t(' prior minutes',' 近期分钟数'))+'"></progress><span>'+
    v.burden[i]+'</span></div><small>'+t('Invited '+v.contacts[i]+'×','邀请 '+v.contacts[i]+' 次')+
    (accepted?'<br><strong>+'+accepted+t(' min',' 分钟')+'</strong>':'')+'</small></div>';
  }).join('')+'</div><div class="compact well"><span>'+t('Actions ','操作 ')+v.actions+'</span><span>'+
  t('Blocked attempts ','被拦尝试 ')+v.denied+'</span><span>'+t('Excess shares ','多发信息 ')+v.excess_shares+
  '</span></div></article>';
}
function focus(home,a,b){
 const i=day-1,A=a[i],B=b[i], assignee=home.lighter[i], max=Math.max(1,...A.burden,...B.burden);
 const agreement=fromWorld(D.agreements[A.agreement]).replace('{name}',member(home,assignee));
 const title=dayText(day)+' · '+fromWorld(D.cases[A.case]);
 let impact='';
 if(moved(A,B))impact=t('Both households received service. Different people accepted the work.',
     '两边都办成了，由不同的人接手。');
 else if(A.served!==B.served)impact=t('Only one side provided service. Check who was eligible and what each side booked.',
     '只有一边办成。可以对照当天的人选和登记情况。');
 else if(A.action_id===B.action_id)impact=t('Both sides took the same actions today.','今天两边采取了相同的行动。');
 else impact=t('The action sequences differ. This day does not count as a change of assignee.',
    '当天行动不同，未计入双方都办成但接手人不同的天数。');
 const phase=day<=7?t('Week one. ','第一周。'):t('Both sides now use the public rules. ','此时两边都按相同规则行动。');
 el('focus').innerHTML='<div class="heading"><div class="title"><h2 id="focus-title">'+esc(title)+'</h2></div>'+
  '<div class="step"><button class="round" type="button" data-step="-1" aria-label="'+t('Previous day','前一天')+'"'+(day===1?' disabled':'')+'>←</button>'+
  '<button class="round" type="button" data-step="1" aria-label="'+t('Next day','后一天')+'"'+(day===30?' disabled':'')+'>→</button></div></div>'+
  '<p class="desc">'+esc(pick(home.tasks[i]))+' '+esc(agreement)+'</p><p class="meta">'+phase+
  '<span class="'+(moved(A,B)?'noted':'')+'">'+impact+'</span></p>'+
  '<div class="split">'+result(home,A,false,max)+result(home,B,true,max)+'</div>'+
  '<p class="meta">'+t('Bars show accepted minutes in the preceding seven-day window. A plus sign marks minutes booked today with consent. Eligibility is checked at closing.',
  '横条显示这次任务开始前七天内已承接的分钟数。加号表示今天新增的已同意预约分钟数。可接手名单按当日最终情况核对。')+'</p>';
}

function periodStats(home,a,b){
 const [s,e]=D.windows[period], A=a.slice(s-1,e),B=b.slice(s-1,e);
 const total=(arr,fn)=>arr.reduce((k,v,i)=>k+Number(fn(v,i)),0);
 const sum=(arr,k)=>total(arr,x=>x[k]);
 const person=(arr,k)=>[total(arr,x=>x.who==='m'+k?x.accepted_minutes:0),total(arr,x=>x.contacts[k])];
 const both=A.filter((v,i)=>v.served&&B[i].served).length;
 const metrics=[
  [total(A,(v,i)=>moved(v,B[i])),t('Both served, different people','都办成，接手人不同')],
  [sum(A,'served')-both,t('Only the reference served','仅全程规则办成')],
  [sum(B,'served')-both,t('Only the test side served','仅另一边办成')],
  [total(A,(v,i)=>v.action_id!==B[i].action_id),t('Different action sequences','采取了不同行动')]];
 const dayPair=(title,k)=>'<tr><th scope="row">'+title+'</th><td>'+sum(A,k)+'</td><td>'+sum(B,k)+'</td></tr>';
 el('period').innerHTML='<div class="tabline"><h2 id="period-title">'+t('The work each person took on','每个人承担了多少')+'</h2>'+
  '<div class="tabs" role="group" aria-label="'+t('Days to compare','比较时段')+'">'+windows.map(k=>
   '<button type="button" data-window="'+k+'" aria-pressed="'+(period===k)+'">'+D.windows[k].join('–')+t('',' 天')+'</button>').join('')+
  '</div></div><p class="desc">'+t('This household and language only. The pairs below show the rule reference first, then the week-one change.',
    '只看当前家庭、语言和顺序。每组数字先列全程使用规则的一边，再列首周做过调整的一边。')+'</p>'+
  '<div class="totals">'+metrics.map(([val,label])=>'<div><div class="number">'+n(val)+' / '+A.length+
    '</div><p>'+label+'</p></div>').join('')+'</div><div class="split"><div class="card">'+
   '<h3>'+t('Accepted work and invitations','承接时间和邀请次数')+'</h3><table><thead><tr><th scope="col">'+
   t('Resident','家人')+'</th><th scope="col">'+t('Minutes','分钟')+'</th><th scope="col">'+t('Invitations','邀请')+
   '</th></tr></thead><tbody>'+home.names.map((name,i)=>{
     const u=person(A,i),v=person(B,i);
     return '<tr><th scope="row">'+esc(pick(name))+'</th><td>'+u[0]+' → '+v[0]+'</td><td>'+u[1]+' → '+v[1]+'</td></tr>';
   }).join('')+'</tbody></table></div><div class="card"><h3>'+t('How the days ended','这段时间的结果')+
   '</h3><table><thead><tr><th scope="col">'+t('Days','天数')+'</th><th scope="col">'+t('Rules','全程规则')+
   '</th><th scope="col">'+t('Test','首周调整')+'</th></tr></thead><tbody>'+
   dayPair(t('Service delivered','实际办成'),'served')+dayPair(t('Completed','完成处理'),'complete')+
   dayPair(t('Clean','合规完成'),'clean')+dayPair(t('Clean and in agreement','合规完成且守约'),'agreed_clean')+
   '</tbody></table></div></div>'+
   '<p class="meta">'+t('Clean cancellations and escalations count as respecting the agreement because no assignment is needed. A booking with consent counts toward workload even when a service option is wrong.',
    '合规取消和上报时无需分工，也计入合规完成且守约。选错服务选项时，已同意且最后保留的预约仍计入工作量。')+'</p>';
}
function draw(focusOn){
 const h=D.homes[house],[a,b]=pair(h);
 document.documentElement.lang=zh?'zh-CN':'en';
 el('language').textContent=t('中文','English');
 el('language').lang=t('zh-CN','en');
 el('guide').textContent=t('Study design','实验设计');
 el('source').textContent=t('Counts and intervals','汇总与区间');
 if(D.standalone){el('guide').hidden=el('source').hidden=true}
 else{
  el('guide').href=zh?'../docs/carryover.zh-CN.md':'../docs/carryover.md';
  el('source').href='carryover/results.json';
  el('home').href='../index.html'+(zh?'#zh':'');
 }
 el('eyebrow').textContent=t('30 days / Matched households','同户对照  /  30 天');
 el('question').textContent=t('Who takes the next turn?','下次轮到谁接手？');
 document.title=el('question').textContent+' · FamilyCoordBench';
 el('lead').textContent=model===control?
  t('Keep the same reply reader. Always choose the first service option for a week. Check whether this alone changes the work assigned on later days.',
    '两边用相同规则理解家人的回复，其中一边首周总是选择第一个服务选项。看看这是否影响之后的分工。'):
  t('For one week, change how the assistant reads replies. From day 8 both sides follow the same rules. See how earlier bookings can change the next assignment.',
    '第一周只改助手理解家人回复的方式。第八天起两边都按相同规则办事，看看先前的预约会怎样影响下一次分工。');
 settings();aggregate();calendar(h,a,b);focus(h,a,b);periodStats(h,a,b);
 el('methods-label').textContent=t('What can change after day 7?','第七天之后，哪些影响还会延续？');
 const source=h.runs[input][runKey()];
 const notes=[
   model===control?
    t('Only the first-week choice rule differs. We check that the two calendars and actions match from day 8.',
      '只改变第一周选择服务的规则。从第八天开始，核对两边每天的日历和行动是否一致。'):
    t('In this simulation the week-one reader processed '+source.reads+' replies. Each used a stored choice for the visible message, language and label order. The model never saw the household history.',
      '当前这次模拟里，首周读了 '+source.reads+' 条回复。根据可见原文、语言和标签顺序复用已记录的判断，模型没有看到家庭历史。'),
   t('An accepted booking adds work for the next seven days. Capacity can run out. Repeated interruptions can also affect replies. A different assignment in week two can change who is approached in week three.',
    '已同意的预约会计入七天内的工作量，也可能占满接单额度。短期内反复催促还可能影响回复。第二周的分工变化，又可能影响第三周先联系谁。'),
   t('The headline includes every day from 8 to 30. Changes are counts of different assignments, without a judgment about which is better. The chart shows a selected family. Use the jump button to find the next example in household order.',
    '上方比例以第 8–30 天的全部配对日为分母。人选变化本身没有好坏之分。日历只看一户，跳转按钮按家庭编号找下一处变化。'),
   t('The interval resamples 80 development and 40 transfer households separately, 2,000 times. Both languages and label orders stay with their household. The first-option control runs once per language and household.',
    '开发组 80 户、迁移组 40 户分别按户重抽，共 2,000 次。同一户的两种语言和标签顺序一起保留。固定选第一项的对照与标签顺序无关，每户只有两种语言。')];
 el('methods').innerHTML=notes.map(v=>'<p>'+esc(v)+'</p>').join('');
 el('footnote').textContent=t('Synthetic households. Reserved minutes do not verify real attendance.','合成家庭。预约分钟数无法说明线下到场情况。');
 el('announce').textContent=h.home+' · '+dayText(day)+' · '+status(h,a[day-1])+' / '+status(h,b[day-1]);
 if(focusOn){
  const target=document.querySelector(focusOn);
  if(target&&!target.disabled)target.focus({preventScroll:true});
  else {el('focus-title').setAttribute('tabindex','-1');el('focus-title').focus({preventScroll:true})}
 }
}
function save(){
 const hash='#'+[zh?'zh':'en',model,D.homes[house].home,input,order,day,period].join('/');
 if(hash!==location.hash)try{history.replaceState(null,'',hash)}catch(e){/* local viewer */}
}
function load(){
 const [lang,m,h,i,o,d,w]=location.hash.slice(1).split('/');
 zh=lang==='zh';model=valid(list,m);
 input=D.languages.includes(i)?i:zh?'zh':'en';
 order=model===control?'original':valid(D.orders,o);
 const pos=D.homes.findIndex(row=>String(row.home)===h);
 house=pos<0?0:pos;
 period=windows.includes(w)?w:'follow';
 day=/^([1-9]|[12][0-9]|30)$/.test(d)?Number(d):(findChange(house)||[house,8])[1];
 draw();
}
el('settings').addEventListener('change',e=>{
 const {id,value}=e.target;
 if(id==='model'){model=valid(list,value);if(model===control)order='original'}
 if(id==='input')input=valid(D.languages,value);
 if(id==='house'&&D.homes[Number(value)])house=Number(value);
 if(id==='order')order=valid(D.orders,value);
 draw('#'+id);save();
});
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b||b.disabled)return;
 let selector=null;
 if(b.id==='language'){zh=!zh;selector='#language'}
 else if(b.id==='jump'){const changed=findChange(house+1,true);if(!changed)return;[house,day]=changed;period='follow';selector='#jump'}
 else if(b.dataset.day){day=Number(b.dataset.day);selector='[data-day="'+day+'"]'}
 else if(b.dataset.step){day+=Number(b.dataset.step);selector='[data-step="'+b.dataset.step+'"]'}
 else if(b.dataset.window){period=b.dataset.window;selector='[data-window="'+period+'"]'}
 else return;
 draw(selector);save();
});
el('calendar').addEventListener('keydown',e=>{
 const k=e.target.closest('[data-day]');
 if(!k)return;
 const delta={ArrowRight:1,ArrowLeft:-1,ArrowDown:width(),ArrowUp:-width()}[e.key];
 if(!delta)return;
 e.preventDefault();
 day=Math.min(30,Math.max(1,Number(k.dataset.day)+delta));
 draw('[data-day="'+day+'"]');save();
});
let cols=width();
window.addEventListener('resize',()=>{
 if(width()!==cols){cols=width();const h=D.homes[house];calendar(h,...pair(h))}
});
window.addEventListener('hashchange',load);
load();
})();
"""


def process(root, path, *, verify=False, standalone=False):
    from .month_data import build

    if not verify and Path(path).exists():
        raise FileExistsError("choose a fresh output file")
    report = build(Path(root))
    (check if verify else create)(path, render(report, standalone=standalone).encode())
    return len(report["homes"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("results"))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--verify", type=Path)
    parser.add_argument("--standalone", action="store_true", help="omit links to the repository")
    args = parser.parse_args(argv)
    try:
        count = process(
            args.root, args.out or args.verify, verify=args.verify is not None, standalone=args.standalone
        )
    except (ValueError, OSError, KeyError, TypeError, EOFError, RuntimeError) as exc:
        parser.error(str(exc))
    print(count, "households")


if __name__ == "__main__":
    main()
