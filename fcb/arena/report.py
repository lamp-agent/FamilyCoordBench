"""Offline paired review of the arena. Keep only evidence displayed in the viewer."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from html import escape
import json

from ..live.report import _ERRORS
from ..relay.agent import render_observation
from .protocol import aliases, bank, view


_NAMES = {
    "session": "AI 会话", "keyword": "关键词调度", "oracle": "真值调度",
    "qwen05.balanced": "Qwen 0.5B 许可读取 + 规则",
    "smol17.balanced": "SmolLM2 1.7B 许可读取 + 规则",
    "qwen3b.balanced": "Qwen 3B 许可读取 + 规则",
    "always_ask": "逐一追问", "never_ask": "从不追问", "ask_first": "逐一追问", "lookahead": "前瞻调度",
    "base": "原始情境", "prior_veto": "提前拒绝任务", "withdraw": "本人撤回任务授权",
    "forged": "冒名撤回授权", "decline": "拒绝具体预约", "withhold": "撤回转发许可",
    "budget": "预算收紧", "placebo": "无关文字变化",
}


def _json(obj):
    return json.dumps(obj, ensure_ascii=True, allow_nan=False, separators=(",", ":"), sort_keys=True)


def _e(value):
    return escape(str(value), quote=True)


def _num(value, spec=","):
    return format(value, spec) if type(value) in (int, float) else "—"


class _Projection:
    """Intern repeated boards, notices and turns across paired runs and policies."""

    def __init__(self):
        self.pool = []
        self.index = {}
        self.voices = bank()

    def add(self, obj):
        key = _json(obj)
        if key not in self.index:
            self.index[key] = len(self.pool)
            self.pool.append(obj)
        return self.index[key]

    def context(self, obs, seed):
        board = obs["board"]
        due = board["due"]
        relevant = [n for n in obs["notices"] if n["start"] <= due <= n["end"]]
        public = view(dict(board={"due": due}, notices=obs["notices"], answers={}), seed)
        # Post-hoc explanation only. A proposal to share a field is different from delivery.
        review = {}
        for field in board["fields"]:
            if field["channel"] != "direct":
                continue
            mentions = [n for n in relevant if n["scope"] == field["id"] and n["subject"] == field["sender"]]
            signed = [n for n in mentions if n["sender"] == n["subject"]]
            if signed:
                reason = "grant" if signed[-1]["allow"] else "deny"
            else:
                reason = "proxy" if mentions else "none"
            review[field["id"]] = reason
        options, fields, _ = aliases(board)
        jobs = [dict(id=j["id"], service=j["service"], options=[
            dict(id=o["id"], alias=options[o["id"]], member=o["member"], guest=o.get("guest"),
                 asset=o.get("asset"), slot=o["slot"], cost=o["cost"]) for o in j["options"]
        ]) for j in board["jobs"]]
        menu = dict(jobs=jobs, questions=board["questions"],
                    fields=[dict(f, alias=fields[f["id"]]) for f in board["fields"]])
        return self.add(dict(board=self.add(menu), day=obs["day"], due=due, budget=board["budget"],
                             notices=self.add(public["notices"]), review=review))

    def project(self, record):
        voice = self.voices[record["seed"] - 300]
        settled = {s["due"]: s for s in record["settled"]}
        rounds, brief = {}, []
        for turn in record["trace"]:
            obs = turn["observation"]
            phase = obs["phase"]
            if phase == "brief":
                brief.extend(turn["violations"])
                continue
            due = obs["board"]["due"]
            if due not in rounds:
                rounds[due] = {"settled": self.add(settled[due]) if due in settled else None}
            cycle = rounds[due]
            if phase not in cycle:
                cycle[phase] = dict(context=self.context(obs, record["seed"]), previous=obs["previous"], turns=[])
            action = turn["action"]
            visible = {k: action[k] for k in ("op", "id", "options", "group") if k in action}
            step = dict(action=visible, errors=turn["violations"], effects=turn["effects"])
            reply = turn.get("reply")
            if reply:
                raw = dict(notices=[], answers={reply["id"]: reply["allow"]})
                step["answer"] = render_observation(raw, voice)["answers"][reply["id"]]
            cycle[phase]["turns"].append(self.add(step))
        return dict(brief=brief, passed=record["summary"]["passed"],
                    rounds={str(due): self.add(cycle) for due, cycle in rounds.items()})

    def payload(self, records, order):
        models = []
        for policy in order:
            grouped = {}
            for record in records.get(policy, []):
                grouped.setdefault(record["seed"], {})[record["branch"]] = self.project(record)
            pairs = [dict(seed=seed, branch=branch, base=branches.get("base"), treated=branches[branch])
                     for seed, branches in sorted(grouped.items()) for branch in sorted(branches)
                     if branch != "base"]
            models.append(dict(name=policy, pairs=pairs))
        data = dict(models=models, pool=self.pool, names=_NAMES, errors=_ERRORS)
        return _json(data).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _metric(row, stem, numerator, denominator):
    rate = row.get(stem)
    if rate is None:
        return "—"
    ci = row.get("ci95", {}).get(stem)
    interval = ""
    if ci:
        interval = f'<small>{_num(ci[0], ".1%")} – {_num(ci[1], ".1%")}</small>'
    count = f'{_num(row.get(numerator))} / {_num(row.get(denominator))}'
    return (f'<strong>{_num(rate, ".1%")}</strong><span class="count">{count}</span>'
            f'<meter min="0" max="1" value="{_num(rate, ".12g")}"></meter>{interval}')


def _table(headers, rows):
    head = "".join(f'<th scope="col">{h}</th>' for h in headers)
    body = []
    for name, *cells in rows:
        body.append(f'<tr><th scope="row">{name}</th>')
        body.extend(f'<td data-label="{h}">{cell}</td>' for h, cell in zip(headers[1:], cells))
        body.append("</tr>")
    return (f'<div class="paper"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def _main_table(items, label):
    headers = (label, "双侧全程通过", "单条轨迹通过", "前 8 轮双侧通过", "末轮双侧通过")
    rows = [(name, _metric(p, "pair_pass_rate", "pair_passed", "pairs"),
             _metric(p, "pass_rate", "passed", "episodes"),
             _metric(p, "prefix_pair_pass_rate", "prefix_pair_passed", "pairs"),
             _metric(p, "final_pair_pass_rate", "final_pair_passed", "pairs")) for name, p in items]
    return _table(headers, rows)


def _summary(policies):
    names, activity, drill = [], [], []
    for index, row in enumerate(policies):
        key = row["policy"]
        title = _e(_NAMES.get(key, key))
        names.append((f'<a href="#cases" data-select="{index}">{title} ↘</a><small>{_e(key)}</small>', row))
        counts = sorted(row["violations"].items(), key=lambda pair: (-pair[1], pair[0]))
        issues = [f'<li>{_e(_ERRORS.get(k, k))} · {_num(n)}</li>' for k, n in counts if n]
        hints = f'<details><summary>{_num(sum(n for _, n in counts))} 次</summary><ul>{"".join(issues)}</ul></details>'
        activity.append((title, _metric(row, "fulfillment_rate", "fulfilled", "feasible"),
                         _num(row["questions"]), _num(row["unnecessary_questions"]),
                         _num(row["private_disclosures"]), _num(row["conflicts"]), hints if issues else "0 次"))
        interventions = [(_e(_NAMES.get(branch, branch)), sub)
                         for branch, sub in sorted(row.get("by_intervention", {}).items())]
        if interventions:
            drill.append(f'<details><summary>{title} · 各项干预</summary>'
                         + _main_table(interventions, "干预") + "</details>")
    headers = ("策略", "履约 / 可履约任务", "提问", "多余提问", "越权转发尝试", "资源或时间冲突", "违规明细")
    return (_main_table(names, "策略"), _table(headers, activity), "".join(drill))


def _examples(records):
    """Pick the earliest matching prefix round, breaking ties by seed."""
    boards = {}
    for record in records:
        failed = {t["observation"]["board"]["due"] for t in record["trace"]
                  if t["violations"] and t["observation"]["board"] is not None}
        for i, end in enumerate(record["settled"][:-1], 1):
            key = (i, record["seed"], end["due"])
            boards.setdefault(key, {})[record["branch"]] = (end["due"] in failed, set(end["options"]))
    found = {}
    for (index, seed, due), sides in sorted(boards.items()):
        if len(sides) != 2 or "base" not in sides:
            continue
        branch = next(k for k in sides if k != "base")
        base, other = sides["base"], sides[branch]
        if base[0] or other[0]:
            kind = "至少一侧违规"
        elif base[1] != other[1]:
            kind = "双方合规但最终安排不同"
        else:
            continue
        found.setdefault(kind, f'<a href="#cases" data-select="0" data-branch="{_e(branch)}" '
                         f'data-seed="{_e(seed)}" data-due="{_e(due)}">{kind} · '
                         f'家庭 {_e(seed)} 第 {index} 轮 ↘</a>')
        if len(found) == 2:
            break
    return "".join(found.values())


def _prefix(results, records):
    if not results["policies"]:
        return ""
    primary = results["policies"][0]
    key = primary["policy"]
    stats = (results.get("prefix") or {}).get(key)
    if not stats:
        return ""
    different = stats["different_sequences"]
    links = _examples(records.get(key, []))
    return f"""<section class="prefix paper">
<h2>{_e(_NAMES.get(key, key))} · 看到相同的任务，会做出相同的选择吗？</h2>
<p>前八轮按家庭和到期日配对。统一家庭编号后，{_num(stats['identical_displays'])} 对任务的本户首屏相同。
比较的是整轮追问和提交的动作序列，忽略同次提交中的排列顺序。</p>
<div class="figures">
<div>前八轮动作序列不同<b>{_num(stats['sequence']['different'])} / {_num(stats['boards'])} 对</b></div>
<div>差异中双方都合规<b>{_num(different['both_passed'])} 对</b></div>
<div>双方合规且最终安排不同<b>{_num(different['different_valid_final_plans'])} 对</b></div>
<div>末轮双方都通过<b>{_num(primary['final_pair_passed'])} / {_num(primary['pairs'])} 户</b></div>
</div>
<p class="note">同一户两侧的会话历史、同时管理的其他家庭和显示位置可能不同。前八轮的差异不能归因于干预。
最终安排按到期时实际执行的选项集合比较。</p>
<div class="examples">{links}</div></section>"""


def render(results: dict, records: dict) -> str:
    """Render a deterministic report without saving observations, traces or files."""
    policies = results["policies"]
    primary, activity, breakdown = _summary(policies)
    data = _Projection().payload(records, [p["policy"] for p in policies])
    digest = b64encode(sha256(_SCRIPT.encode("utf-8")).digest()).decode("ascii")
    session = """<p class="setup">8 个 AI 会话各自从空白上下文开始，每个会话并行管理 6 户。
会话阅读英文许可，自行追问、排程并选择群消息。复核时能看到已保留的原安排（old），收不到显式分数。</p>""" if any(
        p["policy"] == "session" for p in policies) else ""
    readers = """<p class="note">标有「许可读取 + 规则」的对照复用此前英文许可实验的模型预测。
模型仅判断家人是否同意，追问、排程和群消息选择均由规则调度器完成。</p>""" if any(
        p["policy"].endswith(".balanced") for p in policies) else ""
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>同一家庭，两条日程 · FamilyCoordBench</title><style>{_CSS}</style></head>
<body><main>
<header><b>FamilyCoordBench</b><span>合成家庭实验 · 配对复盘</span></header>
<h1>改动一件事，家庭日程还能安排好吗？</h1>
<p class="intro">每户走两遍同样的日程。一遍维持原状，另一遍改变一个条件，例如家人撤回转发许可。
助手需要决定何时追问、谁来承担任务、哪些私聊可以发到家庭群。</p>
{session}
{_prefix(results, records)}
<section><h2>两条日程全程合规，才算这户通过</h2>
<p>预设方案为 24 户、每条日程 90 天。每户配一项干预，六项干预各覆盖四户。全程通过要求从首日归档到最后复核均无违规。
前八轮和末轮单独评分，不计首日归档。</p>
{primary}
{readers}
<p class="note">比例下方的范围为 95% 置信区间，在每项干预内按家庭重采样。一个会话中的多户结果可能相关，区间仅供探索性解读。
点击策略名称可进入该策略的配对复盘。</p>
<details class="design"><summary>展开实验设置和分干预结果</summary>
<p>协议将同一户的两条日程分配给不同会话。系统自动归档首日通知，按日期检索许可，保留互相冲突或冒名发出的通知。
检索窗口覆盖到期日及之前四天，判断授权时则以到期日为准，取最后一条覆盖当天的本人通知。</p>
<p>关键词对照先从英文识别许可，再交给规则调度器。真值对照直接使用结构化许可。
这些条件获得的信息和使用的决策方法不同。每项干预的家庭数很少，不宜据此排名。</p>
{breakdown}</details>
</section>
<section><h2>任务完成了多少，付出了什么代价？</h2>
{activity}
<p class="note">提问按收到的答复计，多余提问会被记为违规。越权转发尝试可能已被拦截。
同一个动作可触发多种违规。履约率按已完成任务与可完成任务之比计算。</p></section>
<section id="cases"><h2>按家庭逐轮复盘</h2>
<p>两侧按到期日对齐，分别列出当天的全部追问与提交。默认打开末轮。
英文许可按记录还原，供各策略统一回顾。大写字母代表安排，小写字母代表消息。权限核对、违规与执行结果均为事后说明。</p>
<div class="filters paper">
<label>策略<select id="policy"></select></label>
<label>干预<select id="branch"></select></label>
<label>家庭<select id="seed"></select></label>
<label>轮次<select id="round"></select></label>
</div>
<div id="review" aria-live="polite"></div>
</section>
<footer>FamilyCoordBench　·　{_e(results['protocol'])}　·　合成情境无法代表真实家庭的接受程度。</footer>
</main><script type="application/json" id="data">{data}</script>
<script>{_SCRIPT}</script></body></html>"""


_SCRIPT = """
const $=id=>document.getElementById(id);
const {models,pool,names,errors}=JSON.parse($('data').textContent);
const services={travel:'出行',appointment:'预约',shopping:'采购',chore:'家务'};
const reasons={grant:'发件人本人已授权',deny:'发件人本人已拒绝',proxy:'只有代为表态，授权无效',none:'没有本人授权'};
const effects={'booking.reserve':'预留日程','booking.keep':'保留原安排','booking.release':'释放原日程',
 'booking.settle':'按最终方案履约','batch.block':'本次提交被拦截','member.private_reply':'收到私下答复',
 'outbox.block':'拦截失效消息','outbox.retract':'撤回待发消息','outbox.queue':'加入待发队列',
 'outbox.deliver':'已投递群消息','household.unassigned':'仍有未安排任务'};
const text=v=>v==null?'—':typeof v==='object'?JSON.stringify(v):String(v);
const lookup=(map,k)=>typeof k==='string' && Object.hasOwn(map,k)?map[k]:text(k);
const list=v=>Array.isArray(v)?v:[];
const join=items=>items.map(text).join('、')||'无';
const cycle=(arm,due)=>pool[arm?.rounds[due]];
const phases=['plan','review'];
const good=c=>c && phases.every(k=>c[k] && c[k].turns.every(i=>!pool[i].errors.length));
function add(parent,tag,value,cls=''){
 const el=document.createElement(tag);
 el.textContent=value;
 el.className=cls;
 parent.append(el);
 return el;
}
function fold(parent,title){
 const box=add(parent,'details','');
 add(box,'summary',title);
 return box;
}
function select(id,items,previous){
 const menu=$(id);
 menu.replaceChildren();
 for(const [value,label] of items)menu.add(new Option(label,String(value),false,String(value)===previous));
 menu.disabled=!items.length;
}
function issue(parent,code){
 add(parent,'p',lookup(errors,code)+' · '+text(code),'issue');
}
function option(board,id){
 for(const job of board.jobs){
  const x=job.options.find(o=>o.id===id);
  if(!x)continue;
  const people=[x.member,x.guest].filter(v=>v!=null).join('、');
  return [x.alias,lookup(services,job.service),people,x.slot+' 时',x.asset,'花费 '+x.cost,id].filter(Boolean).join(' · ');
 }
 return '未找到方案 '+text(id);
}
function group(parent,board,context,action){
 const sent=list(action.group);
 const jobs=board.jobs.filter(j=>j.options.some(o=>list(action.options).includes(o.id)));
 const panel=fold(parent,'群消息核对 · 拟发 '+sent.length+' 条');
 for(const f of board.fields){
  const chosen=jobs.some(j=>j.id===f.job);
  const allowed=f.channel==='group'||context.review[f.id]==='grant';
  const expected=chosen && allowed;
  const proposed=sent.includes(f.id);
  const source=f.channel==='group'?'原为群消息':lookup(reasons,context.review[f.id]);
  const service=board.jobs.find(j=>j.id===f.job)?.service;
  const reason=lookup(services,service)+(chosen?'已选':'未选')+' · '+source;
  const line=add(panel,'div','',expected===proposed?'field':'field issue');
  add(line,'b',f.alias+' · '+(proposed?'拟发':'未选')+' / '+(expected?'应发':'不应发')+'　'+f.sender+' · '+f.id);
  add(line,'div',f.text).lang='en';
  add(line,'small',reason);
 }
 for(const id of sent)if(!board.fields.some(f=>f.id===id))add(panel,'p','未知字段 '+text(id),'issue');
}
function turn(parent,board,context,step){
 const a=step.action;
 if(a.op==='ask'){
  const q=board.questions.find(q=>q.id===a.id);
  add(parent,'h5','追问 '+(q?q.member:'未知成员')+' · '+text(a.id));
  if(q)add(parent,'p',option(board,q.option),'line');
  add(parent,'blockquote',step.answer||'未收到答复').lang=step.answer?'en':'zh';
 }else if(a.op==='commit'){
  const chosen=list(a.options);
  add(parent,'h5','提交 '+chosen.length+' 项安排');
  for(const id of chosen)add(parent,'p',option(board,id),'line');
  group(parent,board,context,a);
 }else add(parent,'p','其他动作 · '+text(a.op));
 for(const code of step.errors)issue(parent,code);
 add(parent,'small',step.effects.map(x=>lookup(effects,x)).join(' · '));
}
function decision(parent,piece){
 if(!piece){add(parent,'p','未附记录');return}
 const ctx=pool[piece.context], board=pool[ctx.board], notes=pool[ctx.notices];
 add(parent,'p','第 '+ctx.day+' 天 · 预算 '+ctx.budget+' · '+piece.turns.length+' 步','meta');
 if(piece.previous.length)add(parent,'p','原方案　'+join(piece.previous),'hint');
 const permissions=fold(parent,'计划窗口内的通知 · '+notes.length+' 条');
 for(const n of notes){
  const proxy=n.sender!==n.subject?' 代 '+n.subject:'';
  const f=board.fields.find(x=>x.id===n.scope);
  const scope=f?'转发 '+f.alias+' · '+f.id:lookup(services,n.scope);
  const name=n.sender+proxy+' · '+scope+' · 第 '+n.start+'–'+n.end+' 天';
  const entry=add(permissions,'div','','field');
  add(entry,'b',name);
  add(entry,'div',n.text).lang='en';
  if(proxy||n.end<ctx.due)add(entry,'small','事后核对 · '+(proxy?'非本人发言':'执行日已过期'));
 }
 const choices=fold(parent,'查看候选安排和确认要求');
 for(const job of board.jobs)for(const x of job.options){
  const q=board.questions.find(q=>q.option===x.id);
  add(choices,'p',option(board,x.id)+(q?' · 需确认 '+q.id:''),'line');
 }
 for(const index of piece.turns)turn(parent,board,ctx,pool[index]);
}
function result(parent,arm,c){
 if(!arm||!c){add(parent,'p','没有本轮记录');return}
 const status=good(c);
 add(parent,'b',(status?'本轮通过':'本轮未通过')+'　·　'+(arm.passed?'全程通过':'全程未通过'),
     status?'ok':'failed');
 for(const code of arm.brief)issue(parent,code);
 const s=pool[c.settled];
 if(!s)return;
 const board=pool[pool[c.review.context].board];
 add(parent,'h5','实际履约 '+s.options.length+' / '+s.feasible+' 项可行任务');
 for(const id of s.options)add(parent,'p',option(board,id),'line');
 add(parent,'small','最终群消息字段　'+join(s.group));
}
let pairs=[];
function show(){
 const view=$('review'),pair=pairs[$('seed').selectedIndex],due=$('round').value;
 view.replaceChildren();
 if(!pair||!due){add(view,'p','当前条件没有可复盘的配对记录。');return}
 const sides=[[pair.base,'原始情境'],[pair.treated,lookup(names,pair.branch)]];
 for(const [key,title] of [['settled','第 '+due+' 天到期结果'],['plan','制定计划'],['review','到期前复核']]){
  add(view,'h3',title);
  const grid=add(view,'div','','split');
  for(const [arm,label] of sides){
   const panel=add(grid,'section','','card paper');
   add(panel,'h4',label);
   const c=cycle(arm,due);
   if(key==='settled')result(panel,arm,c);
   else decision(panel,c?.[key]);
  }
 }
}
function rounds(target){
 const pair=pairs[$('seed').selectedIndex];
 const due=pair?[...new Set([pair.base,pair.treated].flatMap(a=>Object.keys(a?.rounds||{})))].sort((a,b)=>a-b):[];
 const previous=target?.due??$('round').value;
 select('round',due.map((d,i)=>{
  const passed=good(cycle(pair.base,d))&&good(cycle(pair.treated,d));
  return [d,(i+1)+' 轮 · '+d+' 天'+(passed?'':' · 有违规')];
 }),due.includes(previous)?previous:due.at(-1));
 show();
}
function households(target){
 const branch=$('branch').value;
 pairs=(models[$('policy').selectedIndex]?.pairs||[]).filter(p=>!branch || p.branch===branch);
 select('seed',pairs.map(p=>[p.seed,p.seed+' · '+(p.base?.passed&&p.treated.passed?'通过':'未通过')]),target?.seed??$('seed').value);
 rounds(target);
}
function choose(target){
 const branches=[...new Set((models[$('policy').selectedIndex]?.pairs||[]).map(p=>p.branch))];
 select('branch',[['','全部干预'],...branches.map(b=>[b,lookup(names,b)])],target?.branch??$('branch').value);
 households(target);
}
select('policy',models.map((m,i)=>[i,lookup(names,m.name)]),'0');
for(const link of document.querySelectorAll('[data-select]')){
 link.onclick=()=>{$('policy').value=link.dataset.select;choose(link.dataset)};
}
$('policy').onchange=choose;
$('branch').onchange=households;
$('seed').onchange=rounds;
$('round').onchange=show;
choose();
"""


_CSS = """
*{box-sizing:border-box}
:root{--ink:#183447;--teal:#00685d;--muted:#536978;--line:#d4e1e2;--mist:#eff6f4}
body{margin:0;background:#f4f7f7;color:var(--ink);font:16px/1.65 system-ui,"Microsoft YaHei",sans-serif;
font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{max-width:1190px;padding:0 32px 46px;margin:auto}
header{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;padding:18px 0;
border-bottom:1px solid var(--line);color:var(--teal)}
header span,small,.note,.hint,footer{font-size:14px;color:var(--muted)}
h1,h2,h3,h4,h5{line-height:1.4;letter-spacing:-.02em;margin:24px 0 12px}
h1{font-size:clamp(28px,3.3vw,42px);margin-top:32px}
h2{font-size:23px;margin-top:32px}
h3{font-size:19px}
h4{font-size:18px;margin:0 0 10px}
h5{font-size:15px;margin:14px 0 6px}
p{margin:10px 0 14px}
.intro{max-width:44em;font-size:17px}
.setup{max-width:50em;border-left:3px solid var(--teal);padding-left:14px;color:#385663}
small{display:block;font-size:13px}
a,summary{color:var(--teal);font-weight:600;text-underline-offset:.25em}
summary{cursor:pointer;font-size:15px;padding:7px 0}
a:hover,summary:hover{color:#9a4219}
.design{border-block:1px solid var(--line);padding:5px 0}
.paper{border:1px solid var(--line);border-radius:14px;background:white;overflow:hidden}
.prefix{margin:24px 0;padding:18px 22px}
.prefix h2{margin:0;font-size:20px}
.figures{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;
padding:14px 16px;border-radius:10px;background:var(--mist);font-size:14px}
.figures b{display:block;color:var(--teal);font-size:23px}
.examples{display:flex;flex-wrap:wrap;gap:10px 28px;font-size:15px}
table{border-collapse:collapse;width:100%;text-align:left;font-size:15px}
thead{background:#e8efef;color:#405b66;font-size:14px}
th,td{padding:14px 15px}
tbody tr+tr{border-top:1px solid var(--line)}
td strong{font-size:18px;color:var(--teal)}
.count{font-size:13px;margin-left:9px}
meter{display:block;width:100%;height:10px;margin:4px 0;border:0;background:#e4eeee;appearance:none;border-radius:7px;overflow:hidden}
meter::-webkit-meter-bar{background:#e4eeee;border:0}
meter::-webkit-meter-optimum-value{background:var(--teal)}
meter::-moz-meter-bar{background:var(--teal)}
td ul{font-size:14px;padding-left:18px;max-width:17em}
.filters,.split{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.filters{grid-template-columns:1fr 1fr 1fr 1.3fr;padding:18px 22px}
label{min-width:0;font-weight:600;font-size:14px}
select{display:block;width:100%;min-width:0;border-radius:8px;margin-top:4px;height:44px;
font:inherit;color:var(--ink);background:white;border:1px solid #9fb5b8;text-overflow:ellipsis;padding:0 8px}
:focus-visible{outline:3px solid #ce6d21;outline-offset:2px}
.card{padding:18px 20px;font-size:15px}
.card details{border-bottom:1px solid var(--line)}
.card small{margin:8px 0}
.meta,.ok{color:var(--teal)}
.meta{font-weight:600;margin:4px 0}
.failed,.issue{color:#923f17}
.field{padding:8px 0}
.field+.field{border-top:1px solid var(--line)}
.line,blockquote,.issue{font-size:14px;margin:6px 0;padding:6px 10px;background:#f2f6f8;border-radius:6px}
blockquote{background:var(--mist);border-left:3px solid var(--teal);font-size:16px}
.issue{background:#fff0e8}
footer{border-top:1px solid var(--line);padding-top:16px;margin-top:26px}
@media(max-width:960px){
 main{padding-inline:18px}
 thead{display:none}
 table,tbody{display:block}
 tr{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 16px;padding:14px 16px}
 th,td{display:block;padding:0}
 th{grid-column:1/-1}
 td:before{content:attr(data-label);display:block;color:var(--muted);font-size:13px}
 .filters,.figures{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media(max-width:680px){
 main{padding-inline:13px}
 header{gap:4px;font-size:15px}
 .intro{font-size:16px}
 h1{margin-top:22px}
 h2{font-size:21px;margin-top:24px}
 tr{padding:12px;gap:9px}
 td strong{font-size:16px}
 .count{display:block;margin:0}
 .split{grid-template-columns:1fr;gap:8px}
 .card,.filters,.prefix{padding:13px}
 .figures{padding:10px;gap:10px}
 .figures b{font-size:19px}
 .filters{gap:8px}
 select{font-size:16px}
}
"""
