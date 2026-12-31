"""Allocate three competing requests across a household's possible replies."""

from __future__ import annotations

import argparse
import zlib
from pathlib import Path

from .cards import LIMITS, VALUES
from .study import process


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for mode, help_text in (("run", "play a single public card"), ("study", "play all cards")):
        p = sub.add_parser(mode, help=help_text)
        p.add_argument("--out", required=True, type=Path)
        if mode == "run":
            p.add_argument("--home", type=int, default=1008)
            p.add_argument("--limit", type=int, choices=LIMITS, default=2)
            p.add_argument("--value", type=int, choices=VALUES, default=4)
        p.add_argument("--language", choices=("zh", "en"), default="zh")
        p.add_argument("--label", help="public label for a deterministic assistant")
        p.add_argument("--timeout", type=float, default=10)
        p.add_argument(
            "--worker", nargs=argparse.REMAINDER, help="trusted executable and arguments, last"
        )
    verify = sub.add_parser("verify", help="offline replay with independent checks")
    verify.add_argument("folder", type=Path)
    verify.add_argument("--full", action="store_true", help="require the complete reference archive")
    args = vars(parser.parse_args(argv))
    try:
        mode = args.pop("command")
        if mode == "verify":
            rows = process(verify=True, **args)
        else:
            rows = process(args.pop("out"), **args)
        t = rows["all"]
        print(t["cards"], "cards,", t["calendars"], "calendars")
        for key, points in t.items():
            if key.endswith("_points"):
                name = key.removesuffix("_points")
                print(
                    name,
                    f"{points / t['calendars']:.4f} points,",
                    f"{t[name + '_contacts'] / t['calendars']:.4f} contacts per calendar",
                )
        print("All replies available:", round(t["full_information"] / t["calendars"], 4), "points")
        if t.get("pairs"):
            print("Adaptive questions improve", t["adaptive_helps"], "of", t["cards"], "cards")
            print("Using priority improves", t["priority_helps"], "of", t["pairs"], "pairs")
    except (ValueError, KeyError, TypeError, OSError, IndexError, EOFError, zlib.error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
