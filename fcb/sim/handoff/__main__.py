"""FamilySim handoff study. Run local controls or verify an archive without any worker."""
from __future__ import annotations

import argparse
from pathlib import Path

from .suite import run, verify


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="task", required=True)
    cmd = sub.add_parser("run", help="run paired handoffs in a new directory")
    cmd.add_argument("--out", type=Path, required=True)
    cmd.add_argument("--label", help="unique lowercase ID for an optional worker")
    cmd.add_argument("--timeout", type=float, default=30, help="seconds per worker decision")
    cmd.add_argument("--worker", nargs=argparse.REMAINDER, help="trusted local command, must be last")
    sub.add_parser("verify", help="replay all actions offline").add_argument("folder", type=Path)
    args = cli.parse_args(argv)
    try:
        if args.task == "run":
            data = run(args.out, command=args.worker, label=args.label, timeout=args.timeout)
            print("Report:", args.out / "report.html")
        else:
            data = verify(args.folder)
            print("Verified trajectories, handoffs, contact counts, paired outcomes and report.")
        print("policy             arm   delivered   clean   perfect homes   blocked   extra")
        for policy, arms in data.items():
            for arm, stat in arms.items():
                print(f"{policy:<18} {arm:<5} {stat['delivered']:>4}/{stat['episodes']:<5} "
                      f"{stat['clean']:>4} {stat['perfect']:>10}/{stat['households']:<4} "
                      f"{stat['blocked']:>7} {stat['extra']:>7}")
    except (OSError, ValueError, KeyError, EOFError, IndexError, TypeError, RuntimeError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
