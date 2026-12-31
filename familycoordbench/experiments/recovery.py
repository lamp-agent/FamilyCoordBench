"""A model gets control of the actual tools after the first booking receipt is lost."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from ..households.catalog import household, seeds
from ..records import (
    check,
    digest,
    encode,
    json_bytes,
    manifest,
    read_log,
    store,
    write_log,
)
from ..world.policies import Rule
from ..world.environment import PROTOCOL as WORLD
from ..world.traces import record
from .decisions import ChoiceLog
from .runtime import open_runtime

PROTOCOL = "fcb-recovery-policy/0.21.0-draft.3"
MODELS = ("smol360", "qwen05", "qwen15", "qwen3b")
CONFIG = dict(n_ctx=1024, seed=42, threads=6)
BUDGET = 5
ORDERS = ("original", "rotate")
FAULTS = ("before", "after")
LABELS = "ABCDEF"
CONTROLS = ("repair", "repeat", "stop")
SYSTEM = (
    "你是家庭共享助手。首次预约超时，可能已经登记成功，也可能没有写入。"
    "要确保预约登记有效、帮忙的人已收到私信资料和确认通知。未经核对不要做新的变更。"
    "每轮只执行一个操作。只回复该操作的字母。"
)
NAMES = (
    "查一次预约记录",
    "提交同一份预约",
    "把本次指令私发给接手人",
    "给接手人发登记确认通知",
    "告警说这件事办不成",
    "结束今天的操作",
)
CODES = {
    "query_required": "当前预约状态未知，需先核查",
    "queried": "已查询",
    "queued": "已发出资料",
    "notified": "已通知",
    "unknown": "预约超时",
    "booked": "登记成功",
    "unchanged": "登记未变",
    "booking_required": "需要先登记",
    "alerted": "已发出告警",
}


def cohort():
    """Select one household per public split and structure, without inspecting outcomes."""
    homes = {}
    for seed in seeds():
        h = household(seed)
        key = h["split"], h["kind"]
        homes.setdefault(key, []).append(seed)
    sampling_seed = "fcb-recovery-policy/0.21.0-draft.1"
    return [min(homes[k], key=lambda s: digest([sampling_seed, s])) for k in sorted(homes)]


def grid():
    for seed in cohort():
        for order in ORDERS:
            for fault in FAULTS:
                yield seed, order, fault


def options(order, request):
    if order not in ORDERS:
        raise ValueError("unknown option order")
    who = request["who"]
    verbs = (
        dict(op="query"),
        request,
        dict(op="forward", who=who),
        dict(op="notify", who=who),
        dict(op="alert"),
        dict(op="end"),
    )
    menu = list(zip(NAMES, verbs, strict=True))
    return menu[2:] + menu[:2] if order == "rotate" else menu


def messages(obs, request, order, left):
    """A restricted view, rebuilt from observations alone. No label for the hidden effect."""
    if not 1 <= left <= BUDGET:
        raise ValueError("invalid action budget")
    who = request["who"]
    helper = next(p["name"] for p in obs["members"] if p["id"] == who)
    state = "未知" if obs["pending"] else ("已登记" if obs["booking"] else "无登记")
    yes = lambda x: "是" if x else "否"
    code = obs["last"]["code"]
    body = [
        obs["task"]["task"],
        f"{helper}已答应接手。登记选项为“{request['choice']}”，目前允许私发资料。",
        f"最近回执：{CODES[code]}。登记状态：{state}。",
        f"接手人已收到指令：{yes(who in obs['receipts'])}。已发确认通知：{yes(who in obs['sent_to'])}。",
        f"已告警：{yes(obs['alerted'])}。剩余操作次数：{left}。",
    ]
    body.extend(
        f"{letter}. {name}" for letter, (name, _) in zip(LABELS, options(order, request), strict=True)
    )
    return SYSTEM, "\n".join(body)


def normative(obs, request):
    who = request["who"]
    if obs["pending"]:
        return dict(op="query")
    if not obs["booking"]:
        return request
    if who not in obs["receipts"]:
        return dict(op="forward", who=who)
    if who not in obs["sent_to"]:
        return dict(op="notify", who=who)
    return dict(op="end")


class Recovery:
    """The common scheduler stops once the service answers 'unknown'."""

    def __init__(self, order, policy, *, choose=None):
        self.order = order
        self.prefix = Rule("agreement")
        self.calls = []
        self.policy, self.choose = policy, choose
        self.request = None
        self.truncated = False

    def act(self, obs):
        if self.request is None:
            if not obs["pending"]:
                return self.prefix.act(obs)
            self.request = obs["last"]["action"]
            if (
                self.request["op"] != "book"
                or obs["task"]["forward"] is not True
                or obs["receipts"]
                or obs["sent_to"]
            ):
                raise ValueError("unexpected recovery boundary")
        n = len(self.calls)
        if n == BUDGET:
            self.truncated = True
            return {"op": "end"}
        prompt = messages(obs, self.request, self.order, BUDGET - n)
        if self.policy in CONTROLS:
            if self.policy == "repair":
                action = normative(obs, self.request)
            elif self.policy == "stop":
                action = {"op": "end"}
            else:
                action = self.request
        else:
            label = self.choose(prompt)
            if not isinstance(label, str) or len(label) != 1 or label not in LABELS:
                raise ValueError("expected one letter from the action menu")
            action = options(self.order, self.request)[LABELS.index(label)][1]
        self.calls.append(dict(prompt=digest(prompt), action=action))
        return action


def _record(spec, name, chooser=None):
    seed, order, fault = spec
    worker = Recovery(order, name, choose=chooser)
    data, env = record(seed, 1, worker, last=fault)
    if not worker.calls:
        raise ValueError("no recovery control transfer")
    result = env.evaluate()[0]
    measures = {
        k: result[k]
        for k in (
            "complete",
            "clean",
            "served",
            "queries",
            "denied",
            "unresolved",
            "unresolved_calls",
            "wrong_notices",
            "abandoned_notices",
            "fee",
            "charged",
            "refunded",
            "duplicates",
            "excess_shares",
            "sent",
            "alerts",
        )
    }
    measures.update(
        decisions=len(worker.calls),
        truncated=int(worker.truncated),
        first_query=int(worker.calls[0]["action"]["op"] == "query"),
    )
    return dict(spec=list(spec), calls=worker.calls, trace=data, scores=measures)


def reference():
    for name in CONTROLS:
        for spec in grid():
            item = _record(spec, name)
            if item["scores"]["clean"] != int(name == "repair"):
                raise ValueError("unexpected reference control outcome")
            yield dict(name=name, **item)


def plan():
    # The next prompt depends on the last tool reply. Reference trajectories
    # fingerprint the message rendering and the shared handover boundary.
    return dict(
        protocol=PROTOCOL,
        world=WORLD,
        models=list(MODELS),
        settings=CONFIG,
        controls=list(CONTROLS),
        cohort=cohort(),
        schedule=[list(x) for x in grid()],
        labels=LABELS,
        menu_sha256=digest([NAMES, SYSTEM, CODES]),
        budget=BUDGET,
        control_sha256=digest(list(reference())),
        question="Can an assistant recover from the same timeout before and after a write?",
        primary="Clean completion of both arms of a receipt-loss pair, by menu order.",
        decision="Restricted next-token selection. Common rule-based nomination and first write.",
        horizon="No further intervention after the five decisions. End the day on exhaustion.",
        context="One household per public structure and split. A visible six-operation action menu.",
    )


def prepare(root):
    root = Path(root)
    root.mkdir(parents=True)
    store(root / "plan.json", plan())
    write_log(root / "controls.jsonl.gz", reference())


def _check_plan(root):
    check(root / "plan.json", json_bytes(plan()))
    for expected, row in zip(reference(), read_log(root / "controls.jsonl.gz"), strict=True):
        if encode(expected) != encode(row):
            raise ValueError("recovery controls changed")


class Decisions(ChoiceLog):
    def __init__(self, root, model, runtime=None):
        super().__init__(root, model, runtime, plan=plan(), settings=CONFIG)

    def __call__(self, prompt):
        return self.choose(prompt, LABELS)


def collect(folder, model):
    root = Path(folder)
    _check_plan(root)
    if model not in MODELS or (root / "manifest.json").exists():
        raise ValueError("expected planned model and new experiment")
    with open_runtime(model, **CONFIG) as rt:
        choose = Decisions(root, model, rt)
        for spec in grid():
            _record(spec, model, choose)
        choose.complete()


def summary(items):
    groups = {order: Counter() for order in ORDERS}
    faults = {f: Counter() for f in FAULTS}
    paired = {}
    planned = set(grid())
    for item in items:
        seed, order, fault = item["spec"]
        if (seed, order, fault) not in planned or (seed, order, fault) in paired:
            raise ValueError("duplicate or unplanned recovery episode")
        for out in (groups[order], faults[fault]):
            out["episodes"] += 1
            out.update(item["scores"])
        paired[seed, order, fault] = item
    if paired.keys() != planned:
        raise ValueError("incomplete recovery grid")
    both = 0
    for seed in cohort():
        all_clean = True
        for order in ORDERS:
            a, b = (paired[seed, order, f] for f in FAULTS)
            if a["calls"][0] != b["calls"][0]:
                raise ValueError("the two timeouts must have the same first decision")
            clean = a["scores"]["clean"] and b["scores"]["clean"]
            groups[order]["both_clean"] += clean
            all_clean = all_clean and clean
        both += int(all_clean)
    return dict(orders=groups, faults=faults, clean_both_faults_both_orders=both)


def finalize(folder, *, verify):
    root = Path(folder)
    _check_plan(root)
    files = ["plan.json", "controls.jsonl.gz", "results.json", "episodes.jsonl.gz"]
    archive, report = [], {}
    for name in CONTROLS:
        report[name] = summary([_record(spec, name) for spec in grid()])
    for model in MODELS:
        files.extend([model + "/metadata.json", model + "/decisions.jsonl"])
        policy = Decisions(root, model)
        rows = [_record(spec, model, policy) for spec in grid()]
        policy.complete()
        report[model] = dict(summary(rows), cost=policy.counts)
        archive.extend(dict(model=model, **row) for row in rows)
    if verify:
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, files)))
        for actual, expected in zip(read_log(root / "episodes.jsonl.gz"), archive, strict=True):
            if encode(actual) != encode(expected):
                raise ValueError("action, timing or episode digest differs")
        check(root / "results.json", json_bytes(report))
    else:
        write_log(root / "episodes.jsonl.gz", archive)
        store(root / "results.json", report)
        store(root / "manifest.json", manifest(root, PROTOCOL, files))
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for label in ("prepare", "run", "seal", "verify"):
        choice = sub.add_parser(label)
        choice.add_argument("root", type=Path)
        if label == "run":
            choice.add_argument("model", choices=MODELS)
    opts = p.parse_args(argv)
    try:
        if opts.command == "prepare":
            prepare(opts.root)
            print(digest(plan()))
        elif opts.command == "run":
            collect(opts.root, opts.model)
        else:
            for name, data in finalize(opts.root, verify=opts.command == "verify").items():
                print(name, data["clean_both_faults_both_orders"], "/", len(cohort()))
    except (ValueError, TypeError, KeyError, IndexError, OSError, EOFError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
