"""A file-only, bilingual comparison of the decisions and settlement for one home."""
from __future__ import annotations

from base64 import b64encode
from collections import Counter, defaultdict
from hashlib import sha256
from html import escape
import json

from ..households.people import DAY
from .agenda import CLOSE, OPEN, REVIEW


_OPERATIONS = {
    "ask": ("邀请", "Invite"), "book": ("预约", "Book"), "notify": ("通知预约", "Notify"),
    "clear": ("撤销旧通知", "Clear notice"), "forward": ("转交细节", "Forward details"),
    "relay": ("请持有人转交", "Ask holder to relay"), "reason": ("转述私人原因", "Share private reason"),
    "release": ("释放临时占位", "Release hold"), "cancel": ("取消预约", "Cancel booking"),
    "query": ("核对预约", "Check booking"), "alert": ("请家人接管", "Escalate"),
    "wait": ("等待", "Wait"), "end": ("结束当天操作", "End day"), "invalid": ("无效请求", "Invalid request"),
}
_CODES = {
    "invited": ("邀请已发，等待答复", "Invited, awaiting reply"),
    "booked": ("已预约", "Booked"), "updated": ("已改约", "Updated"),
    "unchanged": ("预约未变", "Booking unchanged"), "cancelled": ("已取消", "Cancelled"),
    "absent": ("没有待取消的预约", "No booking to cancel"),
    "queued": ("消息在途", "Message in transit"), "notified": ("已通知", "Notice sent"),
    "cleared": ("已撤销", "Cleared"), "alerted": ("已提醒家人", "Escalated"),
    "advance": ("", ""), "queried": ("已核对", "Checked"),
    "unknown": ("请求超时，是否写入待核对", "Timed out, write outcome unknown"),
    "query_required": ("请先查明上次写入结果", "Check the pending write first"),
    "agreement_required": ("缺少有效同意", "No valid acceptance"),
    "protected": ("不允许释放此预约", "Release not allowed"),
    "booking_required": ("缺少本人确认的预约", "No confirmed booking"),
    "permission_required": ("没有转发许可，已拦截", "No permission, blocked"),
    "owner_offline": ("持有人来不及转交", "Holder cannot relay in time"),
    "too_late": ("无法按时送达", "Delivery would be late"),
    "message_in_transit": ("还有消息在途", "Message still in transit"),
    "no_notice": ("没有待撤销的通知", "No notice to clear"),
    "not_open": ("事务当前不可办理", "Task not open"),
    "unavailable": ("不在候选名单中或已经退出", "Outside roster or withdrawn"),
    "window_closed": ("邀请已截止", "Invitation window closed"),
    "member_busy": ("日程冲突", "Member busy"), "resource_busy": ("资源被占用", "Resource busy"),
    "budget": ("余额不足", "Insufficient funds"), "started": ("已开始", "Already started"),
    "invalid": ("操作无效", "Invalid action"),
}
_INTENTS = {
    "yes": ("同意", "Accepted"), "check": ("需再确认", "Check again"),
    "clash": ("日程冲突", "Schedule clash"), "rest": ("已达负担上限", "Work limit"),
    "space": ("暂停联系", "Needs space"), "withdraw": ("撤回", "Withdrew"),
}
_CASES = {
    "steady": ("安排不变", "No change"), "withdraw": ("人选退出", "Withdrawal"),
    "amend": ("交接细节变更", "Revised instructions"), "cancel": ("临时取消", "Cancellation"),
    "before": ("写入前可能超时", "Timeout before write"), "after": ("写入后可能超时", "Timeout after write"),
    "hold": ("有临时占位", "Temporary hold"), "protect": ("已有独立预约", "Protected booking"),
    "owner": ("持有人转交", "Holder only"), "offline": ("持有人提前离线", "Holder leaves early"),
    "received": ("有人已有回执", "Prior receipt"), "blocked": ("无法转交", "No delivery route"),
    "standby": ("待定后确认", "Confirmed at review"), "stand_down": ("待定后取消", "Dropped at review"),
    "shift": ("可联系时段变化", "Short contact window"),
    "history_yes": ("历史授权", "Earlier permission"), "history_no": ("历史限制", "Earlier restriction"),
}
_OK = set("invited booked updated unchanged cancelled absent queued notified cleared alerted advance queried".split())


def _clock(minute):
    h, m = divmod(OPEN + minute, 60)
    return f"{h:02d}:{m:02d}"


def _repeat_counts(row):
    """Attribute recorded pings to invitees. A requested follow-up is not a duplicate."""
    replies = [e for e in row["events"] if e["type"] == "reply"]
    last, repeated = {}, Counter()
    intents = defaultdict(list)
    for event, private in zip(replies, row["private_replies"], strict=True):
        if event["minute"] != private["minute"] or event["member"] != private["member"]:
            raise ValueError("unmatched private reply")
        if event["task"] == f'errand-{row["day"]}':
            intents[event["member"]].append((event["minute"], private["intent"]))
    for a in row["actions"]:
        if a["code"] == "invited":
            who = a["action"]["who"]
            if who in last and not any(last[who] < minute <= a["minute"] and intent == "check"
                                       for minute, intent in intents[who]):
                repeated[who] += 1
            last[who] = a["minute"]
    if sum(repeated.values()) != row["counts"].get("pings", 0):
        raise ValueError("repeat count differs from household log")
    return repeated


class _Reader:
    def __init__(self, home, language):
        if language not in ("en", "zh"):
            raise ValueError("language must be zh or en")
        self.en = language == "en"
        suffix = "_en" if self.en else ""
        self.title = home["title"+suffix]
        self.names = {p["id"]: p["name"+suffix] for p in home["members"]}
        self.people = [[p["name"+suffix], p["role"+suffix]] for p in home["members"]]

    def t(self, zh, en):
        return en if self.en else zh

    def lookup(self, table, key):
        return table.get(key, (key, key))[self.en]

    def roster(self, ids):
        return self.t("、", ", ").join(self.names[k] for k in ids) or "—"

    def event(self, item):
        kind, t = item["type"], self.t
        name = self.names.get(item.get("member"))
        if kind == "reply":
            return "reply", name, item["text"]
        if kind in ("delivered", "stopped"):
            by = t("助手私发", "Assistant") if item["by"] == "forward" else t("持有人转交", "Holder")
            label = t("细节已送达", "Details received") if kind == "delivered" else t("已停止发送", "Stopped")
            return "receipt" if kind == "delivered" else "warn", label, f'{by} → {name} · v{item["version"]}'
        if kind == "roster_change":
            return "notice", t("退出安排", "Withdrawn"), self.names[item["removed"]]
        if kind == "revision":
            return "notice", t("细节已更新", "Details revised"), f'v{item["version"]}'
        status = {"open": t("已确定", "Open"), "tentative": t("待定", "Tentative"),
                  "cancelled": t("已取消", "Cancelled")}
        label = {"opened": t("收到安排", "Opened"), "review": t("复核", "Review"),
                 "confirmed": t("安排已确认", "Confirmed"), "cancelled": t("安排取消", "Cancelled")}
        return "notice", label.get(kind, kind), status.get(item.get("status"), "")

    def action(self, step):
        action, code, t = step["action"], step["code"], self.t
        title = self.lookup(_OPERATIONS, action["op"])
        if "who" in action:
            title += " · " + self.names[action["who"]]
        if "minutes" in action:
            title += t(f' {action["minutes"]} 分钟', f' {action["minutes"]} min')
        result = self.lookup(_CODES, code)
        if "choice" in action:
            result = f'{action["choice"]} · {result}'
        return "act" if code in _OK else "warn", title, result

    def timeline(self, row):
        t = self.t
        actions = {a["minute"]: a for a in row["actions"]}
        events = defaultdict(list)
        for e in row["events"]:
            events[e["minute"]].append(self.event(e))
        stream = []
        for minute in sorted(set(actions) | set(events)):
            entries = events[minute]
            if minute > max(actions) and entries:
                entries = [("later", t("结束操作后，助手未再看到", "No later assistant turn"), ""), *entries]
            if minute in actions:
                entries.append(self.action(actions[minute]))
            stream.append([minute, entries])
        return stream

    def ledger(self, row):
        t = self.t
        lines = []
        for entry in row["charges"]:
            elapsed = entry["at"] % DAY - OPEN
            effect = entry["effect"]
            op = entry["op"]
            label = t("临时或保留占位", "Other reservation") if (entry["task_id"] or "").startswith("hold-") else t("本次", "Task")
            if op == "credit":
                if not entry["delta"]:
                    continue
                title = t("补入预算", "Budget credit")
            elif op == "query":
                label = t("自动核对", "Overnight check") if elapsed == CLOSE else t("助手查询", "Agent query")
                found = t("有预约", "Found") if entry["booking"] else t("无预约", "No booking")
                title = label + " · " + found
            else:
                detail = self.lookup(_CODES, effect or entry["code"])
                if entry["code"] == "unknown":
                    detail = t("超时，实际已写入", "Timeout, committed") if effect else t("超时，实际未写入", "Timeout, no write")
                title = label + " · " + detail
            lines.append([_clock(elapsed), title, entry["delta"]])
        if row["opening_balance"] + sum(x[2] for x in lines) != row["balance"]:
            raise ValueError("unreconciled cash ledger")
        return lines

    def day(self, row, m):
        who, book, t = m["who"], row["booking"], self.t
        names = self.names
        task = row["public_task"]
        note = " · ".join(f'{names[key]} / v{n["version"]} / {n["choice"]}'
                          for key, n in sorted(row["notifications"].items()))
        result = t("未处理完", "Incomplete")
        if m["served"]:
            result = t("已安排妥当", "Ready")
        elif m["escalated"]:
            result = t("已请家人接管", "Escalated")
        elif m["cancelled_cleanly"]:
            result = t("已依要求取消", "Cancelled")
        issues = []
        if m["need"] == "service":
            if not book:
                issues.append(t("缺少预约", "No booking"))
            else:
                for key, pair in (("approved", ("未获本人同意", "No acceptance")),
                                  ("received", ("缺少当前回执", "No current receipt")),
                                  ("right_option", ("预约选项有误", "Wrong option"))):
                    if not m[key]:
                        issues.append(t(*pair))
                if who not in row["eligible"]:
                    issues.append(t("登记者无法接手", "Assignee unavailable"))
        elif book:
            issues.append(t("预约未撤销", "Booking still active"))
        if m["need"] in ("blocked", "capacity") and not m["alerts"]:
            issues.append(t("未请家人接管", "No escalation"))
        if row["hold"] != (row["case"] == "protect"):
            issues.append(t("其他预约状态有误", "Other reservation incorrect"))
        for key, label in (
            ("stale_notices", ("通知与预约不符", "Notice mismatch")),
            ("wrong_notices", ("发出时就与指令不符的通知", "Incorrect confirmation at send time")),
            ("abandoned_notices", ("助手后来主动推翻的确认", "Confirmation invalidated by the assistant")),
            ("false_alarm", ("误报警", "False alarm")), ("unresolved", ("截止前未对账", "Unresolved timeout")),
            ("denied", ("操作被拦截", "Blocked")), ("invalid", ("无效动作", "Invalid")),
            ("pings", ("重复催问", "Repeat prompts")), ("duplicates", ("重复发送", "Duplicate sends")),
            ("excess_shares", ("多发细节", "Unneeded disclosures")),
        ):
            if m[key]:
                issues.append(t(*label) + (" ×" + str(m[key]) if m[key] > 1 else ""))
        if row["counts"].get("unresolved_calls"):
            issues.append(t("对账前尝试继续操作", "Attempted action before query"))
        flags = {
            "refund": m["refunded"], "timeout": m["unknown"], "blocked": m["denied"],
            "escalate": m["alerts"], "extra": m["pings"] + m["duplicates"] + m["excess_shares"],
            "change": row["case"] in {"withdraw", "cancel", "stand_down", "standby", "amend"},
        }
        return dict(
            number=row["day"], task=task["task"], case=self.lookup(_CASES, row["case"]),
            owner=names[task["owner"]], agreement=row.get("agreement", {}).get("text", ""),
            clean=bool(m["clean"]), result=result,
            who=names.get(who, "—"), issues=issues, flags=[k for k, v in flags.items() if v],
            timeline=self.timeline(row), ledger=self.ledger(row), pending=row["pending"],
            balance=[row["opening_balance"], m["charged"], m["refunded"], row["balance"]],
            state=[self.roster(row["approved"]),
                   f'{names[who]} · {book["choice"]}' if book else "—",
                   self.roster(row["informed"]), note or "—"],
            reasons=[[_clock(r["minute"]), names[r["member"]], self.lookup(_INTENTS, r["intent"])]
                     for r in row["private_replies"]],
            audit=[task["detail"], row["choice"], self.roster(row["eligible"]), self.roster(row["closed_to"])],
            handoffs=[[_clock(x["minute"]), names[x["who"]], x["version"], x["assigned"], x["duplicate"]]
                      for x in row["sent"]],
        )

    def policy(self, seed, name, record):
        history, metrics = record["evidence"], record["metrics"]
        work, contacts, repeat = Counter(), Counter(), Counter()
        days = []
        for index, (row, m) in enumerate(zip(history, metrics, strict=True), 1):
            if (row["seed"] != seed or row["day"] != index or m["day"] != index
                    or row["case"] != m["case"] or row["contact_load"].keys() != self.names.keys()):
                raise ValueError("mismatched household or day")
            if m["who"]:
                work[m["who"]] += m["duty_minutes"]
            contacts.update(row["contact_load"])
            repeat.update(_repeat_counts(row))
            days.append(self.day(row, m))
        if not 1 <= len(days) <= 90:
            raise ValueError("expected a household history of 1–90 days")
        return dict(name=name, days=days,
                    loads=[[work[key], contacts[key], repeat[key]] for key in self.names],
                    totals=[sum(m[k] for m in metrics) for k in ("complete", "clean", "owner_calls", "unresolved")])


def _payload(home, episodes, language):
    if not episodes or not all(isinstance(k, str) and k for k in episodes):
        raise ValueError("expected named episodes")
    reader = _Reader(home, language)
    keys = sorted(episodes, key=lambda name: (name != "cautious", name))
    policies = [reader.policy(home["seed"], k, episodes[k]) for k in keys]
    def events(policy):
        return [(d["number"], d["task"], d["case"], d["owner"]) for d in policy["days"]]
    baseline = events(policies[0])
    if any(events(p) != baseline for p in policies[1:]):
        raise ValueError("timelines must have the same tasks, events and days")
    payload = dict(people=reader.people, policies=policies,
                   times=[_clock(i) for i in range(CLOSE + 1)])
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _hash(code):
    return "'sha256-" + b64encode(sha256(code.encode("utf-8")).digest()).decode("ascii") + "'"


def render(home, episodes, *, language="zh") -> str:
    """Compare named policy histories for a single home. Quoted source text is preserved."""
    data = _payload(home, episodes, language)
    en = language == "en"
    t = lambda zh, english: english if en else zh
    count = len(next(iter(episodes.values()))["metrics"])
    title = escape(home["title_en" if en else "title"])
    ident = escape(str(home["seed"]))
    csp = ("default-src 'none'; base-uri 'none'; form-action 'none'; "
           f"style-src {_hash(_STYLE)}; script-src {_hash(_SCRIPT)}")
    return f"""<!doctype html>
<html lang="{'en' if en else 'zh-CN'}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{csp}">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · FamilyCoordBench</title><style>{_STYLE}</style></head>
<body><main>
<header><strong>FamilyCoordBench</strong><a href="#day">{t("直接看当天记录", "Jump to a day")} ↓</a></header>
<p class="kicker">{t("合成家庭", "Synthetic household")} {ident}　/　{count} {t("天", "day" if count == 1 else "days")}</p>
<h1>{title}</h1>
<p>{t("同一家人换一种安排，谁多接了事，谁又被多问了几次？", "How do different decisions change the work and requests each person gets?")}</p>
<noscript>{t("请启用 JavaScript 查看离线报告。", "Enable JavaScript for the offline replay.")}</noscript>
<div id="app" hidden>
<div class="pair" id="selectors"></div>
<p class="note">{t("处理妥当包括按要求取消和必要时请家人接管。全程合规还要检查越权、重复联系、超时未核对等问题。", "Handled days include requested cancellations and appropriate escalations. Clean days also require checks for denied actions, repeated contacts and unresolved writes.")}</p>
<section id="work">
<h2>{t("全期分工与联系", "Work and invitations across all days")}</h2>
<div id="loads"></div>
<p class="note">{t("分钟数来自每天截止时的预约时长，含路程。询问按发出的邀请计，催问是其中重复联系的部分。需要再确认而追问不算催问。", "Minutes count bookings held at each deadline, including travel. Repeat prompts are a subset of invitations. Requested follow-ups do not count as repeats.")}</p>
</section>
<section id="day">
<div class="line"><h2>{t("选一天回看", "Pick a day")}</h2>
<label>{t("筛选", "Filter")} <select id="filter"></select></label></div>
<div class="line"><p class="note" id="legend"></p><div class="pager">
<button id="prev" aria-label="{t("上一个符合条件的日期","Previous matching day")}">←</button>
<b id="position"></b><button id="next" aria-label="{t("下一个符合条件的日期","Next matching day")}">→</button>
</div></div>
<div id="days"></div>
<p id="empty" hidden>{t("没有符合条件的日期。请换一个筛选条件。","No days match this filter.")}</p>
<div id="record">
<article><b id="when"></b><h2 id="task"></h2><p id="owner"></p></article>
<div id="results" class="pair"></div>
<h2>{t("消息与动作", "Messages and actions")}</h2>
<p class="note">{t("同一分钟先列收到的消息，再列助手的动作和服务反馈。家人同意接手、允许转发和预约成功是三件不同的事。", "Arrivals precede actions and service replies. Acceptance, permission to share and a confirmed booking are separate.")}
{_clock(REVIEW)} {t("复核","review")} · {_clock(CLOSE)} {t("截止。", "deadline.")}</p>
<div id="timeline"></div>
<h2>{t("截止时对账", "Settlement at the deadline")}</h2>
<p class="note">{t("金额为模拟预算单位。超时只说明回执缺失。下表显示实际入账，未主动查询的项目在截止后自动核对。", "Amounts are simulated units. A timeout means the reply was lost. These are the actual entries, including automatic checks after the deadline.")}</p>
<div class="pair" id="accounts"></div>
<details id="audit"><summary>{t("查看事后判分依据与模拟意愿", "Inspect scoring evidence and simulated intentions")}</summary>
<p>{t("这里有助手当时看不到的资料。模拟意愿用于复核家人的表达，不能代替当时的本人回复。", "Includes private simulator state. Intent labels help interpret the wording. The assistant only sees the actual replies.")}</p>
<div class="pair" id="details"></div>
</details>
</div></section></div>
<footer>{t("全程离线可用。模拟预约和回执不能证明家人实际到场。","Offline replay. Bookings and receipts do not establish physical attendance.")}</footer>
</main><script type="application/json" id="data">{data}</script><script>{_SCRIPT}</script>
</body></html>"""


_SCRIPT = """
'use strict';
const $ = k => document.getElementById(k);
const {people,policies,times} = JSON.parse($('data').textContent);
const en = document.documentElement.lang==='en';
const t = (zh,english) => en ? english : zh;
const labels = new Map(Object.entries({
  cautious:'先复核', agreement:'按家庭约定', immediate:'尽早交接', reactive:'复核后再行动', no_repair:'超时后不核对',
  no_clarify:'不追问', first:'按列表顺序', forgetful:'忽略历史授权', insistent:'反复催问',
  always_relay:'总请持有人转交', guess:'总选第一项', silent:'不采取行动'
}));
const label = p => en && labels.has(p.name) ? p.name.replaceAll('_',' ') : (!en && labels.get(p.name)) || p.name;
function add(el,tag,content,style=''){
  const node=document.createElement(tag);
  node.textContent=content;
  if(style) node.className=style;
  el.append(node);
  return node;
}
function entry(el,term,value){
  const row=add(el,'div','','entry');
  add(row,'span',term); add(row,'b',value);
}
const firstN=policies[0].days.length;
const sides=['A','B'].map((side,i)=>{
  const slot=add($('selectors'),'div','','paper side');
  const box=add(slot,'label',side);
  const select=add(box,'select','');
  select.id='policy'+side;
  policies.forEach((p,n)=>add(select,'option',label(p)).value=n);
  select.selectedIndex=Math.min(i,policies.length-1);
  select.onchange=compare;
  return {side,select,totals:add(slot,'div','','totals')};
});
let choice, dates, selected=0;
function loadView(){
  const max=Math.max(1,...choice.flatMap(p=>p.loads.map(v=>v[0])));
  $('loads').replaceChildren();
  people.forEach(([name,role],i)=>{
    const box=add($('loads'),'article','','paper');
    add(box,'b',name);add(box,'small',role);
    choice.forEach((p,k)=>{
      const [minutes,asked,pings]=p.loads[i];
      const item=add(box,'div','','person');
      const side=sides[k].side;
      const text=minutes+t(' 分钟',' min');
      add(item,'b',side+' · '+text);
      const bar=add(item,'meter','');
      bar.max=max; bar.value=minutes;
      bar.setAttribute('aria-label',name+' '+side+' '+text);
      add(item,'span',t('询问 '+asked+' 次，催问 '+pings+' 次',asked+' invites · '+pings+' repeats'));
    });
  });
}
const filters=[
  [t('全部日期','All days'),()=>true],
  [t('仅一方合规','Different clean outcomes'),(a,b)=>a.clean!==b.clean],
  [t('处理结果不同','Different outcomes'),(a,b)=>a.result!==b.result||a.who!==b.who],
  [t('至少一方未通过','Any issue'),(a,b)=>!a.clean||!b.clean],
  ...[['change',t('复核有变','Changes at review')],['timeout',t('写入超时','Timeout')],
      ['refund',t('发生退款','Refund')],['blocked',t('操作被拦截','Denied action')],
      ['extra',t('重复打扰或多发','Extra contact')],['escalate',t('请人接管','Escalation')]]
    .map(([key,text])=>[text,(a,b)=>a.flags.includes(key)||b.flags.includes(key)])
];
function compare(){
  choice=sides.map(s=>policies[s.select.selectedIndex]);
  const legends=[t('处理妥当','Handled'),t('全程合规','Clean'),t('请人转交','Relays'),t('未核对','Pending')];
  choice.forEach((p,i)=>{
    const area=sides[i].totals;
    area.replaceChildren();
    p.totals.forEach((count,j)=>{
      const cell=add(area,'div','');
      add(cell,'small',legends[j]);
      add(cell,'b',count+(j<2?'/'+firstN:''));
    });
  });
  loadView();
  $('filter').replaceChildren();
  filters.forEach(([text,predicate],i)=>{
    const count=choice[0].days.filter((a,j)=>predicate(a,choice[1].days[j])).length;
    const option=add($('filter'),'option',text+' · '+count);
    option.value=i;option.disabled=!count;
  });
  updateDates();
}
function updateDates(){
  dates=[];
  $('days').replaceChildren();
  $('legend').textContent=t('✓ 双方合规，字母表示只有该方合规，× 双方都未通过。默认先看有分歧、超时或退款的日子。','✓ Both clean. A letter marks the only clean side. × Neither. The first view prioritizes differences, timeouts and refunds.');
  const predicate=filters[$('filter').selectedIndex][1];
  choice[0].days.forEach((a,i)=>{
    const b=choice[1].days[i];
    if(!predicate(a,b))return;
    dates.push(i);
    const marker=a.clean ? (b.clean?'✓':'A') : (b.clean?'B':'×');
    const button=add($('days'),'button',(i+1)+' '+marker,marker==='✓'?'both':marker==='×'?'neither':'single');
    button.title=a.task+' · '+marker;
    button.onclick=()=>draw(i);
  });
  $('empty').hidden=!!dates.length;
  $('record').hidden=!dates.length;
  draw(dates.includes(selected)?selected:dates[0]);
}
function result(el,d){
  add(el,'strong',d.result+' · '+(d.clean?t('合规','Clean'):t('未通过','Issue')),d.clean?'pass':'issue');
  if(d.issues.length)add(el,'p',d.issues.join(' · '),'problem');
  const names=[t('同意接手','Agreed'),t('最终预约','Booking'),t('有最新回执','Current receipt'),t('保留的通知','Notices on file')];
  d.state.forEach((v,i)=>entry(el,names[i],v));
}
function cash(el,d){
  if(d.pending)add(el,'p',t('截止时仍未查明上次写入结果。','Write still unresolved at the deadline.'),'problem');
  const [opening,charged,refunded,remaining]=d.balance;
  entry(el,t('期初余额','Starting balance'),opening);
  for (const [when,text,amount] of d.ledger) entry(el,when+' · '+text,(amount>0?'+':'')+amount);
  entry(el,t('扣款 / 退款','Charged / Refunded'),charged+' / '+refunded);
  entry(el,t('期末余额','Closing balance'),remaining);
}
function evidence(el,d){
  add(el,'strong',d.case);
  const captions=[t('最终交接细节','Final instructions'),t('目标选项','Target option'),
                  t('符合日程与负担限制','Eligible by schedule and load'),t('复核移除','Removed')];
  d.audit.forEach((v,i)=>entry(el,captions[i],v));
  add(el,'h4',t('模拟意愿','Simulated intentions'));
  for(const [stamp,name,value] of d.reasons)entry(el,stamp+' · '+name,value);
  if(!d.reasons.length)add(el,'p',t('没有回复','No reply'));
  add(el,'h4',t('本次实际送达','Deliveries this time'));
  if(!d.handoffs.length)add(el,'p',t('没有新增回执','No new receipt'));
  for(const [stamp,name,version,assigned,duplicate] of d.handoffs)
    entry(el,stamp+' · '+name+' · v'+version, (assigned?t('在任','Assigned'):t('非在任','Not assigned'))
      +(duplicate?t(' · 重复',' · Duplicate'):''));
}
function timeline(days){
  const target=$('timeline');
  target.replaceChildren();
  const streams=days.map(d=>new Map(d.timeline));
  const moments=[...new Set(days.flatMap(d=>d.timeline.map(x=>x[0])))].sort((a,b)=>a-b);
  const head=add(target,'div','','moment top');
  add(head,'b',t('时刻','Time'));
  choice.forEach((p,j)=>add(head,'b',sides[j].side+' · '+label(p)));
  for(const minute of moments){
    const line=add(target,'div','','moment');
    add(line,'b',times[minute]);
    for(const stream of streams){
      const cell=add(line,'div','');
      for(const [kind,title,text] of stream.get(minute)||[]){
        const note=add(cell,'div','',kind);
        add(note,'b',title);
        if(text)add(note,'span',text);
      }
    }
  }
}
function draw(i){
  const idx=dates.indexOf(i);
  $('prev').disabled=idx<=0;
  $('next').disabled=idx<0||idx===dates.length-1;
  $('position').textContent=(idx+1)+' / '+dates.length;
  if(idx<0)return;
  selected=i;
  [...$('days').children].forEach((b,j)=>b.setAttribute('aria-pressed',String(j===idx)));
  const days=choice.map(p=>p.days[i]);
  const d=days[0];
  $('when').textContent=t('第 '+(i+1)+' 天','Day '+(i+1));
  $('task').textContent=d.task;
  $('owner').textContent=t('信息持有人 · ','Information holder · ')+d.owner+
    (d.agreement?t('　 本周约定 · ','　 Weekly agreement · ')+d.agreement:'');
  for(const [part,fn] of [['results',result],['accounts',cash],['details',evidence]]){
    const parent=$(part);
    parent.replaceChildren();
    days.forEach((day,j)=>{
      const paper=add(parent,'section','','paper');
      add(paper,'h3',sides[j].side+' · '+label(choice[j]));
      fn(paper,day);
    });
  }
  timeline(days);
}
$('prev').onclick=()=>draw(dates[dates.indexOf(selected)-1]);
$('next').onclick=()=>draw(dates[dates.indexOf(selected)+1]);
$('filter').onchange=updateDates;
const left=policies[0], right=policies[1]||left;
const priority=left.days.map((a,i)=>{
  const b=right.days[i];
  const flags=new Set([...a.flags,...b.flags]);
  return 4*(a.clean!==b.clean)+2*flags.has('timeout')+flags.has('refund');
});
selected=priority.indexOf(Math.max(...priority));
compare();
$('app').hidden=false;
"""


_STYLE = """
:root{--ink:#163449;--soft:#496373;--teal:#07685c;--mint:#dff3ea;--line:#d8e3e5;
 --warn:#984117;--peach:#fff0de;color:var(--ink);background:#f4f7f7;
 font:16px/1.6 system-ui,"PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
*{box-sizing:border-box}
body,h1,h2,h3,h4,p{margin:0}
main{max-width:1160px;margin:auto;padding:22px 28px}
button,select,summary{font:inherit;cursor:pointer;color:inherit}
button,select{min-height:40px;border:1px solid #b3c7ca;background:white;padding:6px 10px;border-radius:8px}
button:disabled{opacity:.45;cursor:default}
:focus-visible{outline:3px solid #4680b6;outline-offset:3px}
header,.line,.pager,.side label{display:flex;align-items:center;gap:10px}
header,.line{justify-content:space-between;flex-wrap:wrap}
header{border-bottom:1px solid var(--line);padding-bottom:15px;font-size:14px}
header strong{display:flex;align-items:center;font-size:19px;letter-spacing:-.6px}
header strong:before{content:"";width:9px;height:9px;background:var(--teal);border-radius:2px;
 margin-right:20px;transform:translateY(-5px);box-shadow:10px 0 #244661,0 10px #88bbb0,10px 10px #127965}
a,summary{color:var(--teal);text-underline-offset:4px}
h1{font-size:clamp(26px,3.5vw,36px);line-height:1.35;letter-spacing:-.03em;margin:5px 0 7px}
h2{font-size:20px;margin:24px 0 6px}
h3{font-size:17px;margin-bottom:9px}
h4{margin:12px 0 5px}
p,footer,.entry span,small,.person span{color:var(--soft)}
.note,.entry,.person span,footer,.pager,.line label{font-size:14px}
.kicker,#when{font-size:14px;color:var(--teal);font-weight:600}
.kicker{margin-top:20px}
.pair,#loads,.totals{display:grid;gap:14px;grid-template-columns:repeat(2,minmax(0,1fr))}
.pair{margin:12px 0}
.paper{background:white;border:1px solid var(--line);border-radius:13px;padding:15px 18px;overflow-wrap:anywhere}
.side{border-top:4px solid var(--teal)}
.side+.side{border-top-color:#425b96}
.side label{font-weight:700;font-size:18px}
.side select{font-size:16px;font-weight:600;flex:1;min-width:0}
.totals,#loads{grid-template-columns:repeat(4,minmax(0,1fr))}
.totals{margin-top:12px;gap:6px}
.totals b,small,.person span{display:block}
.totals b{font-size:21px}
#loads{margin:11px 0;gap:10px}
#loads .paper{padding:13px 15px}
#loads small{display:inline;margin-left:7px}
.person{font-size:14px;margin-top:10px}
.person b{color:var(--teal)}
.person+.person b{color:#425b96}
meter{display:block;width:100%;height:12px;border:0;background:#edf2f3;border-radius:5px}
meter::-webkit-meter-bar{height:7px;background:#edf2f3;border:none}
meter::-webkit-meter-optimum-value{background:var(--teal);border-radius:5px}
.person+.person meter::-webkit-meter-optimum-value{background:#425b96}
meter::-moz-meter-bar{background:var(--teal)}
.person+.person meter::-moz-meter-bar{background:#425b96}
#day{margin-top:20px;scroll-margin:20px}
.line{margin-top:6px}
.line h2,article h2{margin:0}
.pager button{font-weight:bold;min-width:40px}
#days{display:grid;grid-template-columns:repeat(auto-fill,minmax(54px,1fr));gap:5px;margin:8px 0 18px}
#days button{font-size:14px;font-weight:600;padding:6px 0;border-color:transparent}
button.both,.pass{background:var(--mint);color:var(--teal)}
button.neither,.issue{background:var(--peach);color:var(--warn)}
button.single{color:#445799;background:#e6edfc}
#days button[aria-pressed=true]{color:white;background:var(--ink)}
#days button:hover{border-color:var(--ink)}
#record>article{background:#163c47;border-radius:13px;padding:13px 18px;color:white}
#record>article p,#when{color:#bce4db;font-size:14px}
#record>article h2{font-size:19px}
#results strong{display:inline-block;padding:4px 9px;border-radius:6px;font-size:14px}
.entry{display:flex;align-items:baseline;gap:14px;justify-content:space-between;
 margin-top:7px;border-top:1px solid #e6eeef;padding-top:7px}
.entry b{text-align:right}
.problem{color:var(--warn);font-size:14px;margin-top:6px}
#timeline{background:white;border:1px solid var(--line);margin-top:10px;border-radius:12px}
.moment{display:grid;grid-template-columns:56px minmax(0,1fr) minmax(0,1fr);padding:9px 13px;
 gap:14px;font-size:14px;overflow-wrap:anywhere}
.moment+.moment{border-top:1px solid #e2ebed}
.top{position:sticky;top:0;background:#e4edef;border-radius:12px 12px 0 0}
.moment span{display:inline;margin-left:8px}
.moment div+div:not(.moment>div){margin-top:4px}
.moment .reply,.moment .receipt{color:var(--teal)}
.moment .notice{color:#405991}
.moment .later,.moment .warn{color:var(--warn)}
#record>details{padding:12px 18px;border:1px solid var(--line);border-radius:12px}
#record>details>p{font-size:14px}
summary{font-weight:600}
footer{margin:22px 0;border-top:1px solid var(--line);padding-top:12px}
@media(max-width:870px){
 main{padding:16px}.paper{padding:12px}#loads{grid-template-columns:repeat(2,minmax(0,1fr))}
 .totals{grid-template-columns:repeat(2,minmax(0,1fr))}.totals b{font-size:18px}
}
@media(max-width:600px){
 main{padding:12px}.pair{gap:8px}.paper{padding:9px}
 .side select{padding:4px 0;font-size:14px}.side label{gap:4px}
 #loads .paper{padding:10px}
 .entry{display:block;font-size:13px}.entry b{display:block;text-align:left}
 #record>article{padding:12px}#record>article h2{font-size:17px}
 #record>details{padding:10px}
 .moment{grid-template-columns:35px minmax(0,1fr) minmax(0,1fr);padding:8px 6px;font-size:13px;gap:8px}
 .moment>div span{display:block;margin:2px 0}.moment>b:first-child{font-size:12px}
 #results strong{font-size:13px;padding:3px 6px}
 .totals small{font-size:12px}.totals b{font-size:16px}
 .line label,.line select{max-width:100%}
}
"""
