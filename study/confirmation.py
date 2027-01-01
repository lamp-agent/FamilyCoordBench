"""Compare previously recorded model readings with a rebuilt review round, offline."""

from __future__ import annotations

import re
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from familycoordbench.experiments import intentions
from familycoordbench.records import check, digest, json_bytes, store

from . import distribution, review_round
from . import resident_review as members
from .confirmation_counts import summarize
from .review import MODES, ReviewParser, compact, load_rows

VERSION = "fcb-confirmation/1"
RESULTS = Path(__file__).resolve().parents[1] / "results"
READINGS = RESULTS / "intentions"
PLAN = RESULTS / "confirmation-plan.json"


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _design():
    """Bind the exact strings, exposed wording and complete two-order model panel."""
    groups = members.groups()
    slots = {text: cells for group in groups.values() for text, cells in group.items()}
    eligible = sorted(
        t
        for t, cells in slots.items()
        if len({members.EXPECTED[intent] for _, _, intent in cells}) == 1
    )
    _require(
        (len(slots), sum(map(len, slots.values())), len(eligible)) == (64, 72, 63)
        and list(intentions.ORDERS) == ["original", "rotate"]
        and len(intentions.GGUF) == 10
        and distribution.FORMAT == 2
        and members.OPTIONS["reading"] == distribution._ATTITUDE,
        "unexpected comparison design",
    )
    intentions.finalize(READINGS, verify=True)
    choices = {}
    keys = {(text, order) for text in slots for order in intentions.ORDERS}
    for alias in intentions.GGUF:
        decoded = intentions.decisions(READINGS, alias)
        choices[alias] = {
            (t, o): v for (lang, t, o), v in decoded.items() if lang == "zh"
        }
        _require(choices[alias].keys() == keys, "incomplete model panel")
    plan = {
        "protocol": VERSION,
        "distribution": distribution.VERSION,
        "review": review_round.VERSION,
        "materials_sha256": members.MATERIAL,
        "eligible_sha256": digest(eligible),
        "comparison": "Did the person already agree? Treat a reading separately from permission to act.",
        "question": members.QUESTION,
        "wording": members.OPTIONS["reading"],
        "language": "zh",
        "models": list(choices),
        "orders": list(intentions.ORDERS),
        "experiment": intentions.PROTOCOL,
        "archive_sha256": sha256((READINGS / "manifest.json").read_bytes()).hexdigest(),
        "choices_sha256": digest(
            {
                k: sorted((t, o, c) for (t, o), c in v.items())
                for k, v in choices.items()
            }
        ),
        "positions": 72,
        "distinct_messages": 64,
        "maximum_compared": 63,
        "exclusion": "Remove conflicting three-way origins before binarizing. Count exact wording once.",
        "primary": "Initial agreement on the same definite three-way reading. No judge substitutions.",
        "secondary": "Also include disagreements resolved by an independent third reading.",
        "reference": {"confirm": True, "ask": False, "stop": False},
        "decision": {"yes": True, "check": False, "decline": False, "unclear": False},
        "missing": "No reference for unresolved, skipped or unclear human readings.",
        "denominators": {
            "false_confirmation": "not_confirmed",
            "missed_confirmation": "confirmed",
            "unclear": "compared",
            "paired": "compared",
            "zero": "undefined",
        },
        "output": "Private aggregate counts for each model and order. No pooled model or reader ranking.",
    }
    return plan, groups, choices


def plan(path=PLAN, *, verify=True):
    spec, _, _ = _design()
    if verify:
        check(path, json_bytes(spec))
    else:
        store(path, spec)
    return sha256(json_bytes(spec)).hexdigest()


def _items(admin, groups):
    """Use only freshly reconstituted ballots. A judge can resolve one field alone."""
    for n, expected in groups.items():
        group = f"members-{n:02d}"
        directory = admin / "adjudicated" / group
        if not directory.exists():
            directory = admin / "initial" / group
        rows = list(load_rows(directory / "items.jsonl"))
        _require(
            len(rows) == len(expected)
            and digest({r["text"]: r["slots"] for r in rows}) == digest(expected),
            "wrong message panel",
        )
        yield from rows


def _status(mode, stats):
    if mode == "demo":
        return "demonstration_only"
    if not stats["current"]["compared"]:
        return "no_comparable_readings"
    if not stats["initial"]["compared"]:
        return "adjudication_only"
    return "operator_declared_human_participation_unverified"


def analyze(
    source,
    package,
    inbox,
    round_dir,
    out,
    *,
    expected_digest,
    expected_round_digest,
    expected_plan_digest,
    mode="demo",
    judges=None,
    verify=False,
):
    """Rebuild all twelve forms and match the original round before extracting counts."""
    inputs = [Path(p) for p in (source, package, inbox, round_dir)]
    if judges is not None:
        inputs.append(Path(judges))
    out = Path(out)
    members._private(mode, *inputs, out, out.parent)
    for value in (expected_digest, expected_round_digest, expected_plan_digest):
        _require(
            isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value),
            "record all three digests first",
        )
    spec, groups, choices = _design()
    check(PLAN, json_bytes(spec))
    _require(
        sha256(json_bytes(spec)).hexdigest() == expected_plan_digest,
        "comparison plan mismatch",
    )
    if verify:
        _require(out.is_dir() and not out.is_symlink(), "missing comparison")
    else:
        distribution._new(out, *inputs)
        out.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with TemporaryDirectory(prefix=".confirmation-", dir=out.parent) as work:
        fresh = Path(work) / "round"
        report, receipt = review_round._build(
            fresh, *inputs[:3], mode, expected_digest, judges,
            original_member_order=review_round._original_order(inputs[3]),
        )
        _require(receipt == expected_round_digest, "round digest mismatch")
        review_round._compare(fresh, inputs[3])
        stats = summarize(_items(fresh / "admin", groups), choices)
        previous = report["studies"]["members"]["comparison"]
        for stage in ("initial", "current"):
            reference = previous[stage]["messages"]
            _require(
                stats["ambiguous_origin"] == reference["ambiguous_origin"] == 1
                and stats[stage]["compared"] == reference["compared"],
                "coverage mismatch",
            )
        status = _status(mode, stats)
        result = dict(
            protocol=VERSION,
            mode=mode,
            status=status,
            verified_human_participation=False,
            plan_sha256=expected_plan_digest,
            binding_sha256=digest([spec, receipt]),
            **stats,
        )
        stage = Path(work) / "comparison"
        stage.mkdir(mode=0o700)
        store(stage / "report.json", result)
        if verify:
            review_round._compare(stage, out)
        else:
            distribution._new(out, *inputs)
            stage.rename(out)
    return result


def main(argv=None):
    cli = ReviewParser(description=__doc__)
    tasks = cli.add_subparsers(dest="command", required=True)
    spec = tasks.add_parser("plan")
    action = spec.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path)
    action.add_argument("--verify", type=Path)
    for name in ("score", "verify"):
        sub = tasks.add_parser(name)
        for arg in ("source", "package", "inbox", "round_dir", "out"):
            sub.add_argument(arg, type=Path)
        sub.add_argument("--mode", choices=MODES, default="demo")
        sub.add_argument("--judges", type=Path)
        sub.add_argument("--digest", dest="expected_digest", required=True)
        sub.add_argument("--round-digest", dest="expected_round_digest", required=True)
        sub.add_argument("--plan-digest", dest="expected_plan_digest", required=True)
    args = vars(cli.parse_args(argv))
    command = args.pop("command")
    try:
        if command == "plan":
            print(
                plan(args["verify"] or args["out"], verify=args["verify"] is not None)
            )
            return
        result = analyze(**args, verify=command == "verify")
        print(
            compact(
                {
                    k: result[k]
                    for k in ("mode", "status", "verified_human_participation")
                }
            )
        )
    except (ValueError, TypeError, KeyError, IndexError, OSError, RuntimeError):
        cli.error(
            "Check the plan, saved digests, model archive, review mode, storage and complete returns."
        )


if __name__ == "__main__":
    main()
