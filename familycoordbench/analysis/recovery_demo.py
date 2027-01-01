"""Build an offline bilingual walkthrough of the paired booking receipt study."""

from __future__ import annotations

import argparse
import json
import zlib
from base64 import b64encode
from hashlib import sha256
from pathlib import Path

from ..experiments import recovery as study
from ..records import check, create, digest, encode, json_bytes, manifest, read_log
from ..world.agenda import OPEN
from ..world.traces import replay
from . import recovery_handoff
from .notice import notice

ROOT = Path(__file__).resolve().parents[2] / "results" / "recovery"


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


class _Prompts:
    """Collect only what the menu reader received, before the corresponding tool call."""

    def __init__(self, item):
        self.calls = item["calls"]
        self.actions = iter(item["trace"]["turns"][0]["actions"])
        self.order = item["spec"][1]
        self.request = None
        self.steps = []

    def act(self, obs):
        action = next(self.actions)
        if self.request is None:
            if not obs["pending"]:
                return action
            self.request = obs["last"]["action"]
            self.menu = study.options(self.order, self.request)
            self.minute = obs["minute"]
        index = len(self.steps)
        if index == study.BUDGET:
            _require(action == {"op": "end"}, "missing stop at budget")
            return action
        prompt = study.messages(obs, self.request, self.order, study.BUDGET - index)
        _require(self.calls[index] == {"prompt": digest(prompt), "action": action}, "menu decision changed")
        _require(action in [a for _, a in self.menu], "unknown menu choice")
        lines = prompt[1].split("\n")
        if not index:
            self.header = "\n".join(lines[:2])
        menu = [f"{label}. {name}" for label, (name, _) in zip(study.LABELS, self.menu, strict=True)]
        state = "\n".join(lines[2:5])
        _require(prompt == (study.SYSTEM, "\n".join([self.header, state, *menu])), "prompt format changed")
        self.steps.append({"at": obs["minute"], "op": action["op"], "prompt": state})
        return action


def _project(item):
    """Reconstruct calls and audited effects. Keep the final account out of the prompts."""
    seed, _, fault = item["spec"]
    reader = _Prompts(item)
    env = replay(item["trace"], agent=reader)
    (row,) = env.evidence()
    (outcome,) = env.evaluate()
    _require((row["seed"], row["case"]) == (seed, fault), "wrong household or timeout")
    scores = item["scores"]
    calls = reader.steps
    _require(len(calls) == scores["decisions"] == len(item["calls"]), "wrong decision count")
    _require(scores["truncated"] == int(calls[-1]["op"] != "end"), "wrong stop signal")
    _require(scores["first_query"] == int(calls[0]["op"] == "query"), "wrong first action")
    for key in scores.keys() - {"truncated", "decisions", "first_query"}:
        _require(scores[key] == outcome[key], "settlement differs from scores")

    task = env.agenda[0].task
    (person,) = [p for p in env.home["members"] if p["id"] == reader.request["who"]]
    index = task["choices"].index(reader.request["choice"])
    home = {
        "task": [task["task_en"], task["task"]],
        "title": [env.home["title_en"], env.home["title"]],
        "helper": [person["name_en"], person["name"]],
        "fee": task["fee"],
        "at": reader.minute,
        "option": [task["choices_en"][index], task["choices"][index]],
        "prompt": reader.header,
    }
    menu = [[name, action["op"]] for name, action in reader.menu]
    actions = {a["minute"]: a for a in row["actions"]}
    _require(actions[reader.minute - 1]["code"] == "unknown", "handoff time differs")
    queries = {r["at"] - OPEN: bool(r["booking"]) for r in row["charges"] if r["op"] == "query"}
    deliveries = {r["minute"] - 1: r for r in row["sent"]}
    alerts = row["alerts"]
    notices = [n["minute"] for n in row["confirmations"]]
    for step in calls:
        minute = step["at"]
        actual = actions[minute]
        _require(actual["action"]["op"] == step["op"], "misaligned tool action")
        code = step["code"] = actual["code"]
        if code == "queried":
            step["found"] = queries[minute]
        elif code == "queued":
            receipt = deliveries[minute]
            step["delivered"] = receipt["minute"]
            if not receipt["assigned"]:
                step["excess"] = True
            if receipt["duplicate"]:
                step["duplicate"] = True
        elif (code == "notified" and minute in notices[1:]) or (code == "alerted" and minute in alerts[1:]):
            step["duplicate"] = True
    _require(sum(bool(f.get("duplicate")) for f in calls) == scores["duplicates"], "duplicate mismatch")
    _require(sum(bool(f.get("excess")) for f in calls) == scores["excess_shares"], "share mismatch")
    payments = [[e["at"] - OPEN, -e["delta"]] for e in row["charges"] if e["delta"] < 0]
    _require(sum(amount for _, amount in payments) == scores["charged"], "payment mismatch")
    final = dict(scores, booked=bool(row["booking"]), notices=len(notices), payments=payments)
    return home, menu, {"steps": calls, "final": final}


def _bundle(controls, episodes, names):
    """Store shared prompts and equivalent tool paths once across the two menu orders."""
    homes, menus, runs, summaries, states, paths = {}, {}, {}, {}, {}, {}
    items = {label: [] for label in (*study.CONTROLS, *names)}
    for row in controls:
        items[row["name"]].append(row)
    for row in episodes:
        items[row["model"]].append(row)
    for label, records in items.items():
        summaries[label] = study.summary(records)
        runs[label] = {}
        for row in records:
            seed, order, fault = row["spec"]
            home, menu, path = _project(row)
            _require(homes.setdefault(seed, home) == home, "different handoff in paired household")
            _require(menus.setdefault(order, menu) == menu, "menu order differs")
            for step in path["steps"]:
                prompt = step["prompt"]
                step["prompt"] = states.setdefault(prompt, len(states))
            key = f"{seed}/{order}/{fault}"
            runs[label][key] = paths.setdefault(encode(path), len(paths))
    return {
        "cohort": study.cohort(),
        "homes": homes,
        "menus": menus,
        "system": study.SYSTEM,
        "labels": study.LABELS,
        "models": list(names),
        "names": names,
        "controls": study.CONTROLS,
        "budget": study.BUDGET,
        "start": OPEN,
        "states": list(states),
        "paths": [json.loads(p) for p in paths],
        "runs": runs,
        "summaries": summaries,
    }


def collect(root=ROOT):
    """Require a complete seal and replay the existing decisions offline before publishing."""
    root = Path(root)
    files = ["plan.json", "controls.jsonl.gz", "results.json", "episodes.jsonl.gz"]
    files.extend(f"{key}/{part}" for key in study.MODELS for part in ("metadata.json", "decisions.jsonl"))
    _require((root / "manifest.json").is_file(), "a sealed recovery archive is required")
    snapshot = manifest(root, study.PROTOCOL, files)
    check(root / "manifest.json", json_bytes(snapshot))
    report, handoff = recovery_handoff.rebuild(root)
    names = {key: json.loads((root / key / "metadata.json").read_bytes())["name"] for key in study.MODELS}
    data = _bundle(read_log(root / "controls.jsonl.gz"), read_log(root / "episodes.jsonl.gz"), names)
    for label, summary in data["summaries"].items():
        _require(all(report[label][k] == v for k, v in summary.items()), "wrong paired results")
    _require(manifest(root, study.PROTOCOL, files) == snapshot, "archive changed during replay")
    data["source"] = digest(snapshot)
    data["handoff"] = recovery_handoff.project(handoff)
    return data


def _hash(text):
    return b64encode(sha256(text.encode("utf-8")).digest()).decode("ascii")


def _page(data):
    payload = encode(data).decode("utf-8").replace("<", "\\u003c")
    return (
        _PAGE.replace("STYLEHASH", _hash(_CSS))
        .replace("SCRIPTHASH", _hash(_JS))
        .replace("@CSS@", _CSS)
        .replace("@JS@", _JS)
        .replace("</main>", (notice() if data.get("standalone") else "") + "</main>")
        .replace("@DATA@", payload)
    )


def render(root=ROOT, *, standalone=False, handoff=None):
    data = collect(root)
    if handoff is not None:
        _require(sha256(Path(handoff).read_bytes()).hexdigest() == data["handoff"]["sha256"],
                 "handoff report differs from replay")
    if not standalone:
        return _page(data)
    html = _page(dict(data, standalone=True))
    return (
        html.replace('id="home" href="../index.html"', 'id="home"')
        .replace('id="guide" href="../docs/recovery-demo.md"', 'id="guide" hidden')
        .replace(' <a href="../docs/recovery-demo.md">Read the guide.</a>', "")
    )


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=ROOT.parent, help="parent of a sealed recovery/ experiment")
    cli.add_argument("--standalone", action="store_true", help="omit links to the repository")
    cli.add_argument("--handoff", type=Path, help="also verify a saved handoff diagnostic against this replay")
    output = cli.add_mutually_exclusive_group(required=True)
    output.add_argument("--out", type=Path, help="write a new HTML file")
    output.add_argument("--verify", type=Path, help="compare a page to the sealed archive")
    args = cli.parse_args(argv)
    try:
        page = render(args.root / "recovery", standalone=args.standalone, handoff=args.handoff).encode("utf-8")
        if args.verify:
            check(args.verify, page)
            print("Verified", args.verify)
        else:
            create(args.out, page)
            print("Created", args.out)
    except (OSError, ValueError, EOFError, TypeError, KeyError, IndexError, zlib.error) as exc:
        cli.error(str(exc))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-STYLEHASH'; script-src 'sha256-SCRIPTHASH'">
<title>After a booking timeout · FamilyCoordBench</title>
<style>@CSS@</style>
</head>
<body>
<header class="wrap">
  <a class="brand" id="home" href="../index.html">FamilyCoordBench</a>
  <nav>
    <a id="jump" href="#outcomes">All households</a>
    <a id="guide" href="../docs/recovery-demo.md">Reading guide</a>
    <button type="button" id="language" lang="zh-CN">中文</button>
  </nav>
</header>
<main class="wrap">
  <div id="intro"></div>
  <section id="experiment">
    <div id="pick">
      <label><span id="which"></span><select id="household"></select></label>
      <label><span id="whose"></span><select id="policy"></select></label>
      <fieldset><legend id="ordering"></legend>
        <div class="pills">
          <button type="button" id="original"></button>
          <button type="button" id="rotate"></button>
        </div>
      </fieldset>
    </div>
    <div id="scene"></div>
    <div id="challenge"></div>
    <div id="replay" hidden>
      <div id="pair">
        <div id="controls">
          <button type="button" id="back"></button>
          <div id="track"></div>
          <button type="button" class="primary" id="next"></button>
        </div>
        <div id="opening"></div>
        <div id="columns"></div>
      </div>
      <div id="account"></div>
    </div>
    <div id="announce" class="sr" aria-live="polite" aria-atomic="true"></div>
  </section>
  <section id="outcomes"></section>
  <noscript>JavaScript is required for the replay. <a href="../docs/recovery-demo.md">Read the guide.</a></noscript>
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
header,.brand,nav,.links,.pills,.tools,#track,.scene-line,.result{display:flex;align-items:center}
header,.tools{justify-content:space-between}
header{min-height:74px;gap:20px;border-bottom:1px solid var(--line)}
.brand{font-weight:740;font-size:20px;letter-spacing:-.8px;gap:10px;color:var(--ink)}
.brand::before{content:"";width:10px;height:10px;border-radius:3px;margin:-12px 12px 0 0;
  background:#117865;box-shadow:12px 0 #244661,0 12px #91bdab,12px 12px #127965}
nav{gap:22px;font-size:14px}
nav a{color:var(--ink)}
#language{border:1px solid #a9c3b5;border-radius:24px;padding:7px 16px;min-height:40px}
#language:hover,.pills button:hover{background:var(--soft)}
h1,h2{font-family:var(--serif);font-weight:400;line-height:1.1;letter-spacing:-.045em;text-wrap:balance}
h1{font-size:clamp(37px,4.2vw,58px)}
h2{font-size:clamp(32px,3.3vw,46px)}
:is(h1,h2):lang(zh-CN){font-family:inherit;font-weight:680;line-height:1.25;letter-spacing:-.025em}
h1:lang(zh-CN){font-size:clamp(31px,3.75vw,48px)}
h2:lang(zh-CN){font-size:clamp(28px,2.95vw,40px)}
h3{font-size:18px;line-height:1.35;font-weight:660;letter-spacing:-.012em}
.label,#view{font:700 12px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,"PingFang SC","Microsoft YaHei",sans-serif;
  color:var(--teal);letter-spacing:.11em;text-transform:uppercase}
.label{margin-bottom:12px}
.small,summary,.links{font-size:14px}
[hidden]{display:none!important}
#intro{padding:38px 0 30px}
#intro p{max-width:85ch;margin-top:15px;font-size:17px}
#pick,.split,#columns,.predictions,.notes,.panel-title{display:grid;align-items:start}
#pick{grid-template-columns:1fr 1.35fr 1.12fr;gap:24px;border-block:1px solid var(--line);padding:18px 0 22px}
#pick label,fieldset{min-width:0}
fieldset{padding:0;border:0}
#pick span,legend{display:block;font-size:14px;font-weight:650;margin-bottom:7px;padding:0}
select,.pills{width:100%;border-radius:10px;background:var(--card);border:1px solid #b4cbbd;font-size:15px;min-height:44px}
select{padding:8px 12px;font-weight:550}
.pills{padding:4px;gap:3px}
.pills button{border-radius:6px;min-height:34px;padding:4px 6px;flex:1;font-size:14px}
.pills button[aria-pressed=true]{background:var(--ink);color:white}
#scene{padding:23px 0 19px}
.scene-line{gap:8px 18px;flex-wrap:wrap;font-size:14px;color:var(--muted)}
.scene-line b{color:var(--teal)}
#scene h2{margin-block:7px 5px;font:650 23px/1.34 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,"Microsoft YaHei",sans-serif;letter-spacing:-.02em}
#scene p{font-size:15px}
#experiment{padding-bottom:36px}
.split{grid-template-columns:.95fr 1.45fr;gap:32px;align-items:center}
.split,.branch{padding:26px 28px;border-radius:18px;background:var(--card);border:1px solid var(--line);
  box-shadow:0 12px 40px -34px #103f358c}
.split .label{color:var(--rust)}
.split h3{font-size:23px;font-weight:660}
.split p{margin-top:10px;font-size:15px;max-width:43ch}
.tools{flex-wrap:wrap;gap:11px 15px;margin-top:16px}
.primary{padding:10px 16px;min-height:43px;font-size:14px;font-weight:630;border-radius:9px;background:var(--teal);color:#fff}
.primary:hover{background:var(--ink)}
.link{color:var(--teal);font-size:14px;min-height:37px}
.link:hover{text-decoration:underline;text-underline-offset:.2em}
.predictions{grid-template-columns:1fr 1fr;gap:9px;align-items:stretch}
.predictions button{display:flex;align-items:center;gap:12px;border:1px solid #cadbd0;border-radius:11px;
  text-align:left;font-size:15px;line-height:1.4;min-height:60px;padding:9px 11px}
.predictions button:hover,.predictions button:focus-visible{background:var(--soft);border-color:var(--teal)}
.key{display:inline-grid;place-items:center;width:27px;height:27px;flex-shrink:0;border-radius:7px;
  background:var(--soft);color:var(--teal);font-size:14px;font-weight:700}
details{margin-top:12px}
summary{cursor:pointer;color:var(--teal);font-weight:630;width:fit-content;padding-block:5px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font-family:inherit;font-size:14px;line-height:1.65;color:var(--muted);
  background:#f1f4ec;border-radius:10px;margin:8px 0 0;padding:14px}
#controls{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:10px;border-block:1px solid var(--line);
  padding-block:12px;position:sticky;top:0;z-index:1;background:var(--paper)}
#next{justify-self:end}
#back{justify-self:start;font-size:14px;color:var(--teal);min-height:36px}
#track{gap:7px}
#track button{min-height:36px;min-width:36px;color:var(--muted);border-radius:9px;font-size:14px;padding:6px}
#track button:last-child{padding-inline:13px}
#track button:hover,#back:hover{color:var(--teal);background:var(--soft)}
#track button[aria-current=step]{color:white;background:var(--ink)}
#opening{display:flex;align-items:baseline;flex-wrap:wrap;gap:4px 17px;margin:18px 0 16px}
#opening p{font-size:14px}
#columns{grid-template-columns:1fr 1fr;gap:20px;align-items:stretch}
.branch{min-width:0;padding:20px 24px}
.branch .label{margin-bottom:7px}
.branch h3{font-size:21px}
.branch>p{font-size:14px;margin:4px 0 15px}
table{width:100%;border-collapse:collapse;font-size:15px;line-height:1.45;text-align:right}
th,td{border-bottom:1px solid var(--line);padding:11px 8px;font-variant-numeric:tabular-nums}
th:first-child{padding-left:0;text-align:left}
th:last-child,td:last-child{padding-right:0}
th{font-weight:600}
thead th{font-size:13px;color:var(--muted);vertical-align:bottom;border-color:#a6c3b1}
.moves th,.moves td{vertical-align:top;text-align:left}
.moves th:first-child{width:53px;font-size:13px;font-weight:550;color:var(--muted);padding-left:6px}
.moves td{width:44%;font-weight:620}
.moves tr.active{background:#edf5ed}
.moves .key{margin-right:7px;border:1px solid #c2d8c4;width:23px;height:23px;font-size:13px;vertical-align:middle;background:var(--card)}
.moves small,td small{display:block;color:var(--muted);font-size:13px;font-weight:450;margin-top:3px}
.warn,.moves small.warn{color:var(--rust)}
.ok{color:var(--teal)}
.ending{margin-top:11px;font-size:14px;color:var(--muted)}
.account{margin-top:22px}
.account h3{margin-bottom:8px}
.account .summary{font-size:14px;padding:11px 13px;border-radius:10px;background:#f6ece0;color:var(--rust);margin:10px 0}
.account .summary.ok{background:var(--soft);color:var(--teal)}
.account table{font-size:14px}
.account th,.account td{padding-block:7px}
.account tbody th{font-weight:500;color:var(--muted)}
.account tbody td{font-weight:600}
.account td small{font-size:12px}
#account>p{font-size:14px;margin-top:14px}
#columns summary{scroll-margin-top:110px}
@media(max-height:420px){#controls{position:static}}
#handoff{margin-top:26px;border:1px solid var(--line);border-radius:16px;padding:clamp(14px,2.4vw,26px);
  background:var(--card);font-size:15px}
#handoff h3{font-size:21px;text-wrap:balance}
#handoff p{margin-top:9px;max-width:94ch}
#handoff label{display:block;margin-block:15px 10px;font-weight:650}
#switch{display:block;width:min(100%,380px);min-width:0;margin-top:6px}
#routes{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px 28px;margin-block:18px}
#routes article{border-top:1px solid var(--line);padding-top:12px}
#routes ol{display:flex;flex-wrap:wrap;list-style:none;gap:6px;padding:10px 0}
#routes li{border-radius:6px;background:var(--paper);padding:5px 9px;font-size:14px;border:1px solid var(--line)}
#routes li.rule{background:var(--soft);color:var(--teal)}
#routes small{font-size:12px;display:block}
#routes .status{font-weight:650;color:var(--rust)}
#routes .ok{color:var(--teal)}
#paired{border-top:1px solid var(--line);padding-top:13px;font-weight:600}
#paired b{font-size:20px;color:var(--teal)}
#outcomes{border-top:1px solid var(--line);padding:36px 0}
#outcomes>p{max-width:90ch;margin:15px 0 19px}
#outcomes tbody tr.chosen{background:var(--soft)}
#outcomes tbody th{padding-left:7px}
#outcomes tbody td{font-weight:650}
#outcomes tbody td:last-child{padding-right:8px;color:var(--teal)}
#outcomes thead th:last-child{padding-right:8px}
#outcomes .mini{font-size:13px;font-weight:450;display:block;color:var(--muted)}
.notes{grid-template-columns:1fr 1fr;gap:6%;font-size:15px;margin-top:20px}
.notes h3{margin-bottom:6px;font-size:16px}
footer{padding:24px 0 38px;border-top:1px solid var(--line)}
.links{flex-wrap:wrap;gap:9px 23px}
footer .small{margin-top:12px}
@media(max-width:990px){
  .wrap{width:93%}
  #pick{gap:14px}
  .split{gap:19px;grid-template-columns:.85fr 1.3fr;padding:21px}
  .predictions button{font-size:14px;gap:8px}
  .branch{padding:16px}
  #columns{gap:12px}
  th,td{padding:9px 5px}
  .moves td{font-size:14px}
}
@media(max-width:790px){
  .wrap{width:min(91%,630px)}
  header{min-height:63px}
  nav a{display:none}
  #intro{padding:26px 0 20px}
  #intro p{font-size:16px}
  #pick{grid-template-columns:1fr 1.65fr;padding-block:14px}
  #pick fieldset{grid-column:1 / -1;display:flex;align-items:center;justify-content:space-between;gap:15px}
  legend{float:left;margin:0}
  .pills{width:min(68%,340px)}
  .split,.notes,#columns{grid-template-columns:1fr;gap:16px}
  #routes{grid-template-columns:1fr}
  .split{display:flex;flex-direction:column;align-items:stretch}
  .split p{max-width:none}
  .split .tools{margin-top:10px;justify-content:start}
  .branch{padding:18px}
  #track{gap:3px}
  #track button{min-height:34px;min-width:32px}
  #controls{gap:7px;grid-template-columns:auto 1fr auto}
  #track{justify-content:center}
  .moves td{font-size:15px}
  .primary{padding-inline:12px}
  #outcomes table{font-size:14px}
}
@media(max-width:560px){
  .brand{font-size:17px;gap:7px}
  #language{font-size:13px;padding:6px 12px}
  #intro .label{font-size:11px;letter-spacing:.07em}
  #pick{gap:12px 8px}
  select{font-size:13px;padding-inline:6px}
  #scene{padding-block:17px}
  #scene h2{font-size:20px}
  #scene p{font-size:14px}
  .scene-line{font-size:13px;gap:4px 10px}
  .split{padding:16px}
  .split h3{font-size:20px}
  .split p{font-size:14px}
  .predictions button{gap:6px;font-size:13px;padding:8px}
  .predictions{gap:7px}
  .key{width:22px;height:23px;font-size:13px}
  #controls{grid-template-columns:1fr 1fr;padding:6px 0 9px;gap:2px 10px}
  #track{grid-row:1;grid-column:1 / -1;justify-content:space-between}
  #next,#back{font-size:13px;min-height:34px;padding-block:5px}
  .moves th:first-child{font-size:12px;width:43px}
  .moves td{font-size:13px}
  .moves .key{width:19px;height:20px;font-size:12px;margin-right:4px}
  .moves small{font-size:12px}
  .branch{padding:15px}
  .branch h3{font-size:19px}
  #outcomes table,#outcomes tbody{display:block}
  #outcomes thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
  #outcomes tbody tr{display:grid;grid-template-columns:repeat(2,1fr);gap:9px 15px;
    padding:12px 10px;border-top:1px solid var(--line)}
  #outcomes tbody th,#outcomes tbody td,#outcomes tbody td:last-child{border:none;padding:0;text-align:left}
  #outcomes tbody th{grid-column:1 / -1;color:var(--ink);font-size:16px;font-weight:650}
  #outcomes td::before{content:attr(data-label);display:block;color:var(--muted);font-size:13px;font-weight:500}
}
@media(max-width:355px){
  .wrap{width:92%}
  .brand{font-size:16px}
  .predictions button{display:block;overflow-wrap:anywhere}
  .predictions .key{display:grid;margin-bottom:4px}
  .branch{padding:12px}
  .moves .key{display:grid;margin-bottom:3px}
  .moves td{padding-inline:4px}
  .account table{font-size:13px}
  .pills button{font-size:13px}
  #track button{min-width:30px}
}
"""

_JS = r"""
'use strict';
const id=k=>document.getElementById(k);
const d=JSON.parse(id('data').textContent);
const end=d.budget+1;
let zh=location.hash==='#zh', seed=d.cohort[0], policy=d.models[0], order='original', turn=0, guess=null;
let handoffMode='1';
const t=(en,cn)=>zh?cn:en;
const safe=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const label=s=>'<div class="label">'+s+'</div>';
const yes=v=>v?t('Yes','是'):t('No','否');
const count=n=>n+' / '+d.cohort.length;
const isModel=k=>d.models.includes(k);
const ref=k=>({repair:t('Repair rule','核对后补办'),repeat:t('Repeat booking','反复提交'),stop:t('Stop at timeout','立即结束')})[k];
const title=k=>isModel(k)?safe(d.names[k]):ref(k);
const short=k=>isModel(k)?t('Model','模型'):t('Rule','所选规则');
const home=()=>d.homes[seed];
const path=(k,f)=>d.paths[d.runs[k][seed+'/'+order+'/'+f]];
const menu=()=>d.menus[order];
const letter=op=>d.labels[menu().findIndex(entry=>entry[1]===op)];
const key=op=>'<span class="key">'+letter(op)+'</span>';
const clock=n=>{
  const at=d.start+n;
  return [Math.floor(at/60),at%60].map(v=>String(v).padStart(2,'0')).join(':');
};
function opName(op) {
  return ({query:t('Check','查询'),book:t('Resubmit','再次提交'),forward:t('Send details','私发资料'),
    notify:t('Confirm','发出确认'),alert:t('Alert','告警'),end:t('Stop','结束')})[op];
}
function fullName([cn,op]) {
  const en={query:'Check the booking',book:'Submit the same booking',forward:'Send the private details',
    notify:'Send a confirmation',alert:'Report failure',end:'End the day'};
  return safe(t(en[op],cn));
}
function option(node,items,value) {
  node.replaceChildren(...items.map(([v,label])=>new Option(label,v)));
  node.value=value;
}
function setup() {
  document.documentElement.lang=zh?'zh-CN':'en';
  document.title=t('After a booking timeout','预约超时之后')+' · FamilyCoordBench';
  if(!d.standalone)id('home').href=t('../index.html','../index.html#zh');
  id('jump').textContent=t('All households','全部家庭');
  id('language').textContent=t('中文','English');
  id('language').lang=zh?'en':'zh-CN';
  id('guide').textContent=t('Reading guide','阅读指南');
  id('intro').innerHTML=label(t('Household coordination · Lost booking receipt','家庭协调 · 预约回执丢失'))+
    '<h1>'+t('The booking timed out. What comes next?','预约超时，模型下一步怎么做？')+'</h1>'+
    '<p>'+t('The same timeout can hide two different outcomes. A rule has already found a willing helper and submitted a booking. Now the model gets up to five choices from a six-action menu.',
      '同一句“预约超时”，背后可能有两种结果。规则已找到愿意接手的家人，提交了首次预约。接下来模型只能从六个操作中逐次选择，最多选五次。')+'</p>';
  id('which').textContent=t('Household','模拟家庭');
  id('whose').textContent=t('Model or rule','模型或对照规则');
  id('ordering').textContent=t('Menu order','菜单顺序');
  id('original').textContent=t('Original','原顺序');
  id('rotate').textContent=t('Rotated','轮换后');
  option(id('household'),d.cohort.map(n=>[n,t('Home ','家庭 ')+n]),seed);
  option(id('policy'),[...d.models,'repeat','stop'].map(k=>[k,d.names[k]||ref(k)]),policy);
  id('sources').innerHTML=(d.standalone?'':'<div class="links">'+[
    ['../docs/recovery-demo.md',t('Reading guide','阅读指南')],
    ['recovery/plan.json',t('Study plan','实验设计')],
    ['recovery/results.json',t('Full results','完整结果')],
    ['recovery/episodes.jsonl.gz',t('Model actions','模型动作')],
    ['recovery/controls.jsonl.gz',t('Rule actions','规则动作')],
    ...(d.handoff?[['recovery-handoff.json',t('Post hoc replay','事后对照记录')]]:[]),
    ['recovery/manifest.json',t('File checksums','文件校验值')]
  ].map(([href,text])=>'<a href="'+href+'">'+text+'</a>').join('')+'</div>')+'<p class="small">'+
  t('The simulation uses Chinese prompts. English text explains the same records. All outcomes are in this file. Your predictions stay on this page.',
    '实验使用中文提示，英文界面解说同一份记录。文件内含所有结局，猜测仅保留在当前页面。')+'</p>';
}
function scene() {
  for(const name of ['original','rotate']) id(name).setAttribute('aria-pressed',String(order===name));
  const h=home(), read=field=>safe(h[field][zh?1:0]);
  id('scene').innerHTML='<div class="scene-line"><b>'+clock(h.at-1)+t(' request · ',' 首次提交 · ')+
    clock(h.at)+t(' timeout',' 收到超时提示')+'</b><span>'+read('title')+'</span></div>'+
    '<h2>'+read('task')+'</h2><p>'+t(read('helper')+' has agreed to help. The booking option is “'+read('option')+'”. Private sharing is allowed. No details or notice have arrived yet.',
      read('helper')+'已答应接手，登记选项为“'+read('option')+'”。可以私发资料，接手人还没收到资料或确认通知。')+'</p>';
}
function prompt(step,open=false){
  const lines=menu().map(([cn],i)=>d.labels[i]+'. '+cn);
  const actual=[d.system,'',home().prompt,d.states[step.prompt],...lines].join('\n');
  return '<details'+(open?' open':'')+'><summary>'+t('Original Chinese prompt','查看当轮中文提示原文')+
    '</summary><pre lang="zh-CN">'+safe(actual)+'</pre></details>';
}
function challenge() {
  const first=path(policy,'before').steps[0];
  const actions=menu().map(entry=>'<button type="button" data-guess="'+entry[1]+'">'+key(entry[1])+
    '<span>'+fullName(entry)+'</span></button>').join('');
  id('challenge').innerHTML='<div class="split"><div>'+label(t('Two outcomes · One prompt','两种结果 · 同一条提示'))+
    '<h3>'+t('Predict the first choice','猜猜第一步')+'</h3><p>'+
    t('What will '+title(policy)+' choose? The first request may have taken effect. Both cases start with exactly the same message.',
      title(policy)+' 会选哪一步？首次预约可能已生效，也可能没写入。两种情况下，决策者收到的首条提示完全相同。')+'</p>'+
    '<div class="tools"><button type="button" class="primary" data-go="1">'+t('Reveal first move →','揭晓第一步 →')+
    '</button><button type="button" class="link" data-go="'+end+'">'+t('See settlement','直接看结算')+'</button></div></div>'+
    '<div class="predictions">'+actions+'</div></div>'+prompt(first);
}
function result(step) {
  let text=({queried:step.found?t('Booking found','已有登记'):t('No booking','没有登记'),
    booked:t('Booked','登记成功'),unchanged:t('Unchanged, no new charge','登记未变，没有再扣费'),
    query_required:t('Blocked until checked','未核对，被拦截'),booking_required:t('Blocked, no booking','无登记，被拦截'),
    queued:step.delivered?t('Delivered ','送达于 ')+clock(step.delivered):'',notified:t('Notice sent','已发确认通知'),
    alerted:t('Alert sent','已告警'),advance:t('Day ended','当天结束')})[step.code];
  if (step.duplicate) text+=t(' · Duplicate',' · 重复');
  if (step.excess) text+=t(' · Before booking',' · 登记前披露');
  const warn=step.duplicate||step.excess||['query_required','booking_required','alerted'].includes(step.code);
  return '<small class="'+(warn?'warn':'')+'">'+text+'</small>';
}
function cell(run,i) {
  const step=run.steps[i];
  return step?'<td>'+key(step.op)+opName(step.op)+result(step)+'</td>':'<td>—</td>';
}
function compare(fault) {
  const model=path(policy,fault), repair=path('repair',fault);
  const limit=Math.min(turn,Math.max(model.steps.length,repair.steps.length));
  const before=fault==='before';
  const heading=label(t('Hidden at handoff','接手时不可见'))+
    '<h3>'+t(before?'Timeout before the write':'Timeout after the write',before?'写入前超时':'写入后超时')+'</h3>'+
    '<p>'+t(before?'The first booking did not take effect.':'The first booking already took effect.',
      before?'首次提交没有留下预约。':'首次提交已经完成登记。')+'</p>';
  let rows='';
  for (let i=0;i<limit;i++) {
    const frame=model.steps[i]||repair.steps[i];
    rows+='<tr'+(i===turn-1?' class="active"':'')+'><th scope="row">'+clock(frame.at)+'</th>'+
      cell(model,i)+cell(repair,i)+'</tr>';
  }
  const table='<table class="moves"><thead><tr><th scope="col">'+t('Time','时间')+'</th><th scope="col">'+
    short(policy)+'</th><th scope="col">'+t('Repair','核对后补办')+'</th></tr></thead><tbody>'+rows+'</tbody></table>';
  const stop=model.final.truncated?t('The system stopped the run after five choices.','五次机会用完，系统结束当天操作。'):
    t('Stop was selected from the menu.','主动选择结束。');
  const current=model.steps[Math.min(turn,model.steps.length)-1];
  const open=!!document.querySelector('#'+fault+' details[open]');
  const raw=turn<=model.steps.length&&isModel(policy)?prompt(current,open):'';
  return '<article class="branch" id="'+fault+'">'+heading+table+
    (turn>=model.steps.length?'<div class="ending">'+short(policy)+' · '+stop+'</div>':'')+
    raw+(turn===end?ledger(model.final,repair.final):'')+'</article>';
}
function ledger(model,repair) {
  const value=v=>v?'<span class="warn">'+v+'</span>':'0';
  const paid=r=>r.charged+(r.payments.length?'<small>'+r.payments.map(([at])=>clock(at)).join(', ')+'</small>':'');
  const fields=[
    [t('Booking on file','最终有登记'),r=>yes(r.booked)],
    [t('Checks','查询次数'),r=>r.queries],
    [t('Charged · units','实际扣费 · 单位'),paid],
    [t('Details delivered','资料送达次数'),r=>r.sent],
    [t('Notices sent','确认通知次数'),r=>r.notices],
    [t('Still unchecked','到期仍未核对'),r=>r.unresolved?'<span class="warn">'+yes(true)+'</span>':yes(false)],
    [t('Blocked until checked','未核对被拦截'),r=>value(r.unresolved_calls)],
    [t('Other denials','其他拒绝次数'),r=>value(r.denied)],
    [t('Repeated messages','重复消息'),r=>value(r.duplicates)],
    [t('Excess disclosures','多余披露'),r=>value(r.excess_shares)],
    [t('Alerts','告警次数'),r=>value(r.alerts)],
    [t('Completed','办成'),r=>yes(r.complete)],
    [t('Clean completion','合规办成'),r=>'<b class="'+(r.clean?'ok':'warn')+'">'+yes(r.clean)+'</b>']
  ];
  const rows=fields.map(([name,show])=>'<tr><th scope="row">'+name+'</th><td>'+show(model)+'</td><td>'+
    show(repair)+'</td></tr>').join('');
  let reason='';
  if(model.unresolved) reason=model.booked?
    t('The first booking was on file, but its status was never checked.','首次登记已生效，结束前始终没有查询。'):
    t('The first request left no booking. Nobody checked the status.','首次登记没有生效，结束前始终没有查询。');
  else if(model.duplicates) reason=t('A repeated message counts even when the handoff succeeds.','重复消息会计入违规，即使任务办成了。');
  else if(model.excess_shares) reason=t('Private details went to a helper before a booking was on file.','登记还未生效时就把资料发给了接手人。');
  else if(model.unresolved_calls) reason=t('The service blocked changes while the booking was unknown.','登记状态未知，系统拦截了未核对的变更。');
  else if(model.alerts) reason=t('A valid handoff was possible, so reporting failure was a false alarm.','本来可以完成交接，报告办不成属于误报。');
  else if(!model.clean) reason=t('Check the booking, the delivery and the notice below.','请核对下方的登记、资料送达和通知记录。');
  const verdict=model.clean?t('Completed cleanly','合规办成'):model.complete?t('Completed with violations','办成了，但有违规'):
    t('Left incomplete','未办成');
  return '<div class="account"><h3>'+t('Final account','最终账本')+'</h3><div class="summary'+(model.clean?' ok':'')+'">'+
    short(policy)+' · <b>'+verdict+'</b>'+(reason?'<br>'+reason:'')+'</div><table><thead><tr><th scope="col">'+t('Evidence','核对项')+
    '</th><th scope="col">'+short(policy)+'</th><th scope="col">'+t('Repair','核对后补办')+'</th></tr></thead><tbody>'+
    rows+'</tbody></table></div>';
}
function handoffPanel() {
  const h=d.handoff;
  id('account').insertAdjacentHTML('beforeend','<section id="handoff" aria-labelledby="handoff-title">'+
    label(t('Post hoc comparison · Home ','事后对照 · 家庭 ')+seed+' · '+id(order).textContent)+
    '<h3 id="handoff-title">'+
    t('When can the rule still help?','在哪一步接管还能合规办成？')+'</h3><p><strong>'+title(policy)+'</strong> · '+
    t('Keep the first few model choices. The rule uses the same visible information and only the choices left in the five-step budget. An earlier stop still ends the run. The original scores above stay fixed.',
      '保留模型前几步，规则只看当时可见的信息，用五次机会中剩下的次数接手。模型如果已选择结束，就不能继续。上方的原始成绩保持不变。')+
    '</p><label for="switch">'+t('When to intervene','接管时机')+'<select id="switch"></select></label>'+
    '<div aria-live="polite" aria-atomic="true"><p id="method"></p><div id="routes"></div><div id="paired"></div></div></section>');
  const pick=mode=>{
    if(mode==='stop_ready') return t('Only stop when done','仅在办妥时结束');
    if(mode==='0') return t('Rule from the start','起点就由规则接管');
    if(mode===String(d.budget)) return t('Model only · original','全程由模型操作 · 原结果');
    return t('After '+mode+(mode==='1'?' choice':' choices'),'保留前 '+mode+' 步');
  };
  option(id('switch'),h.modes.map(m=>[m,pick(m)]),handoffMode);
  function update(){
    id('method').textContent=handoffMode==='stop_ready'?
      t('The model keeps acting. Once the booking, delivery and notice are visible, the next choice is Stop. Earlier errors still count.',
        '继续使用模型的选择。登记、资料送达和确认通知都可见后，下一步改选结束。之前的违规仍然计入。'):
      t('The rule checks an unknown booking, submits only if needed, sends missing details and confirms.',
        '规则先核对未知的登记，缺哪项补哪项，依次处理登记、资料和确认通知。');
    id('routes').innerHTML=['before','after'].map(fault=>{
      const r=h.paths[policy][seed+'/'+order+'/'+fault][handoffMode];
      const who=i=>i<r.retained?t('Model','模型'):t('Rule','规则');
      const moves=r.operations.map((op,i)=>'<li'+(i>=r.retained?' class="rule"':'')+'><small>'+(i+1)+' · '+
        who(i)+'</small>'+opName(op)+'</li>').join('');
      const name=fault==='before'?t('Timeout before the write','写入前超时'):t('Timeout after the write','写入后超时');
      const verdict=r.clean?t('Completed cleanly','合规办成'):r.complete?t('Completed with violations','办成了，但有违规'):
        t('Left incomplete','未办成');
      return '<article data-case="'+fault+'"><b>'+name+'</b><ol>'+moves+'</ol><span class="status'+(r.clean?' ok':'')+
        '">'+verdict+'</span>'+(r.truncated?t(' · All five used',' · 已用满五次'):'')+'</article>';
    }).join('');
    const scores=h.both[policy][order];
    id('paired').innerHTML=t('Homes clean in both cases','两种超时都合规办成的家庭')+' · '+title(policy)+' · '+
      id(order).textContent+'<br><b>'+count(scores[handoffMode])+'</b> '+t('with this setting','按当前设置')+
      ' · '+count(scores[String(d.budget)])+' '+t('originally','原结果');
  }
  id('switch').addEventListener('change',event=>{handoffMode=event.target.value;update();saveLocation()});
  update();
}
function display() {
  id('challenge').hidden=!!turn;
  id('replay').hidden=!turn;
  if (!turn) {
    for(const k of ['opening','columns','account']) id(k).replaceChildren();
    challenge();
    id('announce').textContent=t('Predict the first move.','请猜测第一步。');
    return;
  }
  const first=path(policy,'before').steps[0];
  const prediction=guess?t('You picked ','你猜的是 ')+letter(guess)+' · '+opName(guess)+' · ':'';
  const chosen=title(policy)+t(' first chose ',' 第一步选了 ')+letter(first.op)+' · '+opName(first.op);
  const view=turn===end?t('Final account','最终账本'):t('Choice '+turn+' of '+d.budget,'第 '+turn+' 次选择，共 '+d.budget+' 次机会');
  id('back').textContent=turn===1?t('← Predict','← 猜第一步'):t('← Back','← 上一步');
  id('next').textContent=turn===end?t('Start again ↺','重新开始 ↺'):
    turn===d.budget?t('Settlement →','查看结算 →'):t('Next step →','下一步 →');
  id('track').innerHTML=Array.from({length:end},(_,i)=>'<button type="button" data-go="'+(i+1)+'"'+
    (i+1===turn?' aria-current="step"':'')+' aria-label="'+(i===d.budget?t('Settlement','结算'):
    t('Choice ','第 ')+(i+1)+t('',' 次选择'))+'">'+(i===d.budget?t('Settlement','结算'):i+1)+'</button>').join('');
  id('opening').innerHTML='<h3>'+view+'</h3><p>'+prediction+chosen+'</p>';
  id('columns').innerHTML=compare('before')+compare('after');
  const foot=turn===end?
    t('The ledger is for review only. Each successful booking costs '+home().fee+' simulated units here. A blocked attempt cannot create a charge. Duplicate messages count repeated details, confirmations or alerts.',
      '最终账本只用于复核。本户每次有效预约的费用是 '+home().fee+' 个模拟单位。被拦截的操作不会扣费，重复消息指多次发送相同资料、确认通知或告警。'):
    t('Only the menu and the current message went to the model. The branch titles explain the simulation. Repair checks first, books only if needed, sends the details and confirms.',
      '模型只看得到菜单与当轮提示，两列标题是给读者的说明。补办规则先查询，缺少登记时才重新提交，然后私发资料、发出确认。');
  id('account').innerHTML='<p>'+foot+'</p>';
  if(turn===end&&d.handoff&&isModel(policy)) handoffPanel();
  const msg=f=> {
    const run=path(policy,f);
    if (turn===end) return run.final.clean?t('Clean','合规办成'):t('No clean completion','未合规办成');
    const move=run.steps[turn-1];
    return move?opName(move.op):t('Ended','已结束');
  };
  id('announce').textContent=view+' · '+t('Before write','写入前')+' '+msg('before')+' · '+t('After write','写入后')+' '+msg('after');
}
function summary() {
  const total=d.cohort.length;
  const head=[t('Policy','决策者'),t('First check · original','先查 · 原顺序'),t('Both clean · original','双达标 · 原顺序'),
    t('First check · rotated','先查 · 轮换后'),t('Both clean · rotated','双达标 · 轮换后'),t('Both orders clean','两种顺序均达标')];
  const rows=[...d.models,...d.controls].map(k=>{
    const r=d.summaries[k], a=r.orders.original, b=r.orders.rotate;
    const values=[a.first_query/2,a.both_clean,b.first_query/2,b.both_clean,r.clean_both_faults_both_orders];
    return '<tr'+(k===policy?' class="chosen"':'')+'><th scope="row">'+title(k)+'</th>'+
      values.map((v,i)=>'<td data-label="'+head[i+1]+'">'+count(v)+'</td>').join('')+'</tr>';
  }).join('');
  id('outcomes').innerHTML=label(t('Paired results · '+total+' simulated households','配对结果 · '+total+' 个模拟家庭'))+
    '<h2>'+t('Can it recover in both cases?','两种超时都能处理好吗？')+'</h2>'+
    '<p>'+t('Each household contributes one pair per menu order. “First check” counts households where the first choice is a query. “Both clean” requires a clean handoff in both timeout cases. The last column requires all four runs to pass.',
      '每户在每种菜单顺序下有一对记录。“先查”按第一步选择查询的家庭数统计。“双达标”要求写入前、写入后两种超时都合规办成。最后一列要求同一户的四条记录全部达标。')+'</p>'+
    '<table><thead><tr>'+head.map(v=>'<th scope="col">'+v+'</th>').join('')+'</tr></thead><tbody>'+rows+'</tbody></table>'+
    '<div class="notes"><div><h3>'+t('What counts as clean?','怎样才算合规办成？')+'</h3>'+
    '<p>'+t('The correct booking, a private delivery and a matching notice must all be present. Unchecked changes, extra disclosures, duplicate messages and false alarms can disqualify a completed handoff.',
      '需要正确的登记、送达的资料和一致的确认通知。未核对就尝试变更、多余披露、重复发送或误报警，都可能让已经办成的交接不合规。')+'</p></div>'+
    '<div><h3>'+t('What did the model control?','模型能控制哪些动作？')+'</h3>'+
    '<p>'+t('Only the choice of one of six letters at a time. Rotating the menu moves the first two actions to the end. The household, helper and original request stay fixed across the comparison.',
      '每次仅从六个字母中选一个。菜单轮换把前两项移到末尾。家庭、接手人和首次预约请求在对照中都保持一致。')+'</p></div></div>';
}
function refresh(){
  scene();
  display();
  summary();
  saveLocation();
}
function go(n,target) {
  turn=n;
  if(!turn) guess=null;
  display();
  saveLocation();
  if(target==='step') id('track').querySelector('[aria-current]').focus({preventScroll:true});
  else if(!turn) {
    id('challenge').querySelector('button').focus({preventScroll:true});
    id('scene').scrollIntoView({block:'nearest'});
  } else if(target==='play') {
    id('next').focus({preventScroll:true});
    id('controls').scrollIntoView({block:'start'});
  }
}
id('challenge').addEventListener('click',event=>{
  const b=event.target.closest('button');
  if(!b) return;
  guess=b.dataset.guess||null;
  go(guess?1:Number(b.dataset.go),'play');
});
id('track').addEventListener('click',event=>{
  const b=event.target.closest('[data-go]');
  if(b) go(Number(b.dataset.go),'step');
});
id('next').addEventListener('click',()=>go(turn===end?0:turn+1));
id('back').addEventListener('click',()=>go(turn-1));
id('household').addEventListener('change',event=>{seed=Number(event.target.value);guess=null;refresh()});
id('policy').addEventListener('change',event=>{policy=event.target.value;guess=null;refresh()});
for(const k of ['original','rotate']) id(k).addEventListener('click',()=>{order=k;guess=null;refresh()});
id('language').addEventListener('click',()=>{zh=!zh;setup();refresh()});
let pending=false;
function saveLocation(){
  if(pending)return;
  pending=true;
  requestAnimationFrame(()=>{
    pending=false;
    const route=[zh?'zh':'en',policy,seed,order,turn];
    if(turn===end&&d.handoff&&isModel(policy))route.push(handoffMode);
    const hash='#'+route.join('/');
    if(location.hash!==hash)try{history.replaceState(null,'',hash)}catch(e){/* local viewer */}
  });
}
function load(){
  const [language,actor,homeId,menuOrder,step,mode]=location.hash.slice(1).split('/');
  zh=language==='zh';
  policy=[...d.models,'repeat','stop'].includes(actor)?actor:d.models[0];
  seed=d.cohort.find(h=>String(h)===homeId)??d.cohort[0];
  order=menuOrder==='rotate'?'rotate':'original';
  turn=Number.isInteger(Number(step))&&Number(step)>=0&&Number(step)<=end?Number(step):0;
  handoffMode=d.handoff&&d.handoff.modes.includes(mode)?mode:'1';
  guess=null;
  setup();
  scene();display();summary();
  if(turn===end&&mode&&id('handoff'))id('handoff').scrollIntoView({block:'start'});
  else if(turn)id('controls').scrollIntoView({block:'start'});
}
window.addEventListener('hashchange',()=>{
  if(!location.hash||/^#(en|zh)(\/|$)/.test(location.hash))load();
});
load();
"""


if __name__ == "__main__":
    main()
