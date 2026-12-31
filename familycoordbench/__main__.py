"""Choose a practice session, a public cohort or an offline replay."""
from __future__ import annotations

import argparse
import sys

from . import __version__


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "--version"):
        parser = argparse.ArgumentParser(prog="familycoordbench", description=__doc__)
        parser.add_argument("--version", action="version", version=__version__)
        commands = parser.add_subparsers(title="commands")
        for command, text in (
            ("run", "play one household and generate a local replay file"),
            ("verify", "replay that household or a reference study"),
            ("study", "generate a full public rule study"),
            ("evaluate", "plan, run, verify or compare complete assistant cohorts"),
            ("joint", "allocate three simultaneous requests"),
            ("contingency", "coordinate a private handoff under a withdrawal forecast"),
            ("timing", "test a handoff before a deadline"),
            ("mcp", "host a local MCP practice session"),
        ):
            commands.add_parser(command, help=text)
        parser.parse_args(args or ["--help"])
        return
    if args[0] == "joint":
        from .joint.__main__ import main as command
    elif args[0] == "contingency":
        from .contingency import main as command
    elif args[0] == "timing":
        from .timing.__main__ import main as command
    elif args[0] == "evaluate":
        from .evaluate import main as command
    elif args[0] == "mcp":
        from .mcp import main as command
    else:
        from .world.cli import main as world
        return world(args)
    return command(args[1:])


if __name__ == "__main__":
    raise SystemExit(main())
