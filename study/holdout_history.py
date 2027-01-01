"""Compare new private errands with independently recorded earlier rounds."""

from __future__ import annotations

import re
from pathlib import Path

from familycoordbench.records import check, digest, json_bytes, store

from . import holdout, holdout_world
from .review import ReviewParser

PROTOCOL = "fcb-holdout-history/1"


def arguments(cli, *, required=False):
    cli.add_argument(
        "--prior",
        action="append",
        nargs=2,
        required=required,
        default=[],
        metavar=("ROUND", "COMMITMENT"),
        help="earlier private round and its recorded commitment, repeat for each round",
    )


def _compare(previous, source):
    """Run the ordinary overlap screen with the old groups before the new ones."""
    groups = previous["groups"]
    n = len(groups)
    report = holdout.audit(dict(source, groups=groups + source["groups"]))
    hits = []
    for row in report["overlaps"]:
        label, _, number = row["reference"].partition("/")
        if row["row"] <= n or label != "private" or int(number) > n:
            raise ValueError("check each source separately before comparing rounds")
        hits.append(
            {"row": row["row"] - n, "prior_row": int(number), "field": row["field"]}
        )
    return hits


def audit(source, prior):
    """Use the same public catalog and protocol. Never return text, paths or answer keys."""
    prior = list(prior)
    if not prior or holdout.mode(source) != "private":
        raise ValueError("a private draft and at least one private round are required")
    public = holdout.audit(source)
    if not public["clear"]:
        raise ValueError("clear the ordinary source check before comparing rounds")
    rounds = {}
    for folder, pin in prior:
        if (
            not isinstance(pin, str)
            or not re.fullmatch("[a-f0-9]{64}", pin)
            or pin in rounds
        ):
            raise ValueError("use a separate saved commitment per round")
        _, vault = holdout_world._frozen(folder, pin)
        old = vault["source"]
        if holdout.mode(old) != "private" or old["protocol"] != source["protocol"]:
            raise ValueError("incompatible earlier round")
        rounds[pin] = {"groups": len(old["groups"]), "matches": _compare(old, source)}
    rows = {hit["row"] for result in rounds.values() for hit in result["matches"]}
    return {
        "protocol": PROTOCOL,
        "mode": "private",
        "source_sha256": digest(source),
        "screen_sha256": digest(public),
        "groups": len(source["groups"]),
        "prior_rounds": len(rounds),
        "prior_groups": sum(r["groups"] for r in rounds.values()),
        "rounds": dict(sorted(rounds.items())),
        "overlap_groups": len(rows),
        "clear": not rows,
    }


def main(argv=None):
    cli = ReviewParser(prog="python -B -m study.holdout_history", description=__doc__)
    cli.add_argument("source", type=Path)
    arguments(cli, required=True)
    target = cli.add_mutually_exclusive_group(required=True)
    target.add_argument("--out", type=Path)
    target.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    try:
        data = audit(holdout._read(args.source), args.prior)
        if args.verify:
            check(args.verify, json_bytes(data))
        else:
            if any(
                args.out.resolve().is_relative_to(Path(folder).resolve())
                for folder, _ in args.prior
            ):
                raise ValueError("keep the report separate")
            store(args.out, data)
    except (
        ValueError,
        TypeError,
        OSError,
        LookupError,
        AttributeError,
        RuntimeError,
        OverflowError,
    ):
        cli.error(
            "Check the private draft against the public catalog first. Check prior rounds, recorded commitments and output."
        )
    print("Private rounds", data["prior_rounds"], "Prior groups", data["prior_groups"])
    print("New groups with overlap", data["overlap_groups"], "of", data["groups"])
    print("History report SHA-256", digest(data))
    return int(not data["clear"])


if __name__ == "__main__":
    raise SystemExit(main())
