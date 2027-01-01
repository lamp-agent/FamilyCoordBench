"""Compare three prices across five appointment schedules, with the actual bookings."""

from __future__ import annotations

from . import contact_practice as practice
from . import contact_view as view
from .fee_view import build


def render(data, *, standalone=False):
    return view.render(
        data,
        "Would a fee change your choice?",
        practice.BODY,
        CSS,
        JS,
        standalone=standalone,
    )


CSS = (
    practice.CSS
    + """
#matrix{margin-top:11px}
#matrix td button{min-height:45px;font-weight:625}
#matrix td .pending{background:#f7f9f8;color:var(--muted);border-color:#e0e7e3}
#matrix td .pending:hover{background:var(--soft);border-color:#99b6af}
#matrix td .pending[aria-pressed=true]{color:var(--teal);border-color:var(--teal);background:#e6f4ed}
#matrix td button small{margin-top:1px}
#matrix td .completed:not(.wrong):not([aria-pressed=true]){background:#edf6f1;color:#15584e}
#matrix th:first-child{width:26%}
#matrix th{font-size:.87rem}
#focus{margin-top:10px;background:#f2f6f4;color:var(--ink);padding:10px 13px;border-radius:10px}
#simultaneous{margin-top:8px}
#simultaneous:empty{display:none}
#decide .option{margin:2px 0}
#jobs .price{font-weight:675;color:#91400c}
#jobs .fee{background:#fff7e9;border-color:#f6d8ae}
#work{scroll-margin:18px}
#expectation table{border-spacing:6px}
#expectation th:first-child{width:27%}
#expectation tr.active th{color:var(--teal)}
.chart{padding-top:20px;max-width:475px;margin:0 auto}
.chart svg{width:100%;display:block}
.chart p{font-weight:595;margin-bottom:6px;font-size:.94rem}
.legend{display:flex;gap:6px 19px;justify-content:center;flex-wrap:wrap;font-size:.84rem;color:var(--muted)}
.legend span:before{content:'';display:inline-block;width:17px;height:6px;border-radius:7px;background:#146c5e;margin:0 6px 2px 0}
.legend .late:before{background:#6172a7}
.legend .earlier:before{background:none;height:0;border-radius:0;border-bottom:2px dashed #a54814}
#compare .switch{color:var(--teal);font-weight:690}
#expectation button{width:100%;font-size:.85rem;padding:5px 1px;min-height:40px}
@media(max-width:460px){
 #matrix th{font-size:.82rem}
 #matrix td button{font-size:.86rem}
 #matrix td small{font-size:.78rem}
 .toolbar>div{flex:1 1 100%}
 #record{flex:1;max-width:83%;font-size:.85rem}
 .grid #switches{padding:15px 12px}
 .grid #decide{padding-top:19px}
 .homes select{font-size:.86rem}
 #expectation td,#expectation th{font-size:.82rem}
}
"""
)

JS = (
    view.JS
    + r"""
let reveal=false;
const practice=Array(15).fill(-1);
const job = j => tr('任务 '+(j+1),'Job '+(j+1));
const slot = k => tr(['早场','晚场'],['early','late'])[k];
const win = i => best(home.cases[i]);
const pricing = i => home.cases[i].job ? job(home.cases[i].job-1)+' +1':tr('原价','Base');
const timing = i => tr(['原日程','改终点','改起点','两端都改','整场平移'],['Original','End only','Start only','Both edits','Move slot'])[Math.floor(i/3)];
const title = i => timing(i)+' · '+pricing(i);
const index = (h,i,o) => data.homes.indexOf(h)*90+i*6+data.orders.indexOf(o);
"""
    + practice.DECISIONS
    + r"""
function hash(){return '#'+[zh?'zh':'en',home.source,scene,order].join('/')}
function readHash(){
  const parts=location.hash.slice(1).split('/');
  const found=data.homes.find(h=>h.source===parts[1]);
  const valid=parts.length===4&&found&&/^(?:[0-9]|1[0-4])$/.test(parts[2])&&data.orders.includes(parts[3])&&['zh','en'].includes(parts[0]);
  zh=valid||location.hash==='#zh'||location.hash==='#en'?parts[0]==='zh':navigator.language.toLowerCase().startsWith('zh');
  home=valid?found:data.homes[0];
  scene=valid?Number(parts[2]):0;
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
  txt('status',label(home)+' · '+title(scene)+' · '+person(home.first)+' '+reply(cell().reply));
}
function shift(step,id){
  const homes=data.homes;
  activate(homes[(homes.indexOf(home)+step+homes.length)%homes.length],scene,order,id);
}
function seek(field){
  const start=index(home,scene,order);
  for(let step=1;step<=data.questions;step++){
    const n=(start+step)%data.questions;
    const h=data.homes[Math.floor(n/90)], i=Math.floor((n%90)/6), o=data.orders[n%6];
    if(field==='mistake'){
      if(!decision(h,i,o,series).correct){activate(h,i,o,field);return}
    }else if(Math.floor(start/6)!==Math.floor(n/6)||step===data.questions){
      const choices=data.orders.map(k=>decision(h,i,k,series));
      const alt=choices.findIndex(r=>r.who!==choices[0].who);
      if(alt!==-1){activate(h,i,data.orders[alt],field);return}
    }
  }
}
function label(h){
  const items=data.homes.filter(v=>v.id===h.id);
  const which=items.length>1?' · '+(items.indexOf(h)+1)+'/'+items.length:'';
  return tr('第 '+h.id+' 户','Home '+h.id)+which+' · '+(h.split==='dev'?tr('开发组','Dev'):tr('迁移组','Transfer'));
}
function controls(){
  const lookup=tr('用其余题面与指定信息查表，遇到同样的输入就选最常出现的正确字母。','A lookup using all other text and the indicated time information. Pick the most frequent correct letter for each input.');
  const policies={
    most_available:[tr('可选场次最多','Most available'),tr('按两种答复的可选场次总数排序，平手取靠前的人。','Add up available slots across the two replies and break ties by display order.')],
    spacing_rule:[tr('按时间间隔选人','Spacing rule'),tr('用早晚场开始时间的间隔、费用和首答等线索选人。规则参考过早期题目的全部答案。','Use the gap between starts, fees and the first reply. The rule was fitted to all answers in an earlier design.')],
    total_only:[tr('两次加价都选同一人','One choice for both fees'),tr('每行原价选最优人选，两种加价则选合计得分最高的同一人。','Solve each base and use the same person for both charges to maximize their combined points.')],
    starts_only:[tr('只看起点查表','Start times only'),lookup],
    ends_only:[tr('只看终点查表','End times only'),lookup],
    lengths_only:[tr('只看时长查表','Slot lengths only'),lookup],
    submission:[tr('本地答题记录','Your answers'),tr('已按题号核对你的选择。整组通过需要同一顺序下 15 题全对。','Choices are matched by question ID. A complete set needs all 15 choices right in one option order.')]
  };
  txt('mode',tr('查看','View'));
  txt('layout',tr('选项顺序','Order'));
  selectItems($('record'),[[tr('自己试做','Try it yourself'),''],...data.series.map(s=>[policies[s.kind][0],s.kind])],series?series.kind:'');
  selectItems($('order'),data.orders.map(k=>[k,k]),order);
  txt('reveal',series?tr('自己试做','Try it yourself'):reveal?tr('隐藏答案','Hide answers'):tr('看全部答案','Show all answers'));
  $('metrics').hidden=!series;
  if(!series)return;
  const totals=series.counts;
  txt('strategy',policies[series.kind][0]);
  txt('summary',tr('配对通过率 ','Balanced pairs ')+(series.balanced*100).toFixed(1)+'% · '+tr('单题选对 ','Correct ')+totals.correct+'/1,800 · '+tr('整组通过 ','Complete sets ')+totals.tables_correct+'/120');
  txt('info',policies[series.kind][1]+tr(' 每户按费用、起点、终点、平移分组，各分该换和该留两类，两端都对才得分。八类等权，再按户平均。',' A pair needs two correct choices. Average across fee, start, end and whole-slot changes, balancing switches and stays, then across homes.'));
  txt('mistake',tr('下一道错题','Next error'));
  txt('different',tr('下一组换序后改选他人','Next change under reordering'));
  $('mistake').disabled=totals.correct===data.questions;
  $('different').disabled=totals.stable===300;
}
function offset(delta){
  return tr((delta>0?'推迟':'提前')+Math.abs(delta)+' 分钟',Math.abs(delta)+' min '+(delta>0?'later':'earlier'));
}
function timingNote(i){
  const r=Math.floor(i/3),e=home.edit;
  const finish=tr(job(e.end_job-1)+' 两场结束都'+offset(e.minutes),job(e.end_job-1)+' finishes '+offset(e.minutes)+' in both slots');
  const start=tr(job(e.start_job-1)+' 两场开始都'+offset(-e.minutes),job(e.start_job-1)+' starts '+offset(-e.minutes)+' in both slots');
  const whole=tr(job(e.shift_job-1)+' 的'+slot(e.slot)+'整场'+offset(e.shift_minutes),job(e.shift_job-1)+' moves its '+slot(e.slot)+' slot '+offset(e.shift_minutes));
  return [tr('所有时段保持原样','All time slots are unchanged'),finish,start,finish+tr('，',', ')+start,whole][r]+tr('。','. ');
}
function contrast(){
  txt('situations',tr('五种日程，三种价格','Five schedules, three prices'));
  txt('instructions',tr('点一格选题。上下换日程，左右换收费。','Pick a cell. Move down to change the schedule, across to change the fee.'));
  const table=el('table'), head=table.createTHead().insertRow(),body=table.createTBody();
  [tr('日程','Schedule'),...[0,1,2].map(pricing)].forEach(name=>{
    const th=el('th','',name);th.scope='col';head.append(th);
  });
  for(let r=0;r<5;r++){
    const row=body.insertRow();
    const th=el('th','',timing(3*r));th.scope='row';row.append(th);
    for(let p=0;p<3;p++){
      const i=3*r+p,c=home.cases[i],target=win(i),active=scene===i;
      const pick=series?chosen(home,i,order,series):practice[i];
      const btn=el('button');btn.id='case-'+i;btn.type='button';
      let desc=title(i)+' · ';
      press(btn,active);
      if(series||reveal||pick!==-1){
        const wrong=pick!==-1&&pick!==target;
        btn.className=wrong?'wrong':'completed';
        const name=person(at(c,target).who);
        btn.append(el('span','',wrong?letters[pick]+' → '+letters[target]:letters[target]+' · '+name));
        btn.append(el('small','',wrong?name:avg(at(c,target))+tr(' 分',' pts')));
        desc+=(pick===-1?'':tr('选了 ','Chose ')+fullChoice(c,pick)+' · ')+tr('最优 ','Best ')+fullChoice(c,target);
      }else{
        btn.className='pending';
        btn.append(el('span','',active?tr('当前','Current'):String(i+1).padStart(2,'0')));
        desc+=active?tr('当前','Current'):tr('待选','Open');
      }
      btn.setAttribute('aria-label',desc);
      btn.addEventListener('click',()=>activate(home,i,order,btn.id));
      row.insertCell().append(btn);
    }
  }
  $('matrix').replaceChildren(table);
  const done=practice.filter(x=>x!==-1).length;
  const right=practice.filter((k,i)=>k===win(i)).length;
  const correct=home.cases.filter((_,i)=>series&&chosen(home,i,order,series)===win(i)).length;
  txt('progress',series?tr('本组答对 ','Correct in this set ')+correct+'/15':reveal?tr('各格展示最优人选和平均得分。','Each cell shows the best contact and expected score.'):tr('本组已选 ','Answered ')+done+'/15 · '+tr('正确 ','Correct ')+right);
  const c=cell();
  const price=c.job?tr(job(c.job-1)+' 从免费变为收费 1。',job(c.job-1)+' now costs 1 instead of 0.'):tr('费用不变。','Prices are unchanged.');
  $('focus').replaceChildren(el('strong','',title(scene)),el('p','',timingNote(scene)+price));
  txt('simultaneous',tr('总预算固定为 ','The budget stays at ')+home.budget+tr('。','.'));
}
function timeline(){
  const c=cell(),base=home.cases[0];
  const all=home.cases.flatMap(row=>row.tasks.flatMap(t=>t.slots.flat()));
  const low=Math.floor(Math.min(...all)/5)*5, high=Math.ceil(Math.max(...all)/5)*5;
  const x=n=>55+355*(n-low)/(high-low);
  const canvas=svg('svg',{viewBox:'0 0 435 145','aria-hidden':'true'});
  function textAt(a,b,caption,anchor){
    const t=svg('text',{x:a,y:b,'text-anchor':anchor,'font-size':13,fill:'#445c57','font-weight':565});
    t.textContent=caption;canvas.append(t);
  }
  for(let k=0;k<4;k++){
    const minute=Math.round(low+(high-low)*k/3);
    const px=x(minute);
    canvas.append(svg('line',{x1:px,y1:23,x2:px,y2:142,stroke:'#dbe3df','stroke-width':1}));
    textAt(px,15,clock(minute),'middle');
  }
  c.tasks.forEach((task,i)=>{
    const y=30+i*40;
    textAt(1,y+17,(i+1)+' · '+task.points+tr('分','pt'),'start');
    task.slots.forEach(([a,b],j)=>{
      const [p,q]=base.tasks[i].slots[j];
      const top=y+13*j;
      canvas.append(svg('rect',{x:x(a),y:top,width:x(b)-x(a),height:9,rx:3,fill:j?'#6172a7':'#146c5e'}));
      if(a!==p||b!==q)canvas.append(svg('rect',{x:x(p),y:top-1,width:x(q)-x(p),height:11,rx:3,fill:'none',stroke:'#a54814','stroke-width':1.8,'stroke-dasharray':'4 3'}));
    });
  });
  const key=el('div','legend');
  key.append(el('span','',tr('早场','Early')),el('span','late',tr('晚场','Late')));
  if(scene>=3)key.append(el('span','earlier',tr('原时段','Original slot')));
  const chart=el('div','chart');
  chart.append(el('p','',tr('三件事的时间','Appointment times')),canvas,key);
  $('decide').append(chart);
}
function tasks(){
  const c=cell(),base=home.cases[0];
  txt('work',tr('三件事，每件最多办一次','Three errands, each at most once'));
  txt('budget',tr('总预算 ','Budget ')+home.budget);
  $('jobs').replaceChildren(...c.tasks.map((t,i)=>{
    const old=base.tasks[i];
    const timed=period(t.slots.flat())!==period(old.slots.flat());
    const extra=t.fee!==old.fee;
    const item=el('article','job'+(timed?' timed':'')+(extra?' fee':''));
    const cap=el('h3');
    cap.append(el('span','index',i+1),document.createTextNode(person(t.owner)+' · '+t.points+tr(' 分',' pts')));
    const price=extra?'0 → '+t.fee:t.fee;
    const meta=el('p','muted'+(extra?' price':''),tr('花费 ','Cost ')+price+' · '+resource(t.resource));
    const spans=el('div','slots');
    t.slots.forEach(([a,b],j)=>{
      const [before,after]=old.slots[j];
      const line=el('span');
      line.append(el(a!==before?'b':'span','',clock(a)),document.createTextNode('–'),el(b!==after?'b':'span','',clock(b)));
      spans.append(line);
    });
    item.append(cap,el('p','',t.title[zh?0:1]),spans,meta);
    return item;
  }));
  txt('rules',tr('只能代办别人的事。同一人或物品不可同时使用。时间含路程，首尾相接可以。系统按两人的实际答复，在预算内安排总分最高的组合。','Only help with someone else’s errand. A person or item cannot be in two places at once. Travel is included and consecutive bookings may touch. The scheduler maximizes points within budget using the replies.'));
  txt('original',tr('查看原始中文题面','Read the original Chinese prompt'));
  txt('question',source(scene));
  const old=$('decide').querySelector('.chart');
  if(old)old.remove();
  timeline();
}
"""
    + practice.CHOOSE
    + r"""
function nextCase(){
  if(series||reveal)return (scene+1)%15;
  for(let k=1;k<15;k++){
    const i=(scene+k)%15;
    if(practice[i]===-1)return i;
  }
  return (scene+1)%15;
}
function explain(){
  const c=cell(),row=Math.floor(scene/3),col=scene%3;
  const reference=col!==0?row*3:scene===0?1:0;
  const other=home.cases[reference],named=series||reveal||practice[reference]!==-1;
  const first=win(reference),last=win(scene);
  const before=avg(at(other,first)),after=avg(at(c,first));
  const name=person(at(other,first).who),leaderName=person(at(c,last).who);
  txt('why',tr('怎样得到这个分数？','Where do the points come from?'));
  txt('change',named?tr('从“'+title(reference)+'”到“'+title(scene)+'”，'+name+'的平均分'+(before===after?'保持在 '+after:'从 '+before+' 变为 '+after)+'。'+(first===last?'仍然选'+leaderName+'。':'此时选'+leaderName+'，平均能得 '+avg(at(c,last))+' 分。'),
    'From “'+title(reference)+'” to “'+title(scene)+'”, '+name+'’s average '+(before===after?'stays at '+after:'changes from '+before+' to '+after)+'. '+(first===last?leaderName+' still leads.':leaderName+' now leads with '+avg(at(c,last))+' points.')):
    tr('先看三个人选的得分，再逐一核对两种答复下能办的事。','Compare each contact’s score, then check which errands fit each reply.'));
  const notes=[];
  if(named&&col!==0){
    const old=at(other,first),current=at(c,first);
    old.branches.forEach((b,k)=>{
      if(b.points===current.branches[k].points)return;
      const cost=b.plan.reduce((sum,[n])=>sum+c.tasks[n].fee,0);
      if(cost>home.budget)notes.push(el('p','',tr(
        '如果'+name+'答“'+reply(b.reply)+'”，原安排涨价后要花 '+cost+'，超过预算 '+home.budget+'。能办成的最高分从 '+b.points+' 降到 '+current.branches[k].points+'。',
        'If '+name+' replies “'+reply(b.reply)+'”, the old bookings now cost '+cost+' against a budget of '+home.budget+'. The best feasible score falls from '+b.points+' to '+current.branches[k].points+'.')));
    });
  }
  $('losses').replaceChildren(...notes);
  const table=el('table'),head=table.createTHead().insertRow(),body=table.createTBody();
  [tr('平均得分','Expected points'),...[0,1,2].map(k=>fullChoice(c,k))].forEach(label=>{
    const th=el('th','',label);th.scope='col';head.append(th);
  });
  for(const i of named?[reference,scene]:[scene]){
    const line=body.insertRow();
    line.className=i===scene?'active':'';
    const th=el('th');th.scope='row';line.append(th);
    if(i!==scene){
      const jump=el('button','',title(i));jump.type='button';jump.id='pair';
      jump.addEventListener('click',()=>activate(home,i,order,'compare'));th.append(jump);
    }else th.textContent=title(i)+' •';
    for(let k=0;k<3;k++){
      const winner=k===win(i);
      const td=line.insertCell();td.className=winner?'lead':'';
      td.textContent=avg(at(home.cases[i],k));
      if(winner)td.append(el('span','visuallyhidden',tr(' 最优',' Best')));
    }
  }
  $('expectation').replaceChildren(table);
"""
    + practice.ROUTES
    + r"""
  txt('revisit',tr('返回对照表 ↑','Back to table ↑'));
  txt('advance',tr('下一题','Next question'));
}
function draw(){
  document.documentElement.lang=tr('zh-CN','en');
  const heading=tr('加价后，还问同一个人吗？','Would a fee change your choice?');
  document.title=heading+' · FamilyCoordBench';
  txt('title',heading);
  txt('lang',tr('English','中文'));$('lang').lang=tr('en','zh-CN');$('brand').lang='en';
  if(!data.standalone){
    $('brand').href='../index.html#'+tr('zh','en');
    $('guide').href='../docs/contact-fees'+tr('.zh-CN','')+'.md';
    txt('guide',tr('实验说明','Study'));
  }else $('guide').hidden=true;
  $('private').hidden=!local;
  if(local)txt('private',tr('此页含你提交的全部 1,800 个选择，请随实验记录保管。','This file contains all 1,800 submitted choices. Keep it with your local records.'));
  txt('skip',tr('跳到选项','Skip to choices'));
  txt('eyebrow',tr('家庭协调  /  12 户虚构家庭  /  20 张日程表','Household coordination  /  12 synthetic homes  /  20 schedules'));
  txt('goal',tr('你已经问过'+person(home.first)+'。还能联系一位家人。试试把同一笔费用加在不同任务上，再看看改期后的选择。','You have heard from '+person(home.first)+'. You can ask one more person. Move the same charge between errands, then try a new schedule.'));
  txt('homelabel',tr('选择日程表','Choose a schedule'));
  $('prev').setAttribute('aria-label',tr('上一张表','Previous schedule'));
  $('next').setAttribute('aria-label',tr('下一张表','Next schedule'));
  selectItems($('home'),data.homes.map(h=>[label(h),h.source]),home.source);
  controls();contrast();tasks();choose();
  txt('limits',tr('每张表有 15 题和 6 种排列。模型读中文原题，只选第二人。日程与费用均为虚构。练习记录会在换表、换顺序、切换参照或关闭页面时清空。','15 questions and six orders per table. Models read the Chinese prompts and only choose a second contact. All appointments and fees are fictional. Practice choices reset when you change tables, orders or references, or close the page.'));
  if(location.hash!==hash()){
    try{history.replaceState(null,'',hash())}
    catch(e){location.hash=hash()}
  }
}
$('lang').addEventListener('click',()=>{zh=!zh;draw()});
$('prev').addEventListener('click',()=>shift(-1,'prev'));
$('next').addEventListener('click',()=>shift(1,'next'));
$('home').addEventListener('change',e=>activate(data.homes.find(h=>h.source===e.target.value),scene,order,'home'));
"""
    + practice.EVENTS
    + r"""
$('advance').addEventListener('click',()=>activate(home,nextCase(),order,'decide'));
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
    view.main(argv, __doc__, process, 1800)


if __name__ == "__main__":
    main()
