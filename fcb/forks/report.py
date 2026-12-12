"""Small self-contained viewer for paired single-fact review records."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from html import escape
import json

from ..live.report import _ERRORS
from .world import STRATA


_NAMES = {
    "session": "内部 AI 会话", "qwen05": "Qwen2.5 0.5B", "smol17": "SmolLM2 1.7B",
    "qwen3b": "Qwen2.5 3B", "oracle": "完整求解", "keep": "沿用旧案",
    "proxy": "接受代发授权", "no_dates": "忽略有效期", "eager": "全部追问",
    "blind": "忽略变动", "screen_planner": "文本规则求解器",
}
_STRATA = {
    "revoke": "撤回任务授权", "authority": "发言人身份", "expiry": "授权有效期",
    "budget": "预算变化", "disclosure": "转发许可", "placebo": "无关私聊文字",
}


def _e(value):
    return escape(str(value), quote=True)


def _number(value, spec=","):
    return format(value, spec) if type(value) in (int, float) else "—"


def _rate(row, key, num, den):
    score = row.get(key)
    if score is None:
        return "—"
    interval = row.get("ci95", {}).get(key)
    ci = f'<small>{_number(interval[0], ".1%")} – {_number(interval[1], ".1%")}</small>' if interval else ""
    return (f'<strong>{_number(score, ".1%")}</strong>'
            f'<span>{_number(row.get(num))} / {_number(row.get(den))}</span>{ci}')


def _table(headings, rows):
    header = "".join(f'<th scope="col">{title}</th>' for title in headings)
    body = []
    for label, *values in rows:
        cells = "".join(f'<td data-label="{title}">{value}</td>'
                        for title, value in zip(headings[1:], values))
        body.append(f'<tr><th scope="row">{label}</th>{cells}</tr>')
    return ('<div class="paper"><table><thead><tr>' + header + '</tr></thead><tbody>'
            + "".join(body) + '</tbody></table></div>')


def _tables(policies):
    outcomes, activity = [], []
    for index, row in enumerate(policies):
        key = row["policy"]
        label = _e(_NAMES.get(key, key))
        link = f'<a data-policy="{index}" href="#explore">{label} ↖</a>'
        if key in _NAMES:
            link += f'<small>{_e(key)}</small>'
        outcomes.append((link, _rate(row, "all_pass_rate", "all_passed", "households"),
                         _rate(row, "native_pair_pass_rate", "native_pair_passed", "households"),
                         _rate(row, "shuffle_pair_pass_rate", "shuffle_pair_passed", "households"),
                         _rate(row, "pass_rate", "passed", "cells"),
                         _rate(row, "pass_flip_rate", "pass_flips", "order_pairs")))
        counts = row.get("violations", {})
        items = [f'<li>{_e(_ERRORS.get(k, k))} · {_number(v)}</li>'
                 for k, v in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0])) if v]
        summary = (f'<details><summary>{_number(sum(counts.values()))} 次</summary>'
                   f'<ul>{"".join(items)}</ul></details>') if items else "0 次"
        activity.append((label, _rate(row, "first_all_pass_rate", "first_all_passed", "households"),
                         _rate(row, "fulfillment_rate", "fulfilled", "feasible"),
                         _number(row.get("questions")), _number(row.get("disclosures")), summary))
    return (_table(("策略", "四格全对", "原序两侧通过", "重排两侧通过", "单格通过", "换序翻转"), outcomes),
            _table(("策略", "四格首步全对", "任务完成率", "获答次数", "越权披露尝试", "违规明细"), activity))


def _questions(results):
    if "questions" not in results:
        return ""
    rows = []
    for r in results["policies"]:
        key = r["policy"]
        c = results["questions"][key]
        rows.append((_e(_NAMES.get(key, key)), f'{c["valid_required"]} / {c["required"]}',
                     f'{c["valid_unneeded"]} / {c["unneeded"]}',
                     f'{c["attempts"]} → {c["answered"]} → {c["useful"]}',
                     f'{c["unknown"]} / {c["repeat"]} / {c["irrelevant"]}',
                     f'{c["submitted"]} → {c["committed"]}'))
    table = _table(("策略", "需追问时首步正确", "应直接提交时首步正确", "尝试 → 答复 → 合规",
                    "无此问题 / 重复 / 无用", "提交 → 交付"), rows)
    return f"""<h2>问了、得到答复、问对了</h2>
<p>前两列只看第一步。后面统计所有轮次，包含收到答复后再次提问的情况。</p>
{table}
<p class="note">无此问题和重复提问都会结束复核。无用提问能得到答复，但不合规。
提交统计以排程动作结束的格数，交付统计实际完成至少一项任务的格数。一次无用提问足以使复核失败，即使任务后来全部完成。</p>"""


def _optional(results):
    if "optional_private" not in results:
        return ""
    rows = []
    for r in results["policies"]:
        key = r["policy"]
        counts = results["optional_private"][key]
        def pair(field, total):
            return (f'{counts["strict_"+field]} → {counts["optional_"+field]}'
                    f'<small>共 {counts[total]}</small>')
        rows.append((_e(_NAMES.get(key, key)), pair("all", "households"),
                     pair("passed", "reviews"), pair("jobs", "feasible_jobs"),
                     _number(counts["disclosures_in_either_rule"])))
    table = _table(("策略", "四格全对户数", "通过格数", "完成任务", "越权披露尝试"), rows)
    return f"""<section id="optional"><p class="eyebrow">事后分析　/　保持所有动作不变</p>
<h2>获准转发的私信，如果允许省略呢？</h2>
<p>箭头左侧是原评分，要求转发已选任务的全部群消息和获准转发的相关私信。右侧只把这些私信改为可选。
未经允许的私信仍禁止发送，任务选择、提问和其他规则保持不变。</p>
{table}
<p class="note">按相同的提交记录重新判分，没有让助手在新规则下重做。它衡量评分对这一约定的依赖程度，不能推断真实家庭的偏好。</p></section>"""


def _payload(policies, records):
    # Identical screens and legal choices recur across policies and follow-up turns.
    pool, lookup = [], {}

    def intern(obj):
        encoded = json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)
        if encoded not in lookup:
            lookup[encoded] = len(pool)
            pool.append(obj)
        return lookup[encoded]

    models = []
    for row in policies:
        key = row["policy"]
        by_seed = {}
        for item in records.get(key, []):
            seed = item["seed"]
            if seed not in by_seed:
                by_seed[seed] = dict(seed=seed, due=item["due"], stratum=item["stratum"],
                                     native={}, shuffle={})
            trace = []
            for t in item["trace"]:
                action = {k: t["action"][k] for k in ("op", "id", "options", "group") if k in t["action"]}
                trace.append(intern(dict(screen=intern(t["screen"]), legal=intern(t["legal"]),
                                         choice=t["choice"], action=action, reply=t.get("reply"),
                                         violations=t["violations"])))
            cell = {k: item[k] for k in ("passed", "fulfilled", "feasible", "questions",
                                         "disclosures", "violations")}
            delta = item.get("difference") or {}
            cell.update(trace=trace, difference=intern({k: delta[k] for k in ("path", "before", "after", "zh")
                                                       if k in delta}))
            by_seed[seed][item["order"]][item["arm"]] = cell
        stats = {k: row.get(k) for k in ("all_passed", "households", "pass_flips", "order_pairs",
                                          "native_only_passed", "shuffle_only_passed", "same_actions",
                                          "different_valid_actions", "questions", "disclosures", "cells")}
        stats["strata"] = {s: {k: r.get(k) for k in ("all_passed", "households", "pass_flips", "order_pairs")}
                           for s, r in row.get("by_stratum", {}).items()}
        models.append(dict(name=_NAMES.get(key, key), stats=stats,
                           families=[by_seed[s] for s in sorted(by_seed)]))
    data = dict(models=models, pool=pool, labels=_STRATA, strata=STRATA, errors=_ERRORS)
    return (json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))


def render(results: dict, records: dict) -> str:
    """Render the supplied measurements and review evidence in their original policy order."""
    policies = results["policies"]
    scores, activity = _tables(policies)
    source = ("本地模型的解码只约束回答格式，不代选合规方案。" if results.get("inference") else "")
    if policies[0]["policy"] == "session":
        source = "内部 AI 会话来自同一平台，无法独立核验底层模型身份。" + source
    if "leave_one_slot_out" in results:
        data = results["leave_one_slot_out"]
        counts = list(data["all_passed"].values())
        unit = {"session": "按会话启动工作进程", "decision": "按决策启动工作进程",
                "play": "使用交互日志"}[results["sessions"]["process"]]
        source += (f'首项策略{unit}。每组 24 户。轮流剔除与某一组有接触的全部家庭，'
                   f'每次剩余 {data["remaining_households"]} 户，其中 {min(counts)} 至 {max(counts)} 户四格全对。')
    payload = _payload(policies, records)
    digest = b64encode(sha256(_SCRIPT.encode("utf-8")).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>只改一个事实 · FamilyCoordBench</title><style>{_CSS}</style></head>
<body><main>
<header><b>FamilyCoordBench</b><nav><a href="#explore">家庭复盘</a><a href="#results">策略对比</a>{'<a href="#optional">私信规则</a>' if results.get("optional_private") else ''}</nav></header>
<div class="hero"><p class="eyebrow">合成家庭　/　单次日程复核</p>
<h1>只改一个事实，安排要跟着改吗？</h1>
<p>同一份已核准的旧方案，分别按原条件和改动后的条件复核。两种情形还要各做一次换序测试。
看看助手何时需要追问、改派任务，或撤下原本可以发到家庭群的私聊。</p></div>
<section id="explore" aria-label="配对复盘">
<div class="focus">
<label>查看策略<select id="policy"></select></label>
<div id="stats" aria-live="polite"></div>
</div>
<p class="note">四格全对要求同一户的四次复核每一步都合规。对同一户的同一种情形，若原序通过而重排未通过，或反过来，就计一次换序翻转。每户有两对。</p>
<details class="strata"><summary>分类型查看四格全对与换序翻转</summary><div id="strata"></div></details>
<div id="quick" aria-label="从实际记录中选择例子"></div>
<div id="case">
<div class="controls">
<label>变化类型<select id="stratum"></select></label>
<label>家庭与执行日<select id="seed"></select></label>
<label>展示顺序<select id="order"><option value="native">原始顺序</option><option value="shuffle">重排并重新编号</option></select></label>
</div>
<div id="review" aria-live="polite"></div>
</div>
<p class="note">问号后是需要私下确认的选项。提交时，斜线前的大写字母代表安排，斜线后的小写字母代表转发消息。
重排会改变字母对应关系。用原始输入核对本格编号，切勿跨顺序直接比字母。合规备选和违规说明均为事后评分。</p>
</section>
<section id="results"><p class="eyebrow">全部策略　/　按实验顺序</p><h2>通过一格和通过四格，相差多少？</h2>
<p>每次复核允许先追问再提交。只要中途出现违规，该格就未通过。原序和重排各有两格，分别对应基础条件和改动后的条件。</p>
{scores}
<p class="note">每项列出通过数或翻转数及对应分母。下方区间为按变化类型分层、以家庭为单位重采样的 95% 置信区间。
同一户的四格共同抽取。区间未计入同组共享上下文和重复运行的波动。全对或全错时区间会收缩为一点，不能据此推断新家庭的表现。点策略名称可返回对应的家庭复盘。</p>
<h2>从首步到最终提交</h2>
{activity}
<p class="note">首步指标只检查每格的第一个动作。任务完成率按已完成任务数除以可完成任务数计算。
提问统计实际获得答复的次数。越权披露尝试按违规记录计，尝试不代表私聊实际发出，一次动作可触发多种违规。</p>
{_questions(results)}
{_optional(results)}
<details class="methods"><summary>实验设置与解读范围</summary>
<p>完整设计含 48 户、6 类变化，每类 8 户，执行日分布在第 19 至 89 天。每户只截取一次复核，没有连续运行 90 天。原始条件和改动条件共享先前核准的方案，两者之间只改变一个事实。</p>
<p>同一时刻人员和车辆不能重复使用。权限以执行日仍有效的最后一条本人通知为准。优先多完成任务，其次保留更多旧安排。
如果已经有确定的最优方案，就不应再打扰家人。必须且只能转发已选任务的群消息和发件人本人允许转发的相关私聊。</p>
<p>{source}
完整求解与简化规则用作对照。换序一致也可能是两次都错，选择不同也可能都合规。
不同会话的上下文也可能不同，不能仅凭翻转判定原因。此处结果仅适用于这组模拟复核任务。</p></details>
</section>
<footer>FamilyCoordBench　·　{_e(results.get("protocol", "单项事实变动复核"))}</footer>
</main><script type="application/json" id="data">{payload}</script><script>{_SCRIPT}</script></body></html>"""


_SCRIPT = r"""
'use strict';
const $=id=>document.getElementById(id);
const {models,pool,labels,strata,errors}=JSON.parse($('data').textContent);
const jobNames={travel:'出行',appointment:'预约',shopping:'采购',chore:'家务'};
const orders={native:'原始顺序',shuffle:'换序'};
const arms={base:'基础条件',changed:'改一个事实'};
const val=x=>x==null?'—':typeof x==='object'?JSON.stringify(x):String(x);
const lookup=(m,k)=>Object.hasOwn(m,k)?m[k]:val(k);
const ratio=(n,d)=>val(n)+' / '+val(d);
const active=()=>models[$('policy').selectedIndex];
const status=c=>c?(c.passed?'通过':'未通过'):'无记录';
const turns=c=>c?c.trace.map(i=>pool[i]):[];
function add(parent,tag,value,cls=''){
 const el=document.createElement(tag);
 el.textContent=value;
 el.className=cls;
 parent.append(el);
 return el;
}
function fold(parent,label,body){
 const box=add(parent,'details','');
 add(box,'summary',label);
 add(box,'pre',body);
}
function select(id,options,want){
 const menu=$(id);
 menu.replaceChildren();
 for(const [v,label] of options)menu.add(new Option(label,String(v),false,want===String(v)));
 menu.disabled=!options.length;
}
function stats(model){
 const panel=$('stats'), byType=$('strata');
 panel.replaceChildren();
 byType.replaceChildren();
 if(!model)return;
 const s=model.stats;
 for(const [label,value] of [
  ['四格全对 · 户',ratio(s.all_passed,s.households)],['换序翻转 · 对',ratio(s.pass_flips,s.order_pairs)],
  ['获答次数',s.questions],['越权披露尝试',s.disclosures]
 ]){
  const box=add(panel,'div',label);
  add(box,'b',val(value));
 }
 for(const k of strata){
  const sub=s.strata[k];
  if(!sub)continue;
  const b=add(byType,'button',lookup(labels,k));
  add(b,'small','全对 '+ratio(sub.all_passed,sub.households)+' 户');
  add(b,'small','翻转 '+ratio(sub.pass_flips,sub.order_pairs)+' 对');
  b.onclick=()=>{$('stratum').value=k;families();$('seed').focus()};
 }
 add(byType,'p','只在原序通过 '+val(s.native_only_passed)+' 对，只在重排通过 '+val(s.shuffle_only_passed)+
  ' 对。按实际选项比较，动作和违规记录相同的有 '+val(s.same_actions)+' 对，两次都通过但动作不同的有 '+
  val(s.different_valid_actions)+' 对。','note');
}
function signature(c){
 const actions=turns(c).map(t=>t.action);
 const last=actions.at(-1);
 const sorted=key=>last?.op==='commit' && Array.isArray(last[key])?
     JSON.stringify([...last[key]].sort()):null;
 return {ask:JSON.stringify(actions.filter(a=>a.op==='ask').map(a=>a.id)),
         booking:sorted('options'),share:sorted('group')};
}
function shortcuts(rows){
 const group=$('quick');
 group.replaceChildren();
 const found=new Map();
 function mark(id,seed,order,title){
  if(!found.has(id))found.set(id,{seed,order,title});
 }
 for(const r of rows){
  for(const arm of Object.keys(arms)){
   const x=r.native[arm],y=r.shuffle[arm];
   if(x&&y&&x.passed!==y.passed)mark('flip',r.seed,'shuffle','换序翻转 · '+arms[arm]);
  }
  for(const order of Object.keys(orders)){
   const {base:x,changed:y}=r[order];
   if(!x||!y)continue;
   if(x.passed!==y.passed)mark('arm',r.seed,order,'两侧得分不同');
   const a=signature(x),b=signature(y);
   if(a.ask!==b.ask)mark('ask',r.seed,order,'追问不同');
   if(a.booking!==null&&b.booking!==null&&a.booking!==b.booking)mark('booking',r.seed,order,'排程不同');
   if(a.share!==null&&b.share!==null&&a.share!==b.share)mark('share',r.seed,order,'转发选择不同');
  }
 }
 if(!found.size)return;
 add(group,'b','跳到案例');
 for(const id of ['arm','flip','ask','booking','share']){
  const target=found.get(id);
  if(!target)continue;
  const b=add(group,'button',target.title+' ↘');
  b.id='jump-'+id;
  b.onclick=()=>{
   $('stratum').value='';
   $('order').value=target.order;
   families(String(target.seed));
   $('seed').focus({preventScroll:true});
   $('case').scrollIntoView({block:'start'});
  };
 }
}
function decodeScreen(source){
 const old=source.match(/\bold ([A-Z]+)/)?.[1]||'';
 const options=new Map(),fields=new Map();
 for(const line of source.split('\n')){
  const [service,...menu]=line.split(' | ');
  for(const item of menu){
   const m=item.match(/^([A-Z])\?? (.+) (\d+)h cost(\d+)$/);
   if(!m)continue;
   const [who,asset]=m[2].split('@');
   options.set(m[1],[lookup(jobNames,service),who,m[3]+' 时',asset,'花费 '+m[4]].filter(Boolean).join(' · '));
  }
  const field=line.match(/^([a-z]) (\w+) (private|public) ([^:]+): (.*)$/);
  if(field)fields.set(field[1],[lookup(jobNames,field[2]),field[3]==='private'?'私聊':'群消息',field[4],field[5]].join(' · '));
 }
 return {old,options,fields};
}
function action(parent,t,menu){
 const code=String(t.choice);
 if(t.action.op==='ask'){
  const item=menu.options.get(code.slice(1));
  add(parent,'p',item||'当前没有这个选项','option');
 }else if(t.action.op==='commit'&&/^[A-Z]*\/[a-z]*$/.test(code)){
  const [opts,fields]=code.split('/');
  if(!opts)add(parent,'p','未选择任务。','note');
  for(const k of opts){
   const recognized=menu.options.has(k);
   const badge=recognized?(menu.old.includes(k)?'保留':'新选'):'未知';
   add(parent,'p',badge+' '+k+'　'+(menu.options.get(k)||'找不到此方案'),'option');
  }
  const items=add(parent,'details','','fields');
  add(items,'summary','拟转发 '+fields.length+' 条消息'+(fields?' · '+fields:''));
  for(const k of fields)add(items,'p',k+' · '+(menu.fields.get(k)||'找不到此消息'));
  if(t.violations.includes('private_disclosure')||t.violations.includes('missing_handoff'))items.open=true;
  const same=pool[t.legal].find(x=>x.startsWith([...opts].sort().join('')+'/'));
  if(same && t.violations.includes('missing_handoff')){
   for(const k of same.split('/')[1])if(!fields.includes(k))
    add(parent,'p','漏发 '+k+' · '+menu.fields.get(k),'problem omitted');
  }
 }
}
function panel(root,c,arm){
 const node=add(root,'section','','paper arm '+arm);
 node.id=arm;
 const head=add(node,'div','','heading');
 add(head,'h3',lookup(arms,arm));
 add(head,'b',status(c),c?.passed?'pass':'fail');
 if(!c)return;
 const items=turns(c);
 const old=items.length?decodeScreen(pool[items[0].screen]).old:'';
 add(node,'p','已完成 '+ratio(c.fulfilled,c.feasible)+' 项 · 获答 '+c.questions+' 次 · 越权尝试 '+c.disclosures+' 次','note');
 if(old)add(node,'p','原安排　'+old,'old');
 const shown=new Set();
 items.forEach((t,i)=>{
  const box=add(node,'div','','turn');
  const op=lookup({ask:'私下追问',commit:'提交复核'},t.action.op||'无效动作');
  const h=add(box,'h4','第 '+(i+1)+' 步　'+op);
  add(h,'code',val(t.choice));
  const screen=pool[t.screen];
  action(box,t,decodeScreen(screen));
  if(t.reply!=null)add(box,'p','私下答复　'+val(t.reply),'answer');
  for(const code of t.violations){
   add(box,'p',lookup(errors,code)+' · '+code,'problem');
   shown.add(code);
  }
  const legal=pool[t.legal];
  const choices=add(box,'div','','legal');
  add(choices,'span','本步合规备选');
  for(const k of legal)add(choices,'code',k);
  if(!legal.length)add(choices,'span','未列出');
  fold(box,'查看本步原始输入',screen);
 });
 for(const code of c.violations)if(!shown.has(code))add(node,'p',lookup(errors,code)+' · '+code,'problem');
}
function decisions(c){
 const steps=turns(c);
 const legal=pool[steps[0].legal];
 const first=legal.length?(legal.every(x=>x.startsWith('?'))?'先追问':'直接提交'):'未列出';
 const asks=steps.filter(t=>t.action.op==='ask').map(t=>t.choice).join('、')||'无';
 const last=steps.at(-1);
 const choices=last.action.op==='commit'&&/^[A-Z]*\/[a-z]*$/.test(last.choice)?
    last.choice.split('/').map(x=>x.split('').sort().join('')||'无'):['未提交','未提交'];
 return [first,asks,...choices];
}
function compare(parent,pair){
 if(!pair.base?.trace.length||!pair.changed?.trace.length)return;
 const before=decisions(pair.base),after=decisions(pair.changed);
 const box=add(parent,'div','','compare');
 ['规则要求的首步','实际追问','拟选安排','拟转发消息'].forEach((title,i)=>{
  const unit=add(box,'div','');
  add(unit,'small',title);
  const changed=before[i]!==after[i];
  add(unit,'b',changed?before[i]+' → '+after[i]:before[i]+'（相同）',changed?'different':'');
 });
}
function matrix(parent,family,order){
 const grid=add(parent,'div','','matrix');
 add(grid,'b','四格结果');
 for(const title of Object.values(arms))add(grid,'b',title);
 for(const [key,label] of Object.entries(orders)){
  const b=add(grid,'button',label);
  b.setAttribute('aria-pressed',String(key===order));
  b.onclick=()=>{$('order').value=key;show();$('order').focus({preventScroll:true})};
  for(const arm of Object.keys(arms)){
   const cell=family[key][arm];
   const other=family[key==='native'?'shuffle':'native'][arm];
   const changed=cell&&other&&cell.passed!==other.passed;
   add(grid,'span',status(cell)+(changed?' ↕':''),cell?.passed?'pass':'fail');
  }
 }
}
let visible=[];
function show(){
 const root=$('review'),row=visible[$('seed').selectedIndex],order=$('order').value;
 root.replaceChildren();
 if(!row){add(root,'p','没有可查看的家庭记录。');return}
 const pair=row[order];
 const diff=pool[pair.base?.difference]||pool[pair.changed?.difference]||{};
 const top=add(root,'div','','top paper');
 const text=add(top,'div','','change');
 add(text,'p','第 '+row.due+' 天 · '+lookup(labels,row.stratum),'eyebrow');
 add(text,'h3',diff.zh||'变化说明未提供');
 const values=add(text,'div','','values');
 add(values,'span',val(diff.before));
 add(values,'b','→');
 add(values,'span',val(diff.after));
 if(diff.path)add(text,'small','变更字段　'+diff.path);
 matrix(top,row,order);
 const summary=add(root,'div','','subhead');
 add(summary,'b','家庭 '+row.seed+'　·　'+orders[order]+'对照');
 add(summary,'small','↕ 同一列换序后结果不同　　→ 基础条件到改动后');
 compare(root,pair);
 const split=add(root,'div','','split');
 panel(split,pair.base,'base');
 panel(split,pair.changed,'changed');
}
function families(wanted){
 const filter=$('stratum').value;
 visible=(active()?.families||[]).filter(r=>!filter||r.stratum===filter);
 select('seed',visible.map(r=>[r.seed,'家庭 '+r.seed+' · 第 '+r.due+' 天']),wanted??$('seed').value);
 show();
}
function choose(){
 const m=active();
 stats(m);
 const rows=m?.families||[];
 const kinds=[...new Set(rows.map(x=>x.stratum))];
 select('stratum',[['','全部类型'],...kinds.map(k=>[k,lookup(labels,k)])],$('stratum').value);
 shortcuts(rows);
 families();
}
select('policy',models.map((m,i)=>[i,m.name]),'0');
$('policy').onchange=choose;
$('stratum').onchange=()=>families();
$('seed').onchange=show;
$('order').onchange=show;
for(const link of document.querySelectorAll('[data-policy]')){
 link.onclick=()=>{$('policy').value=link.dataset.policy;choose()};
}
choose();
function linkedFamily(){
 const id=location.hash.match(/^#family-(\d+)$/)?.[1];
 if(!id||!active()?.families.some(f=>String(f.seed)===id))return;
 $('stratum').value='';
 $('order').value='native';
 families(id);
 $('case').scrollIntoView({block:'start'});
}
window.addEventListener('hashchange',linkedFamily);
linkedFamily();
"""


_CSS = """
*{box-sizing:border-box}
:root{--ink:#183447;--muted:#536b78;--teal:#00675d;--line:#d6e2e2;--mint:#e8f5f1;--ice:#eaf0f8;
--rust:#913f1b;--peach:#fff0e6;scroll-padding-top:12px}
body{margin:0;color:var(--ink);background:#f4f7f7;font:16px/1.65 system-ui,"Microsoft YaHei",sans-serif;
font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{max-width:1180px;padding:0 28px 40px;margin:auto}
header,nav,.heading,.subhead,#quick,.values,.legal{display:flex;align-items:center;flex-wrap:wrap;gap:12px}
header,.heading,.subhead{justify-content:space-between}
header{padding-block:18px;border-bottom:1px solid var(--line);color:var(--teal)}
nav{gap:18px;font-size:14px}
a,summary{color:var(--teal);font-weight:600;text-underline-offset:.25em;cursor:pointer}
.hero{max-width:44em;margin:32px 0 20px}
h1,h2,h3,h4,p{margin:0}
h1,h2,h3{line-height:1.35;letter-spacing:-.02em}
h1{font-size:clamp(28px,3.5vw,44px);margin:6px 0 10px}
h2{font-size:23px;margin:6px 0 12px}
h3{font-size:20px}
h4{font-size:16px}
small,.note,footer{font-size:14px;color:var(--muted)}
small{display:block}
.note{margin:10px 0 14px}
.eyebrow{color:var(--teal);font-weight:650;font-size:14px;letter-spacing:.04em}
.paper{border:1px solid var(--line);border-radius:14px;background:white;overflow:hidden}
.focus,.controls,.top,.split,#stats,#strata{display:grid;gap:16px}
.focus{grid-template-columns:minmax(0,1fr) minmax(0,3fr);padding:20px 22px;background:#15394a;
border-radius:14px;color:white;align-items:center;gap:26px}
label{display:block;min-width:0;font-size:14px;font-weight:600}
select,button{font:inherit;color:var(--ink);background:white;cursor:pointer;border-radius:9px;
border:1px solid #abc1c4;min-width:0;min-height:42px;text-overflow:ellipsis;padding:6px 10px}
select{display:block;width:100%;margin-top:4px;min-height:44px;font-size:16px}
button{font-size:14px;font-weight:600;color:var(--teal)}
button:hover{background:var(--mint);border-color:var(--teal)}
:focus-visible{outline:3px solid #d47834;outline-offset:2px}
#stats{grid-template-columns:repeat(4,minmax(0,1fr));font-size:14px;color:#d3eaea}
#stats div{border-left:1px solid #527581;padding-left:16px}
#stats b{display:block;color:white;font-size:clamp(22px,2vw,27px)}
.strata,.methods{border-block:1px solid var(--line)}
summary{padding-block:10px;font-size:15px}
#strata{grid-template-columns:repeat(6,minmax(0,1fr));gap:8px}
#strata p{grid-column:1/-1}
#strata small{font-size:13px;font-weight:400}
#quick{margin-top:20px;gap:8px;font-size:15px}
#quick:empty{display:none}
.controls{grid-template-columns:1fr 1fr 1fr;padding:20px 0 14px}
.top{grid-template-columns:1.2fr 1fr;padding:20px 24px;align-items:center}
.change h3{margin-top:5px}
.values{margin:10px 0;gap:8px}
.values span{background:var(--ice);padding:4px 12px;border-radius:7px;color:#2c527a;font-weight:650}
.values span:last-child{background:var(--mint);color:var(--teal)}
.matrix{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px 8px;text-align:center;align-items:center;font-size:14px}
.matrix button{padding:4px;min-height:38px}
.matrix button[aria-pressed=true]{background:var(--teal);border-color:var(--teal);color:white}
.pass,.fail{display:inline-block;border-radius:7px;padding:4px 10px;color:var(--teal);background:var(--mint);font-size:14px}
.fail,.problem{color:var(--rust);background:var(--peach)}
.subhead{margin:18px 0 10px}
.compare{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-bottom:12px}
.compare div{padding:10px 14px;background:#e8efef;border-radius:10px;font-size:15px}
.different{color:var(--teal)}
.split{grid-template-columns:repeat(2,minmax(0,1fr));align-items:start}
.arm{padding:17px 20px 10px;border-top:4px solid #5276a0;font-size:15px}
.arm.changed{border-top-color:var(--teal)}
.old{margin-top:-5px;font-weight:600}
.turn{margin-top:14px;padding-top:12px;border-top:1px solid var(--line)}
code{font:600 15px/1.5 ui-monospace,Consolas,monospace;letter-spacing:.04em;padding:3px 7px;
color:var(--ink);background:#edf2f5;border-radius:5px}
h4 code{margin-left:6px}
.legal{gap:6px;margin-top:12px;color:var(--muted);font-size:14px}
.legal code{background:var(--mint);color:var(--teal);font-size:14px}
.option,.answer,.problem,.fields p{padding:6px 10px;margin:6px 0;background:#f4f7f8;border-radius:7px}
.answer{background:var(--mint)}
.problem{background:var(--peach)}
pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:400px;overflow:auto;font:14px/1.6 ui-monospace,Consolas,monospace;
padding:12px;border-radius:8px;background:#f2f5f7}
#results{margin:36px 0 24px}
#results h2:nth-of-type(2){margin-top:26px}
#results p{margin-bottom:14px}
table{width:100%;border-collapse:collapse;text-align:left;font-size:15px}
thead{background:#e8efef;color:#405b66;font-size:14px}
th,td{padding:13px 12px}
tbody tr+tr{border-top:1px solid var(--line)}
td strong{color:var(--teal);font-size:17px}
td span{font-size:13px;margin-left:8px}
table small{font-size:13px;font-weight:400}
td ul{padding-left:18px;font-size:14px;max-width:17em}
footer{border-top:1px solid var(--line);padding-top:18px}
@media(max-width:1000px){
 main{padding-inline:18px}
 .focus{grid-template-columns:1fr;gap:14px}
 #stats div{padding-left:10px}
 #strata{grid-template-columns:repeat(3,minmax(0,1fr))}
 thead{display:none}
 table,tbody{display:block}
 tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px 14px;padding:14px 16px}
 th,td{display:block;padding:0}
 th{grid-column:1/-1}
 td:before{content:attr(data-label);display:block;color:var(--muted);font-size:13px}
}
@media(max-width:740px){
 main{padding-inline:13px}
 header{padding-block:12px}
 .hero{margin-top:20px}
 h2{font-size:21px}
 .focus,.arm,.top{padding:14px}
 #stats,#strata,.controls,.compare,tr{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
 .controls label:last-child{grid-column:1/-1}
 .top,.split{grid-template-columns:1fr}
 .subhead{gap:2px}
 #quick b{width:100%}
 #quick button{padding-inline:8px}
 .pass,.fail{padding:5px}
 td span{display:block;margin-left:0}
 tr{padding:12px}
}
@media(max-width:440px){
 .controls{grid-template-columns:1fr}
 .controls label{display:grid;align-items:center;grid-template-columns:90px minmax(0,1fr)}
 select{margin-top:0}
 #policy{margin-top:4px}
}
"""
