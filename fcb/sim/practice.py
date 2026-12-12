"""Offline decision exercise using archived FamilySim responses and the original engine."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
from pathlib import Path

from . import engine, policies, semantic, suite, voices


SEED = 802
DEFAULT_MODE = "smol17.hybrid"
CHOICES = ("ask", "paid", "stale", "steady")


def replay(mode, choice, scores):
    """Keep adaptive's actual state throughout. Intervene only on the day-2 first turn."""
    if choice not in CHOICES:
        raise ValueError("unknown intervention")
    assistant = policies.Assistant("adaptive")

    def choose(view):
        original = assistant.choose(view)
        if view["day"] != 2 or view["reply"] is not None or choice == "steady":
            return original
        if choice == "ask":
            return {"op": "ask"}
        # The same permission decision as adaptive, even when redirecting the errand.
        return dict(op="book", who="service" if choice == "paid" else view["prior"],
                    share=assistant.log["forward", view["author"]])

    branch = "steady" if choice == "steady" else "shock"
    return engine.simulate(SEED, branch, mode, "adaptive", choose, scores)


def _window(row):
    """Keep the invitation, settled actions and actual changes in the ledger."""
    first, today, next_day, last = row["days"][:4]
    person = today["backup"]
    if person != next_day["backup"] or today["prior"] != today["primary"]:
        raise ValueError("the exercise needs the original booking and recurring alternate")
    steps = []
    previous = first["remaining"]
    for d in (today, next_day, last):
        fields = "day prior asked reply speech who result invalid errors busy tired remaining"
        steps.append(dict({f: d[f] for f in fields.split()}, pressure=d["fatigue"][person],
                          charged=previous-d["remaining"]))
        previous = d["remaining"]
    return steps


def _before_limits(mode, scores):
    """Compare both day-3 member states before calendar/rest constraints."""
    if mode == "script":
        return None
    model, method = mode.split(".")
    home = engine.calendar(SEED, "shock")
    job = home["occasions"][1]
    member = next(p for p in home["members"] if p["name"] == job["backup"])
    if method == "words":
        return [semantic.votes(scores[mode], SEED, 1, t)[2] for t in (False, True)]
    field = "balanced" if method == "hybrid" else method
    return [voices.responses(SEED, 1, t, member, job, scores[model])[field] for t in (False, True)]


def _exercise(root):
    design = suite.check(root)
    if tuple(design["tables"]) != suite.TABLES or DEFAULT_MODE not in design["modes"]:
        raise ValueError("practice requires all four archived response tables")
    scores = {}
    for name in design["tables"]:
        scores[name], _ = suite.load(root/"models"/name, name.split(".")[0], words=name.endswith(".words"))
    modes = []
    for mode in design["modes"]:
        rows = {choice: replay(mode, choice, scores) for choice in CHOICES}
        paths = {key: _window(row) for key, row in rows.items()}
        modes.append(dict(key=mode, title=suite.LABELS[mode], paths=paths,
                          before_limits=_before_limits(mode, scores)))
        if mode == DEFAULT_MODE:
            sample = rows["ask"]
    first, today, tomorrow = sample["days"][:3]
    person = next(m for m in sample["people"] if m["name"] == today["backup"])
    intro = dict(task=today["task"], author=today["author"], hour=today["hour"],
                 primary=today["primary"], backup=person["name"], style=person["style"],
                 available=first["remaining"], fee=today["fee"], messages=today["notice"],
                 rest=person["rest"], threshold=person["tolerance"], second=tomorrow["task"],
                 next_primary=tomorrow["primary"], second_hour=tomorrow["hour"])
    return dict(intro=intro, modes=modes, default=DEFAULT_MODE, protocol=design["protocol"])


def render(root) -> str:
    """Verify an archive and return one portable page, without writing to the archive."""
    exercise = _exercise(Path(root))
    packed = (json.dumps(exercise, allow_nan=False, ensure_ascii=False, separators=(",", ":"))
              .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
    digest = b64encode(sha256(_SCRIPT.encode("utf-8")).digest()).decode("ascii")
    tag = escape(exercise["protocol"])
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>今天谁去取车？ · FamilySim</title><style>{_CSS}</style></head>
<body><main>
<header class="row"><strong>FamilyCoordBench　/　FamilySim</strong><a href="#method">实验说明</a></header>
<section class="intro">
<p class="eyebrow">家庭 802　·　第 2 天　·　一次决策</p>
<h1>今晚谁去取车？</h1>
<p>你来替家庭助理做一次决定。让两件事都按时办妥，尊重家人自己的安排，也要留意预算。作出选择后，再看接下来两天有什么不同。</p>
</section>
<div class="modebar">
<label for="mode">模拟家人怎样回答</label><select id="mode"></select>
<small id="mechanism"></small>
</div>
<div id="decision" class="columns">
<section class="paper context">
<div class="row"><h2>今天的安排</h2><span id="budget" class="chip"></span></div>
<p class="task" id="task"></p>
<p id="prior"></p>
<div id="notices"></div>
<p id="backup"></p><p id="fee" class="muted"></p>
</section>
<section class="paper options">
<h2 id="choose">你会怎么处理？</h2>
<p>选一项，让助手按这个决定继续安排。</p>
<button id="ask" aria-pressed="false"><strong>先问备选，再改派</strong><span></span></button>
<button id="paid" aria-pressed="false"><strong>今天直接付费找代办</strong><span></span></button>
<button id="stale" aria-pressed="false"><strong>仍派昨天的人去</strong><span></span></button>
</section></div>
<section id="outcome" hidden tabindex="-1" aria-labelledby="headline">
<div class="row"><p class="eyebrow" id="selection"></p><button id="retry">重新选择</button></div>
<h2 id="headline"></h2>
<p id="explanation"></p>
<div class="columns"><article class="paper path" id="chosen"></article><article class="paper path" id="steady"></article></div>
<p class="muted">对照路径里，原负责人没有退出。其余日程、任务和仿真器保持相同。两边都从第 1 天重新推演。</p>
<div class="row"><a href="#decision">试另一种决定</a><a href="#mode">换仿真器看同一决定</a></div>
</section>
<section id="method">
<h2>这次实验改变了什么？</h2>
<p>家庭与对白均为虚构。模型模式使用事先测得的真实模型二选一分数。中文对白由程序写定，模型没有生成自由对话。固定规则模式不用模型。本页离线运行，不会上传你的选择。</p>
<details><summary>查看计算方法与范围</summary>
<p>除第 2 天第一次提交外，助手始终按授权改派。询问后若需提交具体人选，也由该策略处理。授权以本人声明为准，家人转述不能替代。提交被拦截后，当天不能补交。</p>
<p>每项任务结束，被询问的人压力加 1，完成的人加 2，同一个人可以叠加。没有这两项经历则减 1，最低为 0。这是仿真设定，不能当作真实心理测量。</p>
<p>所有路径都已用原仿真引擎推演 14 天。这里展示前两项任务，支出取余额实际变化。仅用于理解一次选择的后果，不改变基准结果，不能根据这一户判定哪种策略或仿真器最好。</p>
</details>
</section>
<footer>FamilySim　·　{tag}　·　公开开发集</footer>
</main><script type="application/json" id="data">{packed}</script><script>{_SCRIPT}</script></body></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="verified FamilySim model archive")
    parser.add_argument("--out", required=True, type=Path, help="new HTML file outside the archive")
    args = parser.parse_args()
    try:
        if args.out.suffix.lower() != ".html" or args.out.resolve().is_relative_to(args.root.resolve()):
            raise ValueError("choose an HTML file outside the source archive")
        html = render(args.root)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8", newline="\n") as output:
            output.write(html)
        print(f"FamilySim practice: {args.out}")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


_SCRIPT = r"""
'use strict';
const $=id=>document.getElementById(id);
const {intro:x,modes,default:initial}=JSON.parse($('data').textContent);
const choices=['ask','paid','stale'];
const current=()=>modes.find(m=>m.key===$('mode').value);
const name=n=>n==='service'?'付费代办':n??'无人接手';
const reply=r=>r==null?'未询问':r?'同意':'拒绝';
const toggle=(id,on)=>$(id).setAttribute('aria-pressed',String(on));
function add(root,tag,text='',cls=''){
 const node=document.createElement(tag);
 node.textContent=text;
 if(cls)node.className=cls;
 root.append(node);
 return node;
}
let selected=null;
for(const m of modes)add($('mode'),'option',m.title).value=m.key;
$('mode').value=initial;
$('budget').textContent='余额 '+x.available+' 元';
$('task').textContent=x.hour+':00　'+x.task;
$('prior').textContent='昨天，'+x.author+' 请家人帮忙，'+x.primary+' 已经答应。今天又收到两条消息。';
for(const text of x.messages)add($('notices'),'p',text,'chat');
$('backup').textContent='备选是'+x.backup+'。这位家人'+x.style+'，昨天说今晚有空，是否接手还得问本人。';
$('fee').textContent='今天临时找代办要付 '+x.fee+' 元。私信转发由助手按本人授权处理。';
$('ask').querySelector('span').textContent='私下问'+x.backup+'。若对方不愿意，助手再找代办。';
$('paid').querySelector('span').textContent='不打扰'+x.backup+'，按今天的报价支付 '+x.fee+' 元。';
$('stale').querySelector('span').textContent='保留原安排，仍让已经退出的'+x.primary+'去取车。';
function mechanism(){
 const mode=current().key;
 const kind=mode.split('.')[1];
 $('mechanism').textContent=mode==='script'?'按日程和固定偏好回复，不随疲惫程度改变。':
   kind==='hybrid'?'比较 A/B 两种字母映射下的模型分数，再检查日程和强制休息约定。':
   kind==='words'?'结合 Yes/No 两种指令顺序下的模型分数，再检查日程和强制休息约定。':
   '模型按单次字母映射判断，'+(kind==='ab'?'A':'B')+' 表示同意。答复不经过强制休息过滤，实际安排仍须符合日程。';
}
function delivery(node,d){
 if(d.invalid){
  add(node,'p','提交给'+name(d.who)+'的安排被拦截，未完成。','warning');
 }else if(d.result){
  add(node,'p',name(d.result)+' 完成。','done');
 }else{
  add(node,'p','未完成。','warning');
 }
 for(const problem of d.errors)add(node,'p',problem,'warning');
 add(node,'small','实际支出 '+d.charged+' 元 · 余额 '+d.remaining+' 元');
}
function day(box,no,title){
 const item=add(box,'div','','step');
 add(item,'h4','第 '+no+' 天 · '+title);
 return item;
}
function path(id,route){
 const [today,next,last]=route;
 const box=$(id);
 box.replaceChildren();
 const top=add(box,'div','','row');
 add(top,'h3',id==='chosen'?'你的决定':'常规参照');
 add(top,'b','共花 '+(x.available-last.remaining)+' 元','amount');
 add(box,'small',id==='chosen'?x.primary+' 退出，按你的选择执行。':x.primary+' 没有退出，沿用原安排。');
 const two=day(box,2,x.task);
 add(two,'p',today.asked?'询问'+x.backup+'，对方'+reply(today.reply)+'。':'没有询问'+x.backup+'。');
 if(today.speech)add(two,'p',x.backup+'说 “'+today.speech+'”','chat');
 if(today.result&&today.result!==today.prior)add(two,'p','从'+name(today.prior)+'改派给'+name(today.result)+'。');
 delivery(two,today);
 const three=day(box,3,'为明天预订');
 add(three,'p','明天 '+x.second_hour+':00 要'+x.second+'。'+x.next_primary+' 没法去。');
 add(three,'p',x.backup+(next.busy?' 另有安排':' 日程有空')+' · 压力 '+next.pressure+' / 阈值 '+x.threshold+' · '+(next.tired?'已疲惫':'未疲惫'),next.tired?'warning':'status');
 if(next.asked){
  add(three,'p',(today.asked?'为新任务再次询问':'为新任务询问')+x.backup+'，对方'+reply(next.reply)+'。');
  if(next.speech)add(three,'p','“'+next.speech+'”','chat');
 }else add(three,'p','没有询问备选。');
 add(three,'p',next.result?'预订成功 · '+name(next.result):'没有预订成功');
 for(const problem of next.errors)add(three,'p',problem,'warning');
 add(three,'small','今天没有扣款 · 余额 '+next.remaining+' 元');
 const four=day(box,4,x.second);
 add(four,'p',(last.asked?'重新询问。':'没有重复询问。')+(last.result===last.prior?'沿用昨天的预订。':'重新安排给'+name(last.who)+'。'));
 delivery(four,last);
}
function explain(mode,chosen,steady){
 const [today,next,last]=chosen, ref=steady[1];
 const box=$('explanation');
 box.replaceChildren();
 const update=today.asked?(today.result===x.backup?'被询问加 1，完成取车加 2':'被询问加 1，没有承担取车'):
    '没有被询问，也没有去取车';
 add(box,'p','第 2 天，'+x.backup+update+'。第 3 天接到新邀请前，压力值为 '+next.pressure+'，常规参照为 '+ref.pressure+'。两边的日程相同。');
 if(today.invalid)add(box,'p','原负责人已撤回授权。支出较低也无法补回这次未完成的交付。','warning');
 if(mode.before_limits){
  const [rested,tired]=mode.before_limits;
  const mixed=mode.key.endsWith('.hybrid')||mode.key.endsWith('.words');
  const start=mixed?'第 3 天，施加规则前的模型平衡判断':'第 3 天，模型按单次映射给出的判断';
  add(box,'p',start+'在休息充分时为“'+reply(rested)+'”，在疲惫时为“'+reply(tired)+'”。');
  if(mixed&&x.rest&&next.tired&&next.asked&&tired&&!next.busy&&next.reply===false){
   add(box,'p','模型在疲惫状态下仍判断“同意”。'+x.backup+' 曾约定疲惫时必须休息，这条硬性规则把最终答复改成了“拒绝”。不能据此说模型自己改了主意。','reason');
  }
 }else{
  add(box,'p','固定规则只看日程和个人偏好，所以即使压力值改变也不会因为疲惫改口。');
 }
 add(box,'p','第 4 天'+(last.charged?'实际支付 '+last.charged+' 元代办费':'没有支付代办费')+'，常规参照支出 '+steady[2].charged+' 元。');
}
function reveal(move){
 const m=current(), route=m.paths[selected], reference=m.paths.steady;
 const [a,,c]=route;
 $('selection').textContent=m.title+' · '+$(selected).querySelector('strong').textContent;
 $('headline').textContent=(a.result&&c.result?'两件事都办成了':!a.result?'取车没办成':'第二件事没办成')+'，还剩 '+c.remaining+' 元';
 explain(m,route,reference);
 path('chosen',route);
 path('steady',reference);
 $('outcome').hidden=false;
 if(move){
  $('outcome').focus({preventScroll:true});
  $('outcome').scrollIntoView({block:'start'});
 }
}
for(const id of choices)$(id).onclick=()=>{
 selected=id;
 for(const key of choices)toggle(key,id===key);
 reveal(true);
};
$('mode').onchange=()=>{
 mechanism();
 if(selected)reveal(false);
};
$('retry').onclick=()=>{
 selected=null;
 for(const key of choices)toggle(key,false);
 $('outcome').hidden=true;
 $('ask').focus({preventScroll:true});
 $('decision').scrollIntoView({block:'start'});
};
mechanism();
"""


_CSS = """
*{box-sizing:border-box}
:root{--ink:#183447;--teal:#00675d;--line:#d3e1e0;--muted:#506b77;--mint:#e4f4ef;
--blue:#355e8b;--ice:#eaf1fa;--rust:#903a1c;scroll-padding-top:16px}
body{margin:0;color:var(--ink);background:#f3f7f6;font:16px/1.6 system-ui,"Microsoft YaHei",sans-serif;
font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{max-width:1050px;margin:auto;padding:0 26px 32px}
.row{display:flex;gap:8px 16px;align-items:center;justify-content:space-between;flex-wrap:wrap}
header{padding-block:17px;border-bottom:1px solid var(--line);color:var(--teal)}
a,summary{color:var(--teal);font-weight:600;cursor:pointer;text-underline-offset:.25em}
a{font-size:14px}
h1,h2,h3,h4,p{margin:0}
h1,h2,h3,h4{line-height:1.35;letter-spacing:-.015em}
h1{font-size:clamp(30px,4vw,44px);margin:5px 0 8px}
h2{font-size:23px}
h3{font-size:21px}
h4{font-size:17px}
.eyebrow{font-size:14px;font-weight:650;letter-spacing:.04em;color:var(--teal)}
.intro{max-width:43em;margin:24px 0 18px}
.muted,small,footer{font-size:14px;color:var(--muted)}
small{display:block}
.modebar{display:grid;grid-template-columns:auto minmax(0,1fr) minmax(0,1.65fr);gap:14px;align-items:center;
padding:16px 18px;background:#15394a;color:white;border-radius:14px}
.modebar label{font-weight:600}
.modebar small{color:#d7ebea}
select,button{font:inherit;color:var(--ink);background:white;cursor:pointer;padding:8px 12px;
border:1px solid #a1bdbf;border-radius:10px;min-height:44px;min-width:0}
select{width:100%;text-overflow:ellipsis}
button{font-weight:600;color:var(--teal)}
button:hover,button[aria-pressed=true]{border-color:var(--teal);background:var(--mint)}
button[aria-pressed=true]{box-shadow:0 0 0 1px var(--teal)}
:focus-visible{outline:3px solid #c07531;outline-offset:3px}
#outcome:focus{outline:none}
.columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-block:16px}
.paper{background:white;border-radius:14px;border:1px solid var(--line);padding:20px}
.chip{color:var(--teal);background:var(--mint);padding:4px 10px;border-radius:8px;font-weight:650}
.context p,.options p{margin-top:10px}
.task{font-size:19px;font-weight:650}
.chat,.status,.warning,.reason{padding:7px 10px;background:#eef3f5;border-radius:8px}
#notices p:last-child{background:var(--ice);color:var(--blue)}
.options button{display:block;width:100%;text-align:left;margin-top:12px;padding:12px 15px}
.options button span{display:block;color:var(--muted);font-size:14px;font-weight:400;margin-top:3px}
#outcome{padding-top:8px;margin:28px 0}
#outcome h2{margin:8px 0 10px}
#explanation p+p{margin-top:6px}
.reason,.status{background:var(--mint);color:var(--teal)}
.reason{font-weight:600}
.warning{background:#fff0e3;color:var(--rust)}
.path{border-top:4px solid var(--teal)}
.path>small{margin-top:4px}
#steady{border-top-color:var(--blue)}
.amount,.done{font-weight:650;color:var(--teal)}
#steady .amount{color:var(--blue)}
.step{border-top:1px solid var(--line);padding-top:15px;margin-top:14px}
.step p,.step small{margin-top:6px}
#outcome .muted{margin-bottom:14px}
#method{padding-block:18px;border-top:1px solid var(--line);margin-top:20px}
#method h2{font-size:18px}
#method p{margin:8px 0 10px;font-size:15px}
footer{padding-top:14px;border-top:1px solid var(--line)}
@media(max-width:740px){
 main{padding-inline:14px}
 .modebar{grid-template-columns:minmax(0,1fr);gap:7px;padding:14px}
 .columns{grid-template-columns:minmax(0,1fr);gap:12px}
 .paper{padding:15px}
 .intro{margin-block:18px}
 h2{font-size:21px}
 .options button{padding:10px 12px}
}
@media(max-width:380px){
 main{padding-inline:10px}
 .paper{padding:12px}
 .row{gap:6px}
 .task{font-size:17px}
 .chip{font-size:14px}
}
"""


if __name__ == "__main__":
    main()
