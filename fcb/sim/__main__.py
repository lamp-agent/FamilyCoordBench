"""FamilySim — run an assistant or verify a recorded two-week study locally."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import VERSION
from .suite import inspect, process


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--version", action="version", version=VERSION)
    sub = cli.add_subparsers(dest="task", required=True)
    run = sub.add_parser("run")
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--models", type=Path, help="folder with the four measured voice tables")
    run.add_argument("--label", help="distinct lowercase policy ID")
    run.add_argument("--timeout", type=float, default=30.0)
    run.add_argument("--worker", nargs=argparse.REMAINDER, help="trusted local program, put last")
    sub.add_parser("verify").add_argument("folder", type=Path)
    case = sub.add_parser("inspect")
    case.add_argument("folder", type=Path)
    case.add_argument("--seed", type=int, required=True)
    case.add_argument("--policy", default="adaptive")
    case.add_argument("--mode", default="script")
    case.add_argument("--out", type=Path, required=True)
    args = cli.parse_args(argv)
    try:
        if args.task == "inspect":
            pair = inspect(args.folder, args.seed, args.policy, args.mode)
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open("x", encoding="utf-8", newline="\n") as f:
                json.dump(pair, f, indent=2, ensure_ascii=False, allow_nan=False)
                f.write("\n")
            for b, r in pair.items():
                print(b, r["totals"])
            return
        if args.task == "verify":
            results = process(args.folder, verify=True)
        else:
            results = process(args.out, models=args.models, label=args.label, timeout=args.timeout,
                              command=args.worker)
        print(results["protocol"], results["stats"]["households"], "households,",
              results["audit"]["episodes"], "trajectories,", results["audit"]["days"], "days")
        for c in results["stats"]["cells"]:
            if c["policy"] == "adaptive":
                print(f'{c["mode"]:18} adaptive clean pairs {c["both_clean"]["count"]}/{c["households"]}, '
                      f'shock deliveries {c["shock"]["totals"]["delivered"]}/{7*c["households"]}')
    except (OSError, KeyError, ValueError, RuntimeError, IndexError, TypeError, EOFError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
