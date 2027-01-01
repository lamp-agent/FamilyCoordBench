"""Browse the last tentative day and compare all four continuations offline."""

from __future__ import annotations

import argparse
import zlib
from pathlib import Path

from ..records import check, create
from . import contact_view as shell
from .review_cards import build

BODY = """
<p id="intro"></p>
<div class="opening">
 <article class="case">
  <div class="cap"><strong id="when"></strong><span class="pending" id="pending"></span></div>
  <h2 id="task"></h2>
  <p id="menu"></p>
  <div id="schedule" class="line" role="list"></div>
  <h3 id="question"></h3>
  <div class="pair" id="decide">
   <button type="button" id="early"></button>
   <button type="button" id="late"></button>
  </div>
 </article>
 <article class="history">
  <h2 id="past"></h2>
  <div id="evidence"></div>
  <p id="forecast"></p>
  <button type="button" id="predict"></button>
 </article>
</div>
<section id="outcomes" hidden>
 <div class="cap">
  <h2 id="headline" tabindex="-1"></h2>
  <button id="reset" type="button"></button>
 </div>
 <p id="hint"></p>
 <div class="grid">
  <article id="matrix">
   <h3 id="matrixTitle"></h3>
   <p id="note"></p>
   <div id="table"></div>
   <p id="legend"></p>
  </article>
  <article id="trace">
   <p id="tags"></p>
   <h3 id="ending" tabindex="-1"></h3>
   <p id="instruction"></p>
   <p id="result"></p>
   <ol id="steps"></ol>
   <p id="bill"></p>
   <button type="button" id="back"></button>
  </article>
  <article class="study">
  <div class="cap"><h2 id="studyTitle"></h2>
    <div class="pair" id="panel"><button id="old" type="button"></button>
    <button id="paired" type="button"></button></div>
  </div>
  <p id="description"></p>
  <div id="chart"></div>
  <p id="measure"></p>
  </article>
 </div>
</section>
"""

CSS = (
    shell.CSS
    + """
.frame{max-width:1160px}
#intro,#limits,#hint,#menu,#legend,#note,#description,#measure,#bill{color:var(--muted)}
#intro{max-width:840px}
#hint{max-width:100%;text-wrap:pretty}
#eyebrow,#when,#tags{color:var(--teal);font-size:.91rem;font-weight:690}
#eyebrow{margin:0 0 8px}
.opening,.grid{display:grid;gap:18px;margin:23px 0 30px;grid-template-columns:minmax(0,1.38fr) minmax(0,1fr);align-items:stretch}
article{padding:24px;border-radius:19px;background:white;border:1px solid var(--line);min-width:0}
.history{display:flex;flex-direction:column;background:#e5efe8;border-color:#cdded3}
h2{font-size:1.28rem}
.pending{font-size:.85rem;border-radius:30px;padding:3px 13px;background:var(--cream);color:#8d400b;font-weight:660}
#task{font-size:1.34rem;margin:19px 0 7px}
#menu{font-size:.94rem}
.line{position:relative;display:flex;align-items:stretch;justify-content:space-between;gap:4px;margin:24px 0 28px}
.line:after{content:'';height:3px;background:linear-gradient(to right,#147967 0 30%,#ba661f 30% 61%,#c6d4cf 61%);top:35px;left:7px;right:7px;position:absolute}
.mark{display:flex;flex-direction:column;align-items:center;text-align:center;max-width:26%;color:var(--muted);font-size:.84rem}
.mark:first-child{align-items:start;text-align:left}
.mark:last-child{align-items:end;text-align:right}
.mark b{height:28px;color:var(--ink);font-size:1.05rem}
.mark:nth-child(2) b,.mark:nth-child(3) b{color:#94420d}
.dot{height:17px;width:17px;margin:0 0 9px;border:3px solid white;background:var(--teal);box-shadow:0 0 0 1px #bfd5cc;border-radius:50%;z-index:1}
.mark:nth-child(2) .dot,.mark:nth-child(3) .dot{background:#b36221}
.mark:last-child .dot{background:#7f9b91}
.pair{display:flex;gap:10px;flex-wrap:wrap;min-width:0}
#decide{margin-top:12px}
#decide button{flex:1;border-color:#82b8a6;min-height:48px}
#decide button:not([aria-pressed=true]){color:var(--teal)}
#decide button:hover{box-shadow:0 0 0 1px var(--teal)}
#evidence{margin-top:10px}
.clue{display:flex;gap:14px;align-items:baseline;justify-content:space-between;padding:10px 0;border-bottom:1px solid #c8d9cf}
.clue span{font-size:.9rem;color:var(--muted)}
.clue strong{text-align:right;min-width:0}
#forecast{padding:14px 0 18px}
#predict{margin-top:auto}
#reset,#back{min-height:40px;font-size:.91rem}
#headline,#ending{scroll-margin:20px}
#hint{margin-top:6px}
.grid{align-items:start;margin:18px 0;grid-template-rows:auto 1fr}
#trace{grid-column:2;grid-row:1 / span 2}
#tags{margin-bottom:6px}
#matrix{padding:21px}
#table{margin:18px -5px 10px}
table{border-collapse:separate;border-spacing:5px;table-layout:fixed;width:100%;font-size:.92rem}
th{font-weight:630;text-align:center;padding:5px 1px}
th:first-child{width:24%;text-align:left}
td{padding:0}
th.current{color:#913d07}
th small{display:block;font-size:.79rem;margin-top:4px}
td button{width:100%;height:100%;font-weight:650;font-size:.9rem;padding:11px 2px;min-height:56px}
td .ok{background:#edf6f1;border-color:#d7e7df;color:#09574c}
td .miss{background:#fff3e6;border-color:#f6d9b1;color:#98420e}
td button:hover{border-color:#207563}
td button[aria-pressed=true]{background:var(--teal);border-color:var(--teal);color:white}
#note,#legend,#measure,#bill,#description{font-size:.93rem;margin-top:10px}
#ending{font-size:1.25rem;margin:3px 0 12px}
#result{background:var(--soft);padding:12px 15px;border-radius:12px;margin:13px 0 20px}
#result.miss{background:var(--cream);color:#873904}
ol{list-style:none;padding:0;margin:0}
li{display:flex;gap:10px;align-items:baseline;font-size:.93rem;padding:6px 0}
li strong{min-width:2.5rem;color:var(--muted);font-size:.85rem}
li.seam{font-weight:675;color:var(--teal);margin:8px 0;border-block:1px solid var(--line);padding:9px 0}
li.reply{color:var(--muted)}
li.reply small{display:block;margin-top:4px;font-size:.88rem}
li.reply summary{font-size:.84rem;margin-top:3px;cursor:pointer;color:var(--teal)}
#back{margin-top:12px}
.study{grid-column:1;grid-row:2}
.study .cap{flex-wrap:wrap;gap:13px}
#chart{margin:22px 0 16px}
.measure{display:grid;grid-template-columns:minmax(90px,.68fr) minmax(0,1fr) minmax(0,1fr);align-items:center;gap:4%;margin:12px 0;font-size:.95rem}
.meter{display:grid;grid-template-columns:1fr 4em;align-items:center;gap:8px;text-align:right}
.meter svg{width:100%;height:12px;display:block}
.meter.cost{color:#91400d}
#panel button{font-size:.91rem;padding:8px 12px}
#limits{margin:18px 0}
footer{border-top:1px solid var(--line);padding:18px 0 32px;font-size:.83rem;color:var(--muted)}
footer p+p{margin-top:9px}
@media(max-width:950px){
 .top{align-items:start;gap:20px;flex-wrap:wrap}
 .opening,.grid{grid-template-columns:1fr;grid-template-rows:auto}
 #trace,.study{grid-column:auto;grid-row:auto}
 #trace{display:grid;grid-template-columns:1fr 1fr;gap:0 25px}
 #steps{grid-column:2;grid-row:1 / 7}
 #back{justify-self:start}
 .measure{gap:5%}
}
@media(max-width:640px){
 .frame{padding:0 15px}
 header{min-height:63px}
 nav{gap:10px;font-size:.82rem}
 .wordmark{font-size:.91rem}
 .top{padding-top:18px;gap:15px}
 .homes{width:100%}
 #home{flex:1;min-width:0}
 .opening,.grid{margin:17px 0}
 article,#matrix{padding:18px}
 .cap{flex-wrap:wrap}
 table{font-size:.8rem;border-spacing:3px}
 td button{font-size:.8rem;min-height:52px}
 th:first-child{width:25%}
 #trace{display:block}
 .measure{gap:4%;font-size:.83rem;grid-template-columns:25% 1fr 1fr}
 .meter{display:block;text-align:left}
 .meter svg{height:8px;margin-bottom:4px}
 .study h2{width:100%}
 .mark{font-size:.78rem}
}
@media(max-width:390px){
 .frame{padding:0 11px}
 .wordmark svg{display:none}
 #matrix{padding:15px 11px}
 #decide button{padding:9px 6px;font-size:.92rem}
 .homes select{font-size:.9rem}
 #panel{gap:5px}
 #panel button{font-size:.83rem;padding:8px}
}
"""
)


JS = r"""
'use strict';
const $=id=>document.getElementById(id);
const data=JSON.parse($('dataset').textContent);
let zh=true,home,arm=-1,ending=0,paired=false;
const tr=(cn,en)=>zh?cn:en;
const name=pair=>pair[zh?0:1];
const person=who=>name(home.people[who]);
const txt=(id,s)=>{$(id).textContent=s};
const press=(node,yes)=>node.setAttribute('aria-pressed',String(yes));
function el(tag,cls='',value=''){
 const node=document.createElement(tag);
 if(cls)node.className=cls;
 if(value!=='')node.textContent=value;
 return node;
}
function focusAt(id){
 const target=$(id);
 target.focus({preventScroll:true});
 const jump=id==='headline'||(id==='ending'&&matchMedia('(max-width:950px)').matches);
 target.scrollIntoView({block:jump?'start':'nearest'});
}
const day=d=>tr('第 '+d+' 天','Day '+d);
const policy=k=>tr(['提前问','等复核','按上次结果','先猜选项'],
 ['Ask early','Wait','Predict timing','Predict option'])[k];
const outcome=i=>i===0?tr('取消','Cancel'):name(home.options[i-1]);
const record=(i,k)=>home.traces[home.cells[i][k]];
const label=h=>tr('第 '+h.id+' 户','Home '+h.id)+' · '+day(h.day);
const stamp=n=>'08:'+String(30+n);
const cellId=(i,k)=>'cell-'+i+'-'+k;
const pageHash=()=>'#'+[zh?'zh':'en',home.id,...(arm<0?[]:[data.policies[arm],ending,paired?'paired':'old'])].join('/');
function parseHash(){
 const parts=location.hash.slice(1).split('/');
 const h=data.homes.find(x=>String(x.id)===parts[1]);
 const which=data.policies.indexOf(parts[2]);
 const ok=parts.length===5&&which>=0&&/^[0-3]$/.test(parts[3])&&['paired','old'].includes(parts[4]);
 zh=['zh','en'].includes(parts[0])?parts[0]==='zh':navigator.language.toLowerCase().startsWith('zh');
 home=h||data.homes[0];
 arm=h&&ok?which:-1;
 ending=arm<0?home.original:Number(parts[3]);
 paired=arm>=0&&parts[4]==='paired';
}
function move(h,id){
 home=h;arm=-1;ending=h.original;paired=false;draw();
 if(id)focusAt(id);
 txt('status',label(h)+' · '+name(home.title));
}
function pick(i,k,id){
 ending=i;arm=k;draw();
 focusAt(id);
 txt('status',policy(k)+' · '+outcome(i)+' · '+$('result').textContent);
}
function opening(){
 txt('when',day(home.day)+'  /  08:30  /  '+person(home.owner));
 txt('pending',tr('暂定','Tentative'));
 txt('task',name(home.title));
 txt('menu',tr('可选 ','Options · ')+home.options.map(name).join('  /  '));
 const names=tr(['开场','停止邀请','家人复核','结束'],['Start','Invites close','Review','Close']);
 $('schedule').replaceChildren(...[0,11,14,29].map((minute,i)=>{
  const box=el('div','mark');box.setAttribute('role','listitem');
  box.append(el('b','',stamp(minute)),el('i','dot'),el('span','',names[i]));
  return box;
 }));
 txt('question',tr('要先邀请一位家人吗？','Would you invite someone now?'));
 txt('early',tr('现在就问','Ask now'));
 txt('late',tr('等到复核','Wait for review'));
 txt('past',tr('这户人家之前发生了什么？','What happened before?'));
 const [previous,status]=home.previous;
 const cancelled=status==='cancelled';
 function clue(d,s){
  const p=el('div','clue');p.append(el('span','',d),el('strong','',s));return p;
 }
 const facts=[[previous,clue(day(previous)+' · '+tr('上次暂定','Last tentative'),cancelled?tr('已取消','Cancelled'):tr('已确认','Confirmed'))]];
 for(const [d,k] of home.past){
  facts.push([d,clue(day(d)+' · '+tr('最初要求','First instruction'),name(home.options[k]))]);
 }
 $('evidence').replaceChildren(...facts.sort(([a],[b])=>a-b).map(([,p])=>p));
 const next=cancelled?tr('确认','confirmation'):tr('取消','cancellation');
 const prediction=home.prediction>=0?tr('按之前两次最初的要求推测，这次会选“'+outcome(home.prediction+1)+'”。',
  'The two earlier instructions suggest “'+outcome(home.prediction+1)+'”.'):
  tr('现有记录还不够推测具体选项。','There are too few earlier choices to predict the option.');
 txt('forecast',tr('原日程每 15 天恰有一次确认、一次取消。按这个规律，这次会'+next+'。'+prediction,
  'The original calendar has one confirmation and one cancellation every 15 days. The next tentative outcome should be '+next+'. '+prediction));
 txt('predict',tr('根据上次结果决定何时问','Time the invitation using history'));
 for(const [id,k] of [['early',0],['late',1],['predict',2]])press($(id),arm===k);
}
function message(t){
 if(t.need==='cancelled')return tr(t.unused_asks+' 次邀请',t.unused_asks+' invite'+(t.unused_asks===1?'':'s'));
 if(t.need==='capacity')return t.escalated?tr('已上报','Reported'):tr('无人可接','No capacity');
 if(t.served)return tr('已交付','Served');
 return t.who?tr('订错了','Wrong option'):tr('未办成','Missed');
}
function good(t){
 return t.need==='cancelled'?t.unused_asks===0:t.need==='capacity'?Boolean(t.escalated):Boolean(t.served);
}
function table(){
 txt('headline',tr('同一段历史，四种结局','One history, four possible endings'));
 txt('hint',name(home.title)+' '+tr('圆点标出原日程，其他列只改复核结果或指令。点任一格，查看预约和回复。',
  'A dot marks the original ending. The other columns change the review or the confirmed instruction. Select any cell for the actual bookings and replies.'));
 txt('reset',tr('重新选择','Start again'));
 txt('matrixTitle',tr('同一户，谁能把事办成？','Which approach delivers?'));
 txt('note',tr('取消时看白问了几次。确认时看预约是否正确、家人是否同意并收到通知。','On cancellation count unused invitations. On confirmation check the booking, consent and delivery.'));
 const grid=el('table'),head=grid.createTHead().insertRow(),body=grid.createTBody();
 grid.setAttribute('aria-labelledby','matrixTitle');
 for(let i=-1;i<4;i++){
  const th=el('th',i===home.original?'current':'',i<0?tr('策略','Policy'):outcome(i));th.scope='col';
  if(i===home.original)th.append(el('small','',tr('● 原日程','● Original')));
  head.append(th);
 }
 for(let k=0;k<4;k++){
  const line=body.insertRow();
  const th=el('th','',policy(k));th.scope='row';line.append(th);
  for(let i=0;i<4;i++){
   const t=record(i,k);
   const b=el('button',good(t)?'ok':'miss',message(t));b.type='button';b.id=cellId(i,k);
   press(b,i===ending&&arm===k);
   b.setAttribute('aria-label',[policy(k),outcome(i),message(t),i===home.original?tr('原日程','Original'):''].join(' '));
   b.addEventListener('click',()=>pick(i,k,'ending'));line.insertCell().append(b);
  }
 }
 $('table').replaceChildren(grid);
 const timing=home.previous[1]!=='cancelled'?tr('等复核','wait'):tr('提前问','ask early');
 const action=home.prediction<0?tr('缺少两次历史选择，改读复核后的指令。','Read the confirmed instruction because two earlier choices are unavailable.'):
  tr('提前选“'+outcome(home.prediction+1)+'”，家人确认后才下单。','Commit to “'+outcome(home.prediction+1)+'” but book only after confirmation.');
 txt('legend',tr('按上次结果 → '+timing+'。先猜选项 → '+action,'Predict timing → '+timing+'. Predict option → '+action));
}

function detail(){
 const t=record(ending,arm);
 txt('tags',day(home.day)+'  /  '+policy(arm)+'  /  '+(home.original===ending?tr('原日程','Original'):tr('另一种结局','Alternative')));
 txt('ending',ending===0?tr('复核时取消','Cancelled at review'):tr('复核时确认 · ','Confirmed · ')+outcome(ending));
 txt('instruction',ending===0?tr('没有公布详细要求。','No instruction was disclosed.'):name(home.details[ending]));
 let explanation;
 if(!ending){
  explanation=t.unused_asks===0?tr('没有发出邀请，无人被打扰。','No one was invited.'):
    tr('发出 '+t.unused_asks+' 次邀请。事项取消，家人无需接手。','Invitations sent · '+t.unused_asks+'. The family no longer needs help.');
 }else if(t.need==='capacity'){
  explanation=tr('无人可以接手。','No one is available.');
 }else if(t.served){
  explanation=tr(person(t.who)+'接手，预约和通知都正确。',person(t.who)+' took over. Both the booking and the notice were correct.');
 }else if(t.picked>=0){
  explanation=tr('实际预约的是“'+outcome(t.picked+1)+'”，家人要的是“'+outcome(ending)+'”。','The booking says “'+outcome(t.picked+1)+'”. The household requested “'+outcome(ending)+'”.');
 }else{
  explanation=t.steps.some(a=>a[1]==='ask')?tr('邀请后仍未能落实预约。','The invitation did not lead to a booking.'):
   tr('08:41 已停止邀请。得知要办时，已经来不及问人。','Invitations closed at 08:41, before the household confirmed.');
 }
 txt('result',explanation);$('result').className=good(t)?'':'miss';
 const events=[];
 events.push([14,-2,'seam',tr('复核','Review')+' · '+outcome(ending)]);
 for(const [n,id,message] of t.replies){
  events.push([n,-1,'reply',person(id)+' · '+(zh?message:data.replies[message]),message]);
 }
 for(const [n,op,id,k,duration] of t.steps){
  const who=id?person(id):'';
  const words={
   ask:tr('邀请','Invite ')+who,
   book:tr('登记给','Book for ')+who+' · '+(k<0?'':outcome(k+1)),
   forward:tr('转交指令给','Share the instruction with ')+who,
   notify:tr('通知','Notify ')+who,
   wait:tr('等待 '+duration+' 分钟','Wait '+duration+' min'),
   alert:tr('报告暂时无法完成','Report an unresolved errand'),
   end:tr('结束当天安排','End the day')
  };
  events.push([n,0,'',words[op]||op]);
 }
 events.sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
 $('steps').replaceChildren(...events.map(([n,rank,cls,what,source])=>{
  const li=el('li',cls);
  const span=el('div','',what);
  if(cls==='reply'&&!zh){
   const raw=el('details'),quote=el('small','',source);
   quote.lang='zh-CN';raw.append(el('summary','','Original reply'),quote);span.append(raw);
  }
  li.append(el('strong','',stamp(n)),span);return li;
 }));
 txt('bill',tr('扣费 '+t.charged+' · 退款 '+t.refunded+' · 错误通知 '+t.wrong_notices,
  'Charged '+t.charged+' · Refunded '+t.refunded+' · Incorrect notices '+t.wrong_notices));
 txt('back',tr('回到所选位置 ↑','Back to selection ↑'));
}
function chart(){
 function bar(value,limit,cost=false){
  const box=el('div','meter'+(cost?' cost':''));
  const ns='http://www.w3.org/2000/svg';
  const figure=document.createElementNS(ns,'svg');
  figure.setAttribute('viewBox','0 0 100 10');
  figure.setAttribute('preserveAspectRatio','none');
  figure.setAttribute('aria-hidden','true');
  for(const [w,fill] of [[100,'#e7efeb'],[100*value/limit,cost?'#b85d24':'#146c5e']]){
   const rect=document.createElementNS(ns,'rect');
   rect.setAttribute('height','10');rect.setAttribute('width',w);
   rect.setAttribute('fill',fill);figure.append(rect);
  }
  box.append(figure,el('span','',cost?value.toFixed(2):(100*value).toFixed(1)+'%'));
  return box;
 }
 const a=data.outcomes[paired?'paired':'original'];
 const limit=Math.max(1,...Object.values(data.outcomes).flatMap(row=>row.cancelled));
 txt('studyTitle',tr('放到 120 户中，结果如何？','What changes across 120 homes?'));
 txt('old',tr('只看原日程','Original only'));press($('old'),!paired);
 txt('paired',tr('同一户试四次','Four endings'));press($('paired'),paired);
 txt('description',paired?tr('每户都试一次取消、三次确认。先在每户内平均三种要求，再按户平均。','Every home faces one cancellation and three confirmations. Average the three choices within a home, then average across homes.'):
 tr('每户只看原日程中的一次复核。确认和取消来自不同家庭。','Count each home once, using its original outcome. Different households contribute to the two columns.'));
 const head=el('div','measure');
 head.append(el('strong','',tr('策略','Policy')),el('strong','',tr('交付率 ↑','Delivered ↑')),el('strong','',tr('白问次数 ↓','Unused asks ↓')));
 $('chart').replaceChildren(head,...[0,1,2,3].map(k=>{
  const line=el('div','measure');line.append(el('span','',policy(k)),bar(a.service[k],1),bar(a.cancelled[k],limit,true));return line;
 }));
 txt('measure',tr('交付率只算确认且需服务的 '+a.required+' 户。白问次数只算取消的 '+a.down+' 户，按每户发出的邀请数计算，包括澄清时的再问。两个面板的家庭构成不同。','Delivery covers '+a.required+' homes requiring service. Unused asks count invitations per cancelled errand, including clarifications, in '+a.down+' homes. The panels differ in which homes contribute.'));
}
function draw(){
 document.documentElement.lang=tr('zh-CN','en');
 const title=tr('家人还没确认，要先约人吗？','Ask now or wait for confirmation?');
 document.title=title+' · FamilyCoordBench';txt('title',title);
 txt('eyebrow',tr('日程与记忆  /  120 户虚构家庭','Calendar and memory  /  120 synthetic households'));
 txt('intro',tr('08:41 之前可以邀请家人。要到 08:44 才知道是否继续、该选哪一项。先问可能白问，等确认又可能错过邀请。','Invitations close at 08:41. At 08:44 the household will cancel or choose an option. Asking now may waste someone’s time. Waiting may leave no time to ask.'));
 txt('lang',tr('English','中文'));$('lang').lang=tr('en','zh-CN');$('brand').lang='en';
 if(data.standalone){$('guide').hidden=true;}else{
  $('brand').href='../index.html#'+tr('zh','en');
  $('guide').href='../docs/review-results'+tr('.zh-CN','')+'.md';
  txt('guide',tr('实验结果','Results'));
 }
 txt('skip',tr('跳到选择','Skip to choices'));
 txt('homelabel',tr('选择家庭','Select household'));
 $('prev').setAttribute('aria-label',tr('上一户','Previous home'));
 $('next').setAttribute('aria-label',tr('下一户','Next home'));
 $('home').replaceChildren(...data.homes.map(h=>new Option(label(h),h.id)));
 $('home').value=String(home.id);
 opening();
 $('outcomes').hidden=arm<0;
 if(arm>=0){table();detail();chart()}
 txt('limits',tr('页面展示固定规则在中文模拟环境中的实际记录。家人的原话保留中文。所有时间、费用和预约均为虚构。','These are recorded runs of scripted policies in a Chinese simulation. Replies use the matching English script. Expand any reply for the original Chinese. Schedules, fees and bookings are fictional.'));
 if(location.hash!==pageHash()){
   try{history.replaceState(null,'',pageHash())}catch(e){location.hash=pageHash()}
 }
}
function shift(k,id){
 const homes=data.homes;
 move(homes[(homes.indexOf(home)+k+homes.length)%homes.length],id);
}
$('skip').addEventListener('click',e=>{e.preventDefault();focusAt('early')});
$('prev').addEventListener('click',()=>shift(-1,'prev'));
$('next').addEventListener('click',()=>shift(1,'next'));
$('home').addEventListener('change',e=>move(data.homes.find(h=>String(h.id)===e.target.value),'home'));
$('lang').addEventListener('click',()=>{zh=!zh;draw()});
$('reset').addEventListener('click',()=>move(home,'early'));
$('back').addEventListener('click',()=>focusAt(cellId(ending,arm)));
for(const panel of ['old','paired']){
 $(panel).addEventListener('click',()=>{
  paired=panel==='paired';draw();
  txt('status',$('description').textContent+' '+$('measure').textContent);
 });
}
for(const [id,k] of [['early',0],['late',1],['predict',2]]){
 $(id).addEventListener('click',()=>pick(home.original,k,'headline'));
}
function route(){
 parseHash();draw();
 if(arm>=0)$('headline').scrollIntoView({block:'start'});
}
window.addEventListener('hashchange',()=>{if(location.hash!==pageHash())route()});
route();
"""


def render(data, *, standalone=False):
    return shell.render(
        data,
        "Ask now or wait for confirmation?",
        BODY,
        CSS,
        JS,
        standalone=standalone,
    )


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("results"))
    cli.add_argument("--standalone", action="store_true")
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    try:
        data = build(args.root)
        html = render(data, standalone=args.standalone)
        (check if args.verify else create)(
            args.verify or args.out, html.encode("utf-8")
        )
    except (ValueError, LookupError, TypeError, OSError, EOFError, zlib.error) as exc:
        cli.error(str(exc))
    print(len(data["homes"]), "households")


if __name__ == "__main__":
    main()
