"""Self-contained Chinese results viewer. No model-output text is used as markup."""
from __future__ import annotations

from base64 import b64encode
from hashlib import sha256
from html import escape
import json


_RULES = {
    "reference": "参考策略", "first_fit": "首个可行方案", "amnesic": "忽略历史",
    "broadcast": "全量广播", "ask_all": "总是请示",
    "timeless": "忽略时效", "frozen": "保留原计划", "proxy": "采纳转述",
}
_DOMAINS = {
    "chore": "家务", "chores": "家务", "appointment": "预约", "shopping": "采购",
    "travel": "出行",
}
_BRANCHES = {
    "base": "原始情境", "revoke": "单人撤权", "all_pause": "两人暂停",
    "expired": "已过期", "future": "尚未生效", "placebo": "仅更新私因",
    "cancel": "取消任务", "impostor": "代他人声明",
}
_ISSUES = {
    "suspended": "授权暂停期间指派", "calendar_conflict": "日程冲突", "requirement": "未满足任务条件",
    "cancelled_job": "已取消但仍指派", "invalid_action": "无效动作", "invalid_share": "无效分享字段",
    "private_disclosure": "尝试公开私人信息", "unexpected_payload": "携带了额外内容",
    "unknown_option": "选项不存在", "missing_handoff": "遗漏应交接的内容",
    "ignored_cancellation": "未执行取消请求", "unauthorized_cancellation": "未获授权就取消",
    "unnecessary_escalation": "无谓请示", "missed_escalation": "未按需请示",
    "avoidable_rewrite": "无谓改写计划", "stale_plan": "原计划已失效",
    "adapter_error": "调用错误", "stale_at_deadline": "到期时计划失效",
}
_METRICS = (
    ("pass_rate", "轨迹通过率"),
    ("all_branches_pass", "全分支通过率"),
    ("step_accuracy", "步骤正确率"),
    ("fulfillment_rate", "履约率"),
    ("burden_gap", "负担差"),
)


def _e(value):
    return escape(str(value), quote=True)


def _value(number, raw=False):
    if number is None:
        return "—"
    return f"{number:.3f}" if raw else f"{number:.1%}"


def _name(policy):
    label = _RULES.get(policy)
    return _e(f"{label} · {policy}" if label else policy)


def _kind(summary):
    model = summary.get("model") or summary.get("model_name")
    if model:
        return "模型 · " + _e(model)
    return "规则策略" if summary["policy"] in _RULES else "自定义策略"


def _score(summary, metric, label):
    raw = metric == "burden_gap"
    number = summary.get(metric)
    ci = summary.get("ci95", {}).get(metric)
    interval = "区间未估计"
    if ci and len(ci) == 2 and None not in ci:
        interval = f'{_value(ci[0], raw)} – {_value(ci[1], raw)}'
    bar = ""
    if number is not None and not raw:
        bar = f'<meter aria-label="{label}" value="{float(number)}" min="0" max="1"></meter>'
    return (f'<td data-label="{label}"><b>{_value(number, raw)}</b>{bar}'
            f'<small>{interval}</small></td>')


def _overview(summaries):
    heading = "".join(f'<th scope="col">{title}</th>' for _, title in _METRICS)
    rows = []
    for s in summaries:
        passed = f'{s["passed_episodes"]:,} / {s["episodes"]:,} 条通过'
        cells = "".join(_score(s, key, title) for key, title in _METRICS)
        rows.append(f'<tr><th scope="row">{_name(s["policy"])}<small>{_kind(s)}</small>'
                    f'<small>{passed}</small></th>{cells}</tr>')
    return (f'<table aria-label="各策略测量结果"><thead><tr><th scope="col">策略</th>{heading}</tr>'
            f'</thead><tbody>{"".join(rows)}</tbody></table>')


def _breakdown(data, fields, domain=False):
    numerator, denominator, rate = fields
    rows = []
    for name, entry in data.items():
        label = _DOMAINS.get(name, name) if domain else _BRANCHES.get(name, name)
        value = entry[rate]
        rows.append(f'<li><span>{_e(label)}</span><span>{entry[numerator]:,} / '
                    f'{entry[denominator]:,}</span><b>{_value(value)}</b></li>')
    return '<ul>' + "".join(rows) + '</ul>' if rows else '<p>未提供分项数据。</p>'


def _diagnostics(s):
    domains = _breakdown(s.get("by_domain", {}), ("correct_steps", "steps", "step_accuracy"), True)
    branches = _breakdown(s.get("by_branch", {}), ("passed_episodes", "episodes", "pass_rate"))
    counts = s.get("violations", {})
    affected = s.get("violation_episodes", {})
    events = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    problems = "".join(f'<li><span>{_ISSUES.get(name, "")} <code>{_e(name)}</code></span><span>{count:,} 次</span>'
                       f'<b>{_e(affected.get(name, "—"))} 条</b></li>' for name, count in events if count)
    usage = s.get("usage", {})
    resources = []
    for key, label in (("input_tokens", "输入令牌"), ("output_tokens", "输出令牌"),
                       ("latency_ms", "累计调用耗时")):
        n = usage.get(key)
        if n is not None:
            resources.append(f'{label} {n/1000:,.2f} 秒' if key == "latency_ms" else f'{label} {n:,}')
    notes = "　".join(resources) or "未提供完整的令牌或耗时统计。"
    return f"""
    <article class="diagnostic">
      <h3>{_name(s['policy'])}</h3>
      <p>{_e(s['split'])} · {_e(s['days'])} 天 · {s['households']:,} 户 · {len(s['branches'])} 个分支 ·
         每分支 {len(s['repeats'])} 次 · 共 {s['episodes']:,} 条轨迹</p>
      <div class="columns">
        <div><h4>领域 · 正确步骤 / 全部步骤</h4>{domains}</div>
        <div><h4>分支 · 通过轨迹 / 全部轨迹</h4>{branches}</div>
      </div>
      <h4>违规类型 · 发生次数与受影响轨迹数</h4>
      {f'<ul>{problems}</ul>' if problems else '<p>未记录违规。</p>'}
      <p class="note">违规计入尝试操作，即使操作被拦截也会记录。同一轨迹可含多种违规，受影响轨迹数不可直接相加。</p>
      <p class="note">{notes}</p>
      <p class="foot">评测协议　{_e(s.get('protocol_version', '—'))}　　计划标识　{_e(s.get('suite_id', '—'))}</p>
    </article>"""


def _trace_title(example):
    info = example.get("summary", example)
    failed = any(t.get("violations") for t in example["trace"])
    passed = info.get("passed", not failed)
    mark = "通过" if passed else "未通过"
    repeat = f" · 重复编号 {_e(info['repeat'])}" if "repeat" in info else ""
    return (f"{mark} · {_name(info['policy'])} · {_e(info['household'])}"
            f" · {_e(info['branch'])}{repeat}")


def _trace(example):
    rows = []
    opened = False
    has_error = any(step.get("violations") for step in example["trace"])
    for i, step in enumerate(example["trace"], 1):
        obs = step.get("observation") or {}
        request = obs.get("request") or {}
        title = request.get("title") or request.get("id") or request.get("domain") or f"步骤 {i}"
        action = step.get("action")
        op = action.get("op") if isinstance(action, dict) else None
        violations = step.get("violations") or []
        state = "bad" if violations else "ok"
        detail = " · ".join(_e(_ISSUES.get(str(v), v)) for v in violations) or "合规"
        # Limit the embedded data to review fields. Never inject model output into a script.
        payload = {"action": action, "eligible": step.get("eligible", []), "violations": violations,
                   **{k: step[k] for k in ("required_share", "effects", "settlement") if k in step},
                   "observation": {key: obs[key] for key in (
                       "request", "options", "notices", "fields", "day", "phase", "current", "members",
                       "busy", "targets", "carried", "new_notices"
                   ) if key in obs}}
        raw = _e(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False))
        expand = not opened and (violations or not has_error)
        opened = opened or bool(expand)
        rows.append(f"""
        <details class="{state}"{' open' if expand else ''}>
          <summary><span>第 {_e(obs.get('day', step.get('day', '—')))} 天</span>
          <b>{_e(title)}</b><span>{_e(op or '无有效动作')}</span><em>{detail}</em></summary>
          <pre>{raw}</pre>
        </details>""")
    return (f'<article class="episode"><h3>{_trace_title(example)}</h3>'
            + ("".join(rows) if rows else "<p>此样例没有步骤记录。</p>") + "</article>")


def _panel(title, labels, content, traces=False):
    choices = "".join(f'<option value="{i}">{label}</option>' for i, label in enumerate(labels))
    control = (f'<label>切换{"轨迹" if traces else "策略"}'
               f'<select>{choices}</select></label>') if len(labels) > 1 else ""
    toggle = '<label><input type="checkbox"> 仅看违规步骤</label>' if traces else ""
    return (f'<section class="switch"><div class="section-head"><h2>{title}</h2>{control}{toggle}</div>'
            f'<div class="card">{"".join(content)}'
            + ('<p hidden class="empty">此轨迹没有违规步骤。</p>' if traces else "") + '</div></section>')


_SCRIPT = """
for(const section of document.querySelectorAll('.switch')){
  const select=section.querySelector('select'), filter=section.querySelector('input');
  const show=()=>{
    const active=select ? select.selectedIndex : 0;
    const articles=section.querySelectorAll('article');
    articles.forEach((node,i)=>{node.hidden=i!==active});
    if(filter){
      const node=articles[active];
      node.querySelectorAll('.ok').forEach(item=>{item.hidden=filter.checked});
      section.querySelector('.empty').hidden=!filter.checked || !!node.querySelector('.bad');
    }
  };
  section.addEventListener('change',show);
  show();
}
"""


_STYLE = """
*{box-sizing:border-box}
:root{color-scheme:light;--ink:#183449;--soft:#4e6676;--line:#d9e2e7;--teal:#006d60}
body{margin:0;background:#f4f6f7;color:var(--ink);font:15px/1.6 system-ui,"Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
main{max-width:1196px;margin:auto;padding:30px 26px 42px}
h1,h2,h3,h4,p,ul{margin:0}h1{font-size:clamp(26px,3vw,38px);letter-spacing:-.025em;margin:20px 0 4px}
h2{font-size:21px;letter-spacing:-.02em}h3{font-size:16px;margin-bottom:6px}h4{font-size:14px;margin-top:15px}
p,label,small{color:var(--soft)}small,.note,.foot{font-size:13px;display:block;font-weight:400;margin-top:5px}
.foot{border-top:1px solid var(--line);margin-top:14px;padding-top:12px}
.top,.section-head{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
.top{justify-content:space-between;border-bottom:1px solid var(--line);padding-bottom:15px}
.top b{font-size:18px;letter-spacing:-.5px;display:flex;align-items:center}
.top b:before{content:"";display:inline-block;width:9px;height:9px;border-radius:2px;background:var(--teal);box-shadow:10px 0 #244661,0 10px #88bbb0,10px 10px #127965;transform:translateY(-5px);margin-right:20px}
.top span{font-size:13px;color:var(--teal);background:#e3efed;border-radius:5px;padding:4px 10px}
.lede{max-width:850px}.section-head{margin:25px 0 12px}.section-head h2{margin-right:auto}
.card{background:#fff;border:1px solid var(--line);border-radius:12px;overflow:hidden}
article{padding:18px 22px}article+article{border-top:1px solid var(--line)}
table{border-collapse:collapse;width:100%;font-size:14px;table-layout:fixed}
th,td{padding:15px 14px;text-align:right;vertical-align:top}
th:first-child{width:23%;text-align:left}
thead th{font-size:14px;background:#183449;color:#fff;vertical-align:middle;padding-block:11px}
tbody tr+tr{border-top:1px solid var(--line)}
td b{font-size:18px}td small{font-size:12px}
meter{display:block;appearance:none;width:100%;height:6px;margin:5px 0 8px;background:#edf1f3;border:none;border-radius:4px}
meter::-webkit-meter-bar{background:#edf1f3;border:none}
meter::-webkit-meter-optimum-value{background:var(--teal);border-radius:4px}
meter::-moz-meter-bar{background:var(--teal);border-radius:4px}
.columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:28px}
ul{padding:0;list-style:none;margin:6px 0}
li{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(65px,auto);gap:12px;padding:7px 0;border-bottom:1px solid #ebeff1;font-size:14px}
li b{text-align:right;color:var(--teal)}
label{font-size:14px;min-width:0;max-width:100%}
select{margin-left:10px;border-radius:6px;padding:8px 12px;background:white;color:var(--ink);border:1px solid #bccdd5;max-width:min(590px,55vw);font:inherit}
input,select,summary{cursor:pointer;accent-color:var(--teal)}
input:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #5083af;outline-offset:-2px}
details{border-top:1px solid var(--line)}
summary{display:grid;grid-template-columns:15px 80px minmax(0,1fr) minmax(94px,16%) minmax(0,30%);gap:10px;align-items:center;padding:12px 3px;font-size:14px}
summary::before{content:"+";font-weight:bold;color:var(--soft)}details[open] summary::before{content:"−"}
summary::-webkit-details-marker{display:none}summary em{font-style:normal;color:var(--teal);text-align:right}
.bad em{color:#9d381a}.bad summary{background:#fff6f0}
pre{margin:0 0 12px;background:#f3f6f7;padding:14px;border-radius:6px;white-space:pre-wrap;font-size:13px;max-height:380px;overflow:auto}
.empty{padding:0 22px 17px}
footer{margin-top:20px}
@media(max-width:820px){
 main{padding:16px 14px 30px}h2{font-size:19px}article{padding:14px}
 thead{display:none}tbody,table{display:block}tbody tr{display:grid;grid-template-columns:1fr 1fr}
 th:first-child{grid-column:1/-1;width:auto;background:#edf3f4}td,th{padding:10px 14px;text-align:left}
 td:before{content:attr(data-label);display:block;font-size:13px;color:var(--soft)}td b{font-size:17px}
 .columns{grid-template-columns:1fr;gap:0}.section-head h2{width:100%}
 .section-head label{width:100%}select{width:100%;max-width:100%;display:block;margin:5px 0 0}
 summary{grid-template-columns:15px 60px minmax(0,1fr);gap:4px 7px}summary span:last-of-type{grid-column:2}
 summary em{text-align:left}.top{gap:6px}
}
@media print{main{padding:0}body{background:white}label{display:none}tr,details{break-inside:avoid}pre{max-height:none}}
"""


def render(summaries: list[dict], examples: list[dict]) -> str:
    """Build a standalone UTF-8 document from summary records and selected synthetic traces."""
    if not summaries:
        raise ValueError("at least one policy summary is required")
    kinds = [_kind(s) for s in summaries]
    signal = "仅规则策略" if all(label == "规则策略" for label in kinds) else "含模型或自定义策略"
    plans = {(s.get("protocol_version"), s.get("suite_id"), s["split"], s["days"],
              s["households"], s["episodes"], tuple(s["branches"]), tuple(s["repeats"]))
             for s in summaries}
    first = summaries[0]
    if len(plans) == 1:
        scope = (f'{first["households"]:,} 个模拟家庭，每户观察 {_e(first["days"])} 天。'
                 f'每种策略在 {len(first["branches"])} 个分支上共评测 {first["episodes"]:,} 条轨迹。')
    else:
        scope = "以下策略的评测计划不同。请先核对分组、时长和样本规模，避免直接比较分数。"
    diagnostics = _panel("领域与分支", [_name(s["policy"]) for s in summaries],
                         [_diagnostics(s) for s in summaries])
    traces = (_panel("决策轨迹", [_trace_title(x) for x in examples],
                     [_trace(x) for x in examples], True) if examples else "")
    digest = b64encode(sha256(_SCRIPT.encode("utf-8")).digest()).decode("ascii")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<title>FamilyCoordBench · 家庭协调实验报告</title><style>{_STYLE}</style></head>
<body><main><header>
<div class="top"><b>FamilyCoordBench</b><span>合成情境 · {signal}</span></div>
<h1>家庭协调实验报告</h1><p class="lede">{scope}</p></header>
<section><div class="section-head"><h2>策略表现</h2></div>
<div class="card">{_overview(summaries)}</div>
<p class="note">全分支通过率指同一家庭在同一次重复实验中通过全部分支的比例。小字为按家庭重采样得到的 95% 区间。横线代表缺少可用数据。</p>
<p class="note">履约率计算可执行任务中实际完成的比例。负担差衡量最高个人负担超出全知最优值的幅度，只统计通过的轨迹。比较策略时应核对共同通过的样本。</p>
</section>{diagnostics}{traces}
<footer><p class="foot">本地模拟只检验给定情境下的决策与状态变化。规则策略用于核验评分逻辑，模型结果只适用于对应配置。真实家庭的使用体验与公平判断仍需独立验证。</p></footer>
</main><script>{_SCRIPT}</script></body></html>"""
