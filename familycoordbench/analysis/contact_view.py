"""Single-file browser shell shared by the contact studies."""

from __future__ import annotations

import argparse
import base64
import zlib
from hashlib import sha256
from pathlib import Path

from ..records import check, create, encode
from .notice import notice


def _hash(text):
    return base64.b64encode(sha256(text.encode()).digest()).decode("ascii")


def render(data, title, body, css, script, *, standalone=False):
    payload = encode(dict(data, standalone=standalone)).decode()
    payload = (
        payload.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{_hash(css)}'; script-src 'sha256-{_hash(script)}'; base-uri 'none'; form-action 'none'">
<title>{title} · FamilyCoordBench</title>
<style>{css}</style>
</head>
<body>
<a class="skip" id="skip" href="#decide">Skip to choices</a>
<div class="frame">
<header>
<a id="brand" class="wordmark">
<svg width="29" height="29" aria-hidden="true" viewBox="0 0 32 32">
<rect width="32" height="32" rx="9" fill="#105f55"/>
<path d="M7 16 16 7 25 16 M10 15V24H22V15" stroke="#fff" stroke-width="2.2" fill="none" stroke-linejoin="round" stroke-linecap="round"/>
<circle cx="16" cy="17" r="3" fill="#ffc879"/>
</svg>FamilyCoordBench</a>
<nav><a id="guide"></a><button type="button" id="lang">中文</button></nav>
</header>
<main>
<div class="top">
<div><p id="eyebrow"></p><h1 id="title"></h1></div>
<div class="homes">
<label class="visuallyhidden" id="homelabel" for="home"></label>
<button type="button" id="prev" class="square">‹</button>
<select id="home"></select><button type="button" id="next" class="square">›</button>
</div>
</div>
<noscript>This offline activity needs JavaScript. · 此离线试做页需要启用 JavaScript。</noscript>
<p hidden id="private" role="note"></p>
{body}</main>
<footer><p id="limits"></p>{notice()}</footer>
</div>
<p class="visuallyhidden" id="status" role="status" aria-live="polite" aria-atomic="true"></p>
<script type="application/json" id="dataset">{payload}</script>
<script>{script}</script>
</body>
</html>
"""


CSS = """
:root{--ink:#142d2b;--muted:#506562;--teal:#096358;--line:#d5dfdb;--soft:#e7f3ed;--orange:#ad4c12;--cream:#fff1db;--blue:#3c5491;--paper:#f5f6f2}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{scroll-padding:18px;scrollbar-gutter:stable}
body{margin:0;color:var(--ink);background:var(--paper);font:16px/1.52 system-ui,-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
button,select{font:inherit;line-height:1.28;min-height:43px;cursor:pointer;color:inherit;border:1px solid var(--line);background:#fff;border-radius:10px;padding:9px 13px;font-weight:590;max-width:100%}
button:hover,select:hover{border-color:var(--teal);background:#edf6f2}
button[aria-pressed=true]{background:var(--teal);border-color:var(--teal);color:white}
a[href]{color:var(--teal);text-decoration-thickness:1.2px;text-underline-offset:4px}
a[href]:hover{text-decoration-thickness:2px}
:focus-visible{outline:3px solid #95400b;outline-offset:4px}
:focus:not(:focus-visible){outline:0}
h1,h2,h3,p{margin:0}
h1{font-size:clamp(1.9rem,3vw,2.7rem);line-height:1.17;font-weight:720;letter-spacing:-.038em}
:lang(zh-CN) h1{letter-spacing:.015em}
h2{font-size:1.12rem;line-height:1.35;font-weight:690}
h3{font-size:1rem;line-height:1.38}
.skip,.visuallyhidden{position:absolute;overflow:hidden;width:1px;height:1px;padding:0;white-space:nowrap;clip-path:inset(50%)}
.skip:focus{width:auto;height:auto;top:12px;left:12px;padding:12px;background:white;clip-path:none;z-index:3}
.frame{max-width:1176px;margin:auto;padding:0 28px}
header,nav,.wordmark,.top,.switchrow,.homes,.cap,.speaker,.tabs,.controls,.terms,.branches-head{display:flex;align-items:center;gap:12px}
header,.top,.cap,.terms,.branches-head{justify-content:space-between}
nav,.wordmark,.tabs,.homes{gap:7px}
header{min-height:68px;border-bottom:1px solid var(--line);font-size:.92rem}
nav{gap:21px}
.wordmark,.wordmark[href]{font-size:1.04rem;letter-spacing:-.028em;font-weight:745;text-decoration:none;color:var(--ink)}
.top{padding:25px 0 11px;align-items:end}
"""

JS = r"""
'use strict';
const $ = id => document.getElementById(id);
const data = JSON.parse($('dataset').textContent);
const letters = 'ABC';
const local=data.series.find(item=>item.kind==='submission');
let zh, home, scene, order, choice = -1, shown = -1, series=local||null;
const tr = (cn,en) => zh ? cn : en;
const cell = () => home.cases[scene];
const person = id => home.people[id][zh ? 0 : 1];
const at = (row,i) => row.options[letters.indexOf(order[i])];
const avg = opt => (opt.branches[0].points + opt.branches[1].points) / 2;
const best = row => [0,1,2].reduce((a,b)=> avg(at(row,a))>avg(at(row,b)) ? a : b);
const clock = n => [Math.floor(n/60),n%60].map(x=>String(x).padStart(2,'0')).join(':');
const period = span => span.map(clock).join('–');
const reply = i => tr(['都没空','只早场','只晚场','两场均可'],['Unavailable','Early only','Late only','Both slots'])[i];
const resource = key => ({
  none:tr('无需物品','No equipment'),desk:tr('书桌','Desk'),bike:tr('自行车','Bicycle'),
  car:tr('汽车','Car'),key:tr('钥匙','Key')
})[key];
const txt = (id,value) => {$(id).textContent=value};
function el(tag, cls='', text=''){
  const node=document.createElement(tag);
  if(cls) node.className=cls;
  if(text!=='') node.textContent=text;
  return node;
}
function svg(tag,attrs){
  const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const k of Object.keys(attrs)) n.setAttribute(k,attrs[k]);
  return n;
}
function press(btn,on){btn.setAttribute('aria-pressed',String(on))}
function selectItems(node,records,current){
  node.replaceChildren(...records.map(([label,value])=>new Option(label,value)));
  node.value=String(current);
}
function buttons(id, items, active, action){
  const holder=$(id);
  holder.replaceChildren(...items.map(([name,value],i)=>{
    const button=el('button','',name);
    button.type='button';
    button.id=id+'-'+i;
    press(button,active===value);
    button.addEventListener('click',()=>action(value,button.id));
    return button;
  }));
}
"""


def process(
    root,
    path,
    build,
    render,
    *,
    verify=False,
    standalone=False,
    answers=None,
    score=None,
):
    if not verify and Path(path).exists():
        raise FileExistsError("use a new page filename")
    data = build(Path(root), answers=answers, score=score)
    page = render(data, standalone=standalone or answers is not None)
    (check if verify else create)(path, page.encode("utf-8"))
    return len({h["id"] for h in data["homes"]}), data["questions"]


def main(argv, description, process, count):
    cli = argparse.ArgumentParser(description=description)
    cli.add_argument("--root", type=Path, default=Path("results"))
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--verify", type=Path)
    cli.add_argument("--standalone", action="store_true", help="omit repository links")
    cli.add_argument(
        "--answers",
        type=Path,
        help=f"include all {count:,} letters in a local standalone page",
    )
    cli.add_argument(
        "--score", type=Path, help="also verify the full score for the supplied answers"
    )
    args = cli.parse_args(argv)
    if args.score and not args.answers:
        cli.error("--score requires --answers")
    try:
        homes, menus = process(
            args.root,
            args.out or args.verify,
            verify=args.verify is not None,
            standalone=args.standalone,
            answers=args.answers,
            score=args.score,
        )
    except (
        OSError,
        ValueError,
        TypeError,
        LookupError,
        RuntimeError,
        EOFError,
        zlib.error,
    ):
        cli.error(
            "Check the public study, optional local answers and score, and the selected output."
        )
    print(homes, "households", menus, "questions")
    if args.answers:
        print("This standalone page includes all submitted choices. Keep it local.")
