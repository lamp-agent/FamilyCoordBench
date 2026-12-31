"""Run a household, enter an assistant or reproduce a public study."""
from __future__ import annotations

import argparse
from pathlib import Path
import zlib

from . import match, studies
from .agenda import EXPERIMENTS, HORIZONS
from .policies import POLICIES


def main(argv=None):
    parser = argparse.ArgumentParser(prog="familycoordbench", description=__doc__)
    cmd = parser.add_subparsers(dest="command", required=True)
    demo = cmd.add_parser("run", help="new household match and interactive report")
    demo.add_argument("--home", type=int, default=1000)
    demo.add_argument("--days", type=int, choices=HORIZONS, default=7)
    demo.add_argument("--language", choices=("zh", "en"), default="zh")
    demo.add_argument("--last", choices=EXPERIMENTS, help="override the final morning in a practice run")
    demo.add_argument("--out", type=Path, required=True)
    demo.add_argument("--policies", nargs="*", choices=POLICIES, default=match.DEFAULT)
    demo.add_argument("--label", help="public worker label")
    demo.add_argument("--timeout", type=float, default=10, help="response timeout in seconds")
    demo.add_argument("--pass-api-key", action="store_true", help="pass FCB_COMPAT_API_KEY only to a trusted worker")
    demo.add_argument("--worker", nargs=argparse.REMAINDER, help="executable and arguments, supplied last")
    study = cmd.add_parser("study", help="run a complete public research design")
    study.add_argument("name", choices=studies.STUDIES)
    study.add_argument("--out", required=True, type=Path)
    study.add_argument("--voices", type=Path, help="member-voices archive for the language study")
    verify = cmd.add_parser("verify", help="offline replay, never starts an assistant")
    verify.add_argument("root", type=Path)
    verify.add_argument("--study", choices=studies.STUDIES, help="require a specific full research design")
    verify.add_argument("--voices", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "study":
            output = studies.process(args.out, study=args.name, voice_root=args.voices)
        elif args.command == "run":
            if args.worker == []:
                raise ValueError("empty worker command")
            scores = match.run(args.out, home=args.home, days=args.days, last=args.last,
                               language=args.language, policies=args.policies, worker=args.worker,
                               label=args.label, timeout=args.timeout, pass_key=args.pass_api_key)
            output = None
        elif args.study or (args.root/"plan.json").is_file():
            output = studies.process(args.root, study=args.study, verify=True, voice_root=args.voices)
        else:
            scores = match.verify(args.root)
            output = None
        if output:
            print(output["study"], output["episodes"], "episodes,", output["household_days"], "household-days")
        else:
            for label, s in scores.items():
                print(label, s["complete"], "/", s["days"], "complete,", s["agreed_clean"],
                      "clean with agreement,", s["asks"], "invitations")
    except (ValueError, OSError, AssertionError, EOFError, TypeError, KeyError, IndexError, zlib.error) as exc:
        parser.error(str(exc))
