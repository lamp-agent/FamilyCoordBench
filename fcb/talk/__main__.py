"""FamilyTalk · replay Chinese invitations or evaluate a trusted JSONL reader."""
from __future__ import annotations

import argparse
from pathlib import Path

from . import VERSION
from .suite import process, evaluate


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--version", action="version", version=VERSION)
    sub = cli.add_subparsers(dest="mode", required=True)
    build = sub.add_parser("build", help="assemble an archive using the bundled rule worker")
    build.add_argument("--voices", type=Path, required=True)
    build.add_argument("--panels", type=Path, required=True)
    build.add_argument("--out", type=Path, required=True)
    verify = sub.add_parser("verify", help="recompute a recorded study offline")
    verify.add_argument("folder", type=Path)
    verify.add_argument("--submission", type=Path)
    test = sub.add_parser("evaluate", help="measure a trusted worker on the visible messages")
    test.add_argument("folder", type=Path)
    test.add_argument("--out", type=Path, required=True)
    test.add_argument("--timeout", type=float, default=30)
    test.add_argument("--worker", nargs=argparse.REMAINDER, required=True)
    args = cli.parse_args(argv)
    try:
        if args.mode == "build":
            rows = process(args.out, voices=args.voices, panels=args.panels)
        elif args.mode == "verify" and not args.submission:
            rows = process(args.folder)
        else:
            if args.mode == "evaluate":
                if not args.worker:
                    cli.error("a trusted worker command is required")
                scores = evaluate(args.folder, args.out, args.worker, args.timeout)
            else:
                scores = evaluate(args.folder, args.submission)
            for key, metrics in scores["overall"].items():
                for metric in ("match", "false_booking", "change_follow"):
                    rate = metrics[metric]
                    print(key, metric, f'{rate["numerator"]}/{rate["denominator"]}')
            return
        print("FamilyTalk", len(rows), "dialogues,", 2*len(rows), "turns")
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, IndexError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
