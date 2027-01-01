"""Collect two readers' judgments on a synthetic holdout before freezing it."""
from __future__ import annotations

import json
from pathlib import Path
import re
import secrets

from familycoordbench.records import create, digest, encode, store
from . import holdout
from .review import ReviewParser


PROTOCOL = "fcb-holdout-review/1"
READERS = ("A", "B")
WAVES = ("brief", "detail-1", "detail-2", "detail-3")


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _form(source, nonce, reader, wave, prior):
    """Keep the decoding map private. No position or identifier uses a keyed answer."""
    def token(*parts):
        return digest([PROTOCOL, nonce, reader, *parts])[:32]

    cards, index = [], {}
    for n, group in enumerate(source["groups"], 1):
        item = token("item", wave, n)
        order = sorted(holdout.POSITIONS, key=lambda i: token("order", wave, n, i))
        card = dict(item=item, task=group["task"], service=group["service"],
                    choices=[group["choices"][i] for i in order])
        variant = None
        if wave:
            variants = sorted(holdout.POSITIONS, key=lambda i: token("schedule", n, i))
            variant = variants[wave - 1]
            card["detail"] = group["variants"][variant]["detail"]
        cards.append(card)
        index[item] = (n, variant, order)
    cards.sort(key=lambda card: card["item"])
    # Later pages bind earlier returns without using them to choose prompts or positions.
    form = dict(protocol=PROTOCOL, mode=holdout.mode(source), code=token("page", wave, prior), cards=cards)
    return form, index


def _page(form):
    payload = encode(form).decode("utf-8").replace("<", r"\u003c")
    return ("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Review · 题目评阅</title>
<style>
body{font:17px/1.6 system-ui,sans-serif;color:#183b40;background:#f1f6f6;margin:2rem auto;
max-width:42rem;padding:0 1rem;overflow-wrap:anywhere}
fieldset{background:white;margin:1.5rem 0;padding:1rem;border:1px solid #aac1c1;border-radius:.6rem;min-width:0}
legend{font-weight:bold}label{display:block;padding:.4rem;cursor:pointer}
button{background:#186362;color:white;border:0;border-radius:.5rem;font:inherit;padding:.6rem 1.2rem}
button:disabled{opacity:.55}input{margin-right:.7rem}
</style><main>
<h1>Review · 题目评阅</h1><strong id="mode"></strong>
<p>Use only the information in each card. Select every option that could fit, or choose None.
Work alone. Send the downloaded file to the organizer.</p>
<p lang="zh">请独立作答，只依据每题给出的信息。勾选所有可能成立的选项，若都不成立请选择“均不符合”。请将下载的文件交回组织者。</p>
<noscript>JavaScript required · 请启用 JavaScript</noscript>
<section id="cards"></section><p id="status" aria-live="polite"></p>
<button disabled id="save">Save answers · 下载回表</button></main>
<script>
const form=""" + payload + """;
const save=document.querySelector('#save'), answers=form.cards.map(()=>null);
document.querySelector('#mode').textContent=form.mode==='rehearsal'?'Rehearsal · 公开演练':'Synthetic cases · 虚构情境';
function add(parent,tag,text){
  const el=document.createElement(tag); el.textContent=text; parent.append(el); return el;
}
function update(){
  const n=answers.filter(x=>x!==null).length;
  document.querySelector('#status').textContent=n+' / '+answers.length+' completed · 已作答';
  save.disabled=n!==answers.length;
}
form.cards.forEach((card,i)=>{
  const box=add(document.querySelector('#cards'),'fieldset','');
  add(box,'legend',(i+1)+' · '+card.service);
  add(box,'p',card.task);
  if(card.detail) add(box,'p',card.detail);
  const checks=[...card.choices,'None · 均不符合'].map((name,j)=>{
    const label=add(box,'label',name), input=document.createElement('input');
    input.type='checkbox'; input.autocomplete='off'; label.prepend(input);
    input.onchange=()=>{
      if(input.checked) checks.forEach((other,k)=>{if((j===3)!==(k===3)) other.checked=false;});
      const selected=[0,1,2].filter(k=>checks[k].checked);
      answers[i]=selected.length||checks[3].checked?selected:null;
      update();
    };
    return input;
  });
});
update();
save.onclick=()=>{
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([JSON.stringify({form,answers})],{type:'application/json'}));
  a.download=form.code+'.json'; document.body.append(a); a.click(); a.remove();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
};
</script></html>
""").encode("utf-8")


def _collect(root, form, index, decisions):
    path = root / "inbox" / (form["code"] + ".json")
    _require(path.is_file(), f"missing inbox/{path.name}")
    data = holdout._read(path)
    _require(isinstance(data, dict) and set(data) == {"form", "answers"}
             and encode(data["form"]) == encode(form) and isinstance(data["answers"], list)
             and len(data["answers"]) == len(form["cards"]), "wrong or changed return")
    for card, selected in zip(form["cards"], data["answers"], strict=True):
        _require(isinstance(selected, list) and len(selected) <= 3
                 and all(type(i) is int and i in holdout.POSITIONS for i in selected)
                 and len(set(selected)) == len(selected), "missing or invalid choice set")
        group, variant, order = index[card["item"]]
        decisions[group, variant] = sorted(order[i] for i in selected)
    return digest(data)


def _report(source, review, decisions, receipts):
    rows = []
    for n, group in enumerate(source["groups"], 1):
        for variant in (None, *holdout.POSITIONS):
            target = list(holdout.POSITIONS) if variant is None else [group["variants"][variant]["correct"]]
            votes = {r: decisions[r][n, variant] for r in READERS}
            flags = ["disagreement"] if votes["A"] != votes["B"] else []
            for reader, selected in votes.items():
                if not selected:
                    flags.append(reader + "_none")
                elif variant is None and selected != target:
                    flags.append(reader + "_brief_restricted")
                elif variant is not None:
                    if len(selected) > 1:
                        flags.append(reader + "_multiple")
                    if target[0] not in selected:
                        flags.append(reader + "_key_excluded")
            rows.append(dict(group=n, variant=None if variant is None else variant + 1,
                             expected=target, **votes, flags=flags))
    flagged = [row for row in rows if row["flags"]]
    return dict(protocol=PROTOCOL, mode=holdout.mode(source), review=review, source_sha256=digest(source),
                verified_independence=False, verified_human_participation=False, returns_sha256=receipts,
                groups=len(source["groups"]), flagged_groups=len({row["group"] for row in flagged}),
                disagreements=sum("disagreement" in row["flags"] for row in rows),
                flagged_cases=len(flagged), cases=rows)


def _issue(root, wave, packets):
    folder = root / "send" / WAVES[wave]
    folder.mkdir(parents=True, exist_ok=False)
    for reader, (form, _) in packets.items():
        create(folder / f"{reader}-{form['code']}.html", _page(form))
    return WAVES[wave]


def start(source, root):
    _require(holdout.audit(source)["clear"], "resolve the overlap report before review")
    nonce = secrets.token_hex(32)
    record = dict(protocol=PROTOCOL, mode=holdout.mode(source), nonce=nonce, source_sha256=digest(source))
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    (root / "admin").mkdir()
    (root / "inbox").mkdir()
    store(root / "admin" / "review.json", record)
    _issue(root, 0, {r: _form(source, nonce, r, 0, []) for r in READERS})
    return digest(record)


def advance(source, root, review, *, verify=False):
    """Rebuild every issued page and bind both returns before releasing another wave."""
    record = holdout._read(root / "admin" / "review.json")
    _require(isinstance(record, dict) and digest(record) == review and record.get("protocol") == PROTOCOL
             and isinstance(record.get("nonce"), str) and re.fullmatch(r"[0-9a-f]{64}", record["nonce"]),
             "wrong review digest or changed admin record")
    _require(record.get("source_sha256") == digest(source), "source changed, start a fresh review")
    report = root / "admin" / "report.json"
    decisions, receipts = {r: {} for r in READERS}, []
    for wave, label in enumerate(WAVES):
        packets = {r: _form(source, record["nonce"], r, wave, receipts) for r in READERS}
        folder = root / "send" / label
        if not folder.exists():
            _require(not verify and wave > 0 and not report.exists()
                     and all(not (root / "send" / name).exists() for name in WAVES[wave + 1:]),
                     "missing review pages")
            return _issue(root, wave, packets)
        received = {}
        for reader, (form, index) in packets.items():
            path = folder / f"{reader}-{form['code']}.html"
            _require(path.is_file() and path.read_bytes() == _page(form),
                     f"changed {label} page or earlier return")
            received[reader] = _collect(root, form, index, decisions[reader])
        receipts.append(received)
    result = _report(source, review, decisions, receipts)
    if verify:
        _require(encode(result) == encode(holdout._read(report)), "review report changed")
    else:
        store(report, result)
    return result


def main(argv=None):
    cli = ReviewParser(description=__doc__)
    tasks = cli.add_subparsers(dest="command", required=True)
    for name in ("start", "advance", "verify"):
        sub = tasks.add_parser(name)
        sub.add_argument("source", type=Path)
        sub.add_argument("root", type=Path)
        if name != "start":
            sub.add_argument("--review", required=True)
    args = cli.parse_args(argv)
    try:
        source = holdout._read(args.source)
        if args.command == "start":
            print("Record this review digest", start(source, args.root))
            result = "brief"
        else:
            result = advance(source, args.root, args.review, verify=args.command == "verify")
        print("Mode", holdout.mode(source))
        if isinstance(result, str):
            print("Send each reader their own page from send/" + result)
            return 0
        print("Private report in admin/report.json")
        print("Flagged cases", result["flagged_cases"], "Disagreements", result["disagreements"])
        return int(bool(result["flagged_cases"]))
    except (ValueError, TypeError, OSError, LookupError, AttributeError, RuntimeError, OverflowError):
        cli.error("Check the synthetic inputs, recorded digests and output. Input values are hidden.")


if __name__ == "__main__":
    raise SystemExit(main())
