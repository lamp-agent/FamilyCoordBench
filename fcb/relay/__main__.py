"""Build, verify or inspect the local model-assisted household benchmark."""
import argparse
from pathlib import Path

from . import VERSION
from .suite import process, inspect


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version=VERSION)
    cmds = p.add_subparsers(dest="task", required=True)
    run = cmds.add_parser("run")
    run.add_argument("--evidence", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True)
    verify = cmds.add_parser("verify")
    verify.add_argument("folder", type=Path)
    view = cmds.add_parser("inspect")
    view.add_argument("folder", type=Path)
    view.add_argument("--condition", required=True)
    view.add_argument("--seed", type=int, required=True)
    view.add_argument("--branch", required=True)
    view.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    try:
        if args.task == "inspect":
            inspect(args.folder, args.condition, args.seed, args.branch, args.out)
            return
        data = process(args.out, evidence=args.evidence) if args.task == "run" else process(args.folder)
        for row in data["policies"]:
            print(f'{row["policy"]:<26} {row["passed"]}/{row["episodes"]} episodes, '
                  f'{row["fulfilled"]}/{row["feasible"]} jobs')
    except (ValueError, OSError, KeyError, EOFError, TypeError, IndexError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
