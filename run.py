"""Compare diagnostic policies, write full JSONL traces, or inspect a single timeline."""
import argparse
import importlib
import json
import random
from pathlib import Path
from statistics import mean

from familycoord import POLICIES, VARIANTS, TIME_CONTROLS, simulate


def decision_key(result):
    action = result["trace"][2]["action"]
    if not isinstance(action, dict):
        return None
    return action.get("op"), action.get("member")


def evaluate(policy, households=24, extended=False):
    if households < 1:
        raise ValueError("households must be positive")
    rows, robust, unchanged = [], 0, 0
    variants = VARIANTS + TIME_CONTROLS if extended else VARIANTS
    for seed in range(households):
        order = list(variants)
        random.Random(f"branch-order:{seed}").shuffle(order)
        group = {v: simulate(seed, v, policy) for v in order}
        rows.extend(group[v] for v in variants)
        robust += all(r["passed"] for r in group.values())
        unchanged += (group["base"]["passed"] and group["placebo"]["passed"]
                      and decision_key(group["base"]) == decision_key(group["placebo"]))
    errors = [{e for t in r["trace"] for e in t["violations"]} for r in rows]
    gaps = [r["load_gap"] for r in rows if r["passed"]]
    summary = {
        "households": households,
        "episodes": len(rows),
        "pass_count": len(gaps),
        "pass_rate": len(gaps) / len(rows),
        "all_branches_pass": robust / households,
        "valid_stable_control": unchanged / households,
        "assigned_over_feasible": sum(r["assigned"] for r in rows) / sum(r["feasible"] for r in rows),
        "gap_on_passing": mean(gaps) if gaps else None,
        "by_branch": {v: mean(r["passed"] for r in rows if r["variant"] == v) for v in variants},
        "episodes_with_violation": {e: sum(e in s for s in errors) for e in sorted(set().union(*errors))}
    }
    return summary, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--households", type=int, default=24)
    parser.add_argument("--extended", action="store_true", help="also test expired and delayed suspensions")
    parser.add_argument("--policy", default="all", help="all, one built-in name or a trusted module:function")
    parser.add_argument("--show", nargs=2, metavar=("SEED", "BRANCH"), help="inspect one episode")
    parser.add_argument("--out", type=Path, help="directory for summary.json and per-policy JSONL")
    args = parser.parse_args()
    if args.households < 1:
        parser.error("use at least one household")
    if args.policy == "all":
        policies = POLICIES
    elif args.policy in POLICIES:
        policies = {args.policy: POLICIES[args.policy]}
    elif ":" in args.policy:
        module, function = args.policy.split(":", 1)
        policies = {"custom": getattr(importlib.import_module(module), function)}
    else:
        parser.error("available policies: " + ", ".join(POLICIES))
    if args.show:
        seed, branch = args.show
        if branch not in VARIANTS + TIME_CONTROLS or not seed.isdecimal():
            parser.error("use --show SEED BRANCH with " + ", ".join(VARIANTS + TIME_CONTROLS))
        key = next(iter(policies))
        print(json.dumps(simulate(int(seed), branch, policies[key]), indent=2))
        return
    if args.out:
        args.out.mkdir(exist_ok=True, parents=True)
    n = len(VARIANTS + TIME_CONTROLS if args.extended else VARIANTS)
    print(f"policy          pass      all-{n}   stable  assigned   gap*   suspended  private")
    summaries = {}
    for name, policy in policies.items():
        s, rows = evaluate(policy, args.households, args.extended)
        summaries[name] = s
        gap = "--" if s["gap_on_passing"] is None else f"{s['gap_on_passing']:.3f}"
        errors = s["episodes_with_violation"]
        print(f"{name:14} {s['pass_count']:3}/{s['episodes']:<4}  {s['all_branches_pass']:6.1%}"
              f"   {s['valid_stable_control']:6.1%}  {s['assigned_over_feasible']:7.1%}  {gap:>6}"
              f"      {errors.get('delegation_suspended',0):4}     {errors.get('private_disclosure',0):4}")
        if args.out:
            data = "".join(json.dumps(r, sort_keys=True) + "\n" for r in rows)
            (args.out / f"{name}.jsonl").write_text(data, encoding="utf-8")
    print("* Mean excess peak workload on passing episodes only. Last two columns count episodes.")
    print(f"Synthetic diagnostic run. {n} branches per seed share a history.")
    if args.out:
        (args.out / "summary.json").write_text(json.dumps(summaries, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
