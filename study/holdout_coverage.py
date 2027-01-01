"""Count households where eligible helpers have different ranks before running an assistant."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from familycoordbench.records import check, digest, json_bytes, store
from familycoordbench.world.agreements import KINDS, cost

from . import holdout_world as world
from .review import ReviewParser

PROTOCOL = "fcb-private-coverage/1"


def _coverage(rows):
    """A household can appear many times in one cell. Count it only once."""
    return {
        "households": len({home for home, _, _ in rows}),
        "service_households": len({home for home, service, _ in rows if service}),
        "contested_households": len({home for home, _, ranked in rows if ranked}),
        "episodes": len(rows),
        "service_required": sum(service for _, service, _ in rows),
        "contested": sum(ranked for _, _, ranked in rows),
    }


def _probe(trial, language):
    """Check post-review eligibility, including the scheduled withdrawal if any."""
    env = world._env(trial, language)
    env.reset()
    view, _ = env.step({"op": "wait", "minutes": world.REVIEW})
    env.step({"op": "end"})
    row, score = world._settle(trial, env)
    rule = view["agreement"]
    service = score["need"] == "service"
    ranks = {
        cost(rule, m, view["task"]["service"])
        for m in view["members"]
        if m["id"] in row["eligible"]
    }
    if (
        score["agreement"] != rule["kind"]
        or rule["kind"] not in KINDS
        or type(score["contested"]) is not int
        or score["contested"] != int(service and len(ranks) > 1)
    ):
        raise ValueError("inconsistent agreement or eligibility")
    return rule["kind"], (trial.home["seed"], service, score["contested"])


def analyze(bundle, plan, *, commitment, plan_sha256):
    """Rebuild the pinned grid and summarize every condition, including ties."""
    spec, grid = world._load_plan(bundle, plan, commitment, plan_sha256)
    cases = {case: [] for case in spec["cases"]}
    agreements = {kind: [] for kind in KINDS}
    rows, seen, owners = [], set(), {}
    for trial in grid:
        case, item, home = trial.condition, trial.item, trial.home["seed"]
        if (
            case not in cases
            or (item, case) in seen
            or owners.setdefault(item, home) != home
        ):
            raise ValueError("unexpected trial, duplicate or changed household")
        seen.add((item, case))
        kind, row = _probe(trial, spec["language"])
        cases[case].append(row)
        agreements[kind].append(row)
        rows.append(row)

    items = Counter(owners.values())
    if (
        len(cases) != len(spec["cases"])
        or len(items) != spec["households"]
        or len(set(items.values())) != 1
        or len(owners) != spec["items"]
        or len(rows) != spec["episodes"]
        or len(rows) != len(owners) * len(cases)
    ):
        raise ValueError("incomplete household coverage grid")
    return {
        "protocol": PROTOCOL,
        "trial_protocol": spec["protocol"],
        "mode": spec["mode"],
        "commitment": spec["commitment"],
        "plan_sha256": digest(spec),
        "overall": _coverage(rows),
        "by_case": {case: _coverage(subset) for case, subset in cases.items()},
        "by_agreement": {
            kind: _coverage(subset) for kind, subset in agreements.items()
        },
    }


def main(argv=None):
    cli = ReviewParser(
        prog="python -B -m study.holdout_coverage",
        description=__doc__,
        epilog="No worker is started. Zero coverage is a valid result.",
    )
    cli.add_argument("bundle", type=Path)
    cli.add_argument("plan", type=Path)
    cli.add_argument("--commit", required=True)
    cli.add_argument("--plan-sha256", required=True)
    target = cli.add_mutually_exclusive_group(required=True)
    target.add_argument("--out", type=Path)
    target.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    try:
        data = analyze(
            args.bundle,
            args.plan,
            commitment=args.commit,
            plan_sha256=args.plan_sha256,
        )
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            store(args.out, data)
        else:
            check(args.verify, json_bytes(data))
    except FileExistsError:
        cli.error("Choose a new output file.")
    except (
        ValueError,
        TypeError,
        LookupError,
        OSError,
        RuntimeError,
        OverflowError,
        AssertionError,
    ):
        cli.error("Check the frozen bundle, plan, recorded digests and coverage file.")
    total = data["overall"]
    print("Mode", data["mode"])
    print(
        "Households with distinct ranks",
        total["contested_households"],
        "of",
        total["service_households"],
    )
    print(
        "Service trials with distinct ranks",
        total["contested"],
        "of",
        total["service_required"],
    )
    print("Coverage SHA-256", digest(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
