"""Run and replay the streaming household benchmark."""
import argparse
from pathlib import Path

from . import BRANCHES, DAYS, VERSION
from .suite import CONTROLS, DEFAULT, MODES, plan, run, verify


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--version", action="version", version=VERSION)
    subs = cli.add_subparsers(dest="task", required=True)
    r = subs.add_parser("run")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--days", type=int, choices=DAYS, default=30)
    r.add_argument("--households", type=int, default=2)
    r.add_argument("--start", type=int, default=0)
    r.add_argument("--repeats", type=int, default=1)
    r.add_argument("--branches", nargs="+", choices=BRANCHES, default=BRANCHES)
    r.add_argument("--rules", nargs="+", choices=list(CONTROLS))
    r.add_argument("--label", help="distinct lowercase ID for the one-shot worker")
    r.add_argument("--mode", choices=MODES, help="memory mode for the one-shot worker")
    r.add_argument("--timeout", type=float, default=120)
    r.add_argument("--worker", nargs=argparse.REMAINDER, help="last argument, local executable and arguments")
    v = subs.add_parser("verify")
    v.add_argument("folder", type=Path)
    args = cli.parse_args()
    try:
        if args.task == "verify":
            verify(args.folder)
            return
        if (args.mode or args.worker is not None or args.label is not None) and not (args.worker and args.label):
            cli.error("provide --label and a command after --worker")
        spec = plan(args.households, args.days, args.branches, args.start, args.repeats)
        run(args.out, spec, args.rules or ([] if args.worker else DEFAULT),
            command=args.worker, label=args.label, mode=args.mode or "stream", timeout=args.timeout)
    except (ValueError, OSError, KeyError, TypeError, EOFError, IndexError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
