"""Question grid, letter choices and verified bookings for the two timing studies."""

from . import contact_view as view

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

DECISIONS = r"""const chosen = (h,i,o,s) => letters.indexOf(s.letters[index(h,i,o)]);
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
"""

CHOOSE = r"""function choose(){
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
"""

ROUTES = r"""  txt('assigned',tr('查看各人的两种答复','Inspect both replies for'));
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
"""

EVENTS = r"""$('order').addEventListener('change',e=>activate(home,scene,e.target.value,'order'));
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
"""
