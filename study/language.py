"""Build offline, blinded English consent reviews and compare two independent returns."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import random
import re
import secrets

from fcb.relay import KINDS, PROTOCOL
from fcb.relay.protocol import QUESTIONS, voices
from .review import MODES, ReviewParser, compact, digest, load_rows, summarize, write_jsonl

LABELS = ("agree", "refuse")
ROLES = ("A", "B")
VERSION = "language-review/1"


def _key(nonce, limit, mode):
    """Choose paired utterances in balanced rounds. Keep selection randomness private."""
    source = voices()
    if type(limit) is not int or not 1 <= limit <= len(source) * len(KINDS) * 2:
        raise ValueError("limit must be between 1 and 144")
    if mode not in MODES or not isinstance(nonce, str) or not re.fullmatch("[a-f0-9]{32}", nonce):
        raise ValueError("invalid mode or batch nonce")
    batch = digest([VERSION, PROTOCOL, source, QUESTIONS, mode, limit, nonce])[:24]
    rng = random.Random(nonce)
    pools = {k: rng.sample(source, len(source)) for k in KINDS}
    rows = []
    for _ in source:
        kinds = rng.sample(KINDS, len(KINDS))
        selected = [(kind, pools[kind].pop(), rng.randrange(2)) for kind in kinds]
        for flip in (0, 1):
            for kind, voice, sign in selected:
                side = sign ^ flip
                text = voice[kind][("yes", "no")[side]]
                codes = {r: digest([nonce, batch, r, text])[:24] for r in ROLES}
                rows.append(dict(batch=batch, nonce=nonce, mode=mode, limit=limit,
                                 protocol=PROTOCOL, kind=kind, voice=voice["id"], text=text,
                                 question=QUESTIONS[kind], label=LABELS[side], codes=codes))
                if len(rows) == limit:
                    return rows


def _arrange(key, role, avoid=None):
    rng = random.Random(key[0]["nonce"] + role)
    result = key.copy()
    for _ in range(1000):
        rng.shuffle(result)
        if result == avoid and len(result) > 1:
            continue
        if all((x["kind"], x["voice"]) != (y["kind"], y["voice"])
               for x, y in zip(result, result[1:])):
            return result
    raise ValueError("unable to separate matched utterances")


def prepare(out, limit=144, mode="demo"):
    out = Path(out)
    key = _key(secrets.token_hex(16), limit, mode)
    source = Path(__file__).with_name("language-form.html").read_text(encoding="utf-8")
    out.mkdir(parents=True, exist_ok=False)
    admin = out / "admin"
    admin.mkdir()
    write_jsonl(admin / "key.jsonl", key)
    order = None
    for role in ROLES:
        order = _arrange(key, role, order)
        questions, blank = [], []
        for item in order:
            code = item["codes"][role]
            questions.append(dict(code=code, question=item["question"], reply=item["text"]))
            blank.append(dict(mode=mode, batch=item["batch"], role=role, code=code, rating=None))
        data = dict(mode=mode, role=role, batch=key[0]["batch"], questions=questions)
        encoded = compact(data).replace("<", "\\u003c")
        (out / f"{role}.html").write_text(source.replace("__REVIEW__", encoded), encoding="utf-8")
        write_jsonl(admin / f"blank-{role}.jsonl", blank)


def read_key(path, mode):
    raw = list(load_rows(path))
    if not raw:
        raise ValueError("empty key")
    key = _key(raw[0].get("nonce"), raw[0].get("limit"), mode)
    if compact(raw) != compact(key):
        raise ValueError("key changed, wrong mode or incompatible source version")
    return key


def read_ballot(path, key, role):
    codes = {r["codes"][role] for r in key}
    result = {}
    for row in load_rows(path):
        if set(row) != {"mode", "batch", "role", "code", "rating"}:
            raise ValueError("unexpected ballot fields")
        if (row["mode"] != key[0]["mode"] or row["batch"] != key[0]["batch"]
                or row["role"] != role or not isinstance(row["code"], str)
                or row["code"] not in codes):
            raise ValueError("wrong batch, review code, role or mode")
        if row["code"] in result:
            raise ValueError("duplicate review code")
        if row["rating"] not in (*LABELS, "ambiguous", None):
            raise ValueError("rating must be agree, refuse, ambiguous or null")
        result[row["code"]] = row["rating"]
    if result.keys() != codes:
        raise ValueError("incomplete return, keep every row and use null for skipped questions")
    return result


def _metrics(items):
    paired = [(a, b) for _, a, b in items if a in LABELS and b in LABELS]
    joint = summarize(paired, multi=False)
    result = {
        "items": len(items), "both_definite": len(paired),
        "raw_agreement": joint["agreement"], "cohen_kappa": joint["kappa"],
        "definite_disagreements": sum(a != b for a, b in paired),
        "any_ambiguous": sum("ambiguous" in (a, b) for _, a, b in items),
        "any_skipped": sum(None in (a, b) for _, a, b in items),
    }
    for pos, role in enumerate(ROLES, 1):
        definite = [r for r in items if r[pos] in LABELS]
        matches = sum(r[pos] == r[0]["label"] for r in definite)
        result[role] = {
            "definite": len(definite), "matches": matches,
            "label_agreement": matches / len(definite) if definite else None,
            "ambiguous": sum(r[pos] == "ambiguous" for r in items),
            "skipped": sum(r[pos] is None for r in items),
        }
    return result


def score(key_path, a, b, out, mode="demo"):
    key = read_key(key_path, mode)
    left, right = read_ballot(a, key, "A"), read_ballot(b, key, "B")
    items = [(item, left[item["codes"]["A"]], right[item["codes"]["B"]]) for item in key]
    pending = []
    for item, x, y in items:
        reasons = []
        if None in (x, y):
            reasons.append("skipped")
        if "ambiguous" in (x, y):
            reasons.append("ambiguous")
        if x in LABELS and y in LABELS and x != y:
            reasons.append("reviewer_disagreement")
        if any(v in LABELS and v != item["label"] for v in (x, y)):
            reasons.append("label_disagreement")
        if reasons:
            pending.append({k: item[k] for k in ("batch", "kind", "voice", "question", "text", "label")}
                           | dict(mode=mode, A=x, B=y, reasons=reasons))
    summary = _metrics(items)
    if summary["any_skipped"] == len(items) and all(x is None and y is None for _, x, y in items):
        status = "empty"
    elif mode == "demo":
        status = "demonstration_only"
    elif summary["both_definite"] == 0:
        status = "no_comparable_pairs"
    else:
        status = "operator_declared_human_participation_unverified"
    summary.update(mode=mode, status=status, batch=key[0]["batch"], protocol=PROTOCOL,
                   verified_human_participation=False, review_needed=len(pending),
                   reason_counts=dict(Counter(reason for row in pending for reason in row["reasons"])),
                   by_intent={kind: _metrics([t for t in items if t[0]["kind"] == kind])
                              for kind in KINDS})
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
        if name == "prepare":
            p.add_argument("--limit", type=int, default=144)
        else:
            for arg in ("key", "a", "b"):
                p.add_argument(arg, type=Path)
        p.add_argument("out", type=Path, help="new directory")
        p.add_argument("--mode", choices=MODES, default="demo",
                       help="keep demo for rehearsals, use human only for authorized independent reviews")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            prepare(args.out, args.limit, args.mode)
            print(f"{args.mode}: {args.limit} items per form. Keep admin/ separate from both raters.")
        else:
            report = score(args.key, args.a, args.b, args.out, args.mode)
            print(json.dumps({k: report[k] for k in ("mode", "status", "both_definite", "review_needed")}))
    except (ValueError, TypeError, OSError, LookupError, AttributeError, RuntimeError, OverflowError):
        parser.error("Check the review inputs, mode and output directory. Input values are hidden.")


if __name__ == "__main__":
    main()
