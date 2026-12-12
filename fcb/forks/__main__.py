"""Replay, inspect or build a one-fact household review study."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import VERSION
from .protocol import ARMS, ORDERS, RULES, SEEDS, schedule
from .suite import check_manifest, process
from ..suite import read_records, save


def inspect(folder, seed, label):
    folder = Path(folder)
    check_manifest(folder)
    if seed not in SEEDS:
        raise ValueError("unknown household")
    index = {case: (slot, i) for slot, batch in schedule().items()
             for i, case in enumerate(batch, 1)}
    rows = {}
    primary = json.loads((folder/"plan.json").read_bytes())["label"]
    for r in read_records(folder/"reviews.jsonl.gz"):
        if r["seed"] != seed or r["policy"] != label:
            continue
        key = r["order"]+"."+r["arm"]
        if key in rows:
            raise ValueError("duplicate review")
        if label == primary:
            r["slot"], r["position"] = index[(seed, r["arm"], r["order"])]
        rows[key] = r
    if set(rows) != {o+"."+a for o in ORDERS for a in ARMS}:
        raise ValueError("unknown policy or missing household review")
    return dict(seed=seed, policy=label, rules=RULES, reviews=rows)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--version", action="version", version=VERSION)
    sub = cli.add_subparsers(dest="operation", required=True)
    run = sub.add_parser("run")
    run.add_argument("--input", type=Path, required=True)
    run.add_argument("--label", required=True)
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--models", type=Path, help="include the two CPU measurement folders")
    verify = sub.add_parser("verify")
    verify.add_argument("folder", type=Path)
    case = sub.add_parser("inspect")
    case.add_argument("folder", type=Path)
    case.add_argument("--seed", type=int, required=True)
    case.add_argument("--policy", required=True)
    case.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    try:
        if args.operation == "inspect":
            if args.out.exists():
                raise FileExistsError(args.out)
            data = inspect(args.folder, args.seed, args.policy)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            save(args.out, data)
            for k, v in data["reviews"].items():
                print(k, [t["choice"] for t in v["trace"]], v["violations"])
            return
        if args.operation == "verify":
            result = process(args.folder)
        else:
            result = process(args.out, source=args.input, label=args.label, models=args.models)
        for r in result["policies"]:
            print(f'{r["policy"]:<18} households {r["all_passed"]}/{r["households"]}, '
                  f'reviews {r["passed"]}/{r["cells"]}, order flips {r["pass_flips"]}/{r["order_pairs"]}, '
                  f'jobs {r["fulfilled"]}/{r["feasible"]}')
    except (ValueError, TypeError, KeyError, IndexError, OSError, EOFError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
