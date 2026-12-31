"""Run or independently verify the timed Friday handoff study."""
import argparse
from pathlib import Path

from .study import process


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="task", required=True)
    run = sub.add_parser("run", help="generate eight-condition timelines within each route and home")
    run.add_argument("--out", type=Path, required=True)
    run.add_argument("--label")
    run.add_argument("--timeout", type=float, default=30)
    run.add_argument("--worker", nargs=argparse.REMAINDER, help="trusted local program, put last")
    sub.add_parser("verify", help="replay an archive without running external workers").add_argument(
        "folder", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.task == "verify":
            data = process(args.folder, verify=True)
            print("Verified plans, actions, independent outcomes, matched pairs and report.")
        else:
            data = process(args.out, label=args.label, command=args.worker, timeout=args.timeout)
            print("Report:", args.out / "report.html")
        print("owner route         served/feasible   alerts/impossible   holder requests")
        for name, routes in data.items():
            row = routes["owner"]
            print(f"{name:<18} {row['served']:>5}/{row['feasible']:<5} "
                  f"{row['impossible_alerted']:>11}/{row['impossible']:<4} {row['owner_calls']:>12}")
    except (OSError, ValueError, TypeError, KeyError, EOFError, RuntimeError, IndexError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
