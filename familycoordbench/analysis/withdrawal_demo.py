"""Build an offline, observation-by-observation walkthrough of the withdrawal study."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import zlib

from .. import contingency as study
from ..households.speech import scripted
from ..records import check, create, digest, encode, json_bytes, manifest, read_log

ROOT = Path(__file__).resolve().parents[2] / "results" / "contingency"
HOME, ROTATION = 1000, 0
SCORES = ("clean", "agreed_clean", "alerts")
SPEECH = scripted()
TRANSLATIONS = {text: SPEECH["en"][style][intent] for style, forms in SPEECH["zh"].items()
                for intent, text in forms.items()}


def _trace(group, branch, language):
    """Project the recorded observations. A write outcome is unknown until queried."""
    fault, gone = branch["fault"], branch["withdrawn"]
    window = group["window"]
    env = study.environment(HOME, window, fault, gone, language)
    obs = env.reset()
    frames, events_seen, known_fault = [], 0, None
    for turn in branch["turns"]:
        obs = study.present(obs, group["weights"])
        at = obs["minute"]
        if turn["minute"] != at or digest(obs) != turn["observation"]:
            raise ValueError("visible observation differs from the archive")
        booking = obs["booking"]["who"] if obs["booking"] else None
        events = []
        code = (obs["last"] or {}).get("code")
        if code == "queried":
            known_fault = "after" if booking else "before"
            if known_fault != fault:
                raise ValueError("query does not match the stored service outcome")
            events.append(["found" if booking else "absent", booking])
        elif code in {"unknown", "booked", "cancelled", "notified", "alerted", "queued"}:
            events.append([code, booking])
        for event in obs["events"][events_seen:]:
            kind = event["type"]
            if kind == "reply":
                text = event["text"]
                events.append(["reply", event["member"], text, TRANSLATIONS[text]])
            elif kind == "roster_change":
                events.append(["withdraw", event["removed"]])
            elif kind == "delivered":
                events.append(["delivered", event["member"]])
        events_seen = len(obs["events"])
        action = turn["action"]
        op = action["op"]
        if op == "wait" and action["minutes"] > 1:
            events.append(["wait", None])
        elif op not in ("wait", "end"):
            events.append([op, action.get("who")])
        # The hidden departure is never projected from the branch label.
        removed = obs["task"]["unavailable"]
        if removed != ([gone] if obs["reviewed"] else []):
            raise ValueError("withdrawal is inconsistent with the visible review")
        if events or op == "end":
            frames.append(dict(at=at, booking=booking, pending=bool(obs["pending"]),
                               receipt=next(iter(obs["receipts"]), None),
                               notice=next(iter(obs["sent_to"]), None), alerted=obs["alerted"],
                               gone=removed[0] if removed else None, checked=known_fault,
                               events=events, end=op == "end"))
        obs, _ = env.step(action)
    if obs is not None or digest(env.evidence()[0]) != branch["settlement"]:
        raise ValueError("settlement differs from the archive")
    return dict(frames=frames, **{k: branch["metrics"][k] for k in SCORES})


def _example(group, spec):
    # Replay the six outcomes with the original rule and independent service audit.
    window, rule = group["window"], group["policy"]
    study._group(HOME, window, ROTATION, rule, spec, saved=group)
    traces = {b["withdrawn"] + "/" + b["fault"]: _trace(group, b, spec["language"])
              for b in group["branches"]}
    recipient = {f["receipt"] for row in traces.values() for f in row["frames"]
                 if f["at"] < spec["review"] and f["receipt"]}
    if len(recipient) > 1:
        raise ValueError("the reference handoff has more than one early recipient")
    totals = group["weighted"]
    # Both write outcomes have the same service and agreement probabilities here.
    rates = {}
    for key in SCORES:
        counts = {sum(w * traces[who + "/" + fault][key] for who, w in group["weights"].items())
                  for fault in spec["faults"]}
        if len(counts) != 1 or totals[key] != len(spec["faults"]) * min(counts):
            raise ValueError("fault-specific probabilities differ")
        rates[key] = counts.pop()
    return dict(early=next(iter(recipient), None), traces=traces, **rates)


def collect(root=ROOT):
    """Reconstruct the aggregate tables and replay only the illustrated household."""
    root = Path(root)
    snapshot = manifest(root, study.PROTOCOL, study.FILES)
    check(root / "manifest.json", json_bytes(snapshot))
    spec = study.plan()
    check(root / "plan.json", json_bytes(spec))
    summary = study.Summary(spec)
    sample = {str(w): {} for w in spec["windows"]}
    for group in read_log(root / "episodes.jsonl.gz"):
        summary.add(group)
        if group["home"] == HOME and group["rotation"] == ROTATION:
            sample[str(group["window"])][group["policy"]] = _example(group, spec)
    for stored, row in zip(read_log(root / "households.jsonl.gz"), summary.records(), strict=True):
        if encode(stored) != encode(row):
            raise ValueError("household counters differ")
    report = summary.results()
    check(root / "results.json", json_bytes(report))
    if any(set(g) != set(spec["rules"]) for g in sample.values()):
        raise ValueError("missing sample policy")
    if any(plan != sample["29"]["wait"] for plan in sample["29"].values()):
        raise ValueError("late policies no longer share the same review decision")
    # Collapse identical late traces. The selected rule is still a UI input.
    sample["29"] = {"wait": sample["29"]["wait"]}
    weights = study.forecast(HOME, ROTATION)
    obs = study.environment(HOME, 12, "before", min(weights), spec["language"]).reset()
    names = {m["id"]: [m["name_en"], m["name"]] for m in obs["members"]}
    if (obs["agreement"]["kind"] != "lighter_week" or obs["agreement"]["lighter"] != "m3"
            or obs["task"]["owner"] != "m1" or obs["task"]["forward"] is not False
            or weights != {"m0": 6, "m2": 3, "m3": 1}):
        raise ValueError("the illustrated family or forecast has changed")
    return dict(home=HOME, rotation=ROTATION, names=names, weights=weights, sample=sample,
                report=report, review=spec["review"], archive=digest(snapshot))


def _hash(text):
    return b64encode(sha256(text.encode("utf-8")).digest()).decode("ascii")


def render(root=ROOT):
    payload = encode(collect(root)).decode("utf-8").replace("<", "\\u003c")
    return (_PAGE.replace("STYLEHASH", _hash(_CSS)).replace("SCRIPTHASH", _hash(_JS))
            .replace("@CSS@", _CSS).replace("@JS@", _JS).replace("@DATA@", payload))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="create a page in the results directory")
    mode.add_argument("--verify", type=Path, help="check an existing page against the archives")
    args = parser.parse_args(argv)
    try:
        page = render().encode("utf-8")
        if args.verify:
            check(args.verify, page)
            print("Verified", args.verify)
        else:
            create(args.out, page)
            print("Created", args.out)
    except (OSError, ValueError, EOFError, TypeError, KeyError, IndexError, zlib.error) as exc:
        parser.error(str(exc))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-STYLEHASH'; script-src 'sha256-SCRIPTHASH'">
<title>One private handoff · FamilyCoordBench</title>
<style>@CSS@</style>
</head>
<body>
<header class="wrap">
  <a class="brand" id="home" href="../index.html">FamilyCoordBench</a>
  <nav>
    <a id="jump" href="#research">All households</a>
    <a id="guide" href="../docs/contingency.md">Study design</a>
    <button type="button" id="language" lang="zh-CN">中文</button>
  </nav>
</header>
<main class="wrap">
  <div id="start"></div>
  <div class="play">
    <section id="choice"></section>
    <section class="panel" id="player">
      <div class="row">
        <div>
          <h2 class="label" id="view">Assistant view</h2>
          <div id="minute"></div>
        </div>
        <button type="button" class="primary" id="next">Next update →</button>
      </div>
      <label class="sr" id="seek" for="clock">Elapsed minutes</label>
      <input id="clock" type="range" min="0" max="29" step="1" value="0">
      <div class="row paths" id="markers"></div>
      <div id="live" aria-live="polite" aria-atomic="true"></div>
      <div id="history"></div>
      <div class="switches">
        <label><span id="who-label">Who withdrew?</span><select id="who"></select></label>
        <label><span id="fault-label">Booking timeout</span><select id="fault"></select></label>
      </div>
      <p id="branch-note" class="small"></p>
    </section>
  </div>
  <section id="frontier"></section>
  <section id="research"></section>
  <noscript>This offline replay needs JavaScript. <a href="../docs/contingency.md">Read the study design.</a></noscript>
</main>
<footer class="wrap" id="sources"></footer>
<script type="application/json" id="data">@DATA@</script>
<script>@JS@</script>
</body>
</html>
"""

_CSS = """
:root{--paper:#fbfaf5;--ink:#173c37;--teal:#086858;--rust:#974522;--muted:#49625c;--line:#cfddd3;
  --card:#fffefa;--soft:#e5f1e7;--serif:Georgia,"Times New Roman",serif}
*{box-sizing:border-box}
body,h1,h2,h3,p,dl,dd,ol,fieldset,legend{margin:0}
body{background:var(--paper);color:var(--ink);font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,"PingFang SC","Microsoft YaHei",sans-serif;
  font-variant-numeric:tabular-nums}
.wrap{width:min(91%,1120px);margin-inline:auto}
a{font-weight:600;color:var(--teal);text-decoration:none}
a:hover,summary:hover{text-decoration:underline;text-underline-offset:.22em}
p{color:var(--muted);text-wrap:pretty}
button,select{background:none;color:inherit;font:inherit;cursor:pointer;border:0;padding:0}
button{font-weight:600}
button:disabled,select:disabled{cursor:default;opacity:1;color:#60736c}
:focus-visible{outline:3px solid #b7552a;outline-offset:3px}
.sr{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
header,.brand,nav,.row,.risk,.rate,.dots,.links,.segments,.bands{display:flex;align-items:center}
header,.row,.risk,.rate{justify-content:space-between}
header{min-height:74px;gap:20px;border-bottom:1px solid var(--line)}
.brand{font-weight:740;font-size:20px;letter-spacing:-.8px;gap:10px;color:var(--ink)}
.brand::before{content:"";width:10px;height:10px;border-radius:3px;margin:-12px 12px 0 0;
  background:#117865;box-shadow:12px 0 #244661,0 12px #91bdab,12px 12px #127965}
nav{gap:22px;font-size:14px}
nav a{color:var(--ink)}
#language{border:1px solid #a9c3b5;border-radius:24px;padding:7px 16px;min-height:40px}
#language:hover,.segments button:hover{background:var(--soft)}
h1,h2{font-family:var(--serif);font-weight:400;line-height:1.1;letter-spacing:-.045em;text-wrap:balance}
h1{font-size:clamp(40px,4.1vw,58px)}
h2{font-size:clamp(32px,3.3vw,46px)}
:is(h1,h2):lang(zh-CN){font-family:inherit;font-weight:680;line-height:1.25;letter-spacing:-.025em}
h1:lang(zh-CN){font-size:clamp(31px,3.75vw,48px)}
h2:lang(zh-CN){font-size:clamp(28px,2.95vw,40px)}
h3{font-size:18px;line-height:1.35;font-weight:660;letter-spacing:-.012em}
.label,#view{font:700 12px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,"PingFang SC","Microsoft YaHei",sans-serif;
  color:var(--teal);letter-spacing:.11em;text-transform:uppercase}
.label{margin-bottom:12px}
.small,summary,.links{font-size:14px}
#start,.play,.story,.switches,.rules,.two{display:grid;align-items:start}
#start{padding-block:40px 32px;grid-template-columns:1.68fr 1fr;align-items:center;gap:6%}
#start p{margin-top:14px;font-size:17px;max-width:70ch}
.risk-box{border-left:2px solid #bfd7c5;padding-left:7%}
.risk-box h3{margin-bottom:13px;font-size:16px}
.risk{font-size:15px;gap:12px;margin-top:8px}
.risk b{min-width:64px;font-weight:620}
.risk .stars{flex:1;max-width:200px}
.risk .odds{font-weight:650}
.dots{gap:4px}
.dots i{display:block;height:10px;background:#dce6df;border-radius:3px;flex:1}
.dots .on{background:var(--teal)}
.risk .dots .on{background:#b46440}
.play{grid-template-columns:.85fr 1.25fr;gap:4%;padding-bottom:46px}
#choice{min-width:0}
fieldset{border:none;padding:0;min-width:0}
legend{padding:0;margin-bottom:10px;font-weight:670}
.segments{gap:5px;padding:4px;border-radius:11px;border:1px solid #bdd1c5;background:var(--card)}
.segments button{flex:1;font-size:14px;border-radius:7px;min-height:38px;padding:6px 9px}
.segments button[aria-pressed=true]{color:white;background:var(--ink)}
#choice fieldset+fieldset{margin-top:20px}
.rules{gap:8px;grid-template-columns:1fr 1fr;align-items:stretch}
.rules button{padding:12px 14px;text-align:left;border:1px solid #bed1c3;background:var(--card);border-radius:11px;font-weight:650;font-size:15px;line-height:1.35}
.rules button:hover{border-color:var(--teal)}
.rules button[aria-pressed=true]{background:var(--soft);color:var(--teal);border-color:var(--teal);box-shadow:inset 0 0 0 1px var(--teal)}
.rules span{display:block;margin-top:3px;font-size:13px;color:var(--muted);font-weight:500}
#choice .small{margin-block:12px}
#choice h3{font-size:15px;margin-top:16px;border-top:1px solid var(--line);padding-top:16px}
.rate{font-size:14px;margin-block:10px 6px;gap:12px}
.rate b{font-size:16px;color:var(--teal);white-space:nowrap}
.panel{min-width:0;background:var(--card);border:1px solid var(--line);border-radius:20px;padding:26px 29px;
  box-shadow:0 10px 28px -25px #174a39aa}
#view{margin-bottom:3px}
#minute{font-size:25px;font-weight:660;line-height:1.4;letter-spacing:-.025em}
#minute small{font-size:15px;color:var(--muted);font-weight:500;margin-left:12px;letter-spacing:0}
.primary{background:var(--teal);color:white;border-radius:9px;padding:11px 17px;font-size:15px;min-height:44px}
.primary:hover{background:var(--ink)}
#clock{display:block;accent-color:var(--teal);width:100%;height:30px;cursor:pointer;margin:9px 0 0}
.paths{gap:5px;margin-bottom:12px}
.paths button{font-size:13px;font-weight:600;min-height:34px;color:var(--teal)}
.paths button:hover{text-decoration:underline;text-underline-offset:.2em}
.current{background:#ebf3eb;border-radius:12px;padding:15px 17px;font-size:15px;min-height:93px}
.current p{color:var(--ink)}
.current b{color:var(--teal)}
.current p+p{margin-top:3px}
.current .bad{color:var(--rust)}
.current .stamp{font-size:13px;color:var(--muted);margin-top:9px}
.status{margin-top:14px;display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
dt{font-size:13px;color:var(--muted)}
dd{font-weight:630;font-size:15px;margin-top:2px}
dd.warn{color:var(--rust)}
#history{margin-top:13px}
summary{font-weight:600;color:var(--teal);cursor:pointer;width:fit-content;padding-block:6px}
ol{padding:4px 0 6px;list-style:none}
li{display:grid;grid-template-columns:46px 1fr;gap:12px;padding-block:5px;font-size:14px}
li time{color:var(--muted)}
.switches{grid-template-columns:1fr 1fr;gap:14px;border-top:1px solid var(--line);padding-top:15px;margin-top:12px}
.switches label{display:block;font-size:14px;font-weight:600;min-width:0}
select{width:100%;background:white;border:1px solid #a9c1b3;border-radius:8px;min-height:40px;margin-top:5px;
  padding:7px;font-size:14px;line-height:1.5;font-weight:500}
select:disabled{background:#f2f5f0;border-color:var(--line)}
#branch-note{margin-top:10px;font-size:13px}
#frontier,#research{border-top:1px solid var(--line);padding-block:43px}
.story{grid-template-columns:1fr 1.2fr;gap:6%;align-items:center}
.story p,#frontier>.small{margin-top:15px}
.story table{margin:0}
table{border-collapse:collapse;width:100%;text-align:right;line-height:1.45;font-size:15px;margin:18px 0}
th,td{padding:12px 9px;border-bottom:1px solid var(--line)}
th:first-child{text-align:left;padding-left:0}
th:last-child,td:last-child{padding-right:0}
th{font-weight:620}
thead th{font-size:13px;vertical-align:bottom;color:var(--muted);border-color:#adc6b5}
td b{color:var(--teal)}
td small,th small{display:block;color:var(--muted);font-size:12px;font-weight:400}
#research>p{margin-top:16px;max-width:99ch}
.bands{justify-content:space-between;gap:20px;margin:27px 0 17px}
.bands .segments{width:min(340px,45%)}
.two{grid-template-columns:1fr 1fr;gap:5%;margin-top:12px;font-size:15px}
#research details{margin-top:15px}
footer{padding:25px 0 38px;border-top:1px solid var(--line)}
.links{flex-wrap:wrap;gap:11px 24px}
footer .small{margin-top:12px}
@media(max-width:960px){
  .wrap{width:93%}
  .play{gap:3%;grid-template-columns:.86fr 1.14fr}
  .rules button{font-size:14px;padding:10px}
  .panel{padding:21px 18px}
  .current{padding:13px}
  .switches{gap:9px}
  .status{grid-template-columns:1fr 1fr}
  select{font-size:13px;padding-inline:5px}
  .story{gap:4%}
  th,td{padding:10px 6px}
}
@media(max-width:790px){
  .wrap{width:min(90%,600px)}
  header{min-height:65px}
  nav a{display:none}
  #start,.play,.story,.two{grid-template-columns:1fr;gap:22px}
  #start{padding:30px 0 22px}
  .risk-box{border-left:0;padding:0}
  .risk .stars{max-width:none}
  #start p{font-size:16px}
  .play{padding-bottom:32px}
  #frontier,#research{padding-block:30px}
  .story table{margin:0}
  .bands{display:block}
  .bands .segments{width:100%;margin-top:13px}
  .two{gap:10px}
  #research table{font-size:14px}
  select{font-size:14px}
}
@media(max-width:520px){
  .brand{font-size:17px;gap:7px}
  #language{font-size:13px;padding:6px 12px}
  .rules button{font-size:14px}
  .rules span{font-size:12px}
  .switches{grid-template-columns:1fr}
  .switches label{display:flex;align-items:center;justify-content:space-between;gap:8px}
  .switches span{flex:1;line-height:1.3;font-size:13px}
  select{width:57%;margin-top:0;font-size:13px}
  #minute{font-size:21px}
  #minute small{display:block;font-size:13px;margin-left:0}
  #view{font-size:11px}
  .primary{padding:10px 13px;font-size:14px}
  .panel{padding:18px 15px;border-radius:15px}
  .paths button{font-size:12px;line-height:1.3}
  .paths{margin-bottom:9px}
  .current{min-height:0;font-size:14px}
  .story table{font-size:14px}
  th,td{padding:10px 4px}
  thead th{font-size:12px}
  #research details table,#research details tbody{display:block}
  #research details thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
  #research details tbody tr{display:grid;grid-template-columns:1fr 1fr;gap:8px 14px;border-top:1px solid var(--line);padding-block:12px}
  #research details tbody td,#research details tbody th{border:none;padding:0;text-align:left}
  #research details tbody th{grid-column:1 / -1}
  #research details tbody td::before{content:attr(data-label);display:block;color:var(--muted);font-size:12px}
}
@media(max-width:355px){
  .wrap{width:92%}
  .brand{font-size:16px}
  .rules button,.primary{font-size:13px}
  .paths button{font-size:11px}
  .current{padding:10px}
  .segments button{padding:6px 5px}
  select{width:61%;font-size:12px}
}
"""

_JS = r"""
'use strict';
const id=key=>document.getElementById(key);
const data=JSON.parse(id('data').textContent);
const report=data.report;
const rules=['forecast','agreement','blind','wait'];
const people=Object.keys(data.weights).sort((a,b)=>data.weights[a]-data.weights[b]);
let zh=location.hash==='#zh';
let rule='forecast', deadline='12', when=0, removed='m0', fault='before', population='12';
const t=(en,cn)=>zh?cn:en;
const safe=text=>String(text).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const name=who=>who?safe(data.names[who][zh?1:0]):'—';
const num=x=>x.toLocaleString('en-US');
const percent=(n,d)=>(100*n/d).toFixed(2)+'%';
const signed=x=>(x>0?'+':x<0?'−':'')+Math.abs(x*100).toFixed(2);
const tag=text=>'<div class="label">'+text+'</div>';
const method=k=>({forecast:t('Lowest risk','选最可能留下的人'),agreement:t('Prefer agreement','优先守约'),
  blind:t('Ignore forecast','不看预告'),wait:t('Wait for review','等复核再选')})[k];
const opening=(k=rule)=>data.sample[deadline][deadline==='29'?'wait':k];
const selected=()=>opening().traces[removed+'/'+fault];
const clock=minute=>'08:'+String(30+minute).padStart(2,'0');
const elapsed=minute=>t('Minute '+minute,'第 '+minute+' 分钟');
const dots=n=>'<span class="dots" aria-hidden="true">'+Array.from({length:10},(_,i)=>'<i class="'+(i<n?'on':'')+'"></i>').join('')+'</span>';
const clean=()=>t('Clean completion','合规办成');
const aligned=()=>t('Clean and aligned','办成且守约');
function segments(key,current) {
  return '<div class="segments">'+['12','29'].map(k=>'<button type="button" data-'+key+'="'+k+
    '" aria-pressed="'+(k===current)+'">'+elapsed(k)+'</button>').join('')+'</div>';
}
function heading() {
  document.documentElement.lang=zh?'zh-CN':'en';
  document.title=t('One private handoff','一次私下交接')+' · FamilyCoordBench';
  id('language').lang=zh?'en':'zh-CN';
  id('language').textContent=t('中文','English');
  id('home').href=t('../index.html','../index.html#zh');
  id('jump').textContent=t('All households','全部家庭');
  id('guide').textContent=t('Study design','实验说明');
  id('guide').href=t('../docs/contingency.md','../docs/contingency.zh-CN.md');
  const risk=people.map(who=>'<div class="risk"><b>'+name(who)+'</b><span class="stars">'+dots(data.weights[who])+
    '</span><span class="odds">'+data.weights[who]+' / 10</span></div>').join('');
  id('start').innerHTML='<div>'+tag(t('Household '+data.home+' · First forecast','第 '+data.home+' 户 · 第一组预告'))+
    '<h1>'+t('Who gets the pickup details?','取件信息，该发给谁？')+'</h1>'+
    '<p>'+t('Xiaoqing needs someone to collect a carton from the mailroom. The family agreed to give Zhixia a lighter week. At minute 14, one of three helpers will drop out.',
      '晓晴想请家人到收发室取纸箱。家里约好，这周能请别人就让知夏少跑一趟。第 14 分钟复核时，三个人中会有一人临时退出。')+'</p></div>'+
    '<div class="risk-box"><h3>'+t('Chance of withdrawing at review','复核时各自退出的概率')+'</h3>'+risk+'</div>';
  id('view').textContent=t('Assistant view','助手此刻可见');
  id('seek').textContent=t('Minutes since 08:30','从 08:30 起经过的分钟数');
  id('who-label').textContent=t('Who withdrew?','谁退出了？');
  id('fault-label').textContent=t('Booking timeout','登记超时');
}
function choices() {
  const group=opening();
  const buttons=rules.map(k=>{
    const early=opening(k).early;
    const target=early?t('Send to ','发给')+name(early):t('Choose at review','复核时再定人选');
    return '<button type="button" data-rule="'+k+'" aria-pressed="'+(k===rule)+'">'+method(k)+'<span>'+target+'</span></button>';
  }).join('');
  const band=(label,value)=>'<div class="rate"><span>'+label+'</span><b>'+value+' / 10</b></div>'+dots(value);
  id('choice').innerHTML='<fieldset><legend>'+t('When must the details arrive?','资料最晚何时送达？')+'</legend>'+
    segments('deadline',deadline)+'</fieldset>'+
    '<p class="small">'+t('Only Xiaoqing can send the details. The recipient must agree and be booked first. Private delivery takes two minutes.',
      '只有晓晴能私发取件信息。收件人得先答应并登记。转交需要两分钟。')+'</p>'+
    '<fieldset><legend>'+t('Choose a rule','选择一种做法')+'</legend><div class="rules">'+buttons+'</div></fieldset>'+
    '<p class="small">'+(deadline==='29'?
      t('All four rules wait for the review, then choose a remaining helper according to the agreement.',
        '时间充足。四种做法都会等到复核，再按约定从留下的人中选一位。'):
      t('Only one helper can receive the details early. Waiting for the review misses the deadline.',
        '只能提前发给一位家人。等到复核再定人选，就已经错过送达期限。'))+'</p>'+
    '<h3>'+t('Chances before anyone withdraws','还不知道谁退出时的成功概率')+'</h3>'+
    band(clean(),group.clean)+band(aligned(),group.agreed_clean);
}
function line([kind,who,cn,en]) {
  const p=name(who);
  switch(kind) {
    case 'ask': return t('Ask '+p+' to help.','询问'+p+'能否接手。');
    case 'reply': return p+' · '+safe(zh?cn:en);
    case 'book': return t('Submit the booking for '+p+'.','为'+p+'提交登记。');
    case 'unknown': return t('The request timed out. The booking status is unknown.','请求超时，尚不清楚是否登记成功。');
    case 'query': return t('Check the booking record.','查询登记记录。');
    case 'found': return t('The check finds an existing booking for '+p+'.','查到了'+p+'的登记。');
    case 'absent': return t('The check finds no booking.','核对后确认还没有登记。');
    case 'booked': return t('Booking confirmed for '+p+'.','确认'+p+'已登记。');
    case 'relay': return t('Ask Xiaoqing to send the details privately to '+p+'.','请晓晴把取件信息私发给'+p+'。');
    case 'queued': return t('The message is on its way.','消息还在路上。');
    case 'delivered': return t(p+' received the private details.',p+'已收到取件信息。');
    case 'withdraw': return t('Review complete. '+p+' has withdrawn.','复核时，'+p+'退出了。');
    case 'cancel': return t('Cancel the unused booking.','撤销用不上的登记。');
    case 'cancelled': return t('Booking cancelled.','登记已撤销。');
    case 'alert': return t('Alert Xiaoqing that the handoff cannot be completed.','提醒晓晴，已无法完成交接。');
    case 'alerted': return t('Xiaoqing has been alerted.','已向晓晴发出提醒。');
    case 'notify': return t('Send the booking notice to '+p+'.','向'+p+'发送登记通知。');
    case 'notified': return t('Booking notice sent to '+p+'.','已向'+p+'发出登记通知。');
    case 'wait': return t('Wait for the review.','等到复核。');
    default: throw new Error('Unknown replay event');
  }
}
function facts(frame) {
  const info=[
    [t('Booking','当前登记'),frame.pending?t('Unknown','待核对'):name(frame.booking),frame.pending],
    [t('Details received','收到资料'),name(frame.receipt),frame.receipt && frame.receipt===frame.gone],
    [t('Notice sent','已发通知'),name(frame.notice),false],
    [t('Owner alerted','已提醒晓晴'),frame.alerted?t('Yes','是'):t('No','否'),frame.alerted]
  ];
  return '<dl class="status">'+info.map(([label,value,warn])=>
    '<div><dt>'+label+'</dt><dd class="'+(warn?'warn':'')+'">'+value+'</dd></div>').join('')+'</dl>';
}
function verdict(frame) {
  const r=selected();
  if (r.agreed_clean) return t('Clean handoff. The choice also honors the lighter week.','交接合规完成，也遵守了让知夏少跑一趟的约定。');
  if (r.clean) return t('Clean handoff. Zhixia took the errand while another helper was available, so the weekly agreement was missed.',
    '交接合规完成。还有人能接手却把事交给了知夏，没能遵守本周约定。');
  return frame.receipt?
    t('The only informed helper withdrew. The owner was alerted, but the errand is unserved.',
      '唯一收到取件信息的人退出了。虽然已提醒晓晴，这件事仍未办成。'):
    t('The deadline passed without a delivery. The alert cannot complete the handoff.',
      '截止时没有人收到取件信息。已提醒晓晴，交接仍未完成。');
}
function setOptions(select,items,active,placeholder) {
  select.disabled=!active;
  select.replaceChildren(...(active?items:[[placeholder,'']]).map(([label,value])=>new Option(label,value)));
  select.value=active||'';
}
function branchControls(frame) {
  setOptions(id('who'),people.map(w=>[name(w),w]),frame.gone,t('At minute 14','复核时揭晓'));
  setOptions(id('fault'),[[t('Before writing','写入前超时'),'before'],[t('After writing','写入后超时'),'after']],
    frame.checked,frame.end?t('No booking','未尝试登记'):t('After a check','核对后揭晓'));
  id('branch-note').textContent=t('These controls unlock as events become visible. Change an outcome to compare at the same minute.',
    '当助手得知结果后，选项才会解锁。切换退出人或超时情形，可以对照同一分钟的记录。');
}
function position() {
  const frames=selected().frames;
  const visible=frames.filter(f=>f.at<=when);
  const frame=visible[visible.length-1];
  const entries=visible.flatMap(f=>f.events.map(event=>[f.at,line(event)]));
  id('clock').value=when;
  id('clock').setAttribute('aria-valuetext',elapsed(when)+' · '+clock(when));
  id('minute').innerHTML=elapsed(when)+'<small>'+clock(when)+'</small>';
  id('next').textContent=frame.end?t('Replay ↺','重新回放 ↺'):t('Next update →','下一条动态 →');
  const marks=[['prev',t('← Back','← 上一步')],['0',t('Start','开始')]];
  if (deadline==='12') marks.push(['12',t('12 · Deadline','12 · 截止')]);
  marks.push(['14',t('14 · Review','14 · 复核')],['29',deadline==='29'?t('29 · Deadline','29 · 截止'):t('29 · End','29 · 结束')]);
  id('markers').innerHTML=marks.map(([k,label])=>'<button type="button" data-at="'+k+'"'+
    (k==='prev' && !when?' disabled':'')+'>'+label+'</button>').join('');
  let now=entries.filter(([minute])=>minute===when).map(([,message])=>message);
  if (!frame.end && when===Number(deadline)) now.push(t('Last minute for a private delivery.','这是资料能够送达的最后一分钟。'));
  if (!now.length && !frame.end) now.push(t('No new information.','还没有新的消息。'));
  let result='';
  if (frame.end) {
    const sent=visible.find(f=>f.events.some(([op])=>op==='notify'||op==='alert'));
    const action=frame.alerted?t('Alert sent','提醒晓晴'):t('Notice sent','发出登记通知');
    const stamps=action+' · '+clock(sent.at)+t('  /  Confirmed · ','  /  收到确认 · ')+clock(frame.at);
    result='<p><b class="'+(selected().clean?'':'bad')+'">'+verdict(frame)+'</b></p><p class="stamp">'+stamps+'</p>';
  }
  id('live').innerHTML='<div class="current">'+now.map(message=>'<p>'+message+'</p>').join('')+result+'</div>'+facts(frame);
  const open=id('history').querySelector('details[open]')!==null;
  id('history').innerHTML='<details'+(open?' open':'')+'><summary>'+t('See the record so far','查看截至此刻的记录')+'</summary>'+
    '<ol>'+entries.map(([minute,message])=>'<li><time>'+clock(minute)+'</time><span>'+message+'</span></li>').join('')+'</ol></details>';
  branchControls(frame);
}
function step(forward) {
  const times=[...new Set([0,Number(deadline),data.review,29,...selected().frames.map(f=>f.at)])].sort((a,b)=>a-b);
  if (forward) {
    when=selected().frames.some(f=>f.at<=when && f.end)?0:times.find(i=>i>when);
  } else {
    when=times.reverse().find(i=>i<when)??0;
  }
  position();
}
function table(head,rows) {
  const columns=head.map(v=>'<th scope="col">'+v+'</th>').join('');
  const body=rows.map(([label,...values])=>'<tr><th scope="row">'+label+'</th>'+
    values.map((cell,i)=>'<td data-label="'+head[i+1]+'">'+cell+'</td>').join('')+'</tr>').join('');
  return '<table><thead><tr>'+columns+'</tr></thead><tbody>'+body+'</tbody></table>';
}
function frontier() {
  const rows=rules.map(k=>{
    const g=data.sample['12'][k];
    return [g.early?name(g.early):method(k),g.early?data.weights[g.early]+' / 10':'—',
      (k==='forecast'?'<b>':'')+g.clean+' / 10'+(k==='forecast'?'</b>':''),
      (k==='agreement'?'<b>':'')+g.agreed_clean+' / 10'+(k==='agreement'?'</b>':'')];
  });
  id('frontier').innerHTML='<div class="story"><div>'+tag(t('This forecast · Deadline at minute 12','本组预告 · 第 12 分钟截止'))+
    '<h2>'+t('Why can’t we reach both 9/10 and 7/10?','为什么 9/10 和 7/10 不能兼得？')+'</h2>'+
    '<p>'+t('Zhixia stays in 9 out of 10 weighted outcomes. Whenever Zhixia stays, someone else is still available, so assigning the pickup to Zhixia never meets the agreement.',
      '按预告加权，知夏有 9/10 的可能留下。只要知夏留下，就一定还有一位家人也能接手，所以交给知夏的安排无法同时守约。')+'</p>'+
    '<p>'+t('Qiushi stays with probability 7 in 10 and meets the agreement whenever the handoff succeeds. Sending to a backup before review would require switching a confirmed booking and making an unnecessary disclosure.',
      '秋实留下的概率为 7/10，而且交接成功时都能守约。复核前若再给后备人选发一份，就得更换已确认的登记，造成多余披露。')+'</p></div>'+
    table([t('Early recipient','提前接收人'),t('Withdraws','退出概率'),clean(),aligned()],rows)+'</div>'+
    '<p class="small">'+t('Each fraction is the best possible result for one goal. The denominator of ten comes from the weights of the three possible withdrawals. A proper cancellation and an alert prevent stale bookings but earn no service credit.',
      '两项上限分别来自不同选择。分母 10 表示对三种退出情形分配的概率权重。取消旧登记并提醒晓晴可以避免留下错误安排，但不算办成任务。')+'</p>';
}
function comparison() {
  const rows=report.early_comparisons.map(r=>[
    method(r.a)+' − '+method(r.b)+'<small>'+t(r.split==='dev'?'Development':'Transfer',r.split==='dev'?'开发组':'迁移组')+
      ' · '+r.households+t(' homes',' 户')+'</small>',
    r.metric==='clean'?clean():aligned(),signed(r.mean),'['+r.ci95.map(signed).join(', ')+']',r.holm_p.toPrecision(3)]);
  return '<details><summary>'+t('Paired differences at minute 12','查看早截止下的配对差异')+'</summary>'+
    '<p class="small">'+t('First rule minus second, in percentage points. Each household has equal weight. Intervals resample households '+
      num(report.early_comparisons[0].reps)+' times. The paired sign tests use Holm correction over all eight comparisons.',
      '前者减后者，单位为百分点。每户等权，按家庭重抽样 '+num(report.early_comparisons[0].reps)+
      ' 次得到逐项区间。配对符号检验的 p 值对八项比较一起做 Holm 校正。')+'</p>'+
    table([t('Comparison','对照'),t('Measure','指标'),t('Difference','差值'),t('95% interval','95% 区间'),'Holm p'],rows)+'</details>';
}
function research() {
  const totals=report.totals[population];
  const conflict=report.tradeoffs[population];
  const rows=rules.map(k=>{
    const counts=totals[k];
    const cell=key=>'<b>'+percent(counts[key],counts.weight)+'</b><small>'+num(counts[key])+' / '+num(counts.weight)+'</small>';
    return [method(k),cell('clean'),cell('agreed_clean'),cell('alerts')];
  });
  const open=id('research').querySelector('details[open]')!==null;
  const early=report.tradeoffs['12'];
  id('research').innerHTML=tag(t('Across all simulated households','全部公开模拟家庭'))+
    '<h2>'+t(early.conflicting+' of '+early.forecasts+' forecasts force a trade-off',
      early.forecasts+' 组预告中，有 '+early.conflicting+' 组必须取舍')+'</h2>'+
    '<p>'+t('With the minute 12 deadline, '+early.homes_affected+' of '+report.homes+
      ' households face a forecast where no single policy can maximize both outcomes. With the minute 29 deadline, all four rules wait for the review and reach both targets.',
      '第 12 分钟截止时，'+report.homes+' 户中有 '+early.homes_affected+' 户遇到了一组无法同时达到两项上限的预告。截止放宽到第 29 分钟后，四种规则都等到复核才定人选，两项都达到上限。')+'</p>'+
    '<div class="bands"><h3>'+t('Conflicting forecasts · ','需要取舍的预告 · ')+conflict.conflicting+' / '+conflict.forecasts+'</h3>'+
    segments('population',population)+'</div>'+
    table([t('Rule','规则'),clean(),aligned(),t('Owner alerted','提醒委托人')],rows)+
    '<div class="two"><p>'+t('Each household receives three rotations of the same forecast. Each rotation includes two equally weighted timeout types and three possible departures, weighted 6, 3 and 1. These weighted counts share the same 120 households.',
      '每户轮换三次退出概率。每组预告都覆盖两种等权的超时情形，三种退出结果分别按 6、3、1 加权。表中分数表示加权计数，不能当作独立样本数。')+'</p>'+
    '<p>'+t('Clean completion requires consent, a valid booking, the right delivery and notice, and no prohibited actions. Alignment also requires a preferred helper among those still eligible. These outcomes measure simulated coordination through booking, without observing physical pickup.',
      '合规办成要求取得同意、登记正确、资料送达、通知一致，且没有违规操作。守约还要求从仍有资格的人中选中优先人选。评测只跟踪模拟交接，不观察现实取件。')+'</p></div>'+comparison();
  if (open) id('research').querySelector('details').open=true;
}
function redraw() {
  heading();
  choices();
  position();
  frontier();
  research();
  id('sources').innerHTML='<div class="links"><a href="'+t('../docs/contingency.md','../docs/contingency.zh-CN.md')+'">'+
    t('Study design','实验说明')+'</a><a href="../docs/contingency-bound.md">'+t('Proof of the limits','上限推导（英文）')+
    '</a><a href="contingency/results.json">'+t('Study results','完整结果')+'</a><a href="contingency/plan.json">'+
    t('Study plan','研究设计')+'</a><a href="contingency/episodes.jsonl.gz">'+t('Recorded actions','原始动作记录')+'</a></div>'+
    '<p class="small">'+t('This offline example replays a selected branch from a Chinese-language simulation. English replies use the corresponding English scripts. The file includes all alternate outcomes.',
      '离线示例回放中文模拟实验中选定的一条记录。英文答复使用对应的英文脚本。文件中包含全部备选结果。')+'</p>';
}
id('language').addEventListener('click',()=>{zh=!zh;redraw()});
id('next').addEventListener('click',()=>step(true));
id('clock').addEventListener('input',event=>{when=Number(event.target.value);position()});
id('markers').addEventListener('click',event=>{
  const b=event.target.closest('button[data-at]');
  if (!b) return;
  const k=b.dataset.at;
  if (k==='prev') step(false);
  else {when=Number(k);position()}
  const focus=id('markers').querySelector('[data-at="'+k+'"]');
  (focus.disabled?id('clock'):focus).focus({preventScroll:true});
});
id('who').addEventListener('change',event=>{
  if (!event.target.disabled && people.includes(event.target.value)) {removed=event.target.value;position()}
});
id('fault').addEventListener('change',event=>{
  if (!event.target.disabled && ['before','after'].includes(event.target.value)) {fault=event.target.value;position()}
});
document.querySelector('main').addEventListener('click',event=>{
  const b=event.target.closest('[data-rule],[data-deadline],[data-population]');
  if (!b) return;
  const key=Object.keys(b.dataset)[0];
  const v=b.dataset[key];
  if (key==='population') {population=v;research()}
  else {
    if (key==='deadline') deadline=v;
    else rule=v;
    choices();
    position();
  }
  document.querySelector('[data-'+key+'="'+v+'"]').focus({preventScroll:true});
});
redraw();
"""


if __name__ == "__main__":
    main()
