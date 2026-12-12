"""Deterministic streaming experiment plans, transport isolation and action replay."""
from __future__ import annotations
import gzip
import hashlib
import json
import math
from pathlib import Path
import random
import re

from . import BRANCHES, DAYS, MEMORY_LIMIT, PROTOCOL
from .engine import MODES, simulate
from .policies import POLICIES
from .question_cost import audit_turns
from .report import render
from .statistics import summarize
from ..adapters import StdioPolicy
from ..suite import encode, read_records, save
from ..world import fingerprint

# Run exactly the same joint implementation under three information treatments.
CONTROLS = {name: (policy, "stream") for name, policy in POLICIES.items()}
CONTROLS.update(joint_discard=(POLICIES["joint"], "discard"),
                joint_history=(POLICIES["joint"], "history"))
DEFAULT = ("joint", "lookahead", "omit_latest", "joint_discard", "joint_history",
           "separate", "ask_first", "publish_all", "sticky")


def plan(households=2, days=30, branches=BRANCHES, start=0, repeats=1):
    if any(type(i) is not int or i <= 0 for i in (households, repeats)):
        raise ValueError("positive household and repeat counts required")
    if days not in DAYS or type(start) is not int or start < 0:
        raise ValueError("bad horizon or seed")
    if not branches or set(branches) - set(BRANCHES) or len(branches) != len(set(branches)):
        raise ValueError("invalid or duplicate branch")
    spec = dict(protocol=PROTOCOL, days=days, seeds=list(range(start, start+households)),
                repeats=repeats, branches=sorted(branches), memory_bytes=MEMORY_LIMIT)
    return dict(**spec, suite_id=fingerprint(spec)[:20])


def schedule(spec):
    expected = plan(len(spec["seeds"]), spec["days"], spec["branches"],
                    spec["seeds"][0], spec["repeats"])
    if encode(spec) != encode(expected):
        raise ValueError("plan does not match the protocol")
    grid = [(seed, branch, repeat) for seed in spec["seeds"] for branch in spec["branches"]
            for repeat in range(spec["repeats"])]
    random.Random(spec["suite_id"]).shuffle(grid)
    return grid


def policies(names, label=None, mode="stream"):
    if len(set(names)) != len(names) or set(names) - set(CONTROLS):
        raise ValueError("invalid control selection")
    result = [dict(policy=k, mode=CONTROLS[k][1], source="rule") for k in names]
    if label is not None:
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,48}", label) or label in CONTROLS or mode not in MODES:
            raise ValueError("choose a distinct lowercase worker ID and valid mode")
        result.append(dict(policy=label, mode=mode, source="one-shot-stdio"))
    if not result:
        raise ValueError("no policies selected")
    return result


class OneShot:
    """A new process per observation eliminates in-process carryover between calls."""
    def __init__(self, command, timeout):
        self.command = command
        self.timeout = timeout

    def __call__(self, obs):
        with StdioPolicy(self.command, timeout=self.timeout) as worker:
            data = worker(obs)
            self.last_usage = worker.last_usage
            return data


class Replay:
    def __init__(self, record):
        self.turns = iter(record["trace"])

    def __call__(self, obs):
        row = next(self.turns, None)
        if row is None or encode(row["observation"]) != encode(obs):
            raise ValueError("missing or changed observation")
        self.last_usage = row["usage"]
        return row["response"]


def _episode(spec, config, key, policy):
    seed, branch, repeat = key
    return simulate(policy, seed=seed, days=spec["days"], branch=branch, repeat=repeat,
                    policy_name=config["policy"], mode=config["mode"])


def _path(folder, config):
    return folder/(config["policy"]+".jsonl.gz")


def _verified(folder, spec, config, examples):
    rows = iter(read_records(_path(folder, config)))
    picked = set()
    for key in schedule(spec):
        row = next(rows, None)
        if row is None:
            raise ValueError("missing trajectory")
        # Deterministic controls can be re-run from source. An external agent
        # is never invoked during verification, so only replay is claimed there.
        policy = CONTROLS[config["policy"]][0] if config["source"] == "rule" else Replay(row)
        actual = _episode(spec, config, key, policy)
        if encode(actual) != encode(row):
            raise ValueError("trajectory does not match the frozen plan and replay")
        # Show a consistent household with two contrasting events for each control.
        if key[0] == spec["seeds"][0] and key[2] == 0:
            selected = {
                "joint": ("base", "prior_veto", "withdraw", "withhold"),
                "omit_latest": ("base", "prior_veto"),
                "joint_discard": ("prior_veto",),
                "joint_history": ("prior_veto",),
                "separate": ("budget",), "sticky": ("withdraw",),
                "ask_first": ("prior_veto",), "publish_all": ("withhold",),
            }.get(config["policy"], ("base",))
            options = set(selected).intersection(spec["branches"]) or {spec["branches"][0]}
            if key[1] in options and key[1] not in picked:
                examples.append(row)
                picked.add(key[1])
        yield row
    sentinel = object()
    if next(rows, sentinel) is not sentinel:
        raise ValueError("extra trajectory outside the plan")


def _summaries(folder, spec, configs):
    samples = []
    results = dict(protocol=PROTOCOL, days=spec["days"], households=len(spec["seeds"]),
                   suite_id=spec["suite_id"], repeats=spec["repeats"], branches=spec["branches"],
                   policies=[])
    for config in configs:
        table = summarize(_verified(folder, spec, config, samples))
        table["question_cost"] = audit_turns(read_records(_path(folder, config)))
        results["policies"].append(table)
        print(f'{table["policy"]:<17} {table["passed"]}/{table["episodes"]} passed, '
              f'{table["fulfilled"]}/{table["feasible"]} jobs, {table["questions"]} replies', flush=True)
    samples.sort(key=lambda r: (r["policy"] != "joint", r["policy"], BRANCHES.index(r["branch"])))
    return results, render(results, samples).encode("utf-8")


def _manifest(folder, configs):
    files = [folder/x for x in ("plan.json", "results.json", "report.html")]
    files += [_path(folder, c) for c in configs]
    return dict(policies=configs, sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                         for p in files})


def run(folder, spec, names=DEFAULT, *, command=None, label=None, mode="stream", timeout=120):
    if bool(command) != bool(label) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("a worker requires a label, a command and a positive timeout")
    configs = policies(names, label, mode)
    grid = schedule(spec)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    save(folder/"plan.json", spec)
    for config in configs:
        name = config["policy"]
        agent = OneShot(command, timeout) if name == label else CONTROLS[name][0]
        print(f"Running {name} ({config['mode']})", flush=True)
        with _path(folder, config).open("xb") as dest:
            with gzip.GzipFile(filename="", fileobj=dest, mode="wb", mtime=0, compresslevel=5) as stream:
                for key in grid:
                    row = _episode(spec, config, key, agent)
                    stream.write((encode(row)+"\n").encode("ascii"))
    results, html = _summaries(folder, spec, configs)
    save(folder/"results.json", results)
    (folder/"report.html").write_bytes(html)
    save(folder/"manifest.json", _manifest(folder, configs))
    return results


def verify(folder):
    folder = Path(folder)
    manifest = json.loads((folder/"manifest.json").read_bytes())
    configs = manifest["policies"]
    controls = [c["policy"] for c in configs if c["source"] == "rule"]
    workers = [c for c in configs if c["source"] == "one-shot-stdio"]
    worker = workers[0] if workers else {}
    if configs != policies(controls, worker.get("policy"), worker.get("mode", "stream")):
        raise ValueError("unknown or duplicate policy configuration")
    if _manifest(folder, configs) != manifest:
        raise ValueError("changed manifest or files")
    spec = json.loads((folder/"plan.json").read_bytes())
    schedule(spec)
    tables, html = _summaries(folder, spec, configs)
    if encode(tables) != encode(json.loads((folder/"results.json").read_bytes())):
        raise ValueError("changed summaries")
    if html != (folder/"report.html").read_bytes():
        raise ValueError("changed report")
    print("Verified household plans, decisions, private replies, memory, outcomes, tables and report.")
    return tables
