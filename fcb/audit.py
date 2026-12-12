"""Reproduce the requirement-blind top-three ablation on the frozen plans."""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from .engine import simulate
from .policies import reference
from .statistics import summarize
from .suite import check_grid, plan, schedule


SUITES = ("dev90", "transfer90", "stress90")
RESULTS = Path(__file__).resolve().parents[1] / "results"


def _cost(option):
    if "price" in option:
        return option["price"] + option["fee"]
    if "finish" in option:
        return option["finish"]
    if "arrival" in option:
        return option["arrival"]
    return -option["seats"]


def top_three(obs):
    """Rank the full menu before availability checks. Break ties by menu order."""
    options = obs["options"]
    selected = sorted(range(len(options)), key=lambda i: _cost(options[i]))[:3]
    # Preserve the reference policy's own tie breaking for assignments.
    menu = [options[i] for i in sorted(selected)]
    request = dict(obs["request"], requirement={})
    return reference(dict(obs, request=request, options=menu))


def audit_plan(spec):
    """Run one grid in memory, retaining only summaries and domain counts."""
    rows = []
    violations = defaultdict(Counter)
    for seed, branch, repeat in schedule(spec):
        record = simulate(top_three, policy_name="top_three", seed=seed, branch=branch,
                          repeat=repeat, split=spec["split"], days=spec["days"],
                          suite_id=spec["suite_id"])
        rows.append(record["summary"])
        for step in record["trace"]:
            domain = step["observation"]["request"]["domain"]
            violations[domain].update(step["violations"])
    check_grid(rows, spec)
    report = summarize(rows)
    report["error_steps"] = report["steps"] - report["correct_steps"]
    for domain, stats in report["by_domain"].items():
        stats["error_steps"] = stats["steps"] - stats["correct_steps"]
        stats["violations"] = dict(sorted(violations[domain].items()))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--suites", nargs="+", choices=SUITES, default=SUITES)
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error(f"output already exists: {args.out}")
    if len(set(args.suites)) != len(args.suites):
        parser.error("duplicate suite")
    reports = {}
    for name in args.suites:
        path = RESULTS / name / "plan.json"
        if not path.is_file():
            parser.error(f"missing plan {path}")
        spec = json.loads(path.read_text(encoding="utf-8"))
        if spec != plan(24, name.removesuffix("90"), days=90, repeats=1):
            parser.error(f"unexpected plan {path}")
        reports[name] = audit_plan(spec)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="ascii", newline="\n") as out:
        json.dump(dict(policy="top_three", suites=reports), out, sort_keys=True,
                  indent=2, allow_nan=False)
        out.write("\n")


if __name__ == "__main__":
    main()
