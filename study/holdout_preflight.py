"""Check an unfrozen instruction batch in memory before recruiting reviewers."""

from __future__ import annotations

from familycoordbench.records import encode
from familycoordbench.world.environment import validate_action

from . import holdout
from . import holdout_world as world
from .review import ReviewParser, compact

PROTOCOL = "fcb-holdout-preflight/1"


def _bookable(choice):
    action = {"op": "book", "who": "m0", "choice": choice}
    # The world's output budget counts bytes including the terminating newline.
    return validate_action(action) and len(encode(action)) + 1 <= 65_536


def preflight(
    source, *, language="zh", expect_mode=None, withdrawals="first", amendments="single"
):
    """Return only aggregate diagnostics. The actual freeze uses a fresh nonce."""
    holdout._validate(source)
    mode = holdout.mode(source)
    protocol = world._protocol(withdrawals, amendments)
    cases, _ = world._layout(protocol, withdrawals)
    if language not in ("en", "zh") or expect_mode not in (None, mode):
        raise ValueError("check language and expected mode")
    try:
        # Exercise the real packet builder, discarding every identifier and receipt.
        _, forms, vault, audit = holdout._bundle(source, "0" * 64)
    except ValueError:
        # The builder refuses overlapping rows before it can return the audit.
        audit = holdout.audit(source)
        if audit["clear"]:
            raise
    invalid = sum(
        not _bookable(choice) for g in source["groups"] for choice in g["choices"]
    )
    expected = audit["groups"] * len(holdout.FORMS) * len(cases)
    report = {
        "protocol": PROTOCOL,
        "mode": mode,
        "language": language,
        "groups": audit["groups"],
        "overlap_groups": len({hit["row"] for hit in audit["overlaps"]}),
        "choice_compatible": audit["clear"],
        "invalid_options": invalid,
        "expected_episodes": expected,
        "checked_episodes": 0,
        "failed_episodes": 0,
        "oversize_episodes": 0,
        "world_compatible": False,
    }
    if amendments == "both":
        report.update(
            protocol="fcb-holdout-preflight/3",
            world=protocol,
            withdrawals=withdrawals,
            amendments=amendments,
        )
    elif withdrawals == "all":
        report.update(
            protocol="fcb-holdout-preflight/2",
            world=world.WITHDRAWALS[withdrawals],
            withdrawals=withdrawals,
        )
    if not audit["clear"] or invalid:
        return report

    # Reuse the plan's opening, review, observation budget and settlement checks.
    # A failed episode counts once, even if both observations exceed the budget.
    openings = {}
    grid = world._trials(forms, vault, withdrawals, amendments)
    if amendments == "both":
        world._validate_amendments(grid, vault["key"])
    for trial in grid:
        report["checked_episodes"] += 1
        try:
            opening = world._probe(trial, language)
        except ValueError as error:
            report["failed_episodes"] += 1
            if isinstance(error, world.ObservationTooLarge):
                report["oversize_episodes"] += 1
            continue
        if openings.setdefault(world._opening_group(trial), opening) != opening:
            report["failed_episodes"] += 1
    report["world_compatible"] = (
        report["checked_episodes"] == expected and report["failed_episodes"] == 0
    )
    return report


def main(argv=None):
    cli = ReviewParser(
        prog="python -B -m study.holdout_preflight",
        description="Check a draft before review. No files, assistant calls or scores are produced.",
        epilog="Overlaps or invalid booking options (limit 200 characters) stop the day checks. "
        "Oversize episodes exceed 256 KiB at opening or review and count as failures. "
        "Exit 0 if both checks pass, 1 for incompatibility, 2 for input errors. "
        "After freezing, run study.holdout_world plan with the actual commitment.",
    )
    cli.add_argument("source", metavar="SOURCE", help="draft instruction JSON")
    cli.add_argument(
        "--language",
        choices=("zh", "en"),
        default="zh",
        help="world language (default zh)",
    )
    cli.add_argument(
        "--expect-mode",
        choices=("private", "rehearsal"),
        help="require this source mode",
    )
    cli.add_argument(
        "--withdrawals",
        choices=tuple(world.WITHDRAWALS),
        default="first",
        help="check the first candidate or all three positions, as in the intended plan",
    )
    cli.add_argument(
        "--amendments",
        choices=world.AMENDMENTS,
        default="single",
        help="check one or both alternatives to each original instruction",
    )
    args = cli.parse_args(argv)
    try:
        report = preflight(
            holdout._read(args.source),
            language=args.language,
            withdrawals=args.withdrawals,
            amendments=args.amendments,
            expect_mode=args.expect_mode,
        )
    except (OSError, ValueError, TypeError, LookupError, RuntimeError, OverflowError):
        cli.error(
            "Check the source file, instruction schema and expected mode. Input values are hidden."
        )
    print(compact(report))
    return 0 if report["world_compatible"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
