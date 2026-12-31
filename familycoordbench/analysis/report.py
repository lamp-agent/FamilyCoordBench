"""Build or verify the offline study report distributed in the results directory.

The source studies are verified independently. Here we check their denominators,
the paired point estimates and the exact bytes of the published presentation.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path

from ..records import check, create, digest, encode
from ..world.agenda import CASES
from ..world.studies import STUDIES

ROOT = Path(__file__).resolve().parents[2] / "results"
SPLITS = ("dev", "transfer")
VOICES = ("qwen05", "qwen3b", "script")
LANGS = ("zh", "en")
HISTORY = (7, 30, 90)
WINDOWS = {"matched": len(CASES), "history": len(HISTORY) * 2, "horizon": 90, "language": 14}
FIELDS = {
    "language": "days complete clean served need_service denied",
    "matched": "days complete clean early unused_asks superseded_shares owner_calls",
    "history": "days complete clean owner_calls",
    "horizon": ("days complete clean served need_service agreed_clean priority_gap contested "
                "preferred_contested asks superseded_shares"),
}


def _counts(row, study, days):
    fields = FIELDS[study].split()
    counts = {field: row[field] for field in fields}
    if (any(type(n) is not int or n < 0 for n in counts.values())
            or not counts["clean"] <= counts["complete"] <= counts["days"] == days):
        raise ValueError(f"inconsistent {study} counts")
    if "served" in counts and not (0 < counts["need_service"] <= days
                                  and counts["served"] <= min(counts["need_service"], counts["complete"])):
        raise ValueError("inconsistent service denominator")
    if study == "horizon" and not (counts["agreed_clean"] <= counts["clean"]
                                   and counts["preferred_contested"] <= counts["contested"] <= days):
        raise ValueError("inconsistent agreement counts")
    return counts


def _difference(a, b, metric):
    return a[metric] / a["days"] - b[metric] / b["days"]


def _check_contrast(row, split, n, pairs, expected):
    low, high = row["ci95"]
    if (any(type(row[k]) is not int or row[k] < 0 for k in ("wins", "ties", "losses"))
            or not 0 <= row["sign_p"] <= row["holm_p"] <= 1
            or row["split"] != split or row["households"] != n or row["pairs"] != pairs
            or row["wins"] + row["ties"] + row["losses"] != n
            or not all(isfinite(x) for x in (low, high, row["mean"]))
            or low > high or not isclose(row["mean"], expected, rel_tol=1e-10, abs_tol=1e-12)):
        raise ValueError(f"inconsistent contrast for {split}/{row['metric']}")


def _pool(groups, study):
    """Descriptive counts only. Keep the paired analyses separate by split."""
    return {arm: {field: sum(g[study][arm][field] for g in groups.values())
                  for field in FIELDS[study].split()}
            for arm in STUDIES[study]["arms"]}


def _archive(rows, comparisons, study, split, n):
    spec = STUDIES[study]
    days = n * WINDOWS[study]
    arms = {arm: _counts(rows[f"{split}/{arm}"], study, days) for arm in spec["arms"]}
    if sorted([r["a"], r["b"], r["metric"]] for r in comparisons) != sorted(spec["tests"]):
        raise ValueError("unexpected planned comparisons")
    for r in comparisons:
        expected = _difference(arms[r["a"]], arms[r["b"]], r["metric"])
        episodes = days // {"language": 7, "horizon": 90}.get(study, 1)
        _check_contrast(r, split, n, episodes, expected)
    if study in ("language", "history"):
        cells = LANGS if study == "language" else [
            f"{horizon}/history_{grant}" for horizon in HISTORY for grant in ("yes", "no")
        ]
        for arm, counts in list(arms.items()):
            parts = {}
            for cell in cells:
                path = f"{arm}/{cell}"
                parts[path] = _counts(rows[f"{split}/{path}"], study, days // len(cells))
            if any(sum(part[k] for part in parts.values()) != total for k, total in counts.items()):
                raise ValueError(f"{study} cells disagree with overall counts")
            arms.update(parts)
    return arms


def _wording(comparisons, split, n, rows):
    """Check the exploratory contrasts against matched seven-day numerators."""
    table = {}
    for r in comparisons:
        if r["split"] != split:
            continue
        lang, source, metric = r["language"], r["voice"], r["metric"]
        cell = table.setdefault(f"{lang}/{source}", {})
        if metric in cell:
            raise ValueError("duplicate wording contrast")
        if source == "interaction":
            expected = sum(sign * _difference(rows[f"{v}_strict/{lang}"], rows[f"{v}_loose/{lang}"], "clean")
                           for sign, v in ((1, "qwen05"), (-1, "qwen3b")))
            arms = ("qwen05", "qwen3b")
        else:
            arms = (source + "_strict", source + "_loose")
            expected = _difference(rows[f"{arms[0]}/{lang}"], rows[f"{arms[1]}/{lang}"], metric)
        if (r["a"], r["b"]) != arms:
            raise ValueError("wrong wording contrast direction")
        _check_contrast(r, split, n, n, expected)
        cell[metric] = r
    wanted = {f"{lang}/{source}": {"clean", "complete", "denied"} for source in VOICES for lang in LANGS}
    wanted.update({f"{lang}/interaction": {"clean_contrast"} for lang in LANGS})
    if {k: set(v) for k, v in table.items()} != wanted:
        raise ValueError("incomplete wording contrasts")
    return table


def collect(root=ROOT):
    """Read only the nine summary files, without rerunning assistants or models."""
    root = Path(root)
    groups = {s: {"contrasts": {}} for s in SPLITS}
    fingerprints = {}
    sampling = set()

    def source(name):
        data = json.loads((root / name).read_bytes())
        fingerprints[name] = digest(data)
        return data

    for study in WINDOWS:
        rows = source(f"world-{study}/results.json")
        contrasts = source(f"world-{study}/comparisons.json")
        for split, packet in groups.items():
            n = contrasts[split][0]["households"]
            if type(n) is not int or n < 2 or packet.setdefault("homes", n) != n:
                raise ValueError("inconsistent household count")
            packet[study] = _archive(rows, contrasts[split], study, split, n)
            packet["contrasts"][study] = contrasts[split]
            sampling.update((r["reps"], r["seed"]) for r in contrasts[split])
    wording = source("wording-sensitivity.json")
    if wording["exploratory"] is not True or any(r["split"] not in SPLITS for r in wording["comparisons"]):
        raise ValueError("expected exploratory wording analysis")
    for split, packet in groups.items():
        packet["wording"] = _wording(wording["comparisons"], split, packet["homes"], packet["language"])
    sampling.update((r["reps"], r["seed"]) for r in wording["comparisons"])
    if len(sampling) != 1:
        raise ValueError("inconsistent bootstrap settings")
    reps, seed = sampling.pop()
    if type(reps) is not int or reps < 2 or type(seed) is not int:
        raise ValueError("invalid bootstrap settings")
    return dict(groups=groups, pooled={study: _pool(groups, study) for study in ("matched", "history")},
                reps=reps, seed=seed, sources=fingerprints)


def _policy_hash(code):
    return b64encode(sha256(code.encode("utf-8")).digest()).decode("ascii")


def render(root=ROOT):
    packet = encode(collect(root)).decode("utf-8").replace("<", "\\u003c")
    return (_PAGE.replace("STYLEHASH", _policy_hash(_CSS)).replace("SCRIPTHASH", _policy_hash(_JS))
            .replace("@CSS@", _CSS).replace("@JS@", _JS).replace("@DATA@", packet))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="write a new HTML file alongside the result archives")
    mode.add_argument("--verify", type=Path, help="compare an existing HTML file with the current archives")
    args = parser.parse_args(argv)
    try:
        html = render().encode("utf-8")
        if args.verify:
            check(args.verify, html)
            print("Verified", args.verify)
        else:
            create(args.out, html)
            print("Created", args.out)
    except (ValueError, OSError, KeyError, TypeError, IndexError) as exc:
        parser.error(str(exc))


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-STYLEHASH'; script-src 'sha256-SCRIPTHASH'">
<title>Household studies · FamilyCoordBench</title>
<style>@CSS@</style>
</head>
<body>
<header>
  <div class="wrap bar">
    <a class="brand" href="../index.html">FamilyCoordBench</a>
    <nav id="navigation"></nav>
    <button id="language" type="button" lang="zh-CN">中文</button>
  </div>
</header>
<main class="wrap">
  <section id="replies">
    <div id="intro"></div>
    <div id="readers"></div>
    <div id="evidence" aria-live="polite"></div>
    <div id="reader-notes"></div>
  </section>
  <section id="mornings"></section>
  <section id="memory"></section>
  <section id="quarter"></section>
  <section id="methods"></section>
  <noscript>Enable JavaScript to compare the paired results. The source tables are in
    <a href="world-language/results.json">language</a>,
    <a href="world-matched/results.json">matched mornings</a>,
    <a href="world-history/results.json">permission history</a> and
    <a href="world-horizon/results.json">90-day runs</a>.
  </noscript>
</main>
<script type="application/json" id="data">@DATA@</script>
<script>@JS@</script>
</body>
</html>
"""

_CSS = """
:root{--ink:#173c37;--teal:#076758;--rust:#a04822;--muted:#49625c;--line:#d0ded4;
  --paper:#fbfaf5;--tint:#e8f2e9;--serif:Georgia,"Times New Roman",serif}
*{box-sizing:border-box}
body,h1,h2,h3,p{margin:0}
body{background:var(--paper);color:var(--ink);
  font:16px/1.56 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,"PingFang SC","Microsoft YaHei",sans-serif;
  font-variant-numeric:tabular-nums}
.wrap{width:min(90%,1080px);margin-inline:auto}
a{color:var(--teal);text-underline-offset:.24em}
a:hover{color:var(--rust)}
button{font:inherit;color:inherit;background:none;border:0;padding:0;cursor:pointer}
:focus-visible{outline:3px solid #b65723;outline-offset:3px}
header{border-bottom:1px solid var(--line)}
.bar,.brand,nav,.head,.sources,.picker,.toolbar,.brief,.legend{display:flex;align-items:center}
.bar{min-height:72px;gap:32px}
.brand{font-weight:740;font-size:20px;letter-spacing:-.8px;gap:10px;color:var(--ink);text-decoration:none}
.brand::before{content:"";width:10px;height:10px;border-radius:3px;margin:-12px 12px 0 0;
  background:#117865;box-shadow:12px 0 #244661,0 12px #91bdab,12px 12px #127965}
nav{gap:24px;margin-left:auto;font-size:14px}
nav a{text-decoration:none;font-weight:600;color:var(--ink)}
#language{font-weight:650;font-size:14px;padding:7px 16px;border:1px solid #adc4ba;border-radius:24px}
#language:hover,.picker button:hover{background:var(--tint)}
section{padding-block:50px;border-bottom:1px solid var(--line)}
section:last-child{border:none}
h1,h2{font-family:var(--serif);font-weight:400;line-height:1.12;letter-spacing:-.04em;text-wrap:balance}
h1{font-size:clamp(42px,4.3vw,62px)}
h2{font-size:clamp(33px,3.3vw,46px)}
h3{font-size:18px;font-weight:660;line-height:1.4}
:lang(zh-CN):is(h1,h2){font-family:inherit;letter-spacing:-.022em;font-weight:670;line-height:1.25}
h1:lang(zh-CN){font-size:clamp(34px,3.9vw,50px)}
h2:lang(zh-CN){font-size:clamp(29px,3vw,40px)}
p{color:var(--muted);text-wrap:pretty}
.overline{font-size:12px;font-weight:700;letter-spacing:.13em;text-transform:uppercase;color:var(--teal);margin-bottom:12px}
.lead{font-size:18px;max-width:86ch;margin-block:16px 24px}
.lead:lang(zh-CN){max-width:50em}
.head,.toolbar,.brief{justify-content:space-between;gap:12px;flex-wrap:wrap}
.toolbar{margin:24px 0 15px}
.toolbar p,.legend,.sources,.note,.small,summary{font-size:14px}
.picker{gap:4px;border-radius:10px;border:1px solid #b9cdc1;padding:4px;background:#fff}
.picker button{padding:7px 16px;border-radius:7px;font-size:14px;min-height:36px;font-weight:650}
.picker button[aria-pressed=true]{background:var(--teal);color:white}
.forest{border-block:1px solid var(--line)}
.row{display:grid;grid-template-columns:1.2fr 2.65fr 1.2fr .87fr;gap:14px;align-items:center;text-align:right;
  padding:11px 17px 11px 18px;width:100%;line-height:1.4}
.row>*{min-width:0}
.row>:first-child{text-align:left}
.row+.row{border-top:1px solid var(--line)}
.axis,.sub{font-size:13px;color:var(--muted);line-height:1.4}
.axis{font-weight:600}
.axis .ends{display:flex;justify-content:space-between;position:relative;gap:8px}
.ends b{position:absolute;left:50%;transform:translateX(-50%);font-weight:500}
.row .sub{display:block;font-weight:400}
.row svg{width:100%;display:block;overflow:visible}
.row:hover{background:#eff4ee}
.row[aria-pressed=true]{background:#e0eee4;box-shadow:inset 4px 0 var(--teal)}
.row[aria-pressed=true] .name{color:var(--teal)}
.row:focus-visible{outline-offset:-3px}
.row .pos{color:var(--teal)}
.row .neg{color:var(--rust)}
.row .flat{color:#526562}
.row .name{font-weight:650}
.mobile{display:none}
.legend{align-items:flex-start;justify-content:space-between;gap:16px;margin-top:12px;color:var(--muted)}
.legend b{font-weight:650;color:var(--ink)}
.toolbar+.legend{margin-bottom:10px}
.card{background:#fffefa;border:1px solid var(--line);border-radius:16px;padding:22px 26px;margin:22px 0 18px}
.card p{font-size:15px;margin-top:10px}
.card table{margin-block:12px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:22px}
.grid p{font-size:15px}
.note{margin-top:12px}
.sources{gap:10px 22px;flex-wrap:wrap;margin-top:20px}
.sources a{text-decoration:none;font-weight:620}
.sources a:hover{text-decoration:underline}
.sources a::after{content:" ↗"}
table{width:100%;border-collapse:collapse;text-align:right;font-size:15px;line-height:1.45;margin-block:18px}
th,td{padding:12px 10px;border-bottom:1px solid var(--line)}
th:first-child{text-align:left;padding-left:0}
td:last-child,th:last-child{padding-right:0}
th{font-weight:600}
thead th{font-size:13px;color:var(--muted);vertical-align:bottom;border-bottom:1px solid #abc1b3}
td .sub,th .sub{display:block;font-weight:400}
td b{font-weight:650}
td strong{color:var(--teal)}
details{margin-top:14px}
summary{cursor:pointer;color:var(--teal);font-weight:650;width:fit-content;padding-block:4px}
summary:hover{text-decoration:underline;text-underline-offset:.2em}
details[open] summary{margin-bottom:6px}
details table{font-size:14px;margin-top:12px}
.small{color:var(--muted)}
.brief{gap:22px;align-items:flex-start;margin-block:20px 12px}
.brief>div{flex:1;border-left:2px solid #93c5b0;padding-left:18px;min-width:190px}
.brief b{font-size:28px;line-height:1.3;font-weight:650;display:block;color:var(--teal)}
.brief p{font-size:14px;margin-top:5px}
#methods{padding-bottom:56px}
#methods h2{margin-bottom:20px}
#methods code{display:block;padding:15px 20px;border-radius:10px;background:#123f38;color:#e3f3e9;
  font:14px/1.6 Consolas,monospace;overflow-wrap:anywhere;margin-top:20px}
@media(max-width:900px){
  .wrap{width:93%}
  nav{gap:14px}
  .bar{gap:18px}
  .row{grid-template-columns:1.1fr 1.65fr 1.2fr .86fr;gap:10px;padding-inline:12px}
  .axis,.sub{font-size:12px}
  th,td{padding:10px 7px}
  table{font-size:14px}
}
@media(max-width:760px){
  .wrap{width:min(90%,630px)}
  .bar{min-height:64px;justify-content:space-between}
  nav{display:none}
  section{padding-block:36px}
  .lead{font-size:16px}
  .grid{grid-template-columns:1fr;gap:12px}
  .legend{display:block}
  .legend p+p{margin-top:5px}
  .row{grid-template-columns:1fr 1fr;gap:8px 15px;padding:12px}
  .row .name{text-align:left}
  .row .name .sub{font-size:12px}
  .row .metric{text-align:right;grid-row:2}
  .row svg circle{r:12px}
  .row svg path:first-child{stroke-width:3px}
  .row svg path:last-of-type{stroke-width:7px}
  .row .metric:nth-child(3){text-align:left}
  .axis{display:none}
  .mobile{display:block;font-size:12px;font-weight:500;color:var(--muted)}
  .card{padding:18px}
  .brief{gap:14px}
  .brief b{font-size:24px}
  .toolbar{align-items:flex-start}
  .picker{width:100%}
  .picker button{flex:1;padding-inline:10px}
  table,tbody{display:block}
  thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
  tbody tr{display:grid;grid-template-columns:1fr 1fr;gap:9px 16px;padding:15px 0;border-top:1px solid var(--line)}
  tbody td,tbody th,tbody th:first-child{display:block;text-align:left;border:0;padding:0}
  tbody td::before{content:attr(data-label);font-size:12px;color:var(--muted);display:block;margin-bottom:2px}
  tbody th:first-child{grid-column:1 / -1;font-size:15px}
  tbody td:last-child:nth-child(even){grid-column:1 / -1}
  tbody tr:last-child{padding-bottom:0}
}
@media(max-width:420px){
  .brand{font-size:17px;gap:7px}
  #language{padding:6px 11px;font-size:13px}
  .bar{gap:6px}
  h1{font-size:38px}
  h1:lang(zh-CN){font-size:32px}
  .overline{font-size:11px}
  .sub{font-size:12px}
  .row{gap:9px;padding-inline:9px;font-size:15px}
  .row .name{font-size:14px}
  .sources{gap:8px 14px}
  .card{padding:14px}
  .brief>div{min-width:110px;padding-left:10px}
}
"""

_JS = r"""
'use strict';
const el = id => document.getElementById(id);
const data = JSON.parse(el('data').textContent);
const groups = data.groups;
const allHomes = groups.dev.homes + groups.transfer.homes;
let zh = location.hash === '#zh';
let split = 'transfer';
let horizon = 'transfer';
let selected = 'zh/qwen05';
const t = (en,cn) => zh ? cn : en;
const num = n => n.toLocaleString('en-US');
const unit = () => t('pp','个百分点');
const fmt = v => v && Math.abs(v)<.01 ? Number(v.toPrecision(2)).toString() : v.toFixed(2);
const sign = v => (v>0 ? '+' : v<0 ? '−' : '') + fmt(Math.abs(v));
const text = (en,cn) => '<p>'+t(en,cn)+'</p>';
const sub = label => '<span class="sub">'+label+'</span>';
const rate = (r,k,n='days') => r[k]/r[n];
const ratio = (r,k,n='days') => num(r[k])+' / '+num(r[n]);
const pct = (r,k,n='days') => '<b>'+fmt(rate(r,k,n)*100)+'%</b>'+sub(ratio(r,k,n));
const color = v => v>0 ? 'pos' : v<0 ? 'neg' : 'flat';
const bands = (d,m=100) => '['+d.ci95.map(x=>sign(x*m)).join(', ')+']';
const estimate = (d,m=100) => '<b>'+sign(d.mean*m)+'</b>'+sub(bands(d,m));
const srcName = k => ({qwen05:'Qwen2.5 · 0.5B',qwen3b:'Qwen2.5 · 3B',script:t('Script','脚本')})[k];
const reply = l => l==='zh' ? t('Chinese','中文') : t('English','英文');
const group = s => s==='dev' ? t('Development','开发组') : t('Transfer','迁移组');
const metric = k => ({
  clean:t('Clean completion','合规完成率'), complete:t('Completion','完成率'),
  denied:t('Blocked attempts','被拦截的尝试'), service:t('Service rate','服务率'),
  agreed_clean:t('Clean and aligned','合规且符合约定'), priority_gap:t('Recent work gap','近期工作量差'),
  served:t('Served per day','全部日中的服务完成率'),
  superseded_shares:t('Superseded messages','事后失效的消息'),
  owner_calls:t('Requests to owner','请持有人转交的次数'),
  unused_asks:t('Invitations on cancelled days','取消日发出的邀请')
})[k];
const rule = k => ({
  cautious:t('Prepare early','提前准备'), agreement:t('Follow the weekly agreement','按本周约定分工'),
  immediate:t('Send immediately','立即发消息'), reactive:t('Wait for review','等复核再行动'),
  first:t('First on the list','按名单顺序问'), no_clarify:t('Skip clarification','不追问确认'),
  no_repair:t('Stop at a timeout','超时就结束'), always_relay:t('Always ask the owner','总请持有人转交'),
  forgetful:t('Forget prior permission','忘记旧授权'), guess:t('Pick the first option','选第一项'),
  insistent:t('Ask repeatedly','反复催问'), insistent_static:t('Repeat without feedback','催问不影响回复'),
  silent:t('Take no action','不采取行动')
})[k];
const scale = k => ['clean','complete','served','agreed_clean'].includes(k) ? 100 : 1;
const measure = k => scale(k)===100 ? unit() : k==='priority_gap' ? t('minutes/day','分钟 / 日') : t('per day','次 / 日');
function grid(headings,rows) {
  const labels = headings.map(h=>'<th scope="col">'+h+'</th>').join('');
  const body = rows.map(([name,...cells])=>'<tr><th scope="row">'+name+'</th>'+
    cells.map((v,i)=>'<td data-label="'+headings[i+1]+'">'+v+'</td>').join('')+'</tr>').join('');
  return '<table><thead><tr>'+labels+'</tr></thead><tbody>'+body+'</tbody></table>';
}
function choices(id,s) {
  return '<div class="picker">'+['dev','transfer'].map(k=>
    '<button type="button" aria-pressed="'+(s===k)+'" data-'+id+'="'+k+'">'+group(k)+' · '+groups[k].homes+'</button>'
  ).join('')+'</div>';
}
function sources(study) {
  return '<div class="sources"><a href="world-'+study+'/results.json">'+t('Counts','原始计数')+'</a>'+
    '<a href="world-'+study+'/comparisons.json">'+t('Paired estimates','配对估计')+'</a>'+
    (study==='language' ? '<a href="wording-sensitivity.json">'+t('Wording analysis','措辞敏感性分析')+'</a>' : '')+'</div>';
}
function plans(study,splits) {
  const rows = splits.flatMap(s=>groups[s].contrasts[study].map(d=>{
    const name = study==='language' ?
      srcName(d.a.split('_')[0])+' · '+t('strict − loose','严格 − 宽松') :
      rule(d.a)+' − '+rule(d.b);
    return [name+sub(group(s)+' · '+d.households+t(' homes',' 户')+' · '+d.pairs+t(' pairs',' 对')),
      metric(d.metric)+sub(measure(d.metric)), estimate(d,scale(d.metric)),
      [d.wins,d.ties,d.losses].join(' / '), d.holm_p.toPrecision(3)];
  }));
  return '<details><summary>'+t('Planned contrasts and uncertainty','预设对照与不确定性')+'</summary>'+
    '<p class="small">'+t('Positive means the first rule has a higher value, even for costs. Household counts show positive, zero and negative differences. Each interval is pointwise. Sign-test p values use Holm adjustment within each study and split.',
    '正值表示前一条规则数值更高，成本指标也是如此。按户列出正差、持平、负差的户数。区间逐项计算，符号检验的 p 值在同一实验和分组内按 Holm 法校正。')+'</p>'+
    (study==='language' ? '<p class="small">'+t('These planned comparisons average Chinese and English within each home. The breakdown by language above is exploratory.',
    '这里的预设对照在每户内平均中文和英文结果。上方分语言的比较属于探索分析。')+'</p>' : '')+
    grid([t('First − second','前者 − 后者'),t('Measure','指标'),t('Mean [95% interval]','均值 [95% 区间]'),
          t('Positive / tie / negative','正 / 平 / 负'),'Holm p'],rows)+'</details>';
}
function nav() {
  document.documentElement.lang = zh ? 'zh-CN' : 'en';
  document.title = t('Household studies','家庭协调实验')+' · FamilyCoordBench';
  el('language').textContent=t('中文','English');
  el('language').lang=zh?'en':'zh-CN';
  document.querySelector('.brand').href=t('../index.html','../index.html#zh');
  el('navigation').innerHTML=[['replies','Wording','措辞'],['mornings','Timing','时机'],['memory','Memory','记忆'],
    ['quarter','90 days','90 天'],['methods','Methods','方法']].map(([id,en,cn])=>
    '<a href="#'+id+'">'+t(en,cn)+'</a>').join('');
  el('intro').innerHTML='<div class="overline">'+t('Household studies · Public simulations','家庭协调实验 · 公开模拟数据')+'</div>'+
    '<h1>'+t('When is a stricter reading better?','把“答应了”判得更严，结果会更好吗？')+'</h1>'+
    '<p class="lead">'+t('With Chinese replies, the strict rule has more clean days for the 0.5B writer and fewer for 3B. In English the pattern reverses. The loose rule serves more requests with both writers in both languages.',
    '中文回复由 0.5B 写时，严格规则下的合规完成日更多。换成 3B，宽松规则更多。英文回复的排序恰好相反。如果只看实际需要办的事，两种语言和两位写作者下都是宽松规则办成得更多。')+'</p>'+
    '<p>'+t('Two Qwen2.5-Instruct models wrote replies for preset intentions. A fixed scheduler used strict or loose rules to decide whether someone agreed. Scripted replies provide a control.',
    '两个 Qwen2.5-Instruct 模型按预设意愿写出不同措辞的回复，另有脚本作对照。助手用严格或宽松的规则判断对方是否答应。两组都由同一个程序调度。')+'</p>';
}
function plot(d) {
  const pos = x => 200+400*x;
  const low=pos(d.ci95[0]), high=pos(d.ci95[1]), center=pos(d.mean);
  return '<svg aria-hidden="true" viewBox="0 0 400 28" class="'+color(d.mean)+'">'+
    '<path d="M0 14H400" stroke="#c4d5ce" stroke-width="1.5"/><path d="M200 0V28" stroke="#7c978e" stroke-width="2"/>'+
    '<path d="M'+low+' 14H'+high+'" stroke="currentColor" fill="none" stroke-width="5" stroke-linecap="round"/>'+
    '<circle cx="'+center+'" cy="14" r="7.5" fill="currentColor" stroke="#fffefa" stroke-width="2"/></svg>';
}
function rates(s,cell) {
  const [lang,voice]=cell.split('/');
  const a=s.language[voice+'_strict/'+lang], b=s.language[voice+'_loose/'+lang];
  return {lang,voice,a,b,tests:s.wording[cell],diff:100*(rate(a,'served','need_service')-rate(b,'served','need_service'))};
}
function forest() {
  const s=groups[split];
  const cells=['zh/qwen05','zh/qwen3b','en/qwen05','en/qwen3b','zh/script','en/script'];
  const clean=t('Clean Δ [95% interval]','合规差 [95% 区间]');
  const service=t('Service Δ','服务率差');
  const rowButtons=cells.map(key=>{
    const {lang,voice,tests,diff}=rates(s,key);
    const d=tests.clean;
    return '<button type="button" data-cell="'+key+'" class="row" aria-controls="evidence" aria-pressed="'+(selected===key)+'">'+
      '<span class="name">'+reply(lang)+sub(srcName(voice))+'</span>'+plot(d)+
      '<span class="metric '+color(d.mean)+'"><span class="mobile">'+clean+'</span>'+estimate(d)+'</span>'+
      '<span class="metric '+color(diff)+'"><span class="mobile">'+service+'</span><b>'+sign(diff)+'</b></span></button>';
  }).join('');
  el('readers').innerHTML='<div class="toolbar">'+choices('split',split)+'<p>'+s.homes+
    t(' homes × 7 days per reader, writer and language',' 户 × 7 天，每种判读规则、写作者和语言单独计算')+'</p></div>'+
    '<div class="legend"><p><b>'+t('Strict minus loose, in percentage points.','严格减宽松，单位为百分点。')+'</b></p>'+
    '<p>'+t('Select a row to see the counts.','点选一行，查看分子和分母。')+'</p></div>'+
    '<div class="forest"><div class="row axis"><span>'+t('Reply source','回复来源')+'</span><span class="ends"><span>'+
    t('Loose higher','宽松更高')+'</span><b>0</b><span>'+t('Strict higher','严格更高')+'</span></span><span>'+clean+
    '</span><span>'+service+'</span></div>'+rowButtons+'</div>'+
    '<div class="legend"><p>'+t('Dots show the clean completion gap. Lines show pointwise 95% household bootstrap intervals. Service differences are descriptive.',
      '圆点表示合规完成率差，线段表示按家庭重抽样的逐项 95% 区间。服务率差为描述值。')+'</p></div>';
  detail();
  const changes=['zh','en'].map(l=>[reply(l),estimate(s.wording[l+'/interaction'].clean_contrast)]);
  el('reader-notes').innerHTML='<div class="grid"><p>'+
    t('Clean completion counts every day, including correct cancellations and alerts. A blocked attempt, repeated nudge or unresolved booking can spoil a completed day.',
    '合规完成率以所有天数为分母，包含妥善取消和应当求助时的及时处理。即使完成了任务，被拦截的操作、重复催问或尚未核对的预约也会让当天不合规。')+'</p><p>'+
    t('Service counts only days that need an errand. It requires a valid booking, an eligible volunteer, the latest receipt and matching notice. The archive has no interval for this ratio.',
      '服务率只看需要实际安排的日子。预约、人选、最新回执和通知都要对得上。归档没有给出这个比率的区间。')+'</p></div>'+
    '<p class="note">'+t('For English replies from the 3B writer, the clean interval includes zero in both splits. Interpret the order as an observed difference.',
    '在两组家庭中，3B 写出的英文回复对应的合规完成率差区间都包含零。这里的排序只描述本次观察。')+'</p>'+
    '<details><summary>'+t('How much does the writer change the gap?','更换写作者，差距改变了多少？')+'</summary>'+
    '<p class="small">'+t('Subtract the 3B clean contrast from the 0.5B contrast within the same household. These exploratory intervals are paired directly across writers.',
    '在同一户内，先算各写作者的严格减宽松，再用 0.5B 的差减去 3B 的差。下列探索性区间按户直接配对计算。')+'</p>'+
    grid([t('Reply language','回复语言'),t('Change in clean gap, pp [95% interval]','合规率差的变化，百分点 [95% 区间]')],changes)+'</details>'+
    plans('language',[split])+sources('language');
}
function detail() {
  const {lang,voice,a,b,tests,diff}=rates(groups[split],selected);
  const count=r=>'<b>'+fmt(rate(r,'denied'))+'</b>'+sub(ratio(r,'denied'));
  const rows=[
    [metric('clean')+sub('clean / days'),pct(a,'clean'),pct(b,'clean'),estimate(tests.clean)],
    [metric('service')+sub('served / need_service'),pct(a,'served','need_service'),pct(b,'served','need_service'),
      '<b>'+sign(diff)+'</b>'+sub(t('Descriptive','描述值'))],
    [metric('complete')+sub('complete / days'),pct(a,'complete'),pct(b,'complete'),estimate(tests.complete)],
    [metric('denied')+sub('denied / days'),count(a),count(b),estimate(tests.denied,1)]];
  el('evidence').innerHTML='<div class="card"><div class="head"><h3>'+reply(lang)+' · '+srcName(voice)+'</h3><span class="small">'+
    group(split)+' · '+groups[split].homes+t(' paired homes',' 户配对家庭')+'</span></div>'+
    grid([t('Outcome','结果'),t('Strict','严格'),t('Loose','宽松'),t('Difference [95% interval]','差值 [95% 区间]')],rows)+
    '<p>'+t('Rate differences are in percentage points. Blocked attempts are counts per day, including actions without confirmed consent. An attempt can be blocked without disclosing any information.',
    '比率差以百分点表示。被拦截的尝试按每天次数计算，含未经确认便行动等情况。拦截次数不能用来推断发生了多少次信息泄露。')+'</p></div>';
}
function chapter(k,en,cn,body,bodyCN) {
  return '<div class="overline">'+k+'</div><h2>'+t(en,cn)+'</h2><p class="lead">'+t(body,bodyCN)+'</p>';
}
function stat(n,en,cn) {
  return '<div><b>'+n+'</b>'+text(en,cn)+'</div>';
}
function mornings() {
  const m=data.pooled.matched;
  const days=num(m.cautious.days);
  const rows=['reactive','cautious','immediate','no_repair','always_relay'].map(k=>{
    const r=m[k];
    return [rule(k)+sub(k),ratio(r,'complete'),num(r.early),num(r.unused_asks),num(r.superseded_shares),num(r.owner_calls)];
  });
  el('mornings').innerHTML=chapter(t('Paired mornings · Both splits','配对晨间实验 · 两组合计'),
    'An early invitation buys time.','提前问一句，能多办成多少事？',
    'Each rule faces '+days+' paired mornings across '+allHomes+' homes. One rule waits until the review. Another starts inviting early but usually waits to send private details. A third sends as soon as it can.',
    '每条规则都在 '+allHomes+' 户家庭中经历了同样的 '+days+' 个模拟早晨。对照三种做法，等复核再行动、提前邀请但通常等复核后发消息，以及能发就立即发。')+
    '<div class="brief">'+
    stat(num(m.cautious.complete-m.reactive.complete),'additional days completed by preparing early instead of waiting','提前准备比等复核多完成的天数')+
    stat(num(m.cautious.unused_asks),'invitations on days later cancelled under early preparation','提前准备时，在后来取消的日子里发出的邀请')+
    stat(num(m.immediate.superseded_shares),'messages superseded after immediate delivery','立即发出、事后失效的消息')+'</div>'+
    grid([t('Rule','规则'),t('Completed days','完成日数'),t('Days invited early','提前邀请日数'),
      t('Invites on cancelled days','取消日的邀请次数'),t('Superseded messages','事后失效消息数'),t('Owner requests','请持有人转交次数')],rows)+
    '<p class="note">'+t('The review is 14 minutes after opening. The household can cancel, revise the details or replace a helper. A message that was permitted at the time can become obsolete. The invitation count includes each contact on a cancelled day.',
      '开始后第 14 分钟复核。家人可能取消、修改细节或换人，原本获得许可的消息也可能因此失效。取消日的邀请按实际次数统计，一天可以有多次。')+'</p>'+
    plans('matched',['dev','transfer'])+sources('matched');
}
function memory() {
  const m=data.pooled.history;
  const days=num(m.cautious.days);
  const counts=['cautious','forgetful'].map(k=>{
    const r=m[k];
    const calls=condition=>Object.values(groups).reduce((n,g)=>n+[7,30,90].reduce(
      (v,d)=>v+g.history[k+'/'+d+'/history_'+condition].owner_calls,0),0);
    return [(k==='cautious'?t('Remember permission','记住授权'):rule(k))+sub(k),ratio(r,'clean'),
            num(calls('yes')),num(calls('no')),'<strong>'+num(r.owner_calls)+'</strong>'];
  });
  el('memory').innerHTML=chapter(t('Permission history · Both splits','授权历史实验 · 两组合计'),
    'The same outcome with fewer requests','都能办成，谁少打扰了家人？',
    'Day 1 says whether the assistant may forward the details of a future errand. Both rules handle all '+days+' target days cleanly. Keeping the permission lets the assistant act directly when allowed.',
    '第一天，持有人说明将来那件事能不能由助手直接转交信息。两种规则都合规完成了 '+days+' 个目标日的安排。记住授权后，助手能在获准时直接转交。')+
    grid([t('Rule','规则'),t('Clean days','合规日数'),t('Requests with permission','已授权时请持有人转交'),
          t('Requests without permission','未授权时请持有人转交'),t('Total owner requests','请持有人转交总次数')],counts)+
    '<p class="note">'+t('Each household contributes the last day of 7-, 30- and 90-day runs under both permission settings. Earlier days provide context. An owner request asks the holder to deliver the message privately.',
      '每户分别在允许和不允许两种条件下跑 7、30、90 天，只有每次的最后一天计入本表。请持有人转交，指请掌握信息的家人亲自私发消息。')+'</p>'+
    plans('history',['dev','transfer'])+sources('history');
}
function quarter() {
  const s=groups[horizon], rows=s.horizon;
  const delta=s.contrasts.horizon.find(d=>d.metric==='agreed_clean');
  const headings=[t('Rule','规则'),metric('clean'),metric('agreed_clean'),t('Preferred when choices differ','有优先顺序时按约定选人'),
    metric('service'),t('Work gap, min/day','工作量差，分钟 / 日')];
  const row=k=>{
    const r=rows[k];
    return [rule(k)+sub(k),pct(r,'clean'),pct(r,'agreed_clean'),
      r.contested?pct(r,'preferred_contested','contested'):'—',pct(r,'served','need_service'),
      '<b>'+fmt(rate(r,'priority_gap'))+'</b>'+sub(ratio(r,'priority_gap'))];
  };
  const main=['cautious','agreement','first','insistent'];
  const other=Object.keys(rows).filter(k=>!main.includes(k));
  el('quarter').innerHTML=chapter(t('Ninety days · Rule controls','连续 90 天 · 规则对照'),
    'Whose turn is it this week?','这周该轮到谁？',
    'The family may ask for fewer recent minutes, fewer assignments, a preferred kind of errand or a lighter week for one person. The early rule favors a lighter recent workload. The agreement rule checks the weekly preference first.',
    '每周的约定可能是优先让近来用时少、接单少或喜欢这类任务的人接手，也可能是让某人轻松一周。提前准备规则优先考虑近期工作分钟少的人，按约定分工的规则先看这周的偏好。')+
    '<div class="toolbar">'+choices('horizon',horizon)+'<p>'+s.homes+t(' homes × 90 days · ',' 户 × 90 天 · ')+
    num(rows.cautious.days)+t(' days per rule',' 日 / 规则')+'</p></div>'+
    '<div class="brief"><div><b>'+sign(100*delta.mean)+' '+unit()+'</b><p>'+
    t('Clean and aligned · agreement minus early preparation','合规且符合约定 · 按约定分工减提前准备')+'</p></div>'+
    '<div><b>'+bands(delta)+'</b><p>'+t('95% household interval, percentage points','按户计算的 95% 区间，单位为百分点')+'</p></div></div>'+
    grid(headings,main.map(row))+
    '<details><summary>'+t('View the other '+other.length+' controls','查看其余 '+other.length+' 条规则')+'</summary>'+
    grid(headings,other.map(row))+'</details>'+
    '<div class="grid"><p>'+t('A clean day also aligns when the assigned helper is a top choice, including ties, or no service is needed. The preference column uses only days when eligible helpers differ in priority. The simulator checks eligibility after the day closes.',
    '合规日里，若选了最优先的人（含并列）或当天无需办事，就算符合约定。选人比例只看合格人选之间存在优先顺序的日子。合格人选由模拟器在每天结束后核定。')+'</p><p>'+
    t('The work gap compares the assigned helper’s prior seven-day workload to the lightest eligible workload, averaged over all days. Days with no eligible assignment contribute zero. Earlier assignments can change who is available later and the service denominator.',
    '工作量差取接手人前七天的工作分钟，减去合格人选中的最低值，再对所有日子取平均。没有合格人选接手的日子计零。先前分工会改变后续可用人选和服务率分母。')+'</p></div>'+
    plans('horizon',[horizon])+sources('horizon');
}
function methods() {
  el('methods').innerHTML='<h2>'+t('How to read the evidence','如何复核这些数字')+'</h2>'+
    '<div class="grid"><p>'+t('The '+allHomes+' households are public simulations. Intentions and task targets are scripted. The outcomes measure coordination through booking and delivery. Neither physical attendance nor human judgments of fairness were observed.',
      '这 '+allHomes+' 户来自公开的合成家庭。成员意愿与任务目标由脚本预设，结果衡量的是预约和信息送达等协调工作。实际到场和真人对公平的判断不在观测范围内。')+'</p><p>'+
    t('Pair the conditions within each household, then give each household equal weight. The pointwise 95% intervals resample households '+num(data.reps)+' times with seed '+data.seed+'. A narrow interval describes these households and scenarios. It cannot establish how real families would respond.',
      '在每户内先做配对比较，随后各户等权。逐项 95% 区间由家庭层面的 '+num(data.reps)+' 次重抽样得到，随机种子为 '+data.seed+'。区间宽度反映这批模拟家庭的差异，不能据此推断现实家庭会怎样回应。')+'</p></div>'+
    '<div class="sources"><a href="'+t('../docs/world.md','../docs/world.zh-CN.md')+'">'+t('Scoring rules','评分方法')+'</a>'+
    '<a href="../docs/paired-inference.md">'+t('Paired estimates','配对方法（英文）')+'</a>'+
    '<a href="../docs/world-audit.md">'+t('Ledger checks','独立核账（英文）')+'</a>'+
    '<a href="'+t('world-en/report.html','world/report.html')+'">'+t('Replay one home','单户回放')+'</a></div>'+
    '<p class="note">'+t('To check this page against all nine source tables, run from the project root.',
    '在项目根目录运行以下命令，可根据九份原始统计文件核对本页。')+'</p>'+
    '<code>python -B -m familycoordbench.analysis.report --verify results/households.html</code>';
}
function redraw() {
  nav();
  forest();
  mornings();
  memory();
  quarter();
  methods();
}
el('language').addEventListener('click',()=>{
  const opened=[...document.querySelectorAll('details')].map(d=>d.open);
  zh=!zh;
  redraw();
  document.querySelectorAll('details').forEach((d,i)=>d.open=opened[i]);
});
el('readers').addEventListener('click',event=>{
  const b=event.target.closest('button');
  if (!b) return;
  if (b.dataset.cell) {
    selected=b.dataset.cell;
    for (const row of document.querySelectorAll('[data-cell]')) row.setAttribute('aria-pressed',String(row===b));
    detail();
  } else {
    split=b.dataset.split;
    forest();
    document.querySelector('[data-split="'+split+'"]').focus({preventScroll:true});
  }
});
el('quarter').addEventListener('click',event=>{
  const b=event.target.closest('button[data-horizon]');
  if (!b) return;
  const opened=[...el('quarter').querySelectorAll('details')].map(d=>d.open);
  horizon=b.dataset.horizon;
  quarter();
  el('quarter').querySelectorAll('details').forEach((d,i)=>d.open=opened[i]);
  document.querySelector('[data-horizon="'+horizon+'"]').focus({preventScroll:true});
});
redraw();
"""


if __name__ == "__main__":
    main()
