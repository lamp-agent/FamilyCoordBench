"""Evaluate an assistant over a complete public cohort, including failed sessions."""

from __future__ import annotations

import argparse
import json
import re
import zlib
from collections import Counter
from itertools import product
from pathlib import Path

from .analysis.paired import holm, rate_contrast
from .bridge import Worker, WorkerError
from .households.catalog import SPLITS, seeds
from .records import (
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
from .world.agenda import CASES, CLOSE
from .world.environment import PROTOCOL as WORLD
from .world.policies import POLICIES, Rule
from .world.studies import _burden, _day_rows, _total
from .world.traces import record, replay

PROTOCOL = "fcb-evaluation/1"
TRACKS = ("smoke", "mornings", "month", "quarter", "memory")
FILES = ("plan.json", "episodes.jsonl.gz", "results.json", "households.jsonl.gz", "members.jsonl.gz")
MEASURES = (
    "clean",
    "complete",
    "agreed_clean",
    "served",
    "denied",
    "excess_shares",
    "wrong_notices",
    "abandoned_notices",
    "asks",
    "owner_calls",
)
CREDIT = (
    "clean",
    "complete",
    "agreed_clean",
    "served",
    "cancelled_cleanly",
    "escalated",
    "served_contested",
    "preferred_contested",
)
ERRORS = (
    "launch_failed",
    "invalid_json",
    "broken_pipe",
    "nonzero_exit",
    "unexpected_output",
    "timeout",
    "incomplete_line",
    "early_exit",
    "response_too_large",
    "request_too_large",
    "invalid_observation",
    "transport_error",
    "shutdown_failed",
)
PHASES = {
    "startup": ("launch_failed", "shutdown_failed"),
    "decision": tuple(c for c in ERRORS if c not in ("launch_failed", "nonzero_exit")),
    "shutdown": (
        "broken_pipe",
        "nonzero_exit",
        "unexpected_output",
        "timeout",
        "incomplete_line",
        "response_too_large",
        "shutdown_failed",
    ),
}


def grid(track, split):
    if track not in TRACKS or split not in SPLITS:
        raise ValueError("unknown track or split")
    homes = seeds(split)
    if track == "smoke":
        if split != "dev":
            raise ValueError("smoke is a developer exercise")
        homes = homes[:1]
        settings = [(1, x) for x in ("before", "after", "standby", "stand_down", "blocked")]
    elif track == "mornings":
        settings = [(1, x) for x in CASES]
    elif track == "memory":
        settings = list(product((7, 30, 90), ("history_yes", "history_no")))
    else:
        settings = [(30 if track == "month" else 90, None)]
    return [dict(home=home, days=days, last=last) for home in homes for days, last in settings]


def plan(
    *, track="smoke", split="dev", language="zh", timeout=10.0, rule=None, label=None, identity=None
):
    if language not in ("zh", "en") or type(timeout) not in (int, float) or not 0 < timeout <= 3600:
        raise ValueError("choose zh or en and a timeout of at most one hour")
    if rule is not None:
        if rule not in POLICIES or identity is not None or label not in (None, rule):
            raise ValueError("use the published name for a reference policy")
        label = rule
    elif (
        not isinstance(label, str)
        or not re.fullmatch("[a-z][a-z0-9_]{0,31}", label)
        or label in (*POLICIES, "prototype", "constructor")
    ):
        raise ValueError("give a trusted worker a short, distinct --label")
    if identity is not None and (
        not isinstance(identity, str) or not re.fullmatch("[0-9a-f]{64}", identity)
    ):
        raise ValueError("optional identity is a lowercase SHA-256 digest")
    cases = grid(track, split)
    lengths = [row["days"] for row in cases]
    days = sum(lengths)
    return dict(
        protocol=PROTOCOL,
        world=WORLD,
        track=track,
        split=split,
        language=language,
        label=label,
        rule=rule,
        identity=identity,
        timeout=float(timeout),
        episodes=len(cases),
        homes=len(set(r["home"] for r in cases)),
        simulated_days=days,
        target_days=len(cases) if track == "memory" else days,
        max_requests=days * CLOSE,
        schedule_sha256=digest(cases),
        failure="No success credit for the entire failed session. Preserve all observed effects.",
        measures=list(MEASURES),
    )


class _Session:
    """Let the world settle previous effects, even when an assistant fails."""

    def __init__(self, client):
        self.client = client
        self.received = 0
        self.failure = None

    def stop(self, stage, exc):
        if exc.code not in PHASES[stage]:
            raise ValueError("unexpected transport code") from exc
        if not self.failure:
            self.failure = dict(stage=stage, code=exc.code, received=self.received)

    def act(self, obs):
        if not self.failure:
            try:
                action = self.client.act(obs)
            except WorkerError as exc:
                self.stop("decision", exc)
            else:
                self.received += 1
                return action
        return {"op": "end"}


def _live(config, spec, worker):
    args = (spec["home"], spec["days"])
    options = dict(last=spec["last"], language=config["language"])
    if config["rule"]:
        trace, env = record(*args, Rule(config["rule"]), **options)
        return dict(trace=trace, failure=None), env
    # Worker constructor errors indicate invalid local configuration, not a bad response.
    client = Worker(worker, timeout=config["timeout"])
    session = _Session(client)
    pair = None
    try:
        with client:
            pair = record(*args, session, **options)
    except WorkerError as exc:
        if pair is not None:
            session.stop("shutdown", exc)
        else:
            session.stop("startup", exc)
            pair = record(*args, session, **options)
    trace, env = pair
    return dict(trace=trace, failure=session.failure), env


def _validate(config, spec, row):
    if type(row) is not dict or set(row) != {"trace", "failure"}:
        raise ValueError("expected one trace and its failure status")
    trace, failure = row["trace"], row["failure"]
    expected = dict(spec, language=config["language"], feedback=True)
    if encode({k: trace[k] for k in expected}) != encode(expected):
        raise ValueError("wrong household, day, language or condition")
    actions = [a for day in trace["turns"] for a in day["actions"]]
    if failure is None:
        return len(actions)
    if (
        config["rule"]
        or type(failure) is not dict
        or set(failure) != {"stage", "code", "received"}
        or not isinstance(failure["stage"], str)
        or failure["code"] not in PHASES.get(failure["stage"], ())
        or type(failure["received"]) is not int
    ):
        raise ValueError("invalid failure record")
    n, stage = failure["received"], failure["stage"]
    if not (
        stage == "startup"
        and n == 0
        or stage == "decision"
        and 0 <= n < len(actions)
        or stage == "shutdown"
        and n == len(actions)
    ):
        raise ValueError("invalid decision boundary")
    if any(action != {"op": "end"} for action in actions[n:]):
        raise ValueError("assistant continued after failure")
    return n


class _Report:
    def __init__(self, config):
        self.spec = config
        self.totals = Counter()
        self.raw = Counter()
        self.errors = Counter()
        self.households = []
        self.members = []

    def add(self, spec, row, env, received):
        all_days = _day_rows(env)
        target = all_days[-1:] if self.spec["track"] == "memory" else all_days
        # A failure never erases the prior side effects or their cost. Separate
        # the actually settled totals from credit awarded on target days.
        self.raw.update(_total(all_days))
        counts = _total(target)
        failure = row["failure"]
        if failure is not None:
            self.errors[failure["code"]] += 1
            for key in CREDIT:
                counts[key] = 0
        counts.update(
            episodes=1,
            failed_sessions=int(failure is not None),
            decisions=received,
            requests=received + int(bool(failure and failure["stage"] == "decision")),
        )
        self.totals.update(counts)
        self.households.append(
            dict(
                home=spec["home"],
                case=f"{spec['days']}-{spec['last']}",
                split=self.spec["split"],
                arm=self.spec["label"],
                **{key: counts[key] for key in MEASURES},
            )
        )
        self.members.append(_burden(spec, env))

    def result(self):
        if (
            self.totals["days"] != self.spec["target_days"]
            or self.raw["days"] != self.spec["simulated_days"]
        ):
            raise ValueError("incomplete cohort")
        return dict(
            label=self.spec["label"],
            track=self.spec["track"],
            split=self.spec["split"],
            homes=self.spec["homes"],
            trial=dict(self.totals),
            settled=dict(self.raw),
            transport_errors=dict(self.errors),
        )


def _assemble(root, config, *, verify, worker=None):
    report = _Report(config)

    def walk():
        schedule = grid(config["track"], config["split"])
        source = read_log(root / "episodes.jsonl.gz") if verify else [None] * len(schedule)
        for spec, previous in zip(schedule, source, strict=True):
            if verify:
                row = previous
                n = _validate(config, spec, row)
                rule = Rule(config["rule"]) if config["rule"] else None
                env = replay(row["trace"], agent=rule)
            else:
                row, env = _live(config, spec, worker)
                n = _validate(config, spec, row)
            report.add(spec, row, env, n)
            yield row

    if verify:
        for _ in walk():
            pass
    else:
        write_log(root / "episodes.jsonl.gz", walk())
    for name, rows in (("households", report.households), ("members", report.members)):
        log = root / (name + ".jsonl.gz")
        if verify:
            for a, b in zip(read_log(log), rows, strict=True):
                if encode(a) != encode(b):
                    raise ValueError("household or workload record changed")
        else:
            write_log(log, rows)
    result = report.result()
    (check if verify else create)(root / "results.json", json_bytes(result))
    return result, report.households


def run(root, *, worker=None, **options):
    config = plan(**options)
    if bool(worker) != (config["rule"] is None) or worker == []:
        raise ValueError("supply either --rule or --label and --worker")
    if worker:
        Worker(worker, timeout=config["timeout"])
    root = Path(root)
    root.mkdir(parents=True)
    store(root / "plan.json", config)
    result, _ = _assemble(root, config, verify=False, worker=worker)
    store(root / "manifest.json", manifest(root, PROTOCOL, FILES))
    return result


def verify(root):
    root = Path(root)
    check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, FILES)))
    raw = json.loads((root / "plan.json").read_bytes())
    config = plan(
        **{k: raw[k] for k in ("track", "split", "language", "timeout", "label", "rule", "identity")}
    )
    check(root / "plan.json", json_bytes(config))
    result, rows = _assemble(root, config, verify=True)
    return config, result, rows


def compare(left, right):
    c, a, x = verify(left)
    d, b, y = verify(right)

    def fixed(plan):
        return {k: v for k, v in plan.items() if k not in ("label", "identity", "rule")}

    if c["label"] == d["label"] or fixed(c) != fixed(d):
        raise ValueError("choose different names and identical evaluation conditions")
    if c["track"] == "smoke":
        raise ValueError("a one-home smoke run cannot estimate household variation")
    days = c["target_days"] // c["episodes"]
    contrasts = [
        rate_contrast(x + y, c["label"], d["label"], metric, days, split=c["split"], counts=True)
        for metric in MEASURES
    ]
    for row, prob in zip(contrasts, holm([r["sign_p"] for r in contrasts]), strict=True):
        row["holm_p"] = prob
    return dict(
        protocol=PROTOCOL,
        conditions=fixed(c),
        results=[a, b],
        comparisons=contrasts,
        plans=[digest(c), digest(d)],
        archives=[digest(manifest(root, PROTOCOL, FILES)) for root in (left, right)],
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for mode in ("plan", "run"):
        p = sub.add_parser(mode, help="preview the budget" if mode == "plan" else "start a new cohort")
        p.add_argument("--track", choices=TRACKS, default="smoke")
        p.add_argument("--split", choices=SPLITS, default="dev")
        p.add_argument("--language", choices=("zh", "en"), default="zh")
        p.add_argument("--timeout", type=float, default=10)
        p.add_argument("--label")
        p.add_argument("--identity", help="SHA-256 of your worker and its frozen configuration")
        p.add_argument("--rule", choices=POLICIES)
        if mode == "run":
            p.add_argument("--out", required=True, type=Path)
            p.add_argument("--worker", nargs=argparse.REMAINDER)
    p = sub.add_parser("verify", help="independent offline replay")
    p.add_argument("root", type=Path)
    p = sub.add_parser("compare", help="paired differences between two verified cohorts")
    p.add_argument("first", type=Path)
    p.add_argument("second", type=Path)
    target = p.add_mutually_exclusive_group(required=True)
    target.add_argument("--out", type=Path)
    target.add_argument("--verify", type=Path)
    args = vars(parser.parse_args(argv))
    mode = args.pop("command")
    try:
        if mode == "plan":
            if args["label"] is None and args["rule"] is None:
                args["label"] = "example"
            result = plan(**args)
        elif mode == "compare":
            data = compare(args["first"], args["second"])
            if args["verify"]:
                check(args["verify"], json_bytes(data))
            else:
                store(args["out"], data)
            result = dict(results=data["results"], clean=data["comparisons"][0])
        else:
            result = run(args.pop("out"), **args) if mode == "run" else verify(args["root"])[1]
        print(json_bytes(result).decode("utf-8").rstrip())
        summaries = result.get("results", [result])
        return int(any(s.get("transport_errors") for s in summaries))
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        EOFError,
        AssertionError,
        zlib.error,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
