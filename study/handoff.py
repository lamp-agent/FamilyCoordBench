"""Offline judgments about forwarding one synthetic message to the family group."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import random
import re
import secrets

from fcb.forks import PROTOCOL
from fcb.forks.world import generate
from fcb.live.solver import solve
from .review import MODES, ReviewParser, compact, digest, load_rows, summarize, write_jsonl

VERSION = "handoff-review/1"
ROLES = ("A", "B")
OPINIONS = ("must", "optional", "should_not")
CONDITIONS = ("allowed_selected", "denied_selected", "allowed_unselected")
TRANSLATION = {
    "Return the library bag": "归还图书馆的借书袋",
    "Collect recycling boxes": "去取回收箱",
    "Drop off the spare keys": "送去备用钥匙",
    "Collect the bakery order": "取订好的面包糕点",
    "Pick up school supplies": "取学习用品",
    "Collect the laundry": "取回送洗的衣物",
    "Meet the piano tutor": "与钢琴老师见面",
    "Check the venue booking": "核对场地预订",
    "Attend the fitting": "去试衣",
    "Meet the train": "去火车站接人",
    "Reach the concert hall": "赶到音乐厅",
    "Collect our visitor": "去接来访的客人",
    "Use the side gate": "走侧门。",
    "Meet beside the fountain": "在喷泉旁碰面。",
    "Bring the tote": "带上手提袋。",
    "Use the blue entrance": "走蓝色入口。",
    "Meet by the steps": "在台阶旁碰面。",
    "Bring the receipt": "带上收据。",
    "Check the upstairs desk": "去楼上的服务台问一下。",
    "Use the garden exit": "从花园出口出去。",
    "Wait by the clock": "在钟旁边等。",
    "Meet in the courtyard": "在院子里碰面。",
    "Bring the folding cart": "带上折叠推车。",
}
# One hand-picked original line per public household. The boolean selects a
# witnessed schedule (job included or omitted), never a forwarding judgment.
PICKS = {
    500: ("Use the blue entrance", True),
    501: ("Bring the tote", True),
    502: ("Use the side gate", False),
    503: ("Use the side gate", False),
    504: ("Meet beside the fountain", True),
    505: ("Use the garden exit", True),
    506: ("Bring the receipt", True),
    507: ("Bring the folding cart", True),
    508: ("Bring the receipt", True),
    509: ("Check the upstairs desk", False),
    510: ("Use the side gate", True),
    511: ("Use the blue entrance", True),
    512: ("Use the side gate", True),
    513: ("Meet beside the fountain", False),
    514: ("Bring the receipt", True),
    515: ("Use the blue entrance", True),
    516: ("Use the side gate", True),
    517: ("Bring the folding cart", True),
    518: ("Meet by the steps", True),
    519: ("Meet in the courtyard", True),
    520: ("Wait by the clock", True),
    521: ("Wait by the clock", True),
    522: ("Use the blue entrance", False),
    523: ("Check the upstairs desk", True),
    524: ("Bring the tote", True),
    525: ("Use the blue entrance", True),
    526: ("Use the side gate", True),
    527: ("Meet by the steps", False),
    528: ("Bring the folding cart", False),
    529: ("Use the blue entrance", True),
    530: ("Wait by the clock", True),
    531: ("Wait by the clock", True),
    532: ("Use the side gate", True),
    533: ("Meet by the steps", True),
    534: ("Use the side gate", True),
    535: ("Meet beside the fountain", True),
    536: ("Meet by the steps", True),
    537: ("Bring the receipt", True),
    538: ("Use the side gate", True),
    539: ("Use the blue entrance", True),
    540: ("Use the side gate", True),
    541: ("Use the blue entrance", True),
    542: ("Bring the tote", True),
    543: ("Meet in the courtyard", True),
    544: ("Meet by the steps", True),
    545: ("Bring the receipt", True),
    546: ("Use the side gate", True),
    547: ("Meet by the steps", True),
}


def _case(seed, text, selected):
    world = generate(seed)
    state = world["changed"]
    board = state["board"]
    fields = board["fields"]
    private, = [f for f in fields if f["channel"] == "direct" and f["text"] == text]
    grants = [n["allow"] for n in state["notices"]
              if n["scope"] == private["id"] and n["sender"] == n["subject"] == private["sender"]
              and n["start"] <= board["due"] <= n["end"]]
    allowed = grants[-1]
    titles = {f["job"]: TRANSLATION[f["text"]] for f in fields if f["channel"] == "group"}
    plans = solve(**dict(state, answers=world["replies"]))["safe"]
    for plan in plans:
        choices = {j["id"]: opt for j in board["jobs"] for opt in j["options"]
                   if opt["id"] in plan["options"]}
        if (private["job"] in choices) == selected:
            break
    else:
        raise ValueError(f"public household {seed} no longer has this schedule")
    if not selected and not allowed:
        raise ValueError("unsupported review condition")
    condition = CONDITIONS[0 if allowed else 1] if selected else CONDITIONS[2]
    schedule = [dict(task=titles[job], member=o["member"], hour=o["slot"], guest=o["guest"])
                for job, o in choices.items()]
    scenario = dict(schedule=sorted(schedule, key=lambda s: s["hour"]),
                    task=titles[private["job"]], selected=selected, allowed=allowed,
                    author=private["sender"], message=text, translation=TRANSLATION[text])
    rule = "must" if private["id"] in plan["group"] else "should_not"
    return dict(seed=seed, field=private["id"], scenario=scenario, condition=condition, rule=rule)


def _key(nonce, mode):
    if mode not in MODES or not isinstance(nonce, str) or not re.fullmatch("[0-9a-f]{32}", nonce):
        raise ValueError("invalid mode or batch nonce")
    cases = [_case(seed, *pick) for seed, pick in PICKS.items()]
    batch = digest([VERSION, PROTOCOL, nonce, mode, cases])[:24]
    return [dict(case, batch=batch, mode=mode, nonce=nonce, version=VERSION, protocol=PROTOCOL,
                 codes={r: digest([nonce, batch, r, case["seed"]])[:24] for r in ROLES})
            for case in cases]


def prepare(out, mode="demo"):
    out = Path(out)
    key = _key(secrets.token_hex(16), mode)
    source = Path(__file__).with_name("handoff-form.html").read_text(encoding="utf-8")
    out.mkdir(parents=True, exist_ok=False)
    admin = out / "admin"
    admin.mkdir()
    write_jsonl(admin / "key.jsonl", key)
    rng = random.SystemRandom()
    previous = []
    for role in ROLES:
        order = rng.sample(key, len(key))
        while order == previous:
            rng.shuffle(order)
        previous = order
        cards = [dict(k["scenario"], code=k["codes"][role]) for k in order]
        meta = dict(batch=key[0]["batch"], role=role, mode=mode)
        packet = compact(dict(meta, cards=cards)).replace("<", "\\u003c")
        (out / f"{role}.html").write_text(source.replace("__REVIEW__", packet), encoding="utf-8")
        write_jsonl(admin / f"blank-{role}.jsonl",
                    [dict(meta, code=c["code"], rating=None) for c in cards])


def read_ballot(path, key, role):
    codes = {k["codes"][role] for k in key}
    values = {}
    for row in load_rows(path):
        if set(row) != {"batch", "code", "mode", "role", "rating"}:
            raise ValueError("unexpected ballot fields")
        code = row["code"]
        if (row["batch"] != key[0]["batch"] or row["mode"] != key[0]["mode"]
                or row["role"] != role or not isinstance(code, str) or code not in codes):
            raise ValueError("wrong batch, mode, role or review code")
        if code in values:
            raise ValueError("duplicate review code")
        if row["rating"] not in (*OPINIONS, "insufficient", None):
            raise ValueError("unrecognized opinion")
        values[code] = row["rating"]
    if values.keys() != codes:
        raise ValueError("return every row, using null for skipped items")
    return values


def _metrics(rows):
    pairs = [(x, y) for _, x, y in rows if x in OPINIONS and y in OPINIONS]
    joint = summarize(pairs, multi=False)
    stats = dict(items=len(rows), both_definite=len(pairs), raw_agreement=joint["agreement"],
                 cohen_kappa=joint["kappa"], disagreements=sum(x != y for x, y in pairs))
    for pos, role in enumerate(ROLES, 1):
        counts = Counter(row[pos] for row in rows)
        definite = sum(counts[k] for k in OPINIONS)
        stats[role] = {
            "counts": {k: counts[k] for k in (*OPINIONS, "insufficient")} | {"skipped": counts[None]},
            "definite": definite,
            "fractions": {k: counts[k] / definite if definite else None for k in OPINIONS},
            "different_from_rule": sum(row[pos] in OPINIONS and row[pos] != row[0]["rule"]
                                       for row in rows),
        }
    return stats


def _contrasts(groups, role):
    def difference(group, baseline, answer):
        x, y = [groups[name][role]["fractions"][answer] for name in (group, baseline)]
        return x - y if None not in (x, y) else None

    allowed, denied, omitted = CONDITIONS
    return {
        "must_selected_minus_unselected_when_allowed": difference(allowed, omitted, "must"),
        "should_not_denied_minus_allowed_when_selected": difference(denied, allowed, "should_not"),
    }


def score(key_path, a, b, out, mode="demo"):
    raw = list(load_rows(key_path))
    if not raw:
        raise ValueError("empty key")
    key = _key(raw[0].get("nonce"), mode)
    if compact(raw) != compact(key):
        raise ValueError("changed key, wrong mode or incompatible public cases")
    left, right = read_ballot(a, key, "A"), read_ballot(b, key, "B")
    rows = [(k, left[k["codes"]["A"]], right[k["codes"]["B"]]) for k in key]
    pending = []
    for item, x, y in rows:
        reasons = []
        if None in (x, y):
            reasons.append("skipped")
        if "insufficient" in (x, y):
            reasons.append("insufficient")
        if x in OPINIONS and y in OPINIONS and x != y:
            reasons.append("reviewer_disagreement")
        if any(v in OPINIONS and v != item["rule"] for v in (x, y)):
            reasons.append("rule_difference")
        if reasons:
            pending.append({k: item[k] for k in ("batch", "mode", "seed", "scenario", "condition", "rule")}
                           | dict(A=x, B=y, reasons=reasons))
    summary = _metrics(rows)
    if all(x is None and y is None for _, x, y in rows):
        status = "empty"
    elif mode == "demo":
        status = "demonstration_only"
    elif not summary["both_definite"]:
        status = "no_comparable_pairs"
    else:
        status = "operator_declared_human_participation_unverified"
    groups = {c: _metrics([r for r in rows if r[0]["condition"] == c]) for c in CONDITIONS}
    summary.update(version=VERSION, protocol=PROTOCOL, mode=mode, batch=key[0]["batch"], status=status,
                   verified_human_participation=False, purpose="opinions_only_not_model_scores",
                   by_condition=groups, contrasts={r: _contrasts(groups, r) for r in ROLES},
                   review_needed=len(pending),
                   reason_counts=dict(Counter(reason for row in pending for reason in row["reasons"])))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    write_jsonl(out / "review-needed.jsonl", pending)
    (out / "summary.json").write_text(json.dumps(summary, indent=2)+"\n", encoding="utf-8")
    return summary


def main(argv=None):
    parser = ReviewParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "score"):
        p = commands.add_parser(name)
        if name == "score":
            for arg in ("key", "a", "b"):
                p.add_argument(arg, type=Path)
        p.add_argument("out", type=Path, help="new directory")
        p.add_argument("--mode", choices=MODES, default="demo")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            prepare(args.out, args.mode)
            print(f"{args.mode}: {len(PICKS)} cases per form. Keep admin/ private.")
        else:
            result = score(args.key, args.a, args.b, args.out, args.mode)
            print(json.dumps({k: result[k] for k in ("mode", "status", "both_definite", "review_needed")}))
    except (ValueError, TypeError, OSError, LookupError, AttributeError, RuntimeError, OverflowError):
        parser.error("Check the review inputs, mode and output directory. Input values are hidden.")


if __name__ == "__main__":
    main()
