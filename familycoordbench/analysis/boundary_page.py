"""See when a one-minute overlap changes the best person to ask."""

from __future__ import annotations

from . import contact_practice as practice
from . import contact_view as view
from .boundary_view import build


def render(data, *, standalone=False):
    return view.render(
        data,
        "Does one minute change the choice?",
        practice.BODY,
        practice.CSS,
        JS,
        standalone=standalone,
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
"""
    + practice.DECISIONS
    + r"""function hash(){return '#'+[zh?'zh':'en',home.id,scene,order].join('/')}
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
"""
    + practice.CHOOSE
    + r"""function explain(){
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
"""
    + practice.ROUTES
    + r"""  txt('revisit',tr('回到六格对照 ↑','Back to all six ↑'));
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
"""
    + practice.EVENTS
    + r"""$('advance').addEventListener('click',()=>{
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
