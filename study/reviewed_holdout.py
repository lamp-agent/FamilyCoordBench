"""Optionally bind a complete, unflagged two-reader review to an ordinary freeze."""

from __future__ import annotations

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from familycoordbench import __version__
from familycoordbench.records import check, digest, encode, json_bytes, store

from . import holdout, holdout_history, holdout_review, holdout_world
from .review import ReviewParser

PROTOCOL = "fcb-reviewed-holdout/1"
RECEIPT = "admin/reviewed.json"


class FlaggedReview(ValueError):
    """A verified return requires review before this optional freeze can proceed."""


def _review(source, reading, review, expect_mode):
    holdout._validate(source)
    if holdout.mode(source) != expect_mode:
        raise ValueError("unexpected instruction mode")
    # verify=True replays every page and both returns in every wave. It never
    # advances an incomplete round or creates the missing final report.
    report = holdout_review.advance(source, reading, review, verify=True)
    record = holdout._read(reading / "admin" / "review.json")
    if (
        record["mode"] != expect_mode
        or report["mode"] != expect_mode
        or report["protocol"] != holdout_review.PROTOCOL
        or report["review"] != review
        or report["source_sha256"] != digest(source)
        or len(report["returns_sha256"]) != len(holdout_review.WAVES)
        or any(
            set(wave) != set(holdout_review.READERS)
            for wave in report["returns_sha256"]
        )
        or len(report["cases"]) != len(source["groups"]) * len(holdout_review.WAVES)
    ):
        raise ValueError("inconsistent review")
    if report["flagged_cases"] or any(row["flags"] for row in report["cases"]):
        raise FlaggedReview("resolve the flagged questions and repeat the review")
    return report


class Overlap(ValueError):
    """An earlier round contains a group related to the draft."""


def _history(source, priors):
    if not priors:
        return None
    data = holdout_history.audit(source, priors)
    if not data["clear"]:
        raise Overlap("check the private history report")
    return data


def _receipt(source, report, commitment, version, history):
    if not isinstance(version, str) or not re.fullmatch(
        r"[0-9]+\.[0-9]+\.[0-9]+(?:(?:a|b|rc)[0-9]+)?(?:\.post[0-9]+)?(?:\.dev[0-9]+)?",
        version,
    ):
        raise ValueError("invalid release version")
    return {
        "protocol": PROTOCOL,
        "version": version,
        "mode": report["mode"],
        "holdout_protocol": source["protocol"],
        "review_protocol": report["protocol"],
        "source_sha256": report["source_sha256"],
        "review_sha256": report["review"],
        "report_sha256": digest(report),
        "prior_rounds": history["prior_rounds"] if history else 0,
        "history_sha256": digest(history) if history else None,
        "commitment": commitment,
    }


def _new(root, reading, prior):
    if root.exists() or root.is_symlink():
        raise FileExistsError("choose a new freeze directory")
    if any(
        root.resolve().is_relative_to(path.resolve())
        for path in (reading, *(Path(r) for r, _ in prior))
    ):
        raise ValueError("keep rounds and review files separate")


def freeze(source, reading, root, *, review, expect_mode, prior=()):
    """Stage all local files together and preserve the ordinary commitment."""
    reading, root = Path(reading), Path(root)
    prior = tuple(prior)
    _new(root, reading, prior)
    report = _review(source, reading, review, expect_mode)
    history = _history(source, prior)
    root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".reviewed-", dir=root.parent) as work:
        stage = Path(work) / "round"
        frozen = holdout.freeze(source, stage)
        stage.chmod(0o700)
        receipt = _receipt(source, report, frozen["commitment"], __version__, history)
        if history:
            store(stage / "admin/history.json", history)
        store(stage / RECEIPT, receipt)
        _new(root, reading, prior)
        stage.rename(root)
    return receipt


def verify(
    source, reading, root, *, review, expect_mode, commitment, receipt_sha256, prior=()
):
    """Replay both existing protocols using the version recorded at freeze time."""
    root = Path(root)
    saved = holdout._read(root / RECEIPT)
    if not isinstance(saved, dict) or digest(saved) != receipt_sha256:
        raise ValueError("reviewed freeze receipt differs")
    report = _review(source, Path(reading), review, expect_mode)
    # Reconstruct the original blank forms, answer key and overlap report.
    # This does not plan day trials or impose their extra booking constraints.
    _, vault = holdout_world._frozen(root, commitment)
    if encode(vault["source"]) != encode(source):
        raise ValueError("the frozen and reviewed instructions differ")
    history = _history(source, tuple(prior))
    path = root / "admin/history.json"
    if history:
        check(path, json_bytes(history))
    elif path.exists() or path.is_symlink():
        raise ValueError("missing earlier rounds")
    expected = _receipt(source, report, commitment, saved["version"], history)
    check(root / RECEIPT, json_bytes(expected))
    return expected


def main(argv=None):
    cli = ReviewParser(
        prog="python -B -m study.reviewed_holdout",
        description=__doc__,
        epilog="Checks files only. Human participation and independence need separate records.",
    )
    commands = cli.add_subparsers(dest="command", required=True)
    for name in ("freeze", "verify"):
        sub = commands.add_parser(name)
        sub.add_argument("source", type=Path, help="original reviewed instruction JSON")
        holdout_history.arguments(sub)
        sub.add_argument(
            "reading", type=Path, help="completed holdout review directory"
        )
        sub.add_argument(
            "--review",
            required=True,
            help="digest printed by study.holdout_review start",
        )
        sub.add_argument(
            "--expect-mode", choices=("private", "rehearsal"), required=True
        )
        if name == "freeze":
            sub.add_argument(
                "--out",
                dest="root",
                type=Path,
                required=True,
                help="new freeze directory",
            )
        else:
            sub.add_argument("root", type=Path, help="reviewed freeze directory")
            sub.add_argument(
                "--commit",
                dest="commitment",
                required=True,
                help="recorded freeze commitment",
            )
            sub.add_argument(
                "--receipt-sha256",
                required=True,
                help="recorded reviewed receipt digest",
            )
    options = vars(cli.parse_args(argv))
    action = freeze if options.pop("command") == "freeze" else verify
    try:
        options["source"] = holdout._read(options["source"])
        receipt = action(**options)
    except Overlap:
        print("Earlier rounds overlap. Inspect study.holdout_history before freezing.")
        return 1
    except FlaggedReview:
        print("Review has flagged questions. No reviewed freeze confirmed.")
        return 1
    except (
        OSError,
        ValueError,
        TypeError,
        LookupError,
        AttributeError,
        RuntimeError,
        OverflowError,
    ):
        cli.error(
            "Check the source, mode, complete review, recorded digests and freeze directory."
        )
    print("Mode", receipt["mode"])
    print("Prior rounds checked", receipt["prior_rounds"])
    print("Freeze commitment", receipt["commitment"])
    print("Reviewed receipt SHA-256", digest(receipt))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
