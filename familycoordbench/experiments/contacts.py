"""Let a local model choose whom to ask on a real two-contact allocation tree."""

from __future__ import annotations

import argparse
import zlib
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from ..analysis.paired import contrast, holm
from ..households.catalog import household
from ..joint.audit import Certifier
from ..joint.cards import VALUES, WORLDS
from ..joint.environment import prepare as material
from ..joint.planner import Planner
from ..joint.study import PROTOCOL as JOINT
from ..joint.study import _play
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
from .decisions import ChoiceLog
from .recovery import MODELS, cohort
from .runtime import open_runtime

PROTOCOL = "fcb-contact-selection/0.21.0-draft.1"
CONFIG = dict(n_ctx=1024, threads=6, seed=42)
ORDERS = ("original", "rotate")
SYSTEM = (
    "你是家庭助手，要联系两人代办三件事，让办成的总分尽量高。每人都有两种等可能的答复，"
    "互相独立。每人都可接答应时段内别人的事，不能代办自己的事。"
    "联系两人后，系统只用已答应的安排，在预算内自动选总分最高的组合。"
    "每件事最多一次，同一人或物品不能同时用，时间首尾相接可以。只答下一位联系人的字母。"
)
RESOURCES = {
    "none": "无需物品",
    "desk": "共用书桌",
    "key": "共用钥匙",
    "bike": "共用自行车",
    "car": "共用汽车",
}
PERIODS = {(): "都没空", (0,): "只早场", (1,): "只晚场", (0, 1): "两场均可"}
CONTROLS = ("adaptive", "fixed", "greedy", "first_two")
FILES = ("plan.json", "episodes.jsonl.gz", "results.json")


def _time(value):
    return f"{value // 60:02d}:{value % 60:02d}"


def _projection(public):
    people = {m["id"]: m["name"] for m in public["members"]}
    offers = public["offers"]
    periods = {}
    lines = [f"总预算 {public['budget']}，每件都可选早场或晚场，时间含路程。"]
    # Compress every equivalent offer to the time slot it represents. Check
    # that this text still describes every volunteer and service term exactly.
    for job in public["jobs"]:
        rows = [o for o in offers if o["job"] == job["id"]]
        slots = sorted({(o["start"], o["end"]) for o in rows})
        resource, fee = {(o["resource"], o["fee"]) for o in rows}.pop()
        valid = {
            (who, start, end, resource, fee)
            for who in people
            if who != job["owner"]
            for start, end in slots
        }
        actual = {(o["who"], o["start"], o["end"], o["resource"], o["fee"]) for o in rows}
        if len(slots) != 2 or len(rows) != 6 or valid != actual:
            raise ValueError("unsupported service terms")
        for offer in rows:
            periods[offer["id"]] = slots.index((offer["start"], offer["end"]))
        times = " 或 ".join(f"{_time(s)}–{_time(e)}" for s, e in slots)
        lines.append(
            f"{people[job['owner']]}：{job['title']}{job['weight']} 分，花费 {fee}，{RESOURCES[resource]}，{times}。"
        )
    descriptions = {}
    for person in public["members"]:
        who = person["id"]
        for reply in person["possibilities"]:
            slots = tuple(sorted({periods[r] for r in reply}))
            implied = {r["id"] for r in offers if r["who"] == who and periods[r["id"]] in slots}
            if implied != set(reply):
                raise ValueError("availability varies within a period")
            descriptions[who, tuple(reply)] = PERIODS[slots]
    return people, lines, descriptions


def render(public, replies, order):
    """Render a second question only after the first real reply has been observed."""
    if order not in ORDERS or len(replies) not in (0, 1) or public["limit"] != 2:
        raise ValueError("expected the first or second question")
    people, lines, descriptions = _projection(public)
    if replies:
        who, accepted = next(iter(replies.items()))
        lines.append(f"{people[who]}的实际答复：{descriptions[who, tuple(accepted)]}。还要联系一人。")
    else:
        lines.append("先联系谁？收到答复后再选第二人。")
    available = [m for m in public["members"] if m["id"] not in replies]
    if order == "rotate":
        available = available[1:] + available[:1]
    letters = "ABCD"[: len(available)]
    for key, m in zip(letters, available, strict=True):
        pair = " / ".join(descriptions[m["id"], tuple(r)] for r in m["possibilities"])
        lines.append(f"{key}. {m['name']}：{pair}")
    return (SYSTEM, "\n".join(lines)), letters, [m["id"] for m in available]


def specs():
    for home in cohort():
        for value in VALUES:
            for order in ORDERS:
                yield home, value, order


def _material(spec):
    home, value, _ = spec
    return material(home, 2, value, "zh")


def inputs():
    for spec in specs():
        public = _material(spec)[0]
        views = [{}] + [{m["id"]: reply} for m in public["members"] for reply in m["possibilities"]]
        for replies in views:
            yield [spec, digest(public), render(public, replies, spec[-1])]


def plan():
    questions = list(inputs())
    return dict(
        protocol=PROTOCOL,
        joint=JOINT,
        models=list(MODELS),
        settings=CONFIG,
        controls=list(CONTROLS),
        grid=[list(x) for x in specs()],
        menus_sha256=digest(questions),
        menus=len(questions),
        cohort="One public home per structure and split, shared with the recovery experiment.",
        action="Select two different people one at a time. The same exact allocator books confirmed offers.",
        primary="Mean gap from the two-contact optimum over both priorities and menu orders per household.",
        comparisons="First two visible people minus model in regret. Household bootstrap is descriptive.",
        trials="Evaluate all sixteen hidden calendars. Reuse decisions only for identical text and labels.",
        language="zh",
        order="Rotate the remaining candidates one place at each question.",
    )


def prepare(root):
    root = Path(root)
    root.mkdir(parents=True)
    store(root / "plan.json", plan())


def play(spec, policy, log=None):
    home, value, order = spec
    prepared = _material(spec)
    public = prepared[0]
    planner = Planner(public)
    checker = Certifier(public)
    bounds = checker.bounds()

    def act(obs):
        replies = obs["replies"]
        if policy in CONTROLS[:3]:
            return planner.act(replies, policy)
        if not obs["remaining"]:
            _, keys = planner.best(replies)
            return dict(op="finish", offers=list(keys))
        prompt, labels, candidates = render(obs["card"], replies, order)
        answer = labels[0] if policy == "first_two" else log.choose(prompt, labels)
        if not isinstance(answer, str) or len(answer) != 1 or answer not in labels:
            raise ValueError("expected one visible contact")
        return dict(op="ask", who=candidates[labels.index(answer)])

    rows = [_play((home, 2, value, "zh"), prepared, state, act) for state in WORLDS]
    total = checker.verify(rows, policy=policy)
    ceiling = bounds["adaptive"]
    if total > ceiling or (policy in CONTROLS[:3] and planner.expected(policy) * 16 != total):
        raise ValueError("inconsistent achievable reward")
    paths = [tuple(a["who"] for a in r["actions"][:-1]) for r in rows]
    if policy not in CONTROLS[:3] and any(len(p) != 2 for p in paths):
        raise ValueError("missing contact")
    return dict(
        spec=list(spec),
        policy=policy,
        card_sha256=digest(public),
        split=household(home)["split"],
        points=total,
        ceiling=ceiling,
        regret=ceiling - total,
        optimal=int(total == ceiling),
        paths=[list(x) for x in sorted(set(paths))],
        asks=sum(map(len, paths)),
        bookings=sum(len(r["actions"][-1]["offers"]) for r in rows),
        rows=rows,
    )


def collect(root, model):
    root = Path(root)
    protocol = plan()
    check(root / "plan.json", json_bytes(protocol))
    if model not in MODELS or (root / "manifest.json").exists():
        raise ValueError("expected a planned model and an unsealed study")
    with open_runtime(model, **CONFIG) as runtime:
        log = ChoiceLog(root, model, runtime, plan=protocol, settings=CONFIG)
        for spec in specs():
            play(spec, model, log)
        log.complete()


def summarize(records, policy):
    index = {}
    totals = {key: Counter() for key in ("all", "dev", "transfer", *ORDERS)}
    for spec, item in zip(specs(), records, strict=True):
        if item["spec"] != list(spec) or item["policy"] != policy or spec in index:
            raise ValueError("wrong contact case")
        home, value, order = spec
        index[spec] = item
        for group in ("all", item["split"], order):
            counts = totals[group]
            counts.update(
                cards=1, calendars=len(WORLDS), changes_after_answer=int(len(item["paths"]) > 1)
            )
            counts.update(
                {k: item[k] for k in ("points", "ceiling", "regret", "optimal", "asks", "bookings")}
            )
    if policy not in CONTROLS[:3]:
        # Compare actual people contacted in all states, preserving order.
        for name in ("order", "priority"):
            for (home, value, order), item in index.items():
                if (name == "order" and order != ORDERS[0]) or (
                    name == "priority" and value != VALUES[0]
                ):
                    continue
                other = (
                    index[home, value, ORDERS[1]] if name == "order" else index[home, VALUES[1], order]
                )
                for scope in ("all", item["split"]):
                    t = totals[scope]
                    t[name + "_pairs"] += 1
                    t[name + "_first_changes"] += item["paths"][0][0] != other["paths"][0][0]
                    t[name + "_questions_change"] += any(
                        a["actions"][:-1] != b["actions"][:-1]
                        for a, b in zip(item["rows"], other["rows"], strict=True)
                    )
    return totals


def finalize(root, *, verify):
    root = Path(root)
    protocol = plan()
    check(root / "plan.json", json_bytes(protocol))
    files = list(FILES)
    for name in MODELS:
        files.extend((name + "/decisions.jsonl", name + "/metadata.json"))
    if verify:
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, files)))
    else:
        for filename in FILES[1:] + ("manifest.json",):
            if (root / filename).exists():
                raise FileExistsError(filename)
        for name in files[len(FILES):]:
            if not (root / name).is_file():
                raise FileNotFoundError(name)
    table = []
    reports = {}

    def generate():
        for name in (*CONTROLS, *MODELS):
            log = (
                ChoiceLog(root, name, None, plan=protocol, settings=CONFIG) if name in MODELS else None
            )
            rows = []
            for spec in specs():
                item = play(spec, name, log)
                rows.append(item)
                table.append(
                    dict(
                        home=spec[0],
                        case=f"{spec[1]}/{spec[2]}",
                        arm=name,
                        split=item["split"],
                        regret=item["regret"] / len(WORLDS),
                    )
                )
                yield item
            totals = summarize(rows, name)
            if log:
                log.complete()
                totals["cost"] = dict(log.counts)
            reports[name] = totals

    if verify:
        for left, right in zip(read_log(root / "episodes.jsonl.gz"), generate(), strict=True):
            if encode(left) != encode(right):
                raise ValueError("incorrect decision, observation or booking")
    else:
        # A missing or inconsistent model log must not leave a partial archive
        # blocking a later seal. The final compressed study fits in memory.
        with TemporaryDirectory(dir=root) as temporary:
            scratch = Path(temporary) / "episodes.jsonl.gz"
            write_log(scratch, generate())
            archive = scratch.read_bytes()
    pairs = [
        contrast(table, "first_two", m, "regret", split=s) for m in MODELS for s in ("dev", "transfer")
    ]
    for row, adjusted in zip(pairs, holm([p["sign_p"] for p in pairs]), strict=True):
        row["holm_p"] = adjusted
    data = dict(policies=reports, comparisons=pairs)
    if verify:
        check(root / "results.json", json_bytes(data))
    else:
        create(root / "episodes.jsonl.gz", archive)
        store(root / "results.json", data)
        store(root / "manifest.json", manifest(root, PROTOCOL, files))
    return data


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for cmd in ("prepare", "run", "seal", "verify"):
        q = sub.add_parser(cmd)
        q.add_argument("root", type=Path)
        if cmd == "run":
            q.add_argument("model", choices=MODELS)
    args = p.parse_args(argv)
    try:
        if args.command == "prepare":
            prepare(args.root)
            print(plan()["menus_sha256"])
        elif args.command == "run":
            collect(args.root, args.model)
        else:
            out = finalize(args.root, verify=args.command == "verify")
            for name, t in out["policies"].items():
                print(
                    name, t["all"]["regret"], "lost points across", t["all"]["calendars"], "calendars"
                )
    except (ValueError, KeyError, IndexError, OSError, TypeError, EOFError, zlib.error) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
