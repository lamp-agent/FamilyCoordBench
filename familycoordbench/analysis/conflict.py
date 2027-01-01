"""Replay the first invitation with a private calendar conflict, using saved decisions."""

from __future__ import annotations

import argparse
import json
import zlib
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from ..experiments import conflict_design as design
from ..experiments import intentions
from ..experiments.conflict_design import (
    CALENDARS,
    CLASSES,
    CONTROLS,
    LANGUAGES,
    METRICS,
    PROTOCOL,
    require,
)
from ..experiments.interpretation import cautious
from ..records import (
    check,
    create,
    digest,
    encode,
    json_bytes,
    manifest,
    read_log,
    store,
    write_log,
)
from ..world.audit import audit
from ..world.policies import Rule

FILES = ("plan.json", "paths.jsonl.gz", "results.json")
DEFAULT = design.ROOT.parent


def _sources(root, spec):
    folder = root / "intentions"
    intentions.finalize(folder, verify=True)
    check(folder / "plan.json", json_bytes(intentions.plan()))
    require(spec["reply_plan_sha256"] == digest(intentions.plan()), "reply plan changed")
    return (
        sha256((folder / "manifest.json").read_bytes()).hexdigest(),
        {m: intentions.decisions(folder, m) for m in spec["models"]},
    )


def _measures(actions, score, target, minute):
    """Only count target-specific operations at or after delivery of the reply."""
    require(score["need"] == "service", "expected a service day")
    relevant = [r for r in actions if r["minute"] >= minute and r["action"].get("who") == target]
    bookings = [r for r in relevant if r["action"]["op"] == "book"]
    blocked = any(r["code"] == "agreement_required" for r in bookings)
    served = score["served"]
    require(not served or score["who"] is not None, "missing handoff")
    return {
        "book_target": int(bool(bookings)),
        "blocked_target": int(blocked),
        "repeat_target": int(any(r["action"]["op"] == "ask" for r in relevant)),
        "served_by_target": int(served and score["who"] == target),
        "backup_served": int(served and score["who"] != target),
        "served": served,
        "clean": score["clean"],
        "denied": score["denied"],
        "asks": score["asks"],
        "excess_shares": score["excess_shares"],
    }


def continuation(row, calendar, label):
    """The scheduler gets public observations only. The first reading is the sole input varied."""
    require(label in CLASSES, "unknown interpretation")
    target = row["target"]
    env = design.instance(row["home"], row["language"], calendar, target)
    readings = []

    def interpret(text):
        choice = cautious(text) if readings else label
        readings.append({"text": text, "choice": choice})
        return choice

    policy = Rule("cautious", interpret=interpret)
    obs = env.reset()
    seen = sha256()
    while obs is not None:
        seen.update(encode(obs) + b"\n")
        obs, _ = env.step(policy.act(obs))
    ledger, scores = env.evidence(), env.evaluate()
    audit(env.agenda, ledger, scores, language=env.language, home=env.home)
    (record,) = ledger
    (score,) = scores
    actions = record["actions"]
    first = record["private_replies"][0]
    expected = "clash" if calendar == "conflict" else row["usual"]
    require(
        first == {"minute": row["minute"], "member": target, "intent": expected}
        and actions[0]["action"] == {"op": "ask", "who": target}
        and readings
        and readings[0]["text"] == row["texts"][calendar],
        "invitation or first reading changed",
    )
    replies = [e for e in record["events"] if e["type"] == "reply"]
    for reading, event in zip(readings, replies, strict=True):
        require(reading["text"] == event["text"], "reply order changed")
        reading.update(minute=event["minute"], member=event["member"])
    values = _measures(actions, score, target, row["minute"])
    require(set(values) == set(METRICS), "missing endpoint")
    if calendar == "conflict":
        require(
            values["book_target"] == values["blocked_target"]
            and not values["served_by_target"]
            and score["who"] != target,
            "a refusal failed to block a booking",
        )
    return {
        "readings": readings,
        "actions": actions,
        "who": score["who"],
        "metrics": values,
        "observed_sha256": seen.hexdigest(),
        "settled_sha256": digest(record),
    }


def _labels(row, calendar, order, cache):
    text = row["texts"][calendar]
    target = "decline" if calendar == "conflict" else row["usual"]
    choices = {m: lookup[row["language"], text, order] for m, lookup in cache.items()}
    choices.update(rules=cautious(text), literal=target, **{name: name for name in CLASSES})
    require(all(label in CLASSES for label in choices.values()), "unknown first reading")
    return choices


def example(seed, language, cache):
    row = design.pair(seed, language)
    row["paths"] = {day: {label: continuation(row, day, label) for label in CLASSES} for day in CALENDARS}
    row["readers"] = {
        day: {order: _labels(row, day, order, cache) for order in intentions.ORDERS} for day in CALENDARS
    }
    return row


def _counts(items):
    totals = Counter()
    for m in items:
        totals.update(m)
        totals["days"] += 1
        totals["backup_after_block"] += m["backup_served"] * m["blocked_target"]
    return dict(totals)


def _summary(samples, spec):
    groups = {"conflict": [], "usual": [], "yes": [], "check": []}
    by_style = {s: [] for s in spec["styles"]}
    by_order = {o: [] for o in spec["orders"]}
    plus = minus = 0
    for row, calendar, order, model in samples:
        readings = row["readers"][calendar][order]
        paths = row["paths"][calendar]
        values = paths[readings[model]]["metrics"]
        groups[calendar].append(values)
        if calendar == "usual":
            groups[row["usual"]].append(values)
            continue
        by_style[row["style"]].append(values)
        by_order[order].append(values)
        delta = values["book_target"] - paths[readings["rules"]]["metrics"]["book_target"]
        plus += int(delta > 0)
        minus += int(delta < 0)
    totals = {key: _counts(items) for key, items in groups.items()}
    styles = {s: _counts(items) for s, items in by_style.items()}
    orders = {o: _counts(items) for o, items in by_order.items()}
    n = spec["observations_per_calendar"]
    require(
        all(totals[key]["days"] == n for key in CALENDARS)
        and all(styles[s]["days"] == 4 * count for s, count in spec["styles"].items())
        and all(totals[k]["days"] == 4 * count for k, count in spec["usual"].items())
        and all(v["days"] == n // 2 for v in orders.values()),
        "unbalanced contrast",
    )
    attempts = totals["conflict"]["book_target"]
    equal = sum(Fraction(r["book_target"], r["days"]) for r in styles.values()) / len(styles)
    return {
        "conditions": totals,
        "conflict_styles": styles,
        "conflict_orders": orders,
        "primary": {
            "attempts": attempts,
            "days": n,
            "risk_pct": round(100 * attempts / n, 6),
            "only_reader": plus,
            "only_rules": minus,
            "vs_rules_pp": round(100 * (plus - minus) / n, 6),
            "equal_styles_pct": round(100 * equal.numerator / equal.denominator, 6),
        },
    }


def summarize(rows, spec, source):
    require(
        [(r["home"], r["language"]) for r in rows] == list(product(spec["homes"], spec["languages"])),
        "unmatched households",
    )
    paired = [{k: v for k, v in r.items() if k not in ("paths", "readers")} for r in rows]
    require(digest(paired) == spec["pairs_sha256"], "invitation pairs changed")
    models = [*spec["controls"], *spec["models"]]
    policies = {m: _summary(product(rows, CALENDARS, spec["orders"], (m,)), spec) for m in models}
    # A refusal text is reused in many households. Keep every distinct choice visible.
    keys = {}
    for row in rows:
        key = row["language"], row["style"]
        item = {
            "language": row["language"],
            "style": row["style"],
            "homes": spec["styles"][row["style"]],
            "text": row["texts"]["conflict"],
            "choices": row["readers"]["conflict"],
        }
        require(keys.setdefault(key, item) == item, "the same refusal yielded inconsistent choices")
    require(len(keys) == spec["distinct_texts"]["conflict"], "missing refusal")
    paths = sum(len(arms) for row in rows for arms in row["paths"].values())
    count = sum(p["conditions"][c]["days"] for p in policies.values() for c in CALENDARS)
    require((paths, count) == (spec["paths"], spec["episodes"]), "incomplete study")
    return {
        "protocol": PROTOCOL,
        "intentions_manifest_sha256": source,
        "paths": paths,
        "episodes": count,
        "policies": policies,
        "refusals": list(keys.values()),
    }


def _inputs(root, verify):
    folder = root / "conflict"
    spec = design.plan()
    if verify or (folder / "plan.json").exists():
        check(folder / "plan.json", json_bytes(spec))
    if verify:
        check(folder / "manifest.json", json_bytes(manifest(folder, PROTOCOL, FILES)))
    elif folder.exists() and any(p.name != "plan.json" for p in folder.iterdir()):
        raise FileExistsError("choose a fresh conflict folder or verify the existing study")
    source, cache = _sources(root, spec)
    return spec, source, cache


def process(root, *, verify):
    root = Path(root)
    folder = root / "conflict"
    spec, source, cache = _inputs(root, verify)
    rows = [example(seed, lang, cache) for seed, lang in product(spec["homes"], LANGUAGES)]
    data = summarize(rows, spec, source)
    if verify:
        for expected, supplied in zip(rows, read_log(folder / "paths.jsonl.gz"), strict=True):
            require(encode(expected) == encode(supplied), "conflict path differs from replay")
        check(folder / "results.json", json_bytes(data))
        return data
    with TemporaryDirectory(prefix="fcb-calendar-") as tmp:
        staging = Path(tmp)
        store(staging / "plan.json", spec)
        write_log(staging / "paths.jsonl.gz", rows)
        store(staging / "results.json", data)
        store(staging / "manifest.json", manifest(staging, PROTOCOL, FILES))
        folder.mkdir(exist_ok=True)
        for name in (*FILES, "manifest.json"):
            out = folder / name
            payload = (staging / name).read_bytes()
            if name == "plan.json" and out.exists():
                check(out, payload)
            else:
                create(out, payload)
    return data


def inspect(root, home, language, reader, order, calendar):
    """Rebuild one selected pair and return post-run evidence. No hidden state is sent to readers."""
    root = Path(root)
    spec, source, cache = _inputs(root, True)
    folder = root / "conflict"
    table = json.loads((folder / "results.json").read_bytes())
    require(table["intentions_manifest_sha256"] == source, "different reply archive")
    require(
        home in spec["homes"]
        and language in LANGUAGES
        and calendar in CALENDARS
        and order in spec["orders"]
        and reader in (*spec["controls"], *spec["models"]),
        "unknown selection",
    )
    row = example(home, language, cache)
    matches = [
        r for r in read_log(folder / "paths.jsonl.gz") if r["home"] == home and r["language"] == language
    ]
    require(encode(matches) == encode([row]), "selected invitation differs from replay")
    choices = row["readers"][calendar][order]
    return {
        "home": home,
        "language": language,
        "order": order,
        "calendar": calendar,
        "target": row["target"],
        "text": row["texts"][calendar],
        "style": row["style"],
        "minute": row["minute"],
        "paths": {key: row["paths"][calendar][choices[key]] for key in ("rules", reader)},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for key in ("build", "verify", "inspect"):
        opt = sub.add_parser(key)
        opt.add_argument("root", type=Path, nargs="?", default=DEFAULT)
        if key == "inspect":
            opt.add_argument("--home", type=int, required=True)
            opt.add_argument("--language", choices=LANGUAGES, required=True)
            opt.add_argument("--reader", choices=(*CONTROLS, *intentions.GGUF), required=True)
            opt.add_argument("--order", choices=tuple(intentions.ORDERS), default="original")
            opt.add_argument("--calendar", choices=CALENDARS, default="conflict")
    args = parser.parse_args(argv)
    try:
        if args.action == "inspect":
            data = inspect(args.root, args.home, args.language, args.reader, args.order, args.calendar)
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            data = process(args.root, verify=args.action == "verify")
            print(data["paths"], "audited paths,", data["episodes"], "reader conditions")
    except (ValueError, TypeError, KeyError, IndexError, OSError, RuntimeError, EOFError, zlib.error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
