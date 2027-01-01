"""Pair conditions or two assistants within each household by replaying sealed trials."""

from __future__ import annotations

import zlib
from collections import Counter, defaultdict
from math import fsum
from pathlib import Path

from familycoordbench.analysis.paired import _interval
from familycoordbench.records import check, digest, json_bytes, store

from . import holdout_world as world
from .review import ReviewParser

PROTOCOL = "fcb-private-contrasts/1"
POSITIONS_PROTOCOL = "fcb-private-contrasts/2"
AMENDMENTS_PROTOCOL = "fcb-private-contrasts/3"
REPS, SEED = 2000, 73
QUALITY = ("clean", "agreed_clean")
TRANSITIONS = {
    (1, 1): "both",
    (1, 0): "first_only",
    (0, 1): "second_only",
    (0, 0): "neither",
}
PER_HOME = 3
NON_SERVICE = {"stand_down", "blocked"}


def _estimate(values):
    # Divide once per home. Never treat the instructions as independent samples.
    bounds = _interval(values, REPS, SEED)
    return {
        "mean": round(fsum(values) / len(values), 8),
        "ci95": None if bounds is None else [round(x, 8) for x in bounds],
    }


def _contrast(observations, households, per_home):
    """Consume (home, first, second) triples. Do not save household identifiers."""
    counts, totals = Counter(), defaultdict(Counter)
    for home, first, second in observations:
        if (
            type(first) is not int
            or type(second) is not int
            or (first, second) not in TRANSITIONS
        ):
            raise ValueError("expected binary outcomes")
        cell = TRANSITIONS[first, second]
        counts[cell] += 1
        totals[home][cell] += 1
    if (
        not totals
        or len(totals) != households
        or any(sum(row.values()) != per_home for row in totals.values())
    ):
        raise ValueError("incomplete household pairing")
    ordered = [totals[key] for key in sorted(totals)]
    changes = [row["first_only"] - row["second_only"] for row in ordered]
    return {
        "households": households,
        "pairs": households * per_home,
        "counts": {label: counts[label] for label in TRANSITIONS.values()},
        "higher": sum(d > 0 for d in changes),
        "tied": changes.count(0),
        "lower": sum(d < 0 for d in changes),
        "difference": _estimate([d / per_home for d in changes]),
        "discordance": _estimate(
            [(r["first_only"] + r["second_only"]) / per_home for r in ordered]
        ),
    }


def _within(rows, households, first, second, *, same_final=False):
    paired = defaultdict(dict)
    for (home, item, case), row in rows.items():
        if case not in (first, second):
            continue
        key = (home, row["final"] if same_final else item)
        if case in paired[key]:
            raise ValueError("duplicate condition in pair")
        paired[key][case] = row
    if any(set(pair) != {first, second} for pair in paired.values()):
        raise ValueError("incomplete condition pair")
    return {
        "first": first,
        "second": second,
        "match": "final" if same_final else "initial",
        "metrics": {
            metric: _contrast(
                (
                    (home, p[first][metric], p[second][metric])
                    for (home, _), p in paired.items()
                ),
                households,
                PER_HOME,
            )
            for metric in QUALITY
        },
    }


def _one(bundle, archive, commitment, plan_sha256, report_sha256):
    if not report_sha256:
        raise ValueError("pin the report before comparing")
    rows = {}

    def collect(trial, score, failure):
        key = trial.home["seed"], trial.item, trial.condition
        if key in rows:
            raise ValueError("duplicate episode")
        rows[key] = {
            "final": digest(trial.day.revision or trial.day.task),
            "service": score["need"] == "service",
            "worker_failure": int(failure is not None),
            **{
                metric: 0 if failure is not None else int(score[metric])
                for metric in (*QUALITY, "served")
            },
        }

    verified = world._replay(
        bundle, archive, commitment, plan_sha256, report_sha256, observe=collect
    )
    total, cases = verified["overall"], verified["by_case"]
    protocol = verified["protocol"]
    withdrawals = verified.get("withdrawals")
    conditions, pairs = world._layout(protocol, withdrawals)
    homes = total["households"]
    if set(cases) != set(conditions) or any(
        row["service"] != (case not in NON_SERVICE)
        for (_, _, case), row in rows.items()
    ):
        raise ValueError("inconsistent conditions or service requirements")
    for name, aggregate in [("overall", total), *cases.items()]:
        subset = [
            row for (_, _, case), row in rows.items() if name in ("overall", case)
        ]
        if (
            len(subset) != aggregate["episodes"]
            or sum(r["service"] for r in subset) != aggregate["service_required"]
            or sum(r["worker_failure"] for r in subset) != aggregate["worker_failures"]
            or any(
                sum(r[k] for r in subset) != aggregate[k] for k in (*QUALITY, "served")
            )
            or any(
                sum(r[k] for r in subset if r["service"]) != aggregate[k + "_service"]
                for k in QUALITY
            )
        ):
            raise ValueError("inconsistent marginal totals")
    within = [_within(rows, homes, *pair) for pair in pairs]
    final_pairs = [("steady", "amend")]
    if protocol == world.AMENDMENTS_PROTOCOL:
        final_pairs = [("steady", rev) for rev in world.REVISIONS] + [world.REVISIONS]
    within.extend(_within(rows, homes, *pair, same_final=True) for pair in final_pairs)
    # The new analysis must agree with every transition table in the original receipt.
    for row, published in zip(
        within,
        verified["paired_clean"] + verified["paired_clean_same_final"],
        strict=True,
    ):
        cell = row["metrics"]["clean"]["counts"]
        if published != {"first": row["first"], "second": row["second"], **cell}:
            raise ValueError("inconsistent clean transitions")
    return (
        verified["mode"],
        {
            "report_sha256": report_sha256,
            "worker_failures": total["worker_failures"],
            "conditions": within,
        },
        rows,
        homes,
        protocol,
        withdrawals,
    )


def _both_revisions(first, second, households):
    """One success requires that both alternatives succeed for the same initial instruction."""
    keys = [(h, item) for h, item, case in first if case == world.REVISIONS[0]]

    def joint(rows, home, item, metric):
        outcomes = (rows[home, item, rev][metric] for rev in world.REVISIONS)
        return int(any(outcomes) if metric == "worker_failure" else all(outcomes))

    return {
        metric: _contrast(
            (
                (h, joint(first, h, i, metric), joint(second, h, i, metric))
                for h, i in keys
            ),
            households,
            PER_HOME,
        )
        for metric in (*QUALITY, "worker_failure", "served")
    }


def _between(first, second, households, protocol=world.PROTOCOL, withdrawals=None):
    if first.keys() != second.keys() or any(
        first[k]["final"] != second[k]["final"]
        or first[k]["service"] != second[k]["service"]
        for k in first
    ):
        raise ValueError("expected the same trials and service requirements")
    cases, _ = world._layout(protocol, withdrawals)
    service_cases = set(cases) - NON_SERVICE
    output = {}
    for group in ("all", "service", *cases):
        if group == "all":
            keys, size = first.keys(), PER_HOME * len(cases)
        elif group == "service":
            keys = [k for k in first if first[k]["service"]]
            size = PER_HOME * len(service_cases)
        else:
            keys, size = [k for k in first if k[2] == group], PER_HOME
        metrics = [*QUALITY, "worker_failure"]
        if group == "service" or group in service_cases:
            metrics.append("served")
        output[group] = {
            metric: _contrast(
                ((k[0], first[k][metric], second[k][metric]) for k in keys),
                households,
                size,
            )
            for metric in metrics
        }
    if protocol == world.AMENDMENTS_PROTOCOL:
        output["both_revisions"] = _both_revisions(first, second, households)
    return output


def analyze(
    bundle,
    archive,
    *,
    commitment,
    plan_sha256,
    report_sha256,
    other=None,
    other_report_sha256=None,
):
    """Verify every archive against independent pins before returning any aggregate."""
    if (other is None) != (other_report_sha256 is None):
        raise ValueError("supply both the second archive and its digest")
    mode, run, first, homes, protocol, withdrawals = _one(
        bundle, archive, commitment, plan_sha256, report_sha256
    )
    result = {
        "protocol": {
            world.PROTOCOL: PROTOCOL,
            world.POSITIONS_PROTOCOL: POSITIONS_PROTOCOL,
            world.AMENDMENTS_PROTOCOL: AMENDMENTS_PROTOCOL,
        }[protocol],
        "mode": mode,
        "commitment": commitment,
        "plan_sha256": plan_sha256,
        "households": homes,
        "bootstrap": {"unit": "household", "draws": REPS, "seed": SEED},
        "runs": [run],
    }
    if protocol == world.AMENDMENTS_PROTOCOL:
        result.update(withdrawals=withdrawals, amendments="both")
    if other is not None:
        alt_mode, other_run, second, n, alt_protocol, alt_withdrawals = _one(
            bundle, other, commitment, plan_sha256, other_report_sha256
        )
        if (alt_mode, n, alt_protocol, alt_withdrawals) != (
            mode,
            homes,
            protocol,
            withdrawals,
        ):
            raise ValueError("different plans")
        result["runs"].append(other_run)
        result["between"] = _between(first, second, homes, protocol, withdrawals)
    return result


def main(argv=None):
    cli = ReviewParser(
        prog="python -B -m study.holdout_contrasts",
        description=__doc__,
        epilog="Differences are first minus second. No worker is started. Exit 1 if any worker failed.",
    )
    cli.add_argument("bundle", type=Path)
    cli.add_argument("archive", type=Path)
    cli.add_argument("--commit", required=True)
    cli.add_argument("--plan-sha256", required=True)
    cli.add_argument("--report-sha256", required=True)
    cli.add_argument(
        "--other", type=Path, help="second run in a separate archive directory"
    )
    cli.add_argument("--other-report-sha256")
    target = cli.add_mutually_exclusive_group(required=True)
    target.add_argument("--out", type=Path)
    target.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    try:
        # Two deterministic runs may have identical reports. Check the directories
        # before either replay, including when verifying a saved comparison.
        if args.other is not None and args.archive.samefile(args.other):
            cli.error(
                "Both archives refer to the same directory. Choose a separate run for --other."
            )
        data = analyze(
            args.bundle,
            args.archive,
            commitment=args.commit,
            plan_sha256=args.plan_sha256,
            report_sha256=args.report_sha256,
            other=args.other,
            other_report_sha256=args.other_report_sha256,
        )
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            store(args.out, data)
        else:
            check(args.verify, json_bytes(data))
    except (FileNotFoundError, NotADirectoryError):
        cli.error(
            "A required file or directory is missing. Check the input and output paths."
        )
    except OSError:
        cli.error("Could not access the files. Check permissions and storage.")
    except (
        ValueError,
        TypeError,
        LookupError,
        EOFError,
        RuntimeError,
        OverflowError,
        zlib.error,
    ):
        cli.error(
            "Check the frozen bundle, archive(s), recorded digests and output. Input values are hidden."
        )
    print(
        "Mode",
        data["mode"],
        "Households",
        data["households"],
        "Runs",
        len(data["runs"]),
    )
    print("Contrasts SHA-256", digest(data))
    failures = sum(run["worker_failures"] for run in data["runs"])
    print("Worker failures", failures)
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
