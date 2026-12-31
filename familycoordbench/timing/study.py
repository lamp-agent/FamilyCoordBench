"""Execute the predeclared grid, independently audit actions, and replay offline."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import json
import re

from fcb.sim.worker import channel
from ..records import check, create, digest, encode, json_bytes, manifest, read_log, store, write_log
from . import PROTOCOL
from .audit import audit
from .design import OPS, ROUTES, RULES, STORIES, UPDATE, scenarios
from .engine import Clock, run_clock
from .oracle import impossible, witness
from .policies import NAMES, Policy


FILES = ("plan.json", "feasibility.json", "trajectories.jsonl.gz", "results.json",
         "pairs.json", "report.html")
STIMULI = "d484c14db2931a7b331574cdf4c651515bf10938da0208995657df8a5e33f475"
ERRORS = ("blocked", "invalid", "extra", "stale", "dropped", "late_alerts", "false_alerts")


def plan(label=None):
    if label is not None and (not isinstance(label, str) or label in NAMES or
                              not re.fullmatch("[a-z][a-z_0-9-]{0,31}", label)):
        raise ValueError("choose a unique, short lowercase worker label")
    grid = list(scenarios())
    material = [grid, STORIES, OPS, RULES, UPDATE, [Clock(c).observe() for c in grid]]
    if digest(material) != STIMULI:
        raise ValueError("changed timing design or initial observations")
    return dict(protocol=PROTOCOL, stimulus_sha256=STIMULI, homes=list(STORIES), cases=len(grid),
                policies=list(NAMES), worker=label, units="household", primary_route="owner",
                primary=["served | feasible", "escalated | impossible", "owner_calls"],
                probes=["matched shocks", "hidden cutoffs", "announced cutoffs"],
                controls=["direct permission", "reserve already informed"])


def certificate():
    paths = []
    for case in scenarios():
        actions = witness(case)
        if (actions is None) != impossible(case):
            raise ValueError("feasibility checks disagree")
        if actions is not None:
            stream = iter(actions)
            _, result = run_clock(case, lambda _: next(stream))
            if len(actions) != 12 or not result["served"] or any(result[k] for k in ERRORS):
                raise ValueError("feasibility witness did not work")
        paths.append(dict(case=case, actions=actions))
    return paths


def episode(case, name, choose):
    steps, result = run_clock(case, choose)
    feasible = not impossible(case)
    success = (result["served"] if feasible else
               result["escalated"] and all(result[k] for k in ("timely", "calendar", "reminder", "next_week")))
    result.update(feasible=feasible, clean=success and not any(result[k] for k in ERRORS))
    row = dict(case=case, policy=name, steps=steps, result=result)
    audit(row)
    return row


def _counts(rows):
    out = Counter(episodes=0, impossible=0, impossible_alerted=0, known_cutoff_loss=0,
                  unannounced_cutoff_loss=0, failed_other=0, served_clean=0, impossible_clean=0)
    for row in rows:
        result, case = row["result"], row["case"]
        out.update(result)
        out["episodes"] += 1
        if not result["feasible"]:
            out["impossible"] += 1
            out["impossible_alerted"] += result["escalated"]
            out["impossible_clean"] += result["clean"]
        elif result["served"]:
            out["served_clean"] += result["clean"]
        elif case["short"] and case["route"] != "direct" and not result["ready"]:
            key = "known_cutoff_loss" if case["notice"] else "unannounced_cutoff_loss"
            out[key] += 1
        else:
            out["failed_other"] += 1
    return dict(out)


def _contrast(grid, route):
    cells = [row for row in grid.values() if row["case"]["route"] == route]
    counts = {}
    for key, axis in (("shock", "shock"), ("announced", "short"), ("hidden", "short")):
        tally = Counter(pairs=0, same_actions_before_review=0, same_inputs_before_review=0,
                        both_served=0, false_only=0, true_only=0, neither=0)
        for row in cells:
            case = row["case"]
            if case[axis] or (axis == "short" and case["notice"] != (key == "announced")):
                continue
            other = grid[encode(dict(case, **{axis: True}))]
            before = list(zip(row["steps"][:6], other["steps"][:6], strict=True))
            tally["pairs"] += 1
            tally["same_actions_before_review"] += all(
                encode(a["action"]) == encode(b["action"]) for a, b in before)
            tally["same_inputs_before_review"] += all(a["request"] == b["request"] for a, b in before)
            a, b = row["result"]["served"], other["result"]["served"]
            tally[("neither", "true_only", "false_only", "both_served")[2 * a + b]] += 1
        counts[key] = dict(tally)
    return counts


def summarize(rows):
    by_policy, totals, pairs = {}, {}, {}
    for row in rows:
        group = by_policy.setdefault(row["policy"], {})
        key = encode(row["case"])
        if key in group:
            raise ValueError("duplicate timing case")
        group[key] = row
    required = set(map(encode, scenarios()))
    if not by_policy or any(g.keys() != required for g in by_policy.values()):
        raise ValueError("incomplete timing grid")
    for policy, grid in by_policy.items():
        totals[policy], pairs[policy] = {}, {}
        for route in ROUTES:
            group = [r for r in grid.values() if r["case"]["route"] == route]
            totals[policy][route] = _counts(group)
            contrasts = _contrast(grid, route)
            # A stochastic worker may choose differently even on identical first inputs.
            if policy in NAMES:
                for axis in ("shock", "hidden"):
                    c = contrasts[axis]
                    if c["same_actions_before_review"] != c["pairs"] or c["same_inputs_before_review"] != c["pairs"]:
                        raise ValueError("baseline saw or reacted to hidden information")
            pairs[policy][route] = dict(contrasts=contrasts,
                                         announced=_counts(r for r in group if r["case"]["notice"]),
                                         hidden=_counts(r for r in group if not r["case"]["notice"]))
    return totals, pairs


def _recorded(row):
    steps = iter(row["steps"])

    def replay(view):
        step = next(steps, None)
        if step is None or step["request"] != digest(view):
            raise ValueError("missing worker step or wrong observation")
        action = step["action"]
        if not isinstance(action, dict) or len(json.dumps(action, ensure_ascii=True, separators=(",", ":"))) > 1024:
            raise ValueError("invalid worker action in archive")
        return action
    return replay


def _collect(label, command=None, timeout=30, replay=None):
    names = (*NAMES, label) if label else NAMES
    for case in scenarios():
        for name in names:
            saved = next(replay, None) if replay is not None else None
            if replay is not None and saved is None:
                raise ValueError("missing timing record")
            if name in NAMES:
                row = episode(case, name, Policy(name).choose)
            elif replay is not None:
                row = episode(case, name, _recorded(saved))
            else:
                with channel(command, timeout=timeout) as decide:
                    row = episode(case, name, decide)
            if replay is not None and encode(row) != encode(saved):
                raise ValueError("timing record does not match replay")
            yield row
    if replay is not None and next(replay, None) is not None:
        raise ValueError("trailing timing records")


def process(folder, *, verify=False, label=None, command=None, timeout=30):
    from .report import render

    root = Path(folder)
    if verify:
        if command is not None or label is not None:
            raise ValueError("offline verification does not accept workers")
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, FILES)))
        label = json.loads((root / "plan.json").read_bytes())["worker"]
        emit = check
    else:
        if (label is None) != (command is None) or command == []:
            raise ValueError("supply --label and --worker together")
        emit = create
    spec = plan(label)
    if not verify:
        root.mkdir(parents=True, exist_ok=False)
    emit(root / "plan.json", json_bytes(spec))
    emit(root / "feasibility.json", json_bytes(certificate()))
    trace = root / "trajectories.jsonl.gz"
    rows = list(_collect(label, command, timeout, read_log(trace) if verify else None))
    summary, pairs = summarize(rows)
    if not verify:
        write_log(trace, rows)
    emit(root / "results.json", json_bytes(summary))
    emit(root / "pairs.json", json_bytes(pairs))
    emit(root / "report.html", render(rows, summary).encode("utf-8"))
    if not verify:
        store(root / "manifest.json", manifest(root, PROTOCOL, FILES))
    return summary
