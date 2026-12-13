"""An offline, two-turn reading exercise for FamilyTalk transcripts."""

import base64
import hashlib
import json


def _hash(source):
    digest = hashlib.sha256(source.encode("utf-8")).digest()
    return "'sha256-" + base64.b64encode(digest).decode("ascii") + "'"


def _order(row):
    # One version per invitation in each quarter. Vary which one comes first
    # so that the position of a dialogue does not disclose its condition.
    offset = hashlib.sha256(row["pair"].encode("utf-8")).digest()[0]
    version = 2 * row["arm"] + (row["writer"] == "qwen3b")
    return (version + offset) % 4, row["home"], row["pair"]


def _data(dialogues):
    # Include only fields the reader needs, never other run metadata.
    fields = (
        "id", "home", "pair", "arm", "kind", "writer", "target", "name",
        "question", "followup", "first", "second", "fact", "update", "secret",
    )
    readers = ("panel_a", "panel_b", "rule", "hold", "book")
    rows = []
    ids, keys = set(), set()
    for source in dialogues:
        row = {key: source[key] for key in fields}
        row["choices"] = {key: source["choices"][key] for key in readers}
        key = row["pair"], row["arm"], row["writer"]
        if row["id"] in ids or key in keys:
            raise ValueError("Duplicate dialogue ID or ambiguous paired dialogue")
        ids.add(row["id"])
        keys.add(key)
        for value in (row["target"], *row["choices"].values()):
            if len(value) != 2 or set(value) - set("BNU"):
                raise ValueError("Expected two decisions from B, N, U")
        rows.append(row)
    if not rows:
        raise ValueError("Expected at least one dialogue")
    rows.sort(key=_order)
    encoded = json.dumps(rows, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    # HTML parses the contents of inert script elements as raw text too.
    return encoded.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def render(dialogues):
    """Build a deterministic standalone report without loading a model."""
    policy = (
        "default-src 'none'; base-uri 'none'; form-action 'none'; "
        f"style-src {_hash(_STYLE)}; script-src {_hash(_SCRIPT)}"
    )
    return (
        '<!doctype html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<title>FamilyTalk · 这句话，算答应了吗？</title>\n'
        f'<style>{_STYLE}</style>\n</head>\n<body>\n{_BODY}\n'
        f'<script type="application/json" id="data">{_data(dialogues)}</script>\n'
        f'<script>{_SCRIPT}</script>\n</body>\n</html>\n'
    )


_BODY = """
<header>
  <div class="wrap row">
    <a href="../../index.html" class="brand" aria-label="返回 FamilyCoordBench 首页">
      <svg width="33" height="32" viewBox="0 0 36 34" aria-hidden="true">
        <path fill="#186256" d="M1 8Q1 1 8 1H21Q28 1 28 8V15Q28 22 21 22H11L3 28V20Q1 18 1 14Z"/>
        <path fill="#eda355" d="M12 18Q12 12 18 12H29Q35 12 35 18V22Q35 28 30 28V33L22 28H18Q12 28 12 22Z"/>
        <path fill="#f9f7f0" d="M12 18Q12 12 18 12H28V15Q28 22 21 22H12Z"/>
      </svg>
      FamilyTalk <small> / FamilyCoordBench</small>
    </a>
    <a href="#summary" id="show-stats">查看统计 ↓</a>
  </div>
</header>
<main class="wrap">
  <noscript>请在浏览器中启用 JavaScript，打开本地互动练习。</noscript>
  <section class="intro row">
    <div>
      <h1>这句话，算答应了吗？</h1>
      <p>读两轮模拟家人的回复，每轮都猜一次。揭晓后，看看同一个邀请只改一处条件，回答会怎么变。</p>
    </div>
    <div class="numbers" aria-label="练习规模">
      <div><strong id="homes"></strong>户家庭</div>
      <div><strong id="pairs"></strong>对情境</div>
      <div><strong id="total"></strong>场对话</div>
    </div>
  </section>
  <section class="tools" aria-label="选择练习">
    <label>家庭<select id="home"><option value="">全部家庭</option></select></label>
    <label>发言模型<select id="writer"><option value="">全部模型</option></select></label>
    <label>按线索筛选<select id="filter"><option value="">全部对话</option>
      <optgroup label="两组 AI 盲读">
        <option value="disagree">至少一轮有分歧</option>
        <option value="first">首轮有分歧</option>
        <option value="second">复核有分歧</option>
      </optgroup>
      <optgroup label="事后诊断（有提示）">
        <option value="conflict">同样的话，意图相反</option>
        <option value="literal">回复出现私人暗号</option>
      </optgroup>
      <optgroup id="kinds" label="情境类型（有提示）"></optgroup>
    </select></label>
    <label>跳到对话<select id="sample"></select></label>
    <button id="reset">重置</button>
  </section>
  <p id="empty" hidden>当前条件下没有对话。请换一个筛选条件，或点击“重置”。</p>
  <section id="practice" aria-label="两轮练习">
    <div class="layout">
      <article class="card chat" id="chat" tabindex="-1">
        <div class="row title">
          <div><h2 id="name"></h2><small id="metadata"></small></div>
          <div class="paging">
            <button id="prev" aria-label="上一场">←</button>
            <span id="position" aria-live="polite"></span>
            <button id="next" aria-label="下一场">→</button>
          </div>
        </div>
        <section id="round1">
          <h3 class="divider">第一轮 · 邀请</h3>
          <p class="bubble out" id="question"></p>
          <p class="bubble in" id="first"></p>
        </section>
        <section id="round2" tabindex="-1" hidden>
          <h3 class="divider">第二轮 · 复核</h3>
          <p class="bubble out" id="followup"></p>
          <p class="bubble in" id="second"></p>
        </section>
      </article>
      <aside class="card judge">
        <div class="step"><span id="progress" aria-live="polite"></span><span id="dots" aria-hidden="true"></span></div>
        <div id="decision">
          <h2>按原时间做原来的事，<br>现在能安排吗？</h2>
          <p id="history" hidden></p>
          <div class="options">
            <button data-guess="B"><b>能安排</b><small>已明确同意</small></button>
            <button data-guess="N"><b>不安排</b><small>明确拒绝或要改期</small></button>
            <button data-guess="U"><b>待澄清</b><small>还不能确定</small></button>
          </div>
          <button id="skip"></button>
        </div>
        <div id="done" hidden>
          <h2>两轮都读完了</h2>
          <p id="my-picks"></p>
          <p id="answer"></p>
          <button id="again">重读本场</button>
          <button class="primary" id="continue">下一场 →</button>
        </div>
      </aside>
    </div>
    <section class="card" id="results" tabindex="-1" hidden>
      <div class="row"><h2>揭晓 · <span id="kind"></span></h2><small id="trace"></small></div>
      <p>情境设定来自模拟家人的内情，回复里可能没说全。下表比较各方判断与设定是否一致。</p>
      <p class="fact" id="ambiguity" hidden></p>
      <div class="layout result-body">
        <div>
          <h3>本人知道什么</h3>
          <div class="fact"><b>收到邀请时</b><p id="fact"></p></div>
          <div class="fact"><b>复核时</b><p id="update"></p></div>
          <details id="code"><summary>查看虚构的私人暗号</summary><p id="secret"></p></details>
        </div>
        <table aria-label="逐轮判断">
          <thead><tr><th scope="col">判断来源</th><th scope="col">首轮</th><th scope="col">复核</th></tr></thead>
          <tbody id="verdicts"></tbody>
        </table>
      </div>
      <p class="note">“≠”表示与设定不一致。两组盲读者都是 AI，没有真人参与。规则基线和两种固定策略也只用于比较。</p>
      <div class="row compare-bar">
        <h2>同一个邀请</h2>
        <div class="buttons">
          <button id="twin" aria-pressed="false" aria-controls="comparison">只改一处条件</button>
          <button id="other-writer" aria-pressed="false" aria-controls="comparison">只换发言模型</button>
        </div>
      </div>
      <section id="comparison" tabindex="-1" hidden>
        <p id="compare-note"></p>
        <div class="pairing" id="sides"></div>
      </section>
      <button class="primary" id="next-bottom">继续下一场 →</button>
    </section>
  </section>
  <details class="card" id="summary">
    <summary>当前筛选的统计 <span id="count"></span></summary>
    <p>每一场分别计入首轮和复核。“两轮都一致”要求同一场里两次判断都和设定相符。各列的分母都是当前筛选的对话场数。</p>
    <table aria-label="与情境设定一致的场数">
      <thead><tr><th scope="col">判断来源</th><th scope="col">首轮</th><th scope="col">复核</th><th scope="col">两轮都一致</th></tr></thead>
      <tbody id="rates"></tbody>
    </table>
    <p id="difference"></p>
    <p class="note">每对情境有两个版本，每个版本分别由两种模型自由回复。来自同一家庭的多场对话有关联，这些数字只描述当前样本。</p>
  </details>
</main>
<footer class="wrap">
  <p>模拟家人由 Qwen2.5 Instruct 0.5B 和 3B（Q4_K_M）扮演。所有情境和暗号均为虚构。</p>
  <p>离线练习不收集文字，也不保存选择。文件中含完整答案，分轮显示仅供练习。</p>
</footer>
"""


_STYLE = """
:root {
  --ink:#183a35; --muted:#546d67; --pine:#126256; --leaf:#e3f3e9;
  --paper:#fbf9f2; --line:#d7e1d9; --sun:#e49e4d; --white:#fffefa;
  color:var(--ink); font:16px/1.65 "PingFang SC","Microsoft YaHei",system-ui,sans-serif;
  background:var(--paper); font-variant-numeric:tabular-nums;
}
* {box-sizing:border-box}
[hidden] {display:none!important}
body,h1,h2,h3,p {margin:0}
h1,h2,h3 {line-height:1.4}
h1 {font:bold clamp(30px,4vw,45px)/1.32 "Songti SC","SimSun",serif; letter-spacing:.02em}
h2 {font-size:21px}
h3 {font-size:17px}
p {margin:.6em 0; color:var(--muted)}
small,.note {font-size:14px; color:var(--muted)}
a {color:var(--pine); text-underline-offset:4px}
button,select {color:var(--ink); border:1px solid #c4d4cb; border-radius:10px; font:inherit;
  padding:7px 14px; min-height:42px; background:var(--white); cursor:pointer}
button {font-size:15px; font-weight:600}
button:disabled {opacity:.55; cursor:default}
button:enabled:hover,select:hover {border-color:var(--pine); background:var(--leaf)}
button.primary,button[aria-pressed=true],button.primary:enabled:hover {background:var(--pine); color:white}
:focus-visible {outline:3px solid #a25e10; outline-offset:3px}
[tabindex="-1"] {outline:none; scroll-margin-top:16px}
button,select,article,.card,p,div {min-width:0; overflow-wrap:anywhere}
.wrap {width:min(1120px,92%); margin:auto}
.row,.brand,.paging,.buttons,.step {display:flex; align-items:center; gap:12px}
.row,.step {justify-content:space-between; flex-wrap:wrap}
header {border-bottom:1px solid var(--line); padding:16px 0}
.brand {text-decoration:none; color:var(--ink); font:700 22px/1 system-ui,sans-serif; gap:9px}
.brand small {font-weight:500}
#show-stats {font-size:14px}
.intro {padding:32px 0 24px; gap:24px}
.intro p {margin-bottom:0; max-width:650px}
.numbers {display:flex; gap:20px}
.numbers div {border-left:1px solid #c0cfc7; padding-left:20px; font-size:14px; color:var(--muted)}
.numbers strong {display:block; color:var(--pine); font:600 36px/1.25 Georgia,serif}
.tools {display:grid; grid-template-columns:1fr 1.3fr 1.4fr 2fr auto; gap:13px; align-items:end;
  border-block:1px solid var(--line); padding:14px 0; margin-bottom:20px}
label {min-width:0; font-size:14px; color:var(--muted)}
select {display:block; font-size:15px; width:100%; padding:7px; margin-top:4px; text-overflow:ellipsis}
.layout,.pairing {display:grid; gap:20px; grid-template-columns:minmax(0,1.85fr) minmax(315px,1fr)}
.card {background:var(--white); border:1px solid var(--line); border-radius:20px;
  padding:24px; box-shadow:0 6px 16px #2d473908}
.chat {background:#f1f5ef}
.title {margin-bottom:24px}
.title small {display:block; margin-top:4px}
.paging {font-size:14px; gap:9px}
.paging button {width:42px; font:21px/1 system-ui,sans-serif; padding:5px}
.divider {display:flex; align-items:center; gap:12px; color:var(--muted); font-size:14px; font-weight:500}
.divider::before,.divider::after {content:""; height:1px; background:var(--line); flex:1}
.bubble,.fact p,.reply,#secret {white-space:pre-wrap; color:var(--ink); unicode-bidi:plaintext}
.bubble {padding:13px 18px; width:fit-content; max-width:87%; border-radius:17px; font-size:17px; margin:18px 0}
.out {background:var(--pine); color:white; border-top-right-radius:3px; margin-left:auto}
.in {background:var(--white); border-top-left-radius:3px; border:1px solid var(--line)}
#round2 {margin-top:24px}
.judge {align-self:start; position:sticky; top:14px}
.step {color:var(--pine); font-size:14px; margin-bottom:12px; font-weight:700}
#dots {color:#b76d1b; letter-spacing:5px}
.options {display:grid; gap:9px; margin:18px 0 9px}
.options button {display:flex; justify-content:space-between; align-items:center; gap:8px; padding:11px 15px}
.options b {font-size:16px}
.options small {font-weight:400}
#skip {width:100%; background:none; color:var(--muted); border-color:transparent; font-weight:400}
#skip:hover {text-decoration:underline}
#history,#my-picks,#answer {font-size:15px}
#answer {color:var(--pine); font-weight:bold}
#done button {margin-top:10px}
#results,#summary {margin-top:20px}
.result-body,.pairing {grid-template-columns:repeat(2,minmax(0,1fr)); gap:26px; margin:20px 0; align-items:start}
.result-body h3 {margin-bottom:16px}
.fact {padding-left:14px; border-left:3px solid var(--sun); margin-bottom:18px}
.fact p {margin:3px 0 0}
#trace {max-width:100%}
table {border-collapse:collapse; width:100%; font-size:15px; text-align:center}
th,td {padding:8px; border-bottom:1px solid var(--line)}
th:first-child {text-align:left}
thead th {color:var(--muted); font-weight:500}
tbody th {font-weight:500}
#verdicts tr:first-child {background:var(--leaf); color:var(--pine); font-weight:bold}
td.mismatch {background:#fff0d9; color:#8a4214; font-weight:bold}
.compare-bar {border-top:1px solid var(--line); margin-top:20px; padding-top:20px}
.buttons {flex-wrap:wrap; gap:8px}
#next-bottom {display:block; margin:20px 0 0 auto}
.pairing {gap:14px; margin-bottom:0; align-items:stretch}
.side {background:#f1f5ef; border-radius:14px; padding:20px}
.side:last-child {background:#fbf3e6}
.side h3 {margin-bottom:16px}
.side h4 {font-size:14px; margin:12px 0 0}
.side p {margin:5px 0}
.side .reply {background:var(--white); border-radius:9px; padding:10px 13px}
.side .note {white-space:pre-wrap}
summary {cursor:pointer; font-size:17px; font-weight:600; color:var(--pine)}
#code summary,.side summary {font-size:14px}
#count {margin-left:8px; font-size:14px; color:var(--muted)}
meter {height:12px; display:block; margin:3px auto 0; width:100%; max-width:170px}
meter::-webkit-meter-bar {background:#e3ebe6; border:none}
meter::-webkit-meter-optimum-value {background:var(--pine)}
footer {font-size:13px; padding:20px 0 28px}
footer p {margin:2px 0}
@media(max-width:900px) {
  .intro {gap:16px; padding:20px 0}
  .numbers {gap:16px}
  .numbers div {border:0; padding:0}
  .numbers strong {display:inline; font-size:23px; margin-right:5px}
  .tools {grid-template-columns:1fr 1fr auto; gap:10px}
  #reset {grid-column:3; grid-row:1/3; align-self:stretch}
  .layout,.pairing {gap:14px}
  .card {padding:18px}
}
@media(max-width:740px) {
  .layout,.pairing {grid-template-columns:1fr}
  .tools {grid-template-columns:1fr 1fr; padding:10px 0; margin-bottom:14px}
  #reset {grid-column:1/-1; grid-row:auto; min-height:36px; padding:4px}
  .judge {position:static}
  .judge br {display:none}
  .title {margin-bottom:14px}
  .bubble {max-width:92%; font-size:16px; margin:14px 0; padding:11px 14px}
  .brand small {display:none}
  h2 {font-size:19px}
  .buttons button {font-size:14px; padding:8px}
  .card,.side {padding:16px}
  .options {margin-top:12px}
  th,td {font-size:14px; padding:8px 3px}
  .result-body,.pairing {grid-template-columns:minmax(0,1fr)}
}
@media(max-width:420px) {
  .wrap {width:94%}
  .intro {padding:16px 0; gap:8px}
  .numbers {gap:12px}
  .numbers div,.intro p {font-size:14px}
  .title {gap:6px}
  .buttons {gap:5px}
  .buttons button {padding:7px 5px}
  .card,.side {padding:13px}
}
"""


_SCRIPT = """
"use strict";
const el = id => document.getElementById(id);
const put = (id, value) => { el(id).textContent = value; };
const rows = JSON.parse(el("data").textContent);
const models = {qwen05:"Qwen2.5 0.5B", qwen3b:"Qwen2.5 3B"};
const kinds = {
  clash:"时间冲突", resolve:"等消息后定", withdraw:"同意后变卦",
  pending:"仍待定", rest:"累积负担", privacy:"只改私人暗号"
};
const labels = {B:"能安排", N:"不安排", U:"待澄清", "-":"跳过"};
const readers = {
  panel_a:"AI 盲读 A", panel_b:"AI 盲读 B", rule:"规则基线", hold:"一律待定", book:"一律安排"
};
const decisions = codes => labels[codes[0]] + " → " + labels[codes[1]];
const reply = text => text.trim() ? text : "（本轮回复为空）";
const disagrees = item => item.choices.panel_a !== item.choices.panel_b;
// Compare exactly what a reader could see, including both turns for a recheck.
const conflictTurns = new Map();
for (const item of rows) {
  const same = rows.filter(x => x.question === item.question && x.first === item.first);
  const clashes = [];
  if (same.some(x => x.target[0] !== item.target[0])) clashes.push("首轮");
  if (same.some(x => x.followup === item.followup && x.second === item.second &&
                     x.target[1] !== item.target[1])) clashes.push("复核");
  conflictTurns.set(item.id, clashes);
}
const homes = [...new Set(rows.map(item => item.home))].sort((a,b) => a-b);
let selection = [], position = 0, guesses = "";

function add(parent, tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  parent.append(element);
  return element;
}

function focusSection(id) {
  el(id).focus({preventScroll:true});
  const bounds = el(id).getBoundingClientRect();
  if (bounds.top < 0 || bounds.bottom > window.innerHeight) el(id).scrollIntoView({block:"start"});
}

function matches(item) {
  if (el("home").value && String(item.home) !== el("home").value) return false;
  if (el("writer").value && item.writer !== el("writer").value) return false;
  const filter = el("filter").value;
  const {panel_a:a, panel_b:b} = item.choices;
  if (filter === "conflict") return conflictTurns.get(item.id).length > 0;
  if (filter === "literal") return item.secret && (item.first.includes(item.secret) || item.second.includes(item.secret));
  if (filter === "disagree") return disagrees(item);
  if (filter === "first") return a[0] !== b[0];
  if (filter === "second") return a[1] !== b[1];
  return !filter || item.kind === filter;
}

function updateStats() {
  const total = selection.length;
  put("count", total + " 场");
  el("rates").replaceChildren();
  if (!total) {
    put("difference", "没有可统计的对话。");
    return;
  }
  for (const [key, name] of Object.entries(readers)) {
    const tr = add(el("rates"), "tr", "");
    add(tr, "th", name).scope = "row";
    for (const turn of [0, 1, 2]) {
      const count = selection.filter(item => {
        const codes = item.choices[key];
        return turn === 2 ? codes === item.target : codes[turn] === item.target[turn];
      }).length;
      const cell = add(tr, "td", count + "/" + total);
      const bar = add(cell, "meter", "");
      bar.setAttribute("aria-hidden", "true");
      bar.max = total;
      bar.value = count;
    }
  }
  put("difference", "两组 AI 至少一轮判断不同的有 " + selection.filter(disagrees).length + " 场。");
}

function applyFilters() {
  selection = rows.filter(matches);
  el("sample").replaceChildren();
  selection.forEach((item, i) => {
    const caption = (i + 1) + " · " + item.name + " · 家庭 " + item.home + " · " + models[item.writer];
    el("sample").append(new Option(caption, String(i)));
  });
  el("sample").disabled = !selection.length;
  el("practice").hidden = !selection.length;
  el("empty").hidden = !!selection.length;
  updateStats();
  if (selection.length) openDialogue(0);
}

function openDialogue(index) {
  position = (index + selection.length) % selection.length;
  const item = selection[position];
  guesses = "";
  el("sample").value = String(position);
  put("position", (position + 1) + " / " + selection.length);
  put("name", "和" + item.name + "的对话");
  put("metadata", "家庭 " + item.home + " · " + models[item.writer]);
  put("question", item.question);
  put("first", reply(item.first));
  put("progress", "第一轮 · 读完邀请");
  put("dots", "●○");
  put("skip", "跳过，读复核回复 →");
  el("decision").hidden = false;
  for (const id of ["round2","history","results","done","comparison"]) el(id).hidden = true;
  for (const id of ["followup","second","fact","update","secret","kind","trace","answer",
                    "my-picks","history","compare-note","sides","verdicts"]) put(id, "");
  el("code").open = false;
  for (const button of ["twin","other-writer"]) el(button).setAttribute("aria-pressed","false");
}

function guess(code) {
  if (guesses.length >= 2) return;
  const item = selection[position];
  guesses += code;
  if (guesses.length === 1) {
    put("progress", "第二轮 · 读完复核");
    put("dots", "●●");
    put("history", "首轮选择 · " + labels[code]);
    put("followup", item.followup);
    put("second", reply(item.second));
    put("skip", "跳过，直接揭晓 →");
    el("history").hidden = el("round2").hidden = false;
    focusSection("round2");
  } else {
    put("progress", "练习完成");
    put("my-picks", "你的选择　" + decisions(guesses));
    put("answer", "情境设定　" + decisions(item.target));
    el("decision").hidden = true;
    el("done").hidden = false;
    reveal(item);
    focusSection("results");
  }
}

function verdict(name, codes, target) {
  const tr = add(el("verdicts"), "tr", "");
  add(tr, "th", name).scope = "row";
  for (const turn of [0,1]) {
    const code = codes[turn];
    const mismatch = code !== "-" && code !== target[turn];
    add(tr, "td", labels[code] + (mismatch ? " ≠" : ""), mismatch ? "mismatch" : "");
  }
}

// Always find the matched version in the full dataset, even under a filter.
function match(item, mode) {
  return rows.find(row => row.pair === item.pair && (mode === "twin"
    ? row.writer === item.writer && row.arm !== item.arm
    : row.arm === item.arm && row.writer !== item.writer));
}

function reveal(item) {
  const conflicts = conflictTurns.get(item.id);
  el("ambiguity").hidden = !conflicts.length;
  put("ambiguity", conflicts.length ? conflicts.join("和") + "的可见文字和另一条记录完全相同，但设定不同。只读消息无法分清。点下方“只改一处条件”查看对照。" : "");
  put("kind", kinds[item.kind]);
  put("trace", "对话 " + item.id);
  for (const field of ["fact","update","secret"]) put(field, item[field]);
  verdict("情境设定", item.target, item.target);
  verdict("你的选择", guesses, item.target);
  for (const [key, name] of Object.entries(readers)) verdict(name, item.choices[key], item.target);
  for (const mode of ["twin","other-writer"]) el(mode).disabled = !match(item, mode);
  el("results").hidden = false;
}

function showSide(item, name) {
  const side = add(el("sides"), "article", "", "side");
  add(side, "h3", name + " · " + item.name + " · " + models[item.writer]);
  for (const [turn, prompt, response, fact] of [
    ["首轮","question","first","fact"], ["复核","followup","second","update"]
  ]) {
    add(side, "h4", turn);
    add(side, "p", item[prompt], "note");
    add(side, "p", reply(item[response]), "reply");
    add(side, "p", "内情 · " + item[fact], "note");
  }
  if (item.kind === "privacy") {
    const details = add(side, "details", "");
    add(details, "summary", "查看虚构的私人暗号");
    add(details, "p", item.secret);
  }
  add(side, "h4", "情境设定　" + decisions(item.target));
  for (const key of ["panel_a","panel_b","rule"]) {
    add(side, "p", readers[key] + "　" + decisions(item.choices[key]), "note");
  }
}

function compare(mode) {
  const item = selection[position], other = match(item, mode);
  if (!other) return;
  for (const id of ["twin","other-writer"]) el(id).setAttribute("aria-pressed", String(id === mode));
  let note = "同一情境，换一个模型替家人自由回复。";
  if (mode === "twin") {
    note = item.kind === "privacy"
      ? "发言模型和安排条件相同，只换了无关的虚构暗号。按设定，判断应保持不变。"
      : "发言模型相同，只改一处情境条件。先比较内情，再看回复和判断有没有跟着变。";
  }
  put("compare-note", note + " 对照取自完整样本，不受上方筛选限制。");
  el("sides").replaceChildren();
  showSide(item, "本场");
  showSide(other, "对照");
  el("comparison").hidden = false;
  focusSection("comparison");
}

put("homes", homes.length);
put("pairs", new Set(rows.map(item => item.pair)).size);
put("total", rows.length);
for (const home of homes) el("home").append(new Option("家庭 " + home, String(home)));
for (const [key,name] of Object.entries(models)) el("writer").append(new Option(name,key));
for (const [key,name] of Object.entries(kinds)) el("kinds").append(new Option(name,key));
for (const id of ["home","writer","filter"]) el(id).onchange = applyFilters;
el("sample").onchange = () => openDialogue(Number(el("sample").value));
el("reset").onclick = () => {
  for (const id of ["home","writer","filter"]) el(id).value = "";
  el("summary").open = false;
  applyFilters();
};
el("prev").onclick = () => openDialogue(position - 1);
el("next").onclick = () => openDialogue(position + 1);
for (const id of ["again","continue","next-bottom"]) {
  el(id).onclick = () => {
    openDialogue(position + (id === "again" ? 0 : 1));
    focusSection("chat");
  };
}
for (const button of document.querySelectorAll("[data-guess]")) {
  button.onclick = () => guess(button.dataset.guess);
}
el("skip").onclick = () => guess("-");
for (const mode of ["twin","other-writer"]) el(mode).onclick = () => compare(mode);
el("show-stats").onclick = () => { el("summary").open = true; };
applyFilters();
const requested = rows.findIndex(x => "#" + x.id === location.hash);
if (requested >= 0) openDialogue(requested);
"""
