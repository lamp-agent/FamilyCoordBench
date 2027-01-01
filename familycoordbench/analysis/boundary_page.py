"""See when a one-minute overlap changes the best person to ask."""

from __future__ import annotations

from . import contact_view as view
from .boundary_view import build


def render(data, *, standalone=False):
    return view.render(
        data, "Does one minute change the choice?", BODY, CSS, JS, standalone=standalone
    )


BODY = """<p id="goal"></p>
<div class="toolbar">
<div><label id="mode" for="record"></label><select id="record"></select></div>
<div><label id="layout" for="order"></label><select id="order"></select></div>
<button type="button" id="reveal"></button>
</div>
<section id="metrics" hidden class="card" aria-labelledby="strategy">
<h2 id="strategy"></h2><p id="summary"></p><p class="muted" id="info"></p>
<div class="actions"><button type="button" id="mistake"></button><button type="button" id="different"></button></div>
</section>
<div class="grid">
<section class="card" id="switches" aria-labelledby="situations">
<h2 id="situations"></h2><p class="muted" id="instructions"></p>
<div id="matrix"></div><p id="progress" class="muted"></p><div id="focus"></div><p id="simultaneous" class="muted"></p>
</section>
<section class="card" id="decide" tabindex="-1" aria-labelledby="selection">
<p id="first"></p><h2 id="selection"></h2><p id="possible" class="muted"></p>
<div id="choices" role="group" aria-labelledby="selection"></div>
<button id="terms" type="button"></button>
<div id="answer" hidden><p id="verdict"></p><button type="button" id="inspect"></button></div>
</section>
</div>
<section class="card" aria-labelledby="work">
<div class="cap"><h2 id="work" tabindex="-1"></h2><p id="budget"></p></div>
<div id="jobs"></div><p id="rules" class="muted"></p>
</section>
<section id="compare" class="card" hidden aria-labelledby="why" tabindex="-1">
<h2 id="why"></h2><p id="change"></p>
<div id="losses"></div><div id="expectation"></div>
<div class="cap"><h3 id="assigned"></h3><div class="tabs" id="people" role="group" aria-labelledby="assigned"></div></div>
<div id="routes"></div><p id="equal" class="muted"></p>
<div class="actions"><button type="button" id="revisit"></button><button type="button" id="advance"></button></div>
</section>
<details class="card"><summary id="original"></summary><pre id="question" lang="zh-CN"></pre></details>
"""

CSS = (
    view.CSS
    + """
#eyebrow,#first{color:var(--teal);font-weight:680;font-size:.91rem;letter-spacing:.015em;margin-bottom:5px}
h1{font-size:clamp(1.85rem,3.25vw,2.43rem)}
#goal{max-width:74ch}
#private{background:var(--cream);color:#74340b;border-radius:8px;padding:8px 12px;margin-bottom:10px}
.homes select{font-size:.94rem}
.square{width:42px;padding:4px;font-size:1.35rem}
.toolbar,.toolbar>div,.actions{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.toolbar{margin:16px 0;gap:11px 24px}
.toolbar label{font-weight:620;font-size:.95rem}
.toolbar select{font-size:.94rem}
#reveal,#advance,#inspect{background:var(--teal);color:white;border-color:var(--teal)}
#reveal{margin-left:auto}
#reveal:hover,#advance:hover,#inspect:hover{background:#16483e}
button:disabled{cursor:default;opacity:.7}
.grid{display:grid;grid-template-columns:1.23fr 1fr;gap:16px}
.card{background:white;border:1px solid var(--line);border-radius:17px;padding:19px 22px;margin-bottom:16px;min-width:0}
.muted,footer,details,pre,#focus{font-size:.92rem;color:var(--muted)}
.muted{margin-top:5px}
#budget,#summary{font-weight:670;color:var(--teal)}
#summary{margin-top:8px}
.actions{margin-top:14px}
#matrix{margin:12px 0 8px}
table{border-collapse:separate;border-spacing:5px;width:100%;table-layout:fixed;line-height:1.34}
th,td{padding:0;text-align:center;font-size:.9rem}
th{color:var(--muted);font-weight:590}
thead th{padding:3px 1px}
th:first-child{width:24%;text-align:left}
tbody th{color:var(--ink)}
td button{display:grid;align-content:center;justify-items:center;width:100%;min-height:53px;padding:6px 2px;line-height:1.24}
td small{font-size:.81rem;font-weight:540;margin-top:3px}
td .wrong,.option.wrong{border-color:#c86322;background:#fff5e9;color:#883b0b}
td button[aria-pressed=true]{background:#dbf4eb;border-color:var(--teal);color:#064f46;box-shadow:inset 0 0 0 1.5px var(--teal)}
td .wrong[aria-pressed=true]{background:#ffebd6;color:#843709;box-shadow:inset 0 0 0 1.5px var(--orange);border-color:var(--orange)}
#focus{display:grid;gap:8px;margin-top:14px}
.closeup{background:#f7f8f7;border-radius:10px;padding:10px 14px}
.closeup p{display:flex;flex-wrap:wrap;justify-content:space-between;gap:0 10px}
.closeup strong{color:var(--ink);font-weight:660}
.closeup svg{display:block;width:100%;max-height:54px;margin:6px 0}
#choices{display:grid;gap:7px;margin-top:14px}
.option{text-align:left;display:grid;grid-template-columns:32px 1fr auto;gap:9px;align-items:center;padding:10px 13px}
.option[aria-pressed=true]{color:var(--ink);background:var(--soft);border:2px solid var(--teal);padding:9px 12px}
.option.wrong[aria-pressed=true]{background:#fff3e2;border-color:var(--orange)}
.option small{display:block;font-weight:460;color:var(--muted);margin-top:3px;font-size:.87rem}
.option .key,.index{display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;background:#f0f3f3;border-radius:8px;font-weight:670;color:var(--ink)}
.option.right .key{background:var(--teal);color:#fff}
.option .points{font-size:.95rem;text-align:right;color:var(--teal)}
#answer{margin:12px 0 1px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px;font-size:.95rem}
#verdict{flex:1 1 175px}
#jobs{display:grid;grid-template-columns:repeat(3,1fr);gap:9px;margin:14px 0}
.job{background:#f6f7f5;border:1px solid #ecf0ef;border-radius:11px;padding:14px;line-height:1.43}
.job:first-child{margin-left:0}
.job.timed{background:#eef8f3;border-color:#c4e2d9}
.job .index{background:#e5ebe9;width:25px;height:25px;margin-right:7px}
.timed .index{background:var(--teal);color:white}
.job p{margin:7px 0}
.job .slots{display:flex;flex-wrap:wrap;gap:4px 10px;font-size:.93rem;font-weight:585}
.slots b{color:var(--teal);font-weight:715}
#rules{max-width:96ch}
#why,#change{margin-bottom:7px}
#losses p{background:var(--cream);color:#6c3410;padding:10px 13px;border-left:4px solid #c65c18;line-height:1.55;margin:9px 0}
#terms{color:var(--teal);border:0;font-size:.9rem;padding:8px 1px;line-height:1.4}
#progress:empty{display:none}
#expectation{background:#f5f7f5;border-radius:10px;padding:9px 11px;margin:15px 0}
#expectation th:first-child{width:28%}
#expectation td{padding:6px 0}
#expectation .lead{background:var(--teal);color:white;border-radius:6px;font-weight:670}
#expectation .now{font-weight:720}
.cap,.tabs{flex-wrap:wrap}
#routes{display:grid;grid-template-columns:1fr 1fr;gap:13px;margin:14px 0}
.route{border:1px solid var(--line);border-radius:11px;padding:15px}
.route p{margin-top:8px}
.route h3{color:var(--teal);font-size:1rem}
.route .line{border-top:1px solid var(--line);padding-top:8px}
.route strong{display:block}
summary{font-weight:640;cursor:pointer}
pre{font-family:inherit;white-space:pre-wrap;line-height:1.7}
footer{padding:0 0 32px}
.attribution{margin-top:13px}
.attribution p{margin-top:8px}
@media(max-width:900px){
 .grid{grid-template-columns:1fr 1fr}
 .frame{padding:0 16px}
 .card{padding:17px}
 .top{flex-wrap:wrap;align-items:center}
 .job{padding:10px}
 .toolbar{gap:9px 16px}
 .option{padding:10px 11px}
 .option[aria-pressed=true]{padding:9px 10px}
 .option small{font-size:.84rem}
}
@media(max-width:780px){
 .grid,#routes,#jobs{grid-template-columns:1fr;gap:0}
 .route,.job{margin-top:8px}
 .top{padding:18px 0 10px}
 #reveal{margin-left:0}
 .cap{gap:9px}
 header{min-height:60px}
 nav{gap:10px}
 .wordmark,.wordmark[href]{font-size:.91rem;gap:6px}
 .wordmark svg{width:24px}
 #matrix{margin:10px -5px 0}
 #expectation{margin:13px -6px;padding:7px}
 th,td{font-size:.87rem}
}
@media(max-width:460px){
 .frame{padding:0 11px}
 .card{padding:15px 13px}
 h1{font-size:1.75rem}
 .toolbar{gap:8px}
 .toolbar>div{gap:5px}
 .toolbar label,.toolbar select,#reveal{font-size:.9rem}
 th:first-child{width:22%}
 .closeup{padding:10px}
 #guide{font-size:.85rem}
 nav{gap:7px}
 #lang{padding:7px;min-height:40px}
 .wordmark,.wordmark[href]{font-size:.86rem;gap:4px}
 .wordmark svg{width:20px}
}
@media(max-width:365px){
 header{flex-wrap:wrap;gap:5px;padding:8px 0}
 table{border-spacing:3px}
 .option{gap:5px}
 td button{font-size:.86rem}
 .homes{gap:5px;flex-wrap:wrap}
}
@media(forced-colors:active){
 button[aria-pressed=true],.option.right,.lead{outline:2px solid Highlight}
}
"""
)

JS = (
    view.JS
    + r"""
let reveal=false;
const practice=Array(6).fill(-1);
const names = () => tr(['间隔 1 分钟','首尾相接','重叠 1 分钟'],['1 min apart','Touching','1 min overlap']);
const phase = i => names()[Math.floor(i/2)];
const job = j => tr('任务 '+(j+1),'Job '+(j+1));
const win = i => best(home.cases[i]);
const slot = i => tr(['早场','晚场'],['early','late'])[i];
const index = (h,i,o) => data.homes.indexOf(h)*36+i*6+data.orders.indexOf(o);
const chosen = (h,i,o,s) => letters.indexOf(s.letters[index(h,i,o)]);
const whom = (c,o,k) => c.options[letters.indexOf(o[k])].who;
function decision(h,i,o,s){
  const c=h.cases[i], k=chosen(h,i,o,s);
  const who=whom(c,o,k);
  const correct=avg(c.options[letters.indexOf(o[k])])===Math.max(...c.options.map(avg));
  return {k,who,correct};
}
function source(i){
  const lines=home.cases[i].lines;
  const suffix=[...order].map((key,k)=>letters[k]+lines[5+letters.indexOf(key)].slice(1));
  return data.system+'\n\n'+[...lines.slice(0,5),...suffix].join('\n');
}
function fullChoice(c,k){return letters[k]+' · '+person(at(c,k).who)}
function setFocus(id){
  $(id).focus({preventScroll:true});
  $(id).scrollIntoView({block:'nearest'});
}
function hash(){return '#'+[zh?'zh':'en',home.id,scene,order].join('/')}
function readHash(){
  const parts=location.hash.slice(1).split('/');
  const found=data.homes.find(h=>String(h.id)===parts[1]);
  const valid=parts.length===4&&found&&/^[0-5]$/.test(parts[2])&&data.orders.includes(parts[3])&&['zh','en'].includes(parts[0]);
  zh=valid||location.hash==='#zh'||location.hash==='#en'?parts[0]==='zh':navigator.language.toLowerCase().startsWith('zh');
  home=valid?found:data.homes.find(h=>h.id===1014);
  scene=valid?Number(parts[2]):2;
  order=valid?parts[3]:'ABC';
  choice=shown=-1;
  practice.fill(-1);
  reveal=false;
}
function activate(h,i,o,id){
  if(home!==h||order!==o||series)practice.fill(-1);
  home=h;scene=i;order=o;choice=practice[scene];shown=-1;
  draw();
  if(id)setFocus(id);
  txt('status',home.id+' · '+phase(scene)+' · '+person(home.first)+' '+reply(cell().reply));
}
function shift(step,id){
  const homes=data.homes;
  activate(homes[(homes.indexOf(home)+step+homes.length)%homes.length],scene,order,id);
}
function seek(field){
  const start=index(home,scene,order);
  for(let step=1;step<=data.questions;step++){
    const n=(start+step)%data.questions;
    const h=data.homes[Math.floor(n/36)], i=Math.floor((n%36)/6), o=data.orders[n%6];
    if(field==='mistake'){
      if(!decision(h,i,o,series).correct){activate(h,i,o,field);return}
    }else if(Math.floor(start/6)!==Math.floor(n/6)||step===data.questions){
      const choices=data.orders.map(k=>decision(h,i,k,series));
      const alt=choices.findIndex(r=>r.who!==choices[0].who);
      if(alt!==-1){activate(h,i,data.orders[alt],field);return}
    }
  }
}
function controls(){
  const labels={
    most_available:tr('可选场次最多','Most available'),
    start_gap:tr('只看档期和开始时间等线索','Start-time rule'),
    without_minute:tr('看不到时长变化','No duration change visible'),
    without_reply:tr('看不到首答','First reply hidden'),
    endpoint_matches:tr('只保留结束与开始是否相等','Exact matches only'),
    submission:tr('本地答题记录','Your answers')
  };
  txt('mode',tr('查看','View'));
  txt('layout',tr('选项顺序','Order'));
  selectItems($('record'),[[tr('自己试做','Try it yourself'),''],...data.series.map(s=>[labels[s.kind],s.kind])],series?series.kind:'');
  selectItems($('order'),data.orders.map(k=>[k,k]),order);
  txt('reveal',series?tr('自己试做','Try it yourself'):reveal?tr('隐藏答案','Hide answers'):tr('看六格答案','Show all six answers'));
  $('metrics').hidden=!series;
  if(!series)return;
  const notes={
    most_available:tr('把两种可能答复的可选场次相加，平手取靠前的人。','Add up available slots across the two replies and break ties by display order.'),
    start_gap:tr('用可能答复、任务分值和开始时间排序，忽略所有结束时间。','Rank availability, task values and start times. Ignore all end times.'),
    without_minute:tr('已知全部分数。固定家庭和首答，在三种时长下始终找同一个人，使总得分最高。','With all payoffs known, choose one person per home and first reply to maximize points across durations.'),
    without_reply:tr('已知全部分数。固定家庭和时长，在两种首答下始终找同一个人，使总得分最高。','With all payoffs known, choose one person per home and duration to maximize points across replies.'),
    endpoint_matches:tr('事后查看答案。用是否与其他任务的开始时间相等来替代结束时间，其余文字保留。相同输入取最常见的正确项。','Retrospective lookup. Replace each end with its exact matches to other starts, retain the rest of the text and take the most frequent correct letter.'),
    submission:tr('选择按题号匹配。整组通过要求同一顺序下六格都选对。','Choices are matched by question ID. A complete set needs all six answers right in the same order.')
  };
  const totals=series.counts;
  txt('strategy',labels[series.kind]);
  txt('summary',tr('整组通过 ','Complete sets ')+totals.tables_correct+'/192 · '+tr('单题选对 ','Correct choices ')+totals.correct+'/1,152 · '+tr('整户通过 ','Perfect homes ')+totals.perfect_homes+'/32');
  txt('info',notes[series.kind]);
  txt('mistake',tr('下一道错题','Next error'));
  txt('different',tr('下一组换序后改选他人','Next change under reordering'));
  $('mistake').disabled=totals.correct===data.questions;
  $('different').disabled=totals.stable===192;
}
function contrast(){
  const first=person(home.first);
  txt('situations',tr('换一份答复，或改一分钟','Change the reply or the duration'));
  txt('instructions',tr('只改'+job(home.moved)+' 早晚两场的结束时间。点任一格切换题目。','Only the two end times for '+job(home.moved)+' change. Choose a cell to see that case.'));
  const table=el('table'), head=table.createTHead().insertRow(), body=table.createTBody();
  [first,...names()].forEach(label=>{const th=el('th','',label);th.scope='col';head.append(th)});
  for(let r=0;r<2;r++){
    const row=body.insertRow();
    const title=r===0&&!zh?'No slots':reply(home.cases[r].reply);
    const th=el('th','',title);th.scope='row';row.append(th);
    for(let p=0;p<3;p++){
      const i=2*p+r,c=home.cases[i],active=i===scene,target=win(i);
      const candidate=series?chosen(home,i,order,series):practice[i];
      const solved=reveal||series||candidate!==-1;
      const personName=person(at(c,target).who);
      const button=el('button');
      button.id='case-'+i;button.type='button';press(button,active);
      let desc=title+' · '+phase(i)+' · ';
      if(solved){
        const wrong=candidate!==-1&&target!==candidate;
        const result=wrong?letters[candidate]+' → '+letters[target]:letters[target]+' · '+personName;
        desc+=(candidate===-1?'':tr('选了 ','Chose ')+fullChoice(c,candidate)+' · ')+tr('最优 ','Best ')+fullChoice(c,target);
        button.append(el('span','',result));
        if(wrong){button.classList.add('wrong');button.append(el('small','',personName))}
        if(!wrong&&candidate!==-1)button.append(el('small','',tr('选对','Correct')));
      }else{
        const time=clock(c.tasks[home.moved].slots[home.seams[0][0]][1]);
        button.append(el('span','',time),el('small','',active?tr('当前','Current'):tr('结束','End')));
        desc+=time;
      }
      button.setAttribute('aria-label',desc);
      button.addEventListener('click',()=>activate(home,i,order,button.id));
      row.insertCell().append(button);
    }
  }
  $('matrix').replaceChildren(table);
  const tries=series?home.cases.map((_,i)=>chosen(home,i,order,series)):practice;
  const attempted=tries.filter(k=>k!==-1).length, correct=tries.filter((k,i)=>k===win(i)).length;
  txt('progress',attempted===0?'':tr('本组已答 '+attempted+'/6，选对 '+correct+' 题。','This set · '+attempted+'/6 tried, '+correct+' correct.')+
    (correct===6?tr('整组通过。',' Complete set.'):tr(' 箭头从所选项指向最优项。',' Arrows show chosen → best.')));
  $('focus').replaceChildren();
  for(const [own,j,k,t] of home.seams){
    const end=cell().tasks[home.moved].slots[own][1];
    const delta=end-t;
    const box=el('div','closeup');
    const firstLine=el('p');
    firstLine.append(el('strong','',job(home.moved)+' · '+slot(own)),el('span','',tr(clock(end)+' 结束','Ends '+clock(end))));
    const secondLine=el('p');
    secondLine.append(el('strong','',job(j)+' · '+slot(k)),el('span','',tr(clock(t)+' 开始','Starts '+clock(t))));
    const fig=svg('svg',{viewBox:'0 0 400 52','aria-hidden':'true',preserveAspectRatio:'none'});
    const x=200+delta*40;
    fig.append(svg('rect',{x:0,y:4,width:x,height:17,rx:4,fill:'#096358'}),
               svg('rect',{x:200,y:31,width:200,height:17,rx:4,fill:'#405991'}));
    if(delta!==0)fig.append(svg('rect',{x:Math.min(200,x),y:0,width:40,height:52,fill:delta>0?'#d86918':'#52716b',opacity:'.18'}));
    [x,200].forEach(a=>fig.append(svg('path',{d:'M'+a+' 0V52',stroke:delta>0?'#994100':'#395650','stroke-width':'1.6','stroke-dasharray':'4 3'})));
    box.append(firstLine,fig,secondLine);$('focus').append(box);
  }
  txt('simultaneous',phase(scene)+' · '+tr('图中只画交界前后各 5 分钟，完整时间见下方任务。','The diagram shows five minutes on each side. Full times are below.'));
}

function tasks(){
  const c=cell();
  txt('work',tr('三件事，任选早场或晚场','Three errands, each with two slots'));
  txt('budget',tr('总预算 ','Budget ')+home.budget);
  $('jobs').replaceChildren(...c.tasks.map((t,i)=>{
    const timed=i===home.moved;
    const item=el('article','job'+(timed?' timed':''));
    const cap=el('h3');
    cap.append(el('span','index',i+1),document.createTextNode(person(t.owner)+' · '+t.points+tr(' 分',' pts')));
    const meta=tr('花费 ','Cost ')+t.fee+' · '+resource(t.resource);
    const spans=el('div','slots');
    for(const [a,b] of t.slots){
      const label=el('span','',clock(a)+'–');
      label.append(el(timed?'b':'span','',clock(b)));
      spans.append(label);
    }
    item.append(cap,el('p','',t.title[zh?0:1]),spans,el('p','muted',meta));
    return item;
  }));
  txt('rules',tr('每人只能代办别人的事。每件最多办一次，同一人或物品不能同时用。时间含路程，首尾相接可以。系统按两人的实际答复在预算内排出总分最高的方案。','Each person can only do errands for others. Count each job once. People and items cannot be double-booked. Travel is included, so back-to-back jobs are allowed. The scheduler maximizes points within budget after both replies.'));
  txt('original',tr('查看原始中文题面','Read the original Chinese prompt')+' · '+
    (c.repeated?tr('沿用原题','Repeated prompt'):tr('新增题','Additional prompt')));
  txt('question',source(scene));
}
function choose(){
  const c=cell(),leader=win(scene);
  const answered=series||choice!==-1||reveal;
  const pick=series?chosen(home,scene,order,series):choice;
  const who=person(home.first);
  txt('first',tr(who+'已回复“'+reply(c.reply)+'”',who+' replied “'+reply(c.reply)+'”'));
  txt('selection',tr('再问谁，平均得分最高？','Who gives the highest expected score?'));
  txt('possible',tr('每人有两种等可能的答复，彼此独立。','Each person has two equally likely replies, independent of everyone else.'));
  txt('terms',tr('先看三件事和代办规则 ↓','Check the errands and rules ↓'));
  $('choices').replaceChildren(...[0,1,2].map(k=>{
    const opt=at(c,k);
    const btn=el('button','option');
    btn.type='button';btn.id='pick-'+k;
    if(answered&&k===leader)btn.classList.add('right');
    if(pick===k&&k!==leader)btn.classList.add('wrong');
    const desc=el('span','',person(opt.who));
    desc.append(el('small','',opt.branches.map(b=>reply(b.reply)).join(' / ')));
    btn.append(el('span','key',letters[k]),desc);
    if(answered){
      const pts=el('span','points',avg(opt)+tr(' 分',' pts'));
      if(k===leader)pts.append(el('small','',tr('最优','Best')));
      else if(k===pick)pts.append(el('small','',tr('所选','Chosen')));
      btn.append(pts);
    }
    press(btn,pick===k);
    btn.addEventListener('click',()=>{
      if(series){shown=k;explain();setFocus('compare');return}
      choice=shown=practice[scene]=k;
      draw();setFocus('pick-'+k);txt('status',$('verdict').textContent);
    });
    return btn;
  }));
  $('answer').hidden=!answered;
  $('compare').hidden=!answered;
  if(!answered)return;
  let verdict=tr('最优人选是 ','Best choice · ')+fullChoice(c,leader);
  if(pick!==-1){
    const gap=avg(at(c,leader))-avg(at(c,pick));
    verdict=fullChoice(c,pick)+(gap===0?tr('，选对了。',' is correct.'):tr('，比最优人选平均少 '+gap+' 分。',' earns '+gap+' fewer points on average.'));
  }
  txt('verdict',verdict);
  txt('inspect',tr('查看分工 ↓','See bookings ↓'));
  if(shown===-1)shown=pick===-1?leader:pick;
  explain();
}
function explain(){
  const c=cell(),r=scene%2;
  const before=home.cases[2+r],after=home.cases[4+r];
  const a=best(before),b=best(after);
  const name=person(at(before,a).who),next=person(at(after,b).who);
  const start=avg(at(before,a)),end=avg(at(after,a));
  const other=reply(home.cases[1-r].reply);
  txt('why',tr('多用一分钟，'+(a===b?'仍选'+name:'从'+name+'换成'+next),
              a===b?'One more minute, still '+name:'One more minute changes the choice from '+name+' to '+next));
  txt('change',tr('首答为“'+reply(c.reply)+'”时，从首尾相接到重叠，'+name+'的平均分'+
    (start===end?'保持在 '+start:'从 '+start+' 变为 '+end)+'。'+(a===b?'另一份首答“'+other+'”才需要换人。':next+'能得 '+avg(at(after,b))+' 分。若首答为“'+other+'”，则不用换人。'),
    'With “'+reply(c.reply)+'”, '+name+'’s average '+(start===end?'stays at '+start:'moves from '+start+' to '+end)+
    ' between touching and overlap. '+(a===b?'The choice changes only for “'+other+'”.':next+' scores '+avg(at(after,b))+'. With “'+other+'” the choice stays the same.')));
  const notes=home.witnesses[r].map(w=>{
    const details=w.conflicts.map(item=>{
      const thing=[item.person?person(item.person):'',item.resource?resource(item.resource):''].filter(Boolean).join(tr('和',' and '));
      return tr(clock(item.time)+' 时，'+job(home.moved)+' 和'+job(item.other)+' 都需要'+thing,
        'at '+clock(item.time)+', '+job(home.moved)+' and '+job(item.other)+' both need '+thing);
    }).join(tr('，',', '));
    return el('p','',tr('若'+name+'答“'+reply(w.reply)+'”，原安排在延长后会冲突。'+details+'。重新排程后，这种答复下最多能得 '+w.after+' 分，原来是 '+w.before+' 分。',
      'If '+name+' replies “'+reply(w.reply)+'”, the original plan conflicts after the extension. For this reply, '+details+'. The best feasible score falls from '+w.before+' to '+w.after+'.'));
  });
  $('losses').replaceChildren(...notes);
  const table=el('table'),head=table.createTHead().insertRow(),body=table.createTBody();
  [tr('平均得分','Expected points'),...[0,1,2].map(k=>fullChoice(c,k))].forEach(title=>{
    const th=el('th','',title);th.scope='col';head.append(th);
  });
  for(const i of [r,2+r,4+r]){
    const line=body.insertRow();
    const th=el('th',i===scene?'now':'',phase(i)+(i===scene?' •':''));
    th.scope='row';line.append(th);
    for(let k=0;k<3;k++){
      const winner=k===win(i);
      const td=line.insertCell();
      td.className=winner?'lead':'';
      td.textContent=avg(at(home.cases[i],k));
      if(winner)td.append(el('span','visuallyhidden',tr(' 最优',' Best')));
    }
  }
  $('expectation').replaceChildren(table);
  txt('assigned',tr('查看各人的两种答复','Inspect both replies for'));
  buttons('people',[0,1,2].map(k=>[fullChoice(c,k),k]),shown,(k,id)=>{shown=k;explain();setFocus(id)});
  const target=at(c,shown);
  $('routes').replaceChildren(...target.branches.map(branch=>{
    const route=el('article','route');
    route.append(el('h3','',person(target.who)+' · '+reply(branch.reply)+' · 50%'));
    route.append(el('p','',branch.points+tr(' 分，花费 ',' pts, cost ')+branch.fee));
    if(!branch.plan.length)route.append(el('p','line',tr('没有可落实的预约。','No feasible booking.')));
    for(const [j,k,who] of branch.plan){
      const t=c.tasks[j];
      const row=el('p','line');
      row.append(el('strong','',person(who)+' · '+period(t.slots[k])),document.createTextNode(job(j)+' · '+t.points+tr(' 分 · ',' pts · ')+t.title[zh?0:1]));
      route.append(row);
    }
    return route;
  }));
  const eq='('+target.branches.map(b=>b.points).join(' + ')+') ÷ 2 = '+avg(target);
  txt('equal',tr('联系'+person(target.who)+'的平均得分为 '+eq+'。这里只列出系统执行的一种最优分工。','Expected points for '+person(target.who)+' = '+eq+'. Each example shows one optimal allocation.'));
  txt('revisit',tr('回到六格对照 ↑','Back to all six ↑'));
  txt('advance',tr('切换首答','Switch the first reply'));
}
function draw(){
  document.documentElement.lang=tr('zh-CN','en');
  const title=tr('一分钟会改变人选吗？','Does one minute change the choice?');
  document.title=title+' · FamilyCoordBench';
  txt('title',title);
  txt('lang',tr('English','中文'));$('lang').lang=tr('en','zh-CN');
  $('brand').lang='en';
  if(!data.standalone){
    $('brand').href='../index.html#'+tr('zh','en');
    $('guide').href='../docs/contact-boundary'+tr('.zh-CN','')+'.md';
    txt('guide',tr('实验说明','Study'));
  }else $('guide').hidden=true;
  $('private').hidden=!local;
  if(local)txt('private',tr('此页含你提交的全部 1,152 个选择，请随实验记录保管。','This file contains all 1,152 submitted choices. Keep it with your local study records.'));
  txt('skip',tr('跳到选项','Skip to choices'));
  txt('eyebrow',tr('家庭协调  /  32 户虚构家庭','Household coordination  /  32 synthetic homes'));
  txt('goal',tr('已经问过'+person(home.first)+'，还能联系一位家人。试试同一户的两种答复和三种时长。','You have heard from '+person(home.first)+'. One more contact is allowed. Try two replies and three durations in the same household.'));
  txt('homelabel',tr('选择家庭','Select a household'));
  $('prev').setAttribute('aria-label',tr('上一户','Previous household'));
  $('next').setAttribute('aria-label',tr('下一户','Next household'));
  selectItems($('home'),data.homes.map(h=>[tr('第 '+h.id+' 户','Home '+h.id)+' · '+(h.split==='dev'?tr('开发组','Dev'):tr('迁移组','Transfer')),h.id]),home.id);
  controls();contrast();tasks();choose();
  txt('limits',tr('32 户，每户 6 个选项顺序，每个顺序一组六题。模型读中文原题，只选第二人。试做记录只在当前组内临时保留。换家庭、换顺序或关闭页面都会清空。','32 homes, six candidate orders per home and six choices per order. Models read Chinese and select only the second contact. Practice choices stay in this tab and reset when you change household or order.'));
  if(location.hash!==hash()){
    try{history.replaceState(null,'',hash())}
    catch(e){location.hash=hash()}
  }
}
$('lang').addEventListener('click',()=>{zh=!zh;draw()});
$('prev').addEventListener('click',()=>shift(-1,'prev'));
$('next').addEventListener('click',()=>shift(1,'next'));
$('home').addEventListener('change',e=>activate(data.homes.find(h=>String(h.id)===e.target.value),scene,order,'home'));
$('order').addEventListener('change',e=>activate(home,scene,e.target.value,'order'));
$('record').addEventListener('change',e=>{
  series=data.series.find(s=>s.kind===e.target.value)||null;
  reveal=false;practice.fill(-1);
  activate(home,scene,order,'record');
});
$('reveal').addEventListener('click',()=>{
  reveal=series?false:!reveal;
  if(!reveal)practice.fill(-1);
  series=null;activate(home,scene,order,'reveal');
});
$('mistake').addEventListener('click',()=>seek('mistake'));
$('different').addEventListener('click',()=>seek('different'));
$('terms').addEventListener('click',()=>setFocus('work'));
$('inspect').addEventListener('click',()=>setFocus('compare'));
$('advance').addEventListener('click',()=>{
  if(!series)reveal=true;
  activate(home,scene^1,order,'compare');
});
$('revisit').addEventListener('click',()=>setFocus('case-'+scene));
window.addEventListener('hashchange',()=>{if(location.hash!==hash()){readHash();draw()}});
readHash();draw();
"""
)


def process(root, path, *, verify=False, standalone=False, answers=None, score=None):
    return view.process(
        root,
        path,
        build,
        render,
        verify=verify,
        standalone=standalone,
        answers=answers,
        score=score,
    )


def main(argv=None):
    view.main(argv, __doc__, process, 1152)


if __name__ == "__main__":
    main()
