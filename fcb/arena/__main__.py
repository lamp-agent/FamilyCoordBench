"""Score eight direct scheduling sessions or verify their complete replay."""
import argparse
from pathlib import Path

from . import VERSION
from .suite import process


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    run.add_argument("--input", type=Path, required=True)
    run.add_argument("--label", required=True)
    run.add_argument("--out", type=Path, required=True)
    verify = sub.add_parser("verify")
    verify.add_argument("folder", type=Path)
    inspect = sub.add_parser("inspect")
    inspect.add_argument("folder", type=Path)
    inspect.add_argument("--seed", required=True, type=int)
    inspect.add_argument("--branch", default="base")
    inspect.add_argument("--due", required=True, type=int, choices=range(9, 90, 10))
    inspect.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "inspect":
            from .inspection import export
            export(args.folder, args.seed, args.branch, args.due, args.out)
            return
        result = (process(args.out, source=args.input, label=args.label)
                  if args.command == "run" else process(args.folder))
    except (ValueError, KeyError, OSError, TypeError, EOFError, IndexError) as exc:
        parser.error(str(exc))
    for p in result["policies"]:
        print(f'{p["policy"]:<22} pairs {p["pair_passed"]}/{p["pairs"]}, '
              f'timelines {p["passed"]}/{p["episodes"]}, '
              f'boards {p["valid_boards"]}/{p["boards"]}, delivered {p["fulfilled"]}/{p["feasible"]}')
    print("Reconstructed session decisions and verified action legality.")


if __name__ == "__main__":
    main()
