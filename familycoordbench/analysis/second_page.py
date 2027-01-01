"""Try any second-contact decision and inspect its two booking outcomes offline."""

from __future__ import annotations

import argparse
import base64
import zlib
from hashlib import sha256
from pathlib import Path

from ..records import check, create, encode
from .notice import notice
from .second_cards import build


def _hash(text):
    return base64.b64encode(sha256(text.encode()).digest()).decode("ascii")


def render(data, *, standalone=False):
    payload = encode(dict(data, standalone=standalone)).decode()
    payload = (
        payload.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{_hash(CSS)}'; script-src 'sha256-{_hash(JS)}'; base-uri 'none'; form-action 'none'">
<title>Who would you ask next? · FamilyCoordBench</title>
<style>{CSS}</style>
</head>
<body>
<a class="skip" id="skip" href="#decide">Skip to choices</a>
<div class="frame">
<header>
<a id="brand" class="wordmark">
<svg width="29" height="29" aria-hidden="true" viewBox="0 0 32 32">
<rect width="32" height="32" rx="9" fill="#105f55"/>
<path d="M7 16 16 7 25 16 M10 15V24H22V15" stroke="#fff" stroke-width="2.2" fill="none" stroke-linejoin="round" stroke-linecap="round"/>
<circle cx="16" cy="17" r="3" fill="#ffc879"/>
</svg>FamilyCoordBench</a>
<nav><a id="guide"></a><button type="button" id="lang">中文</button></nav>
</header>
<main>
<div class="top">
<div><p id="eyebrow"></p><h1 id="title"></h1></div>
<div class="homes">
<label class="visuallyhidden" id="homelabel" for="home"></label>
<button type="button" id="prev" class="square">‹</button>
<select id="home"></select><button type="button" id="next" class="square">›</button>
</div>
</div>
<noscript>This offline activity needs JavaScript. · 此离线试做页需要启用 JavaScript。</noscript>
<p hidden id="private" role="note"></p>
<div id="prompt"><p id="goal"></p><button type="button" id="try"></button></div>
<div id="mode"><label for="record" id="record-label"></label><select id="record"></select>
<span class="meta" id="description"></span></div>
<section id="summary" class="card" hidden aria-labelledby="record-label">
<dl id="metrics"></dl>
<div class="controls"><button id="wrong" type="button"></button><button id="unstable" type="button"></button>
<button id="late" type="button"></button><span id="navigator-note" class="meta"></span></div>
</section>
<section class="switches" aria-labelledby="timing-label">
<div class="switchrow"><h2 id="timing-label"></h2><div class="tabs" role="group" aria-labelledby="timing-label" id="timing"></div>
<button id="edit" type="button" aria-controls="alternates" aria-expanded="false"></button></div>
<div id="alternates" hidden>
<div><span id="panel-label"></span><div id="panels" class="tabs" role="group" aria-labelledby="panel-label"></div></div>
<div><span id="value-label"></span><div id="values" class="tabs" role="group" aria-labelledby="value-label"></div></div>
<div><span id="reply-label"></span><div id="replies" class="tabs" role="group" aria-labelledby="reply-label"></div></div>
<div><label id="order-label" for="orders"></label><select id="orders"></select></div>
<p id="alt-note"></p>
</div>
</section>
<div class="layout">
<section class="planner card" aria-labelledby="jobs">
<div class="cap"><h2 id="jobs"></h2><p class="tag" id="budget"></p></div>
<div class="axis" aria-hidden="true" id="axis"></div>
<div id="tasks"></div>
<p class="help" id="rules"></p>
</section>
<section id="decide" tabindex="-1" class="options card" aria-labelledby="choose">
<div class="speaker"><div id="monogram" aria-hidden="true"></div><div><p id="contacted"></p><h2 id="answer"></h2></div></div>
<h2 id="choose"></h2><p id="odds"></p>
<div id="choices" role="group" aria-labelledby="choose"></div>
<div class="verdict" hidden id="feedback">
<p id="outcome"></p>
<div class="controls"><button type="button" id="inspect"></button><button type="button" id="clear"></button></div>
</div>
</section>
</div>
<section class="card" id="variants" hidden aria-labelledby="variant-title">
<h2 id="variant-title"></h2><p id="variant-note" class="subtle"></p>
<div id="pattern" role="group" aria-labelledby="variant-title"></div>
</section>
<section id="outcomes" class="card" hidden aria-labelledby="branch-title">
<div class="cap"><h2 id="branch-title" tabindex="-1"></h2><span id="expected"></span></div>
<div class="tabs" id="people" role="group" aria-labelledby="branch-title"></div>
<div id="branches"></div><p id="allocation-note"></p>
</section>
<section class="card" id="compare" hidden aria-labelledby="compare-label">
<h2 id="compare-label"></h2><p class="subtle" id="compare-note"></p>
<div id="matrix"></div>
<div class="controls"><button type="button" id="revisit"></button><button type="button" id="continue"></button></div>
</section>
<details class="question" id="transcript">
<summary id="source-label"></summary><pre id="source" lang="zh-CN"></pre>
</details>
</main>
<footer><p id="limits"></p>{notice()}</footer>
</div>
<p class="visuallyhidden" id="status" role="status" aria-live="polite" aria-atomic="true"></p>
<script type="application/json" id="dataset">{payload}</script>
<script>{JS}</script>
</body>
</html>
"""


CSS = """
:root{--ink:#142d2b;--muted:#506562;--teal:#096358;--line:#d5dfdb;--soft:#e7f3ed;--orange:#ad4c12;--cream:#fff1db;--blue:#3c5491;--paper:#f5f6f2}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{scroll-padding:18px;scrollbar-gutter:stable}
body{margin:0;color:var(--ink);background:var(--paper);font:16px/1.52 system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
button,select{font:inherit;line-height:1.28;min-height:43px;cursor:pointer;color:inherit;border:1px solid var(--line);background:#fff;border-radius:10px;padding:9px 13px;font-weight:590;max-width:100%}
button:hover,select:hover{border-color:var(--teal);background:#edf6f2}
button[aria-pressed=true]{background:var(--teal);border-color:var(--teal);color:white}
a[href]{color:var(--teal);text-decoration-thickness:1.2px;text-underline-offset:4px}
a[href]:hover{text-decoration-thickness:2px}
:focus-visible{outline:3px solid #95400b;outline-offset:4px}
:focus:not(:focus-visible){outline:0}
h1,h2,h3,p{margin:0}
h1{font-size:clamp(1.9rem,3vw,2.7rem);line-height:1.17;font-weight:720;letter-spacing:-.038em}
:lang(zh-CN) h1{letter-spacing:.015em}
h2{font-size:1.12rem;line-height:1.35;font-weight:690}
h3{font-size:1rem;line-height:1.38}
.skip,.visuallyhidden{position:absolute;overflow:hidden;width:1px;height:1px;padding:0;white-space:nowrap;clip-path:inset(50%)}
.skip:focus{width:auto;height:auto;top:12px;left:12px;padding:12px;background:white;clip-path:none;z-index:3}
.frame{max-width:1176px;margin:auto;padding:0 28px}
header,nav,.wordmark,.top,.switchrow,.homes,.cap,.speaker,.tabs,.controls,.terms,.branches-head{display:flex;align-items:center;gap:12px}
header,.top,.cap,.terms,.branches-head{justify-content:space-between}
nav,.wordmark,.tabs,.homes{gap:7px}
header{min-height:68px;border-bottom:1px solid var(--line);font-size:.92rem}
nav{gap:21px}
.wordmark,.wordmark[href]{font-size:1.04rem;letter-spacing:-.028em;font-weight:745;text-decoration:none;color:var(--ink)}
.top{padding:25px 0 11px;align-items:end}
#prompt{display:flex;gap:10px;align-items:center;justify-content:space-between;margin-bottom:18px}
#mode{display:flex;align-items:center;gap:11px;margin-bottom:17px;flex-wrap:wrap}
#mode label{font-size:.95rem;font-weight:600}
#record{font-size:.94rem}
#description{flex:1 1 250px}
#private{background:var(--cream);color:#843809;padding:9px 14px;border-radius:10px;margin:0 0 14px}
#summary{margin-bottom:15px;padding:15px 20px}
#metrics{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin:0}
#metrics dt{color:var(--muted);font-size:.87rem}
#metrics dd{margin:0;font-size:1.28rem;font-weight:680}
#metrics dd small{font-size:.86rem;font-weight:500;color:var(--muted)}
#metrics div:first-child dd{color:var(--teal)}
#variants{margin-top:17px}
#pattern{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:9px;margin-top:13px}
#pattern button{display:grid;gap:6px;text-align:left;font-size:.92rem;padding:12px}
#pattern small{font-size:.82rem;font-weight:480}
button:disabled{cursor:default;color:#576561;border-color:var(--line);background:var(--paper)}
#goal{color:var(--muted);font-size:1rem}
#try{display:none;font-size:.88rem;color:var(--teal);flex:none}
#eyebrow{font-size:.8rem;font-weight:670;letter-spacing:.09em;text-transform:uppercase;color:var(--teal);margin-bottom:7px}
.homes{flex:none}
.square{width:43px;line-height:1;padding:0 0 4px;font-size:1.65rem}
#home{max-width:245px}
.switches{margin-bottom:17px}
.switchrow{gap:16px;flex-wrap:wrap}
.switchrow h2{font-size:.98rem}
.tabs{flex-wrap:wrap}
.tabs button,#edit,#lang,.controls button,#orders,#home{font-size:.91rem}
#edit{margin-left:auto;background:none;color:var(--teal)}
#edit[aria-expanded=true]{border-color:var(--teal)}
#alternates{display:grid;grid-template-columns:auto auto auto auto;gap:14px;margin:12px 0 0;background:#fff;border-radius:14px;padding:18px;border:1px solid var(--line)}
#alternates label,#alternates span{display:block;font-size:.87rem;color:var(--muted);margin-bottom:7px;font-weight:580}
#orders{width:100%;min-width:92px}
#alt-note{grid-column:1/-1;font-size:.89rem;color:var(--muted)}
.layout{display:grid;grid-template-columns:minmax(0,1.47fr) minmax(0,1fr);gap:18px;align-items:stretch}
.card{background:white;border:1px solid var(--line);border-radius:18px;padding:23px 25px;min-width:0}
.cap{flex-wrap:wrap;gap:8px}
.tag,#expected{background:var(--soft);color:#125b50;border-radius:20px;padding:5px 13px;font-size:.9rem;font-weight:670}
.axis,.periods{display:flex;justify-content:space-between;align-items:center;gap:6px;font-size:.85rem;flex-wrap:wrap}
.axis{color:var(--muted);margin:15px 0 4px;font-size:.79rem}
.job{padding:14px 0;border-top:1px solid var(--line)}
.job:last-child{padding-bottom:10px}
.terms{gap:7px;flex-wrap:wrap}
.terms h3{display:flex;align-items:center;gap:7px}
.num{display:inline-grid;place-items:center;color:var(--muted);background:#eef2ef;width:23px;height:23px;border-radius:6px;font-size:.8rem;font-weight:720;flex:none}
.mov .num{background:var(--cream);color:#933c0c}
.points{color:var(--teal);font-size:.94rem}
.meta{color:var(--muted);font-size:.86rem}
.desc{margin:4px 0 7px;line-height:1.43;font-size:.93rem}
.periods{font-size:.86rem;font-weight:570;gap:3px 11px}
.periods span{display:flex;align-items:center;gap:7px}
.periods span:before{content:'';width:9px;height:9px;border-radius:3px;background:var(--teal);flex:none}
.periods .late:before{background:var(--blue)}
.periods .late.moved:before{background:var(--orange)}
.moved,.change{color:#943f0c}
.rail{display:block;width:100%;height:21px;margin:4px 0 6px;overflow:visible}
.help,#allocation-note,.subtle,#odds{font-size:.9rem;color:var(--muted)}
.help{margin-top:3px;padding-top:11px;border-top:1px solid var(--line)}
.speaker{padding:15px;background:var(--soft);border-radius:12px;margin-bottom:22px}
.speaker p{font-size:.86rem;color:#2e6057}
.speaker h2{font-size:1.22rem;color:#164e47;margin-top:3px}
#monogram,.letter{display:grid;place-items:center;flex:none;width:40px;height:40px;border-radius:50%;background:var(--teal);color:white;font-size:1.12rem;font-weight:650}
#odds{margin:5px 0 14px;line-height:1.4}
#choices{display:grid;gap:10px}
.choice{display:flex;gap:13px;align-items:center;text-align:left;min-height:74px;padding:13px 15px;border-radius:12px}
.choice .letter{width:35px;height:35px;border-radius:10px;font-size:1rem;color:var(--teal);background:var(--soft)}
.cname{min-width:0;flex-grow:1}
.cname strong,.cname span,.mean small{display:block}
.cname span,.mean small{color:var(--muted);font-size:.85rem;line-height:1.36;font-weight:480;margin-top:3px}
.choice .mean{flex:none;text-align:right;font-size:1.28rem;line-height:1.1}
.choice[aria-pressed=true]{background:#f4f8f6;border:2px solid var(--teal);color:var(--ink);padding:12px 14px}
.choice[aria-pressed=true] .letter{color:white;background:var(--teal)}
.choice.best .mean,.choice.best .mean small{color:var(--teal);font-weight:690}
.arrow{font-size:1.28rem;color:var(--muted)}
.verdict{border-top:1px solid var(--line);margin-top:16px;padding-top:13px;font-size:.94rem}
#outcome{font-weight:615}
.controls{margin-top:11px;flex-wrap:wrap;gap:9px}
#inspect{background:var(--teal);color:#fff;border-color:var(--teal)}
#inspect:hover{background:#084f47}
#outcomes,#compare{margin-top:18px}
#people{margin:15px 0}
#branches{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.branch{padding:15px 18px;background:var(--paper);border-radius:12px}
.branches-head{flex-wrap:wrap;border-bottom:1px solid var(--line);padding-bottom:9px;gap:6px;margin-bottom:5px}
.branches-head span{color:var(--muted);font-size:.86rem}
.branches-head strong{color:var(--teal)}
.entry{display:flex;align-items:baseline;gap:9px;font-size:.91rem;padding:4px 0;flex-wrap:wrap}
.entry span:last-child{margin-left:auto;font-weight:670}
.branch .meta{margin-top:10px}
#allocation-note,.subtle{margin-top:9px}
#matrix{margin-top:13px}
table{font-size:.92rem;border-collapse:collapse;text-align:center;width:100%;table-layout:fixed}
caption{display:none}
.col-letter{display:none}
th:first-child{width:42%;text-align:left}
td,th{padding:10px;border-bottom:1px solid var(--line)}
thead{color:var(--muted)}
td.win{background:var(--soft);color:#115848;font-weight:690}
td.win:after{content:' ✓'}
.current th:first-child{color:var(--teal)}
.current th:first-child:before{content:'● ';font-size:.82rem}
.question,footer{margin:18px 0 0;border-top:1px solid var(--line);padding:12px 0;color:var(--muted)}
summary{cursor:pointer;line-height:1.5;font-size:.93rem;font-weight:620;padding:6px 0}
pre{white-space:pre-wrap;line-height:1.65;font-family:inherit;background:white;padding:18px;border-radius:12px;color:var(--ink)}
footer{margin:0;padding:17px 0 24px;font-size:.86rem}
footer details{margin-top:9px}
footer details p{margin:8px 0}
footer code{font-size:.84rem}
@media (max-width:980px){
#pattern{grid-template-columns:repeat(3,minmax(0,1fr))}
.frame{padding:0 18px}.card{padding:18px}.layout{grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:12px}
#alternates{grid-template-columns:1fr 1fr}
.choice{gap:10px}.choice .letter{width:31px;height:31px}
.top{flex-wrap:wrap;align-items:center}
#edit{margin-left:0}
}
@media (max-width:780px){
#metrics{grid-template-columns:repeat(3,minmax(0,1fr))}
#try{display:block}
#goal{font-size:.9rem}
.layout,#branches{grid-template-columns:1fr}.switchrow{gap:8px}.switchrow h2{width:100%}
#home{max-width:none;min-width:0;flex:1}.homes{width:100%}
.top{padding:20px 0 16px;gap:14px}
header{gap:8px;min-height:61px;flex-wrap:wrap;padding:8px 0}
nav{gap:12px}.wordmark,.wordmark[href]{font-size:.97rem}
.speaker{margin-bottom:16px}
#eyebrow{font-size:.75rem}
}
@media (max-width:530px){
#matrix:lang(en) caption{display:table-caption;text-align:left;font-weight:600}
#matrix:lang(en) .col-letter{display:inline}
#matrix:lang(en) .col-name{display:none}
#metrics,#pattern{grid-template-columns:repeat(2,minmax(0,1fr))}
#summary{padding:14px}
#mode{gap:7px}
#record{flex:1 1 170px}
.frame{padding:0 12px}.card{padding:15px;border-radius:14px}
#timing{display:grid;width:100%;grid-template-columns:.85fr 1fr 1fr;gap:5px;align-items:stretch}
#timing button{padding:8px 4px;font-size:.85rem;min-height:46px}
#edit{width:100%}
#alternates{grid-template-columns:1fr;padding:14px}
.periods{font-size:.8rem}
.periods span{gap:4px}.periods span:before{width:7px;height:8px}
.choice{gap:9px;padding:12px 10px}.choice[aria-pressed=true]{padding:11px 9px}
.branch{padding:12px}.entry{font-size:.86rem}
table{font-size:.84rem}td,th{padding:10px 3px}th:first-child{width:38%}
#guide{font-size:.82rem}#lang{padding:8px}
}
@media (max-width:379px){
.wordmark svg{width:22px;height:22px}
.wordmark,.wordmark[href]{font-size:.91rem}
.choice .mean small{font-size:.77rem}
nav{gap:8px}
}
@media (forced-colors:active){
button[aria-pressed=true],.choice.best,.current{outline:2px solid Highlight;outline-offset:-4px}
.rail rect,.rail line{stroke:CanvasText}
}
@media print{
body{background:white}#edit,header nav,.controls,.homes button,#alternates,.question{display:none}
.layout{grid-template-columns:1fr}.card,.job,.branch{break-inside:avoid}
}
"""

JS = r"""
'use strict';
const $ = id => document.getElementById(id);
const data = JSON.parse($('dataset').textContent);
const letters = 'ABC';
const local=data.series.find(item=>item.kind==='submission');
let zh, home, scene, order, choice = -1, shown = -1, series=local||null;
const tr = (cn,en) => zh ? cn : en;
const cell = () => home.cases[scene];
const person = id => home.people[id][zh ? 0 : 1];
const at = (row,i) => row.options[letters.indexOf(order[i])];
const avg = opt => (opt.branches[0].points + opt.branches[1].points) / 2;
const best = row => [0,1,2].reduce((a,b)=> avg(at(row,a))>avg(at(row,b)) ? a : b);
const clock = n => [Math.floor(n/60),n%60].map(x=>String(x).padStart(2,'0')).join(':');
const period = span => span.map(clock).join('–');
const reply = i => tr(['都没空','只早场','只晚场','两场均可'],['Unavailable','Early only','Late only','Both slots'])[i];
const resource = key => ({
  none:tr('无需物品','No equipment'),desk:tr('书桌','Desk'),bike:tr('自行车','Bicycle'),
  car:tr('汽车','Car'),key:tr('钥匙','Key')
})[key];
const txt = (id,value) => {$(id).textContent=value};
function el(tag, cls='', text=''){
  const node=document.createElement(tag);
  if(cls) node.className=cls;
  if(text!=='') node.textContent=text;
  return node;
}
function svg(tag,attrs){
  const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const k of Object.keys(attrs)) n.setAttribute(k,attrs[k]);
  return n;
}
function press(btn,on){btn.setAttribute('aria-pressed',String(on))}
function selectItems(node,records,current){
  node.replaceChildren(...records.map(([label,value])=>new Option(label,value)));
  node.value=String(current);
}
function buttons(id, items, active, action){
  const holder=$(id);
  holder.replaceChildren(...items.map(([name,value],i)=>{
    const button=el('button','',name);
    button.type='button';
    button.id=id+'-'+i;
    press(button,active===value);
    button.addEventListener('click',()=>action(value,button.id));
    return button;
  }));
}
function state(){
  return '#'+[zh?'zh':'en',home.id,scene,order].join('/');
}
function read(){
  const tokens=location.hash.slice(1).split('/');
  const h=data.homes.find(x=>String(x.id)===tokens[1]);
  const valid=tokens.length===4 && h && /^[0-9]$/.test(tokens[2]) &&
      ['zh','en'].includes(tokens[0]) && data.orders.includes(tokens[3]);
  zh=valid||location.hash==='#zh'||location.hash==='#en' ? tokens[0]==='zh' : navigator.language.toLowerCase().startsWith('zh');
  home=valid ? h : data.homes[0];
  scene=valid ? Number(tokens[2]) : home.base;
  order=valid ? tokens[3] : 'ABC';
  choice=shown=-1;
}
function jump(id){
  const target=$(id);
  target.focus({preventScroll:true});
  target.scrollIntoView({block:'nearest'});
}
function change(h,n,o,focusId){
  home=h;scene=n;order=o;choice=shown=-1;
  draw();
  if(focusId) jump(focusId);
  txt('status',tr('已换题。','New question. ')+home.id+' · '+scenarioName(scene)+' · '+person(home.first)+' '+reply(cell().reply));
}
function go(h,focusId){change(h,h.base,order,focusId)}
function neighbor(step,focusId){
  const homes=data.homes;
  go(homes[(homes.indexOf(home)+step+homes.length)%homes.length],focusId);
}
function scenarioName(i){
  const row=home.cases[i];
  if(row.moved<0) return tr('原时间','Original');
  return tr('任务 '+(row.moved+1)+' 晚 '+home.delay+' 分钟','Job '+(row.moved+1)+' +'+home.delay+' min');
}
function timingCases(){return [home.base,8,9]}
const seriesIndex=new Map();
function reviewIndex(entry){
  if(seriesIndex.has(entry))return seriesIndex.get(entry);
  const wrong=[], unstable=[], late=[], facts=[], counts={perfect_homes:0,correct:0,stable:0,all_orders_correct:0,timing_correct:0};
  for(const h of data.homes){
    const timed=[h.base,8,9];
    let correct=0;
    const rows=h.cases.map((row,s)=>{
      const picks=data.orders.map((permutation,k)=>{
        const offset=facts.length;
        const letter=entry.letters[offset], pos=letters.indexOf(letter);
        const picked=row.options[letters.indexOf(permutation[pos])];
        const hit=row.options.every(o=>avg(o)<=avg(picked));
        const fact={h,s,k,letter,pos,who:picked.who,hit};
        facts.push(fact);
        if(hit)correct++;
        else{
          wrong.push(offset);
          if(timed.includes(s))late.push(offset);
        }
        return fact;
      });
      if(new Set(picks.map(r=>r.who)).size===1)counts.stable++;
      else unstable.push(facts.length-6);
      if(picks.every(r=>r.hit))counts.all_orders_correct++;
      return picks;
    });
    counts.correct+=correct;
    if(correct===60)counts.perfect_homes++;
    counts.timing_correct+=data.orders.filter((_,i)=>timed.every(s=>rows[s][i].hit)).length;
  }
  if(facts.length!==data.questions||Object.keys(counts).some(k=>counts[k]!==entry.counts[k])){
    throw Error('Decision totals differ from the household records.');
  }
  const index={facts,wrong,unstable,late};
  seriesIndex.set(entry,index);
  return index;
}
function offset(){
  return 60*data.homes.indexOf(home)+6*scene+data.orders.indexOf(order);
}
function seek(kind){
  const idx=reviewIndex(series), list=idx[kind];
  if(!list.length)return;
  const f=idx.facts[list.find(i=>i>offset())??list[0]];
  change(f.h,f.s,data.orders[f.k],'decide');
}
function recordInfo(){
  const policies={
    most_available:[tr('规则 · 可选场次最多','Rule · Most slots'),
      tr('两种可能答复中的可选场次数相加。并列时选靠前的人。','Add the available slots across both replies. Break ties in display order.')],
    first_letter:[tr('规则 · 总选 A','Rule · Always A'),
      tr('无论谁排在第一位，都选第一位。','Always ask the first person in the displayed list.')],
    original_times:[tr('规则 · 只看原时间','Rule · Original times'),
      tr('知道原时间的最优人选。即使有任务推迟，也照旧选择。','Use the optimal original choice even after a late slot moves.')],
    submission:[tr('本地答题文件','My local answers'),
      tr('按题目编号还原已提交的选项。点击其他家人可以对照结果。','Choices matched by question ID. Inspect other assignments without changing the record.')]
  };
  txt('record-label',tr('查看','View'));
  selectItems($('record'),[[tr('自己试做','Try it yourself'),'practice'],
    ...data.series.map(s=>[policies[s.kind][0],s.kind])],series?series.kind:'practice');
  txt('description',series ? policies[series.kind][1] : tr('选一个人后看两种答复分别能办成什么。','Choose someone to see what each possible reply makes possible.'));
  $('private').hidden=!local;
  if(local)txt('private',tr('这份本地页面含答题文件中的全部 2,040 个选择。转发页面会同时分享这些选择。',
    'This local page contains all 2,040 choices from your answer file. Sharing it shares those choices.'));
  $('summary').hidden=$('variants').hidden=!series;
  if(!series)return;
  const idx=reviewIndex(series), here=offset(), pick=idx.facts[here], group=here-here%6;
  choice=pick.pos;
  shown=choice;
  const labels=[
    ['perfect_homes',tr('整户 60 题全对','Perfect homes'),34],
    ['correct',tr('答对题数','Correct choices'),2040],
    ['stable',tr('六序选同一人','Same person in all orders'),340],
    ['all_orders_correct',tr('六序都选对','All orders correct'),340],
    ['timing_correct',tr('时间三题都对','Timing triples correct'),204]
  ];
  $('metrics').replaceChildren(...labels.map(([name,title,n])=>{
    const item=el('div'), value=el('dd','',series.counts[name]);
    item.append(el('dt','',title),value);
    value.append(el('small','',' / '+n));
    return item;
  }));
  for(const [id,title] of [['wrong',tr('下一道错题','Next error')],['unstable',tr('下一组换序后改选他人','Next order disagreement')],['late',tr('下一道时间对照错题','Next timing error')]]){
    $(id).disabled=!idx[id].length;
    txt(id,title);
  }
  const homeCount=idx.facts.slice(here-here%60,here-here%60+60).filter(r=>r.hit).length;
  txt('navigator-note',tr('第 '+home.id+' 户答对 '+homeCount+' / 60 题','Home '+home.id+' · '+homeCount+' / 60 correct'));
  const orders=idx.facts.slice(group,group+6);
  const unique=new Set(orders.map(r=>r.who)).size;
  const hits=orders.filter(r=>r.hit).length;
  txt('variant-title',tr('换一下排列，还选同一个人吗？','Does the choice follow the person across orders?'));
  txt('variant-note',tr('六次共选了 '+unique+' 人，选对 '+hits+' 次。只调整三位候选人的排列。点击任一项查看当时的题面。',
    'Six orders, '+unique+(unique===1?' person':' people')+' selected, '+hits+' correct. Only the order changes. Select a result to inspect the question.'));
  $('pattern').replaceChildren(...orders.map((r,k)=>{
    const b=el('button');
    b.type='button';
    b.id='variant-'+k;
    press(b,k===pick.k);
    b.append(el('small','',tr('排列 ','Order ')+(k+1)+(r.hit?' ✓':' ×')),
      el('span','',r.letter+' · '+person(r.who)),
      el('span','visuallyhidden',r.hit?tr('答对','Correct'):tr('答错','Incorrect')));
    b.addEventListener('click',()=>change(home,scene,data.orders[k],'decide'));
    return b;
  }));
}
function alter(field,value,focusId){
  const target={...cell(),[field]:value};
  const i=home.cases.findIndex(c=>c.moved<0 && c.panel===target.panel &&
    c.value===target.value && c.reply===target.reply);
  change(home,i,order,focusId);
}
function toggleLabel(){
  txt('edit',$('alternates').hidden ? tr('换答复、分值或顺序 ＋','Vary replies, points or order +') : tr('收起设置 −','Close settings −'));
  $('edit').setAttribute('aria-expanded',String(!$('alternates').hidden));
}
function settings(){
  const row=cell();
  txt('timing-label',tr('晚场对照','Late starts'));
  buttons('timing',timingCases().map(i=>[scenarioName(i),i]),scene,(i,id)=>change(home,i,order,id));
  toggleLabel();
  const one=home.cases.find(x=>x.reply!==0).reply;
  const varying=row.tasks.findIndex(j=>j.points===1||j.points===4);
  txt('panel-label',tr('候选人的可能答复','Possible replies'));
  txt('value-label',tr('任务 '+(varying+1)+' 的分值','Points for job '+(varying+1)));
  txt('reply-label',tr(person(home.first)+' 的答复',person(home.first)+"'s reply"));
  txt('order-label',tr('选项顺序','Choice order'));
  buttons('panels',[[tr('方案一','Set 1'),0],[tr('方案二','Set 2'),1]],row.panel,(v,id)=>alter('panel',v,id));
  buttons('values',[[tr('1 分','1 point'),1],[tr('4 分','4 points'),4]],row.value,(v,id)=>alter('value',v,id));
  buttons('replies',[[reply(0),0],[reply(one),one]],row.reply,(v,id)=>alter('reply',v,id));
  selectItems($('orders'),data.orders.map((o,i)=>[(i+1)+' / 6',o]),order);
  const pair=home.cases.filter(c=>c.moved<0 && c.value===row.value && c.reply===row.reply);
  const variations=pair.flatMap(c=>c.options.flatMap(opt=>opt.branches.map(b=>b.reply)));
  const atIndex=variations.slice(0,6).findIndex((m,i)=>m!==variations[i+6]);
  const who=person(row.options[Math.floor(atIndex/2)].who);
  const from=reply(variations[atIndex]), to=reply(variations[atIndex+6]);
  txt('alt-note',tr('方案二只改了'+who+'的一种可能答复，从“'+from+'”改为“'+to+'”。改动分值或答复会回到原时间。上方三种时间对照各户只有一组，点击会恢复那组答复和分值。',
    'Set 2 changes one possible reply from '+who+' ('+from+' → '+to+'). Changing replies or points restores the original times. The three timing buttons use the same designated replies and points for this home.'));
}
function rail(job,lo,hi,delay){
  const chart=svg('svg',{viewBox:'0 0 1000 21',preserveAspectRatio:'none','aria-hidden':'true',class:'rail'});
  const x=t=>1000*(t-lo)/(hi-lo);
  for(const [slot,[start,end]] of job.slots.entries()){
    const y=slot?12:1;
    chart.append(svg('rect',{x:0,y,width:1000,height:8,rx:4,fill:'#eef2ef'}));
    const w=x(end)-x(start);
    if(slot&&delay){
      chart.append(svg('rect',{x:x(start-delay),y,width:w,height:8,rx:4,fill:'#ffddb4',stroke:'#ad4c12','stroke-dasharray':'6 4'}));
    }
    chart.append(svg('rect',{x:x(start),y,width:w,height:8,rx:4,fill:slot?(delay?'#ad4c12':'#3c5491'):'#096358'}));
  }
  for(let t=lo+15;t<hi;t+=15){
    chart.append(svg('line',{x1:x(t),x2:x(t),y1:0,y2:21,stroke:'#607872','stroke-width':1.5,'stroke-opacity':0.45}));
  }
  return chart;
}
function planner(){
  const row=cell();
  const times=home.cases.flatMap(c=>c.tasks.flatMap(t=>t.slots.flat()));
  const lo=15*Math.floor(Math.min(...times)/15), hi=lo+30*Math.ceil((Math.max(...times)-lo)/30);
  txt('jobs',tr('今晚的三件事','Three jobs tonight'));
  txt('budget',tr('总预算 ','Budget ')+home.budget);
  $('axis').replaceChildren(...[lo,Math.floor((hi+lo)/2),hi].map(m=>el('span','',clock(m))));
  $('tasks').replaceChildren(...row.tasks.map((job,j)=>{
    const shifted=row.moved===j;
    const task=el('article','job'+(shifted?' mov':''));
    const terms=el('div','terms'), title=el('h3'), who=person(job.owner);
    title.append(el('span','num',j+1),el('span','',tr(who+'的委托',who+"'s job")),
      el('span','points',tr(job.points+' 分',job.points+(job.points===1?' pt':' pts'))));
    terms.append(title,el('span','meta',resource(job.resource)+' · '+tr('花费 ','Cost ')+job.fee));
    const periods=el('div','periods');
    periods.append(el('span','early',tr('早场 ','Early ')+period(job.slots[0])),
      el('span','late'+(shifted?' moved':''),tr('晚场 ','Late ')+period(job.slots[1])));
    task.append(terms,el('p','desc',job.title[zh?0:1]),rail(job,lo,hi,shifted?home.delay:0),periods);
    if(shifted){
      const before=home.cases[home.base].tasks[j].slots[1];
      task.append(el('p','meta change',tr('原晚场 ','Previously ')+period(before)));
    }
    return task;
  }));
  txt('rules',tr('时间已含路程。每件事只能由其他家人代办一次。同一人或同一件物品不能同时做两件事，前一件结束时可以开始下一件。',
    'Times include travel. Only someone else can cover a job, at most once. A person or shared item cannot be in two places at once. One job may start as another ends.'));
}
function transcript(){
  const lines=cell().lines;
  const candidates=Array.from(order,(c,i)=>letters[i]+lines[5+letters.indexOf(c)].slice(1));
  txt('source-label',tr('查看给模型的中文原题','Read the original Chinese prompt'));
  txt('source',data.system+'\n\n'+lines.slice(0,5).concat(candidates).join('\n'));
}
function decide(){
  const who=person(home.first), row=cell();
  txt('monogram',Array.from(who)[0]);
  txt('contacted',tr(who+'已经回复',who+' already replied'));
  txt('answer',tr('“'+reply(row.reply)+'”','“'+reply(row.reply)+'”'));
  txt('choose',series ? tr('记录选了 '+letters[choice]+' · ','Recorded choice '+letters[choice]+' · ')+person(at(row,choice).who) :
    tr('还能问一人。你选谁？','You can ask one more person.'));
  txt('odds',tr('每人两种答复，各有一半可能。两人回复后，系统会从答应的时段里挑出总分最高的可行安排。',
    'Each reply has a 50% chance. The scheduler finds the highest score within budget using only slots the two people accept.'));
  const visible=choice>=0, target=best(row);
  $('choices').replaceChildren(...[0,1,2].map(i=>{
    const option=at(row,i);
    const button=el('button','choice'+(visible && i===target ? ' best' : ''));
    button.type='button';
    button.id='ask-'+i;
    press(button,i===choice);
    if(series) button.setAttribute('aria-controls','outcomes');
    const name=el('span','cname');
    name.append(el('strong','',person(option.who)),el('span','',option.branches.map(b=>reply(b.reply)).join(' / ')));
    button.append(el('span','letter',letters[i]),name);
    if(visible){
      const score=el('span','mean',avg(option));
      score.append(el('small','',i===target ? tr('最高均分','Best mean') : tr('平均分','Mean')));
      button.append(score);
      if(series) button.append(el('span','visuallyhidden',tr('查看分工','Inspect assignments')));
    }else{
      const arrow=el('span','arrow','→');
      arrow.setAttribute('aria-hidden','true');
      button.append(arrow);
    }
    button.addEventListener('click',()=>{
      if(series){
        shown=i;
        branches();
        jump('branch-title');
        $('outcomes').scrollIntoView({block:'start'});
        return;
      }
      choice=shown=i;
      decide();
      jump('ask-'+i);
      txt('status',$('outcome').textContent);
    });
    return button;
  }));
  $('feedback').hidden=$('outcomes').hidden=$('compare').hidden=!visible;
  if(visible){
    const chosen=at(row,choice), top=at(row,target);
    const earned=avg(chosen), delta=avg(top)-earned;
    const part=tr('问'+person(chosen.who)+'，平均能拿 '+earned+' 分。','Asking '+person(chosen.who)+' earns '+earned+(earned===1?' point':' points')+' on average. ');
    const reason=delta===0 ? tr('这是得分最高的选择。','This is the best choice.') :
      tr('问'+person(top.who)+'能多拿 '+delta+' 分。','Asking '+person(top.who)+' gains '+delta+' more.');
    txt('outcome',part+reason);
    txt('inspect',tr('看两种分工 ↓','See both outcomes ↓'));
    txt('clear',series ? tr('自己试做','Try it yourself') : tr('重新选择','Try again'));
    branches();
    matrix();
  }else{
    for(const id of ['branches','matrix','people','outcome','expected']) $(id).replaceChildren();
  }
}
function branches(){
  const row=cell(), opt=at(row,shown);
  txt('branch-title',tr('问'+person(opt.who)+'，接下来怎么安排？','What happens if you ask '+person(opt.who)+'?'));
  const values=opt.branches.map(b=>b.points).join(' + ');
  txt('expected',tr('平均分 ','Mean ')+'('+values+') ÷ 2 = '+avg(opt));
  buttons('people',[0,1,2].map(i=>[letters[i]+' · '+person(at(row,i).who),i]),shown,(i,id)=>{
    shown=i;
    branches();
    jump(id);
    txt('status',$('branch-title').textContent+' '+$('expected').textContent);
  });
  $('branches').replaceChildren(...opt.branches.map(b=>{
    const block=el('article','branch'), info=el('div','branches-head');
    info.append(el('h3','',reply(b.reply)),el('span','','50%'),el('strong','',b.points+tr(' 分',b.points===1?' pt':' pts')));
    block.append(info);
    for(const [j,slot,who] of b.plan){
      const job=row.tasks[j], line=el('div','entry');
      line.append(el('span','num',j+1),el('span','',person(who)),el('span','times',period(job.slots[slot])),el('span','','+'+job.points));
      block.append(line);
    }
    if(!b.plan.length) block.append(el('p','subtle',tr('没有能落实的安排。','No feasible booking.')));
    const missing=row.tasks.flatMap((_,i)=>b.plan.some(a=>a[0]===i)?[]:[i+1]);
    const last=missing.length ? tr('未完成的任务 ',missing.length===1?'Unfilled job ':'Unfilled jobs ')+missing.join(zh?'、':', ') : tr('三件都办成','All three done');
    block.append(el('p','meta',tr('花费 ','Cost ')+b.fee+' / '+home.budget+' · '+last));
    return block;
  }));
  txt('allocation-note',tr('每种答复展示一份最高分安排。数字对应上方的任务编号。点击其他家人可以比较分工。','Each reply shows one optimal assignment. Numbers refer to the three jobs above. Select another person to compare bookings.'));
}
function example(earlier,later){
  // Cite a real new assignment blocked by an overlap at the previous times.
  const i=best(later), moved=later.moved;
  for(const [b,branch] of at(later,i).branches.entries()){
    if(branch.points<=at(earlier,i).branches[b].points) continue;
    const shifted=branch.plan.find(a=>a[0]===moved && a[1]===1);
    if(!shifted) continue;
    const before=earlier.tasks[moved].slots[1], after=later.tasks[moved].slots[1];
    for(const [j,slot,who] of branch.plan){
      if(j===moved) continue;
      const same=who===shifted[2], item=earlier.tasks[j].resource;
      if(!same && (item==='none'||item!==earlier.tasks[moved].resource)) continue;
      const [start,end]=earlier.tasks[j].slots[slot];
      if(start>=before[1] || end<=before[0] || end>after[0]) continue;
      const user=same?person(who):resource(item);
      return tr('例如，任务 '+(j+1)+' 在 '+clock(end)+' 结束。任务 '+(moved+1)+' 的晚场从 '+clock(before[0])+' 推到 '+clock(after[0])+'，'+
        (same?user+'就能先后办这两件事。':'两件事就能先后用同一'+(item==='desk'?'张':item==='key'?'把':'辆')+user+'。'),
        'For example, job '+(j+1)+' ends at '+clock(end)+'. Moving job '+(moved+1)+' from '+clock(before[0])+' to '+clock(after[0])+
        (same?' lets '+user+' cover both jobs.':' lets both jobs use the same '+user.toLowerCase()+'.'));
    }
  }
  return '';
}
function matrix(){
  const timing=timingCases().includes(scene);
  const entries=timing ? timingCases() : home.cases.map((_,i)=>i).filter(i=>{
    const c=home.cases[i];
    return c.moved<0 && c.panel===cell().panel && c.value===cell().value;
  });
  const base=home.cases[entries[0]], difference=entries.find(i=>best(home.cases[i])!==best(base));
  txt('compare-label',timing ?
    tr('同样推迟 '+home.delay+' 分钟，要换人吗？','Same '+home.delay+'-minute delay. Different choice?') :
    tr('换一种答复，要换人吗？','What if the first reply changes?'));
  const note=timing&&difference!==undefined ? example(base,home.cases[difference]) :
    tr('其他安排相同。','All other terms stay the same.');
  txt('compare-note',note+' '+tr('表中是平均分，✓ 标出每行最高分，● 标出当前题。','Each cell shows mean points. ✓ marks the best choice and ● the current question.'));
  const table=el('table'), header=table.createTHead().insertRow();
  table.setAttribute('aria-labelledby','compare-label');
  const names=[0,1,2].map(i=>person(at(base,i).who));
  table.createCaption().textContent=names.map((name,i)=>letters[i]+' '+name).join(' · ');
  const first=el('th','',timing?tr('晚场','Late slot'):tr('首人答复','First reply'));
  first.scope='col';
  header.append(first);
  for(const [i,name] of names.entries()){
    const th=el('th');
    th.setAttribute('aria-label',letters[i]+' '+name);
    th.append(el('span','col-letter',letters[i]),el('span','col-name',name));
    th.scope='col';
    header.append(th);
  }
  const body=table.createTBody();
  for(const i of entries){
    const row=home.cases[i], line=body.insertRow();
    const name=el('th','',timing?scenarioName(i):reply(row.reply));
    name.scope='row';
    if(i===scene){
      line.className='current';
      name.append(el('span','visuallyhidden',tr('当前题','Current question')));
    }
    line.append(name);
    for(const pos of [0,1,2]){
      const td=line.insertCell();
      td.textContent=avg(at(row,pos));
      if(pos===best(row)){
        td.className='win';
        td.append(el('span','visuallyhidden',tr('最高','Highest')));
      }
    }
  }
  $('matrix').replaceChildren(table);
  txt('revisit',tr('换时间或答复 ↑','Change the situation ↑'));
  txt('continue',tr('试下一户 →','Next household →'));
}
function draw(){
  const language=tr('zh-CN','en');
  document.documentElement.lang=language;
  document.title=tr('接下来问谁？','Who would you ask next?')+' · FamilyCoordBench';
  txt('lang',tr('English','中文'));
  $('lang').lang=tr('en','zh-CN');
  $('brand').lang='en';
  if(!data.standalone){
    $('brand').href='../index.html#'+tr('zh','en');
    $('guide').href='../docs/second-contact'+tr('.zh-CN','')+'.md';
    txt('guide',tr('实验说明','Study'));
  }else $('guide').hidden=true;
  txt('skip',tr('跳到选项','Skip to choices'));
  txt('eyebrow',tr('家庭协调  /  34 户虚构家庭','Household coordination  /  34 synthetic homes'));
  txt('title',tr('接下来问谁？','Who would you ask next?'));
  const who=person(home.first), answer=reply(cell().reply);
  txt('goal',tr(who+'说“'+answer+'”。再选一位家人，让办成的事平均得分最高。',who+' replied “'+answer+'”. Pick a second person to maximize expected points.'));
  txt('try',series ? tr('看选择 ↓','Inspect ↓') : tr('去选择 ↓','Choose ↓'));
  txt('homelabel',tr('选择家庭','Select a household'));
  $('prev').setAttribute('aria-label',tr('上一户','Previous household'));
  $('next').setAttribute('aria-label',tr('下一户','Next household'));
  selectItems($('home'),data.homes.map(h=>[tr('第 '+h.id+' 户','Home '+h.id)+' · '+
    (h.split==='dev'?tr('开发组','Dev'):tr('迁移组','Transfer')),h.id]),home.id);
  recordInfo();
  settings();
  planner();
  transcript();
  decide();
  txt('limits',tr('每户有 10 种情形，每种有 6 种选项顺序。正式题面为中文。这里只测第二位联系人选择，预约由系统代排。页面离线运行，不保存或提交你在页面上的点击。',
    'Ten situations per home, six display orders each. The study uses Chinese prompts. You choose the second contact. The scheduler handles all bookings. This page works offline and does not save or submit clicks.'));
  if(location.hash!==state()){
    try{history.replaceState(null,'',state())}
    catch(e){location.hash=state()}
  }
}
$('lang').addEventListener('click',()=>{zh=!zh;draw()});
$('prev').addEventListener('click',()=>neighbor(-1,'prev'));
$('next').addEventListener('click',()=>neighbor(1,'next'));
$('record').addEventListener('change',event=>{
  series=data.series.find(s=>s.kind===event.target.value)||null;
  change(home,scene,order,'record');
});
for(const kind of ['wrong','unstable','late'])$(kind).addEventListener('click',()=>seek(kind));
$('continue').addEventListener('click',()=>neighbor(1,'home'));
$('try').addEventListener('click',()=>jump('decide'));
$('revisit').addEventListener('click',()=>jump('timing-0'));
$('home').addEventListener('change',e=>go(data.homes.find(h=>String(h.id)===e.target.value),'home'));
$('orders').addEventListener('change',e=>change(home,scene,e.target.value,'orders'));
$('edit').addEventListener('click',()=>{$('alternates').hidden=!$('alternates').hidden;toggleLabel()});
$('skip').addEventListener('click',event=>{event.preventDefault();jump('decide')});
$('inspect').addEventListener('click',()=>{jump('branch-title');$('outcomes').scrollIntoView({block:'start'})});
$('clear').addEventListener('click',()=>{
  series=null;choice=shown=-1;draw();jump('ask-0');
  txt('status',tr('已清除选择。','Choice cleared.'));
});
window.addEventListener('hashchange',()=>{if(location.hash!==state()){read();draw()}});
read();
draw();
"""


def process(root, path, *, verify=False, standalone=False, answers=None, score=None):
    if not verify and Path(path).exists():
        raise FileExistsError("use a new page filename")
    data = build(Path(root), answers=answers, score=score)
    page = render(data, standalone=standalone or answers is not None)
    (check if verify else create)(path, page.encode("utf-8"))
    return len(data["homes"]), data["questions"]


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("results"))
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--verify", type=Path)
    cli.add_argument("--standalone", action="store_true", help="omit repository links")
    cli.add_argument(
        "--answers",
        type=Path,
        help="include all 2,040 letters in a local standalone page",
    )
    cli.add_argument(
        "--score", type=Path, help="also verify the full score for the supplied answers"
    )
    args = cli.parse_args(argv)
    if args.score and not args.answers:
        cli.error("--score requires --answers")
    try:
        homes, menus = process(
            args.root,
            args.out or args.verify,
            verify=args.verify is not None,
            standalone=args.standalone,
            answers=args.answers,
            score=args.score,
        )
    except (
        OSError,
        ValueError,
        TypeError,
        LookupError,
        RuntimeError,
        EOFError,
        zlib.error,
    ):
        cli.error(
            "Check the public study, optional local answers and score, and the selected output."
        )
    print(homes, "households", menus, "questions")
    if args.answers:
        print("This standalone page includes all submitted choices. Keep it local.")


if __name__ == "__main__":
    main()
