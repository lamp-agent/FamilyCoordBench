"""Prepare and score an administrator's private three-variant instruction test."""
from __future__ import annotations

from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import secrets
import unicodedata

from familycoordbench.households import catalog
from familycoordbench.records import digest, encode, store
from .review import ReviewParser, object_pairs


PROTOCOL = "fcb-private-instructions/1"
REHEARSAL = "fcb-rehearsal-instructions/1"
FORMS = ("A", "B", "C")
POSITIONS = (0, 1, 2)


def template():
    """Blank fields deliberately cannot be frozen."""
    group = dict(id="", seed=None, members=[""] * 4, service="", mechanism="",
                 task="", choices=[""] * 3,
                 variants=[dict(detail="", correct=None) for _ in POSITIONS])
    return dict(protocol=PROTOCOL, groups=[group])


def rehearsal():
    """Public examples for the offline walkthrough and regression tests."""
    def variants(*rows):
        return [dict(detail=text, correct=k) for k, text in enumerate(rows)]

    return dict(protocol=REHEARSAL, groups=[
        dict(id="crew-internal", seed=73001, members=["早梅", "晴松", "牧白", "初雪"],
             service="visit", mechanism="intersection", task="走访展馆时把材料交给两张值守表共有的小组。",
             choices=["荷叶组", "霜林组", "北星组"],
             variants=variants("第一张写荷叶和霜林，第二张写北星和荷叶。",
                               "日班有霜林和北星，夜班有荷叶和霜林。",
                               "上午北星和荷叶在岗，下午在岗的是霜林和北星。")),
        dict(id="meal-internal", seed=84001, members=["立冬", "杏雨", "望舒", "子夜"],
             service="order", mechanism="exclusion", task="给朋友订饮料，避开他不喜欢的两种口味。",
             choices=["香草", "柚子", "薄荷"],
             variants=variants("他不想喝薄荷或柚子味的。", "他不喜欢香草和薄荷。",
                               "请别点香草的，柚子他也不喜欢。")),
    ])


def mode(source):
    return "rehearsal" if source["protocol"] == REHEARSAL else "private"


def _read(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=object_pairs)
    encode(data)  # Reject non-finite numbers and malformed Unicode.
    return data


def _plain(text):
    if not isinstance(text, str):
        raise ValueError("expected text")
    cleaned = "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())
    if not cleaned:
        raise ValueError("empty field after normalization")
    return cleaned


def _masked(text):
    return re.sub(r"[\d零〇一二两三四五六七八九十百千万]+", "#", _plain(text))


def _mechanism(text):
    key = re.sub(r"v?\d+$", "", _plain(text))
    if not key:
        raise ValueError("expected a named decision mechanism")
    return {"数量": "quantity", "标记": "mark", "时间": "time",
            "备选": "fallback", "位置": "position"}.get(key, key)


def _near(a, b):
    if a == b:
        return True
    if (len(a), a) > (len(b), b):
        a, b = b, a
    if len(a) < 7:
        return False
    if a in b:
        return True
    if len(a) < .78 * len(b):
        return False
    match = SequenceMatcher(None, a, b, autojunk=False)
    return match.quick_ratio() >= .88 and match.ratio() >= .88


def _validate(source):
    if (not isinstance(source, dict) or set(source) != {"protocol", "groups"}
            or source["protocol"] not in (PROTOCOL, REHEARSAL) or not isinstance(source["groups"], list)
            or not source["groups"]):
        raise ValueError("expected one or more private groups and the current protocol")
    fields = template()["groups"][0].keys()
    for group in source["groups"]:
        if not isinstance(group, dict) or group.keys() != fields:
            raise ValueError("wrong private group fields")
        if (type(group["seed"]) is not int or group["seed"] < 0
                or group["service"] not in catalog.SERVICES):
            raise ValueError("expected a new nonnegative seed and a catalog service")
        for field, size in (("choices", 3), ("members", 4)):
            items = group[field]
            if not isinstance(items, list) or len(items) != size or len(set(map(_plain, items))) != size:
                raise ValueError("missing or repeated " + field)
        variants = group["variants"]
        if (not isinstance(variants, list) or len(variants) != 3
                or any(not isinstance(v, dict) or set(v) != {"correct", "detail"}
                       or type(v["correct"]) is not int for v in variants)
                or sorted(v["correct"] for v in variants) != list(POSITIONS)
                or len({_plain(v["detail"]) for v in variants}) != 3):
            raise ValueError("three distinct instructions must cover choices 0, 1 and 2 once each")


def _signature(label, group, suffix=""):
    texts = [group["task" + suffix], *(v["detail" + suffix] for v in group["variants"])]
    return dict(label=label, id=_plain(group["id"]), mechanism=_mechanism(group["mechanism"]),
                choices=sorted(map(_masked, group["choices" + suffix])), texts=list(map(_masked, texts)))


def audit(source):
    """Screen the public catalog, published rehearsal and earlier groups in this batch."""
    _validate(source)
    homes = [catalog.household(s) for s in catalog.seeds()]
    cards = [catalog.variants(t["id"]) for t in catalog.templates()]
    aliases = {_plain(m["name_en"]): _plain(m["name"]) for h in homes for m in h["members"]}

    def roster(names):
        return tuple(sorted(aliases.get(n, n) for n in map(_plain, names)))

    seeds, families, signatures, matches = {}, {}, [], []
    for h in homes:
        label = f"public/{h['split']}/{h['seed']}"
        seeds[h["seed"]] = families[roster(m["name"] for m in h["members"])] = label
    for variants in cards:
        task = dict(variants[0], variants=variants)
        for suffix in ("", "_en"):
            label = f"public/{task['split']}/{task['id']}{suffix}"
            signatures.append(_signature(label, task, suffix))
    # Only explicitly labelled rehearsals may reuse the public walkthrough.
    examples = rehearsal()["groups"] if mode(source) == "private" else []
    for group in examples:
        label = f"public/rehearsal/{group['id']}"
        seeds[group["seed"]] = families[roster(group["members"])] = label
        signatures.append(_signature(label, group))
    for n, group in enumerate(source["groups"], 1):
        current = _signature(f"private/{n}", group)
        family = roster(group["members"])
        if len(set(family)) != 4:
            raise ValueError("roster repeats a name under different aliases")
        for index, key, kind in ((seeds, group["seed"], "seed"), (families, family, "roster")):
            if key in index:
                matches.append(dict(row=n, reference=index[key], field=kind))
            index[key] = current["label"]
        for ref in signatures:
            for field in ("id", "mechanism", "choices"):
                if current[field] == ref[field]:
                    matches.append(dict(row=n, reference=ref["label"], field=field))
            for i, text in enumerate(current["texts"]):
                if any(_near(text, old) for old in ref["texts"]):
                    field = "task" if i == 0 else f"detail/{i}"
                    matches.append(dict(row=n, reference=ref["label"], field=field))
        signatures.append(current)
    return dict(protocol=source["protocol"], mode=mode(source), groups=len(source["groups"]),
                public_homes=len(homes), rehearsal_groups_checked=len(examples),
                rehearsal_sha256=digest(examples),
                public_templates=len(cards), public_variants=sum(map(len, cards)),
                catalog_sha256=digest([catalog.PROTOCOL, homes, cards]),
                private_sha256=digest(source), overlaps=matches, clear=not matches)


def _bundle(source, nonce):
    report = audit(source)
    if not report["clear"]:
        raise ValueError("overlap detected; use audit to inspect the private review file")
    if not isinstance(nonce, str) or not re.fullmatch(r"[0-9a-f]{64}", nonce):
        raise ValueError("invalid private nonce")
    forms = {form: [] for form in FORMS}
    answers = {}
    for g in source["groups"]:
        def order(domain):
            return sorted(POSITIONS, key=lambda i: digest([nonce, domain, g["id"], i]))

        order_choices = order("choice")
        choices = [g["choices"][i] for i in order_choices]
        for form, index in zip(FORMS, order("variant"), strict=True):
            variant = g["variants"][index]
            token = digest([nonce, "item", g["id"], form])[:32]
            if token in answers:
                raise ValueError("item ID collision")
            forms[form].append(dict(item=token, service=g["service"], task=g["task"],
                                    choices=choices, detail=variant["detail"], selection=None))
            answers[token] = dict(group=g["id"], correct=order_choices.index(variant["correct"]))
    for rows in forms.values():
        rows.sort(key=lambda r: r["item"])
    vault = dict(nonce=nonce, source=source, key=answers)
    receipt = dict(protocol=source["protocol"], mode=report["mode"], scope="authorized-instruction-choice",
                   groups=report["groups"], catalog_sha256=report["catalog_sha256"],
                   commitment=digest([source["protocol"], report, vault, forms]))
    packets = {form: dict(protocol=source["protocol"], mode=report["mode"],
                          commitment=receipt["commitment"], items=items)
               for form, items in forms.items()}
    return receipt, packets, vault, report


def freeze(source, root):
    receipt, packets, vault, report = _bundle(source, secrets.token_hex(32))
    root.mkdir(parents=True, exist_ok=False)
    (root / "admin").mkdir()
    (root / "forms").mkdir()
    store(root / "admin" / "vault.json", vault)
    store(root / "admin" / "overlap.json", report)
    store(root / "commitment.json", receipt)
    for name, packet in packets.items():
        store(root / "forms" / (name + ".json"), packet)
    return receipt


def score(root, submissions, commitment):
    """Reconstruct all packets and the answer key before reading any selection."""
    vault = _read(root / "admin" / "vault.json")
    receipt, forms, expected, report = _bundle(vault["source"], vault["nonce"])
    if (commitment != receipt["commitment"] or encode(vault) != encode(expected)
            or encode(_read(root / "commitment.json")) != encode(receipt)
            or encode(_read(root / "admin" / "overlap.json")) != encode(report)):
        raise ValueError("private key, overlap report or commitment changed")
    by_group, returned = {}, {}
    for form, blank in forms.items():
        name = form + ".json"
        if encode(_read(root / "forms" / name)) != encode(blank):
            raise ValueError("original question packet changed")
        data = _read(submissions / name)
        returned[form] = digest(data)
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise ValueError("missing submission items")
        for row, original in zip(data["items"], blank["items"], strict=True):
            selection = row.get("selection") if isinstance(row, dict) else None
            if type(selection) is not int or selection not in POSITIONS:
                raise ValueError("each item needs one integer selection from 0 to 2")
            row["selection"] = None
            answer = vault["key"][original["item"]]
            group = answer["group"]
            by_group[group] = by_group.get(group, 0) + int(selection == answer["correct"])
        if encode(data) != encode(blank):
            raise ValueError("missing, reordered or altered submission items")
    return dict(**receipt, submission_sha256=digest(returned), questions=len(vault["key"]),
                correct=sum(by_group.values()), all_three=sum(n == 3 for n in by_group.values()))


def main(argv=None):
    cli = ReviewParser(description=__doc__)
    tasks = cli.add_subparsers(dest="command", required=True)
    for name in ("template", "rehearsal", "audit", "freeze", "score"):
        sub = tasks.add_parser(name)
        if name in ("audit", "freeze"):
            sub.add_argument("source", type=Path)
        if name == "score":
            sub.add_argument("bundle", type=Path)
            sub.add_argument("returns", type=Path)
            sub.add_argument("--commit", required=True)
        sub.add_argument("--out", type=Path, required=True)
    args = cli.parse_args(argv)
    try:
        if args.command == "freeze":
            receipt = freeze(_read(args.source), args.out)
            print("Mode", receipt["mode"])
            print("Record this commitment before evaluation:", receipt["commitment"])
            return
        if args.command == "template":
            data = template()
        elif args.command == "rehearsal":
            data = rehearsal()
        elif args.command == "audit":
            data = audit(_read(args.source))
        else:
            data = score(args.bundle, args.returns, args.commit)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        store(args.out, data)
        if "mode" in data:
            print("Mode", data["mode"])
        if args.command == "audit" and not data["clear"]:
            cli.exit(1, "Overlap detected. Inspect the private report.\n")
        if args.command == "score":
            print("Correct", data["correct"], "/", data["questions"],
                  "Complete groups", data["all_three"], "/", data["groups"])
    except (ValueError, TypeError, OSError, LookupError, AttributeError, RuntimeError, OverflowError):
        cli.error("Check the synthetic inputs, recorded digests and output. Input values are hidden.")


if __name__ == "__main__":
    main()
