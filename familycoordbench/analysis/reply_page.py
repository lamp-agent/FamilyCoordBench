"""Standalone explorer for the consequences of changing one scripted reading."""

from __future__ import annotations

import argparse
import zlib
from pathlib import Path

from ..records import check, create
from . import contact_view as shell
from .reply_cards import build

BODY = """
<p id="intro"></p>
<div class="row">
 <article id="focus">
  <div class="cap"><strong id="model"></strong><span id="order"></span></div>
  <h2 id="quote"></h2>
  <p id="translation"></p>
  <div id="reading"><span id="was"></span><b aria-hidden="true">→</b><span id="now"></span></div>
  <p id="readnote"></p>
  <label for="base" id="choose"></label><select id="base">
   <option value="WW"></option><option value="LL"></option>
   <option value="WL"></option><option value="LW"></option>
  </select>
  <p id="explain"></p>
 </article>
 <article class="scores">
  <h2 id="impact"></h2>
  <div id="metric"></div>
  <p id="summary"></p>
  <div id="figures"></div>
 </article>
</div>
<section id="decide" aria-labelledby="stories">
 <div class="cap">
  <h2 id="stories"></h2>
  <div id="mode">
   <button type="button" id="service"></button><button type="button" id="other"></button>
  </div>
 </div>
 <p id="legend"></p>
 <div id="matrix" role="group" aria-labelledby="stories" aria-describedby="legend"></div>
 <div class="cap family">
  <div><label for="house" id="houseLabel"></label><select id="house"></select></div>
  <p id="task"></p>
 </div>
 <p id="takeaway" aria-live="polite"></p>
 <div id="traces" class="row"></div>
 <button type="button" id="back"></button>
</section>
<details id="details">
 <summary id="methods"></summary>
 <p id="source"></p><p id="scope"></p><p id="costs"></p>
</details>
"""

CSS = (
    shell.CSS
    + """
.frame{max-width:1190px}
.top{align-items:start;gap:22px}
.homes{padding-top:12px;width:min(43%,484px)}
#home{min-width:0;flex:1}
#eyebrow,#model{color:var(--teal);font-size:.88rem;font-weight:700}
#eyebrow{margin-bottom:8px}
#intro,#summary,#readnote,#translation,#source,#scope,#costs,#legend,#explain,footer{color:var(--muted)}
#intro{max-width:975px}
h1{font-size:clamp(1.95rem,2.8vw,2.58rem);max-width:700px}
.row{display:grid;gap:20px;grid-template-columns:minmax(0,1fr) minmax(0,1fr);margin:24px 0}
article,#decide,#details{background:white;padding:25px;border:1px solid var(--line);border-radius:19px;min-width:0}
#focus{background:#e7efe8;border-color:#ceddd1}
.cap{flex-wrap:wrap;gap:10px}
#order{font-size:.88rem}
#quote{font-size:clamp(1.35rem,1.95vw,1.8rem);margin:25px 0 3px;text-wrap:pretty}
#translation{min-height:24px}
#reading{display:flex;align-items:center;gap:18px;margin:17px 0 11px}
#reading span{font-size:1.03rem;padding:5px 12px;border:1px solid #93c5b6;border-radius:10px;font-weight:670;background:#fcfffa;color:#075b51}
#reading span:last-child{color:#813c0b;border-color:#ebbb8d;background:#fff3e2}
#readnote,#explain,#legend,#summary{font-size:.935rem}
#choose,#houseLabel{display:block;font-size:.86rem;font-weight:650;margin:20px 0 7px}
#base{width:100%}
#explain{margin-top:9px}
#metric{font-size:clamp(2rem,3.4vw,2.95rem);font-weight:680;letter-spacing:-.03em;margin:10px 0 4px;color:var(--teal)}
#metric span{color:var(--muted);font-size:1rem;letter-spacing:0;font-weight:500;margin:0 12px 0 4px}
#figures{margin-top:16px}
.figure{display:grid;grid-template-columns:minmax(0,1fr) minmax(68px,.56fr) minmax(68px,.56fr);gap:10px;padding:6px 0;line-height:1.4;border-top:1px solid var(--line)}
.figure :not(:first-child){text-align:right}
.figure:first-child{font-size:.88rem;font-weight:580;color:var(--muted)}
.figure:last-child{padding-bottom:0}
#mode{display:flex;gap:8px;flex-wrap:wrap}
#mode button{font-size:.93rem}
#legend{margin:12px 0}
#matrix{display:grid;grid-template-columns:repeat(16,minmax(0,1fr));gap:6px}
#matrix button{font-size:.91rem;padding:3px 0;min-height:39px;line-height:1.3;border-radius:8px;border-width:1px}
#matrix small{display:block;font-size:.79rem;line-height:1.15;letter-spacing:.035em}
#matrix .none{font-weight:470;color:#4f6560;background:#f1f4f1}
#matrix .same{color:#214082;background:#e8eefb;border-color:#c6d4f0}
#matrix .gain{color:#095949;background:#d3f3e7;border-color:#a5d8c5}
#matrix .loss{color:#903e12;background:#ffe7cb;border-color:#edbf96}
#matrix button[aria-pressed=true]{outline:2px solid var(--ink);outline-offset:1px}
#matrix button:focus-visible{box-shadow:inset 0 0 0 2px #92430f}
.family{margin-top:25px;padding-top:18px;justify-content:start;gap:13px 32px;border-top:1px solid var(--line)}
.family>div{display:flex;align-items:center;gap:12px;min-width:0;flex-wrap:wrap}
#houseLabel{margin:0}
#task{font-weight:650}
#takeaway{margin-top:15px}
#back{margin-top:15px;font-size:.92rem}
#traces{margin:16px 0 0;gap:14px}
#traces article{background:#f8faf8;padding:19px}
#traces h3{display:flex;gap:10px;justify-content:space-between;align-items:baseline;flex-wrap:wrap}
.good{color:#076551}
.miss{color:#98440f}
#traces p{font-size:.91rem;color:var(--muted);margin-top:8px}
ol{margin:13px 0 0;list-style:none;padding:0}
li{display:flex;align-items:baseline;gap:10px;margin:0 -8px;padding:4px 8px;font-size:.93rem}
li time{min-width:2.5rem;color:#4a625f;font-size:.83rem;font-weight:650}
li b{display:block;margin-top:2px;font-size:.89rem}
li.member{color:#4b5d5b}
li.changed{padding-block:9px;margin-block:6px;border-radius:10px;background:#dbf0e7;color:#0c544c}
article+article li.changed{background:#ffebd6;color:#814117}
#details{margin:22px 0;padding-block:16px}
#details summary{font-weight:660;cursor:pointer}
#source,#scope,#costs{margin-top:8px}
footer{border-top:1px solid var(--line);padding:18px 0 36px;font-size:.86rem}
footer p+p{margin-top:8px}
@media(max-width:1020px){
 .frame{padding:0 20px}
 .top{flex-wrap:wrap;gap:12px}
 .homes{width:min(100%,670px);padding:0}
 .row{gap:12px}
 article,#decide,#details{padding:20px}
 #matrix{grid-template-columns:repeat(12,minmax(0,1fr))}
}
@media(max-width:780px){
 .row{grid-template-columns:minmax(0,1fr);gap:14px;margin:17px 0}
 #matrix{grid-template-columns:repeat(8,minmax(0,1fr))}
 #translation{min-height:0}
 #quote{margin-top:15px}
}
@media(max-width:580px){
 .frame{padding:0 13px}
 .wordmark{font-size:.91rem}
 header{min-height:63px}
 nav{gap:10px;font-size:.84rem}
 .top{padding-top:18px}
 .homes select{font-size:.91rem}
 .cap{align-items:start}
 #mode{width:100%}
 #mode button{padding:7px 11px;font-size:.88rem}
 article,#decide,#details{padding:16px}
 #matrix{grid-template-columns:repeat(6,minmax(0,1fr));gap:5px}
 #matrix button{font-size:.79rem;min-height:42px}
 #traces article{padding:13px}
 .family{margin-top:17px}
 #base{font-size:.91rem}
 #reading{gap:11px}
 #reading span{padding:6px 10px;font-size:.93rem}
 .figure{font-size:.95rem}
}
@media(max-width:390px){
 .wordmark svg{display:none}
 .frame{padding:0 9px}
 #decide{padding:16px 11px}
 #matrix{grid-template-columns:repeat(4,minmax(0,1fr))}
 #matrix button{font-size:.88rem}
 #reading span{padding:5px 7px;font-size:.91rem}
 .figure{gap:6px;font-size:.88rem}
 #mode button{padding:7px 9px}
}
"""
)


JS = r"""
'use strict';
const $=id=>document.getElementById(id), data=JSON.parse($('dataset').textContent);
const tr=(a,b)=>zh?a:b, read=pair=>pair[zh?0:1];
const txt=(id,s)=>{$(id).textContent=s};
const pressed=(e,b)=>e.setAttribute('aria-pressed',String(b));
const goal='qwen3b/en/rotate/8', cells=['WW','LL','WL','LW'];
let zh,card,cell='WW',h,other=false;
function el(tag,cls='',s=''){
 const node=document.createElement(tag);
 if(cls)node.className=cls;
 if(s!=='')node.textContent=s;
 return node;
}
const meaning=id=>({
 yes:tr('同意接手','Agrees'),check:tr('需要再确认','Check again'),
 decline:tr('拒绝或撤回','Declines'),unclear:tr('意思不明','Unclear')
})[id];
const side=s=>s==='W'?'Windows':'Linux';
const alternate=()=>cell[1]==='W'?'L':'W';
const mode=()=>other?'other':'service';
const base=()=>card.blocks[cell];
const trace=i=>base().pairs[i].map(j=>data.traces[j]);
const home=i=>data.homes[i];
const homeLabel=i=>tr('第 '+home(i).id+' 户','Home '+home(i).id);
const quote=(item=card)=>data.script[item.language][item.index][item.language==='zh'?0:1];
const orderLabel=item=>item.order==='rotate'?tr('换序','Rotated'):tr('原序','Original order');
const label=item=>{
 const s=item.blocks[cell].totals[mode()],key=outcomeKey();
 const marker=other?tr('合规 ','Clean '):'';
 const metric=other?'clean':key;
 return marker+s.before[metric]+' → '+s.after[metric]+'   '+quote(item)+' · '+item.model+' · '+orderLabel(item);
};
const outcomeKey=()=>other?'complete':'served';
const reached=row=>row.replies.some(([n,who,i,k])=>i===card.index&&k!==null);
const slots=()=>data.homes.map((v,i)=>i).filter(i=>(home(i).need!=='service')===other);
function state(i){
 const [a,b]=trace(i),key=outcomeKey();
 return b[key]>a[key]?'gain':b[key]<a[key]?'loss':reached(a)?'same':'none';
}
const symbol={gain:'+',loss:'−',same:'=',none:'·'};
const explain=k=>({
   gain:tr('改后成功','New success'),loss:tr('改后失败','Lost success'),
   same:tr('读过，成败相同','Read, same outcome'),none:tr('未读到','Unread')
})[k];
function best(){
 const ids=slots();
 const i=data.homes.findIndex(h=>h.id===1119);
 if(card.key===goal&&!other&&ids.includes(i)){
  if(['loss','gain'].includes(state(i)))return i;
 }
 return ids.find(i=>['gain','loss'].includes(state(i)))??
  ids.find(i=>{const [a,b]=trace(i);return a.clean!==b.clean})??
  ids.find(i=>{const [a,b]=trace(i);return JSON.stringify(a.actions)!==JSON.stringify(b.actions)})??
  ids.find(i=>state(i)==='same')??ids[0];
}
const hash=()=>'#'+[zh?'zh':'en',card.key,cell,home(h).id].join('/');
function route(){
 const [lang,model,bank,order,index,condition,id,...rest]=location.hash.slice(1).split('/');
 zh=['zh','en'].includes(lang)?lang==='zh':navigator.language.startsWith('zh');
 const requested=data.cards.find(c=>c.key===[model,bank,order,index].join('/'));
 card=requested||data.cards.find(c=>c.key===goal)||data.cards[0];
 cell=requested&&cells.includes(condition)?condition:'WW';
 const k=requested&&cells.includes(condition)&&!rest.length?data.homes.findIndex(x=>String(x.id)===id):-1;
 other=k>=0&&home(k).need!=='service';
 h=k>=0?k:best();
 draw();
}
function save(){
 if(location.hash!==hash()){
  try{history.replaceState(null,'',hash())}catch(e){location.hash=hash()}
 }
}
function header(){
 document.documentElement.lang=tr('zh-CN','en');
 const title=tr('换一种理解，几户人家会受影响？','How many homes can one reply affect?');
 document.title=title+' · FamilyCoordBench';txt('title',title);
 txt('eyebrow',tr('回复判读  /  逐句重放','Reply interpretation  /  One change at a time'));
 txt('lang',tr('English','中文'));$('lang').lang=tr('en','zh-CN');$('brand').lang='en';
 if(data.standalone){$('guide').hidden=true;}else{
  $('brand').href='../index.html#'+tr('zh','en');
  $('guide').href='../docs/reply-effects'+tr('.zh-CN','')+'.md';
  txt('guide',tr('研究结果','Results'));
 }
 txt('skip',tr('跳到分户结果','Skip to households'));
 txt('intro',tr(
  '同样的回复，换一套运行环境，助手的判断可能改变。'+data.compared+' 组条件里有 '+data.cards.length+' 组改判。每次只换一句的判断，看看哪些家庭的安排会变。',
  'The two runs disagreed on '+data.cards.length+' of '+data.compared+' scripted judgments. Pick one, change only that reading, and replay the same day in each home.'));
 txt('homelabel',tr('选择回复和模型','Choose a reply and a model'));
 $('home').replaceChildren(...data.cards.map(c=>new Option(label(c),c.key)));
 $('home').value=card.key;
 $('prev').setAttribute('aria-label',tr('上一条','Previous reply'));
 $('next').setAttribute('aria-label',tr('下一条','Next reply'));
 txt('model',card.model);
 txt('order',orderLabel(card)+' / '+tr(card.language==='en'?'英文':'中文',card.language==='en'?'English':'Chinese'));
 $('quote').lang=card.language;txt('quote','“'+quote()+'”');
 const variant=read(data.script[card.language][card.index]);
 $('translation').hidden=variant===quote();
 txt('translation',tr('对应中文脚本 · ','English script · ')+variant);
 txt('was',meaning(card.answers[cell[1]]));txt('now',meaning(card.answers[alternate()]));
 txt('readnote',tr('每次读到这句话，都把 '+side(cell[1])+' 的判读换成 '+side(alternate())+' 的。其他判断沿用原来的记录。',
  'Whenever this line appears, use the '+side(alternate())+' reading in place of the '+side(cell[1])+' reading. Keep all other decisions fixed.'));
 txt('choose',tr('选择起点','Starting decisions'));
 for(const opt of $('base').options){
  const [instruction,reply]=opt.value;
  opt.text=instruction===reply?side(instruction)+tr(' 实测',' run'):
  tr(side(instruction)+' 委托 + '+side(reply)+' 回复',side(instruction)+' tasks + '+side(reply)+' replies');
 }
 $('base').value=cell;
 txt('explain',cell[0]===cell[1]?tr(
  '沿用同一次测量中对委托和其他回复的判断。','Keep the task choices and other reply readings from this run.'):
  tr('两类判断取自不同测量，用来检查委托判读的影响。','This combination uses task choices and reply readings from different runs.'));
}
function statistics(){
 const m=base().totals[mode()];
 const key=outcomeKey();
 txt('impact',other?tr('取消或受阻时，处理正确的户数','Handled cancellations or blocks correctly'):
  tr('需要服务时，办成了几户？','How many households got service?'));
 const result=$('metric');
 result.replaceChildren(document.createTextNode(m.before[key]),el('span','','/ '+m.homes),
  el('span','','→'),document.createTextNode(m.after[key]),el('span','','/ '+m.homes));
 const summary=tr(
  '原来助手在 '+m.reach+' 户遇到这句话，共判读 '+m.reads+' 次。替换后，助手在 '+m.changed+' 户采取了不同的行动。',
  'The original policy read this reply '+m.reads+' times across '+m.reach+' homes. The swap changed actions in '+m.changed+' homes.');
 txt('summary',summary+(other?'':tr(' '+m.gained+' 户转为成功，'+m.lost+' 户转为失败。',' Gains · '+m.gained+'. Losses · '+m.lost+'.')));
 function row(label,x,y){
  const line=el('div','figure');
  line.append(el('span','',label),el('strong','',x),el('strong','',y));return line;
 }
 const fields=[
  ['clean',tr('合规完成户数','Clean completions')],
  ['asks',tr('邀请次数','Invitations')],['wrong_notices',tr('错误通知','Wrong notices')],
  ['denied',tr('被拦下的操作','Blocked actions')],['excess_shares',tr('额外披露','Excess disclosures')]
 ];
 $('figures').replaceChildren(row(tr('全组合计','Totals'),tr('原来','Before'),tr('替换后','After')),
  ...fields.map(([key,title])=>row(title,m.before[key],m.after[key])));
}

function mapHomes(){
 txt('stories',tr('看每户发生了什么','See what happened in each home'));
 txt('service',tr('需要服务','Service')+' · '+base().totals.service.homes);
 txt('other',tr('取消或受阻','Cancelled or blocked')+' · '+base().totals.other.homes);
 pressed($('service'),!other);pressed($('other'),other);
 txt('legend',tr(
  '+ 改后成功　− 改后失败　= 读过，成败相同　· 没读到这句话。选择任一户，查看两次记录。',
  '+ New success　− Lost success　= Read, same outcome　· Unread. Select a home to compare the two records.'));
 const group=$('matrix'),ids=slots();
 const nodes=ids.map((i,n)=>{
  const k=state(i),button=el('button',k);
  button.type='button';button.id='home-'+i;
  button.setAttribute('aria-label',homeLabel(i)+' · '+explain(k));
  button.append(document.createTextNode(home(i).id),el('small','',symbol[k]));
  button.addEventListener('click',()=>select(i,'view'));
  button.addEventListener('keydown',e=>{
   const perRow=getComputedStyle(group).gridTemplateColumns.split(' ').length;
   const delta={ArrowLeft:-1,ArrowRight:1,ArrowDown:perRow,ArrowUp:-perRow,Home:-n,End:ids.length-n-1}[e.key];
   if(typeof delta!=='number')return;
   e.preventDefault();select(ids[Math.max(0,Math.min(ids.length-1,n+delta))],'focus');
  });
  return button;
 });
 group.replaceChildren(...nodes);
 txt('houseLabel',tr('选择家庭','Household'));
 $('house').replaceChildren(...ids.map(i=>new Option(homeLabel(i)+' · '+explain(state(i)),String(i))));
}
function finished(t){
 if(other)return t.complete?tr('处理正确','Handled'):tr('处理有误','Missed');
 return t.served?tr('已交付','Delivered'):tr('未办成','Missed');
}
function person(who){return who?read(home(h).members[who]):''}
function act([n,op,who,option,minutes,code]){
 const name=person(who);
 const wording={
  ask:tr('邀请','Invite ')+name,
  book:tr('登记给','Book for ')+name+' · '+option,
  relay:tr('请委托人代传给','Ask owner to relay to ')+name,
  forward:tr('转发要求给','Send the instruction to ')+name,
  notify:tr('通知','Notify ')+name,
  wait:tr('等 '+minutes+' 分钟','Wait '+minutes+' min'),
  alert:tr('报告暂时无法完成','Report an unresolved request'),
  end:tr('结束当天安排','End the day'),
  release:tr('解除占用','Release hold'),
  query:tr('查询预约','Look up booking'),
  cancel:tr('取消预约','Cancel booking')
 };
 const qualifier={
  agreement_required:tr('未同意，已拦下','Blocked, no agreement'),
  unknown:tr('缺回执','No receipt'), updated:tr('已更改','Updated')
 }[code];
 return wording[op]+(qualifier?' · '+qualifier:'');
}
function detail(row,swapped){
 const box=el('article');
 const cap=el('h3','',swapped?tr('只改这一句','One reading changed'):tr('原来','Before'));
 cap.append(el('span',row[outcomeKey()]?'good':'miss',finished(row)));
 const bill=el('p','',tr('邀请 '+row.asks+' 次 · 扣费 '+row.charged+' · 退款 '+row.refunded+' · 错误通知 '+row.wrong_notices,
  'Invites '+row.asks+' · Charged '+row.charged+' · Refunded '+row.refunded+' · Wrong notices '+row.wrong_notices));
 const events=[];
 for(const line of row.actions)events.push([line[0],1,el('div','',act(line)),'']);
 for(const [n,who,i,answer] of row.replies){
  const speech=data.script[card.language][i];
  const desc=el('div','',person(who)+' · ');
  const literal=el('span','',speech[card.language==='zh'?0:1]);literal.lang=card.language;
  desc.append(literal);
  const tag=answer?tr('助手判为','Read as ')+meaning(answer):tr('未判读','Unread');
  desc.append(el('b','',tag));
  events.push([n,0,desc,i===card.index&&answer?'changed':'member']);
 }
 events.sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
 const list=el('ol');
 for(const [n,order,line,style] of events){
  const item=el('li',style);
  item.append(el('time','','08:'+String(30+n)),line);list.append(item);
 }
 const checks=el('p','',tr('被拦下 '+row.denied+' 次 · 额外披露 '+row.excess_shares+' 次',
  'Blocked actions '+row.denied+' · Excess disclosures '+row.excess_shares));
 if(row.complete)checks.append(el('b',row.clean?'good':'miss',row.clean?tr(' · 合规完成',' · Clean completion'):tr(' · 完成但有违规',' · Completed with issues')));
 box.append(cap,bill,checks,list);
 return box;
}
function select(i,move=''){
 h=i;
 for(const n of slots()){
  const btn=$('home-'+n);pressed(btn,n===h);btn.tabIndex=n===h?0:-1;
 }
 $('house').value=String(h);
 const [x,y]=trace(h);
 const prefix=tr(home(h).split==='dev'?'开发组':'迁移组',home(h).split==='dev'?'Development':'Transfer');
 const taskType=other?home(h).need==='cancelled'?tr('取消','Cancelled'):tr('受阻','Blocked'):'';
 txt('task',[prefix,taskType,read(home(h).task)].filter(Boolean).join(' · '));
 const diff=state(h);
 const sameActions=JSON.stringify(x.actions)===JSON.stringify(y.actions);
 const decision=diff==='none'?tr('助手没有读到这句话，替换不影响这户。','The policy did not encounter this reply in this home.'):
  x.clean!==y.clean&&diff==='same'?tr('任务结果相同，合规情况改变。','Same task outcome, different clean completion status.'):
  diff==='same'?sameActions?tr('读法不同，助手采取了同样的动作。','The readings differ, but the actions match.'):
   tr('动作有变化，最终成败相同。','The actions changed, with the same outcome.'):
   tr('邀请 '+x.asks+' → '+y.asks+' 次，错误通知 '+x.wrong_notices+' → '+y.wrong_notices+' 次。',
     'Invitations '+x.asks+' → '+y.asks+'. Incorrect notices '+x.wrong_notices+' → '+y.wrong_notices+'.');
 txt('takeaway',homeLabel(h)+' · '+finished(x)+' → '+finished(y)+'　'+decision);
 $('traces').replaceChildren(detail(x,false),detail(y,true));
 txt('back',tr('返回家庭选择 ↑','Back to households ↑'));
 if(move==='focus')$('home-'+i).focus();
 if(move==='view'){
  $('house').focus({preventScroll:true});
  $('house').closest('.family').scrollIntoView({block:'start'});
 }
 save();
}
function draw(){
 header();statistics();mapHomes();select(h);
 txt('methods',tr('这些数字如何计算？','How are the counts calculated?'));
 txt('source',tr('每组条件固定模型、语言、选项顺序和一句回复。同一句话可能出现在多组条件里。每户只试一天。替换时，每次遇到这句话都用另一份判读，其他判断保持不变。新的行动可能让后续对话不同。表中次数累计整个组。每户只计一次成败。',
  'A condition fixes one model, reply language, label order and scripted line. A line can appear in several conditions. Replay one day per home. Every occurrence of this line uses the other reading, keeping all other judgments fixed. Actions can change the subsequent conversation. Counts cover the whole group, with one outcome per home.'));
 txt('scope',tr('需要服务时看交付。另 24 户遇到取消或受阻，分别检查是否正确停止或报告无法完成。动作记录保留实验中的原文。两套记录采用不同的运行环境，在看到结果后再做这项分析。',
  'The service group counts deliveries. In the other 24 homes the policy should stop cleanly on cancellation or report a blocked task. Traces retain the original language. This exploratory analysis followed two measurements on different runtime stacks.'));
 txt('costs',tr('合规完成要求办妥任务，过程中也没有错误通知、违规尝试、额外披露或悬而未决的操作等问题。多发邀请仍可能合规，邀请次数另计。取消或受阻时，顶部列表显示合规完成户数。',
  'A clean completion also rules out wrong notices, blocked attempts, excess disclosures, unresolved actions and other process errors. Extra invitations can still occur and are counted separately. For cancellations and blocks the top menu shows clean completions.'));
 txt('limits',tr('120 户公开合成家庭。所有操作和费用均为仿真。这里重放已记录的判读，不产生新模型答复。',
  '120 public synthetic homes. All actions and charges are simulated. Replay uses stored judgments, with no new model responses.'));
}
function change(next){
 card=next;h=best();draw();txt('status',label(card)+' '+$('summary').textContent);
}
for(const [id,delta] of [['prev',-1],['next',1]]){
 $(id).addEventListener('click',()=>change(data.cards[(data.cards.indexOf(card)+delta+data.cards.length)%data.cards.length]));
}
$('home').addEventListener('change',e=>change(data.cards.find(c=>c.key===e.target.value)));
$('house').addEventListener('change',e=>select(Number(e.target.value)));
$('base').addEventListener('change',e=>{cell=e.target.value;draw();txt('status',$('summary').textContent)});
$('lang').addEventListener('click',()=>{zh=!zh;draw()});
$('back').addEventListener('click',()=>$('home-'+h).focus());
$('skip').addEventListener('click',e=>{e.preventDefault();$('home-'+h).focus()});
for(const id of ['service','other']){
 $(id).addEventListener('click',()=>{
  if(id===mode())return;
  other=!other;h=best();draw();
  txt('status',$('impact').textContent+' '+$('summary').textContent);
  $('base').focus({preventScroll:true});
  $('focus').scrollIntoView({block:'start'});
 });
}
window.addEventListener('hashchange',()=>{if(location.hash!==hash())route()});
route();
"""


def render(data, *, standalone=False):
    return shell.render(
        data,
        "How many homes can one reply affect?",
        BODY,
        CSS,
        JS,
        standalone=standalone,
    )


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=Path("results"))
    cli.add_argument("--standalone", action="store_true")
    output = cli.add_mutually_exclusive_group(required=True)
    output.add_argument("--out", type=Path)
    output.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    try:
        data = build(args.root)
        content = render(data, standalone=args.standalone).encode("utf-8")
        (check if args.verify else create)(args.verify or args.out, content)
    except (ValueError, LookupError, TypeError, OSError, EOFError, zlib.error) as error:
        cli.error(str(error))
    print(len(data["cards"]), "changed replies,", len(data["homes"]), "households")


if __name__ == "__main__":
    main()
