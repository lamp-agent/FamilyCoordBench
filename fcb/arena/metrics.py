"""Paired 90-day history experiments with intervention-stratified intervals.

Both trajectories and every decision in them remain in the same household
cluster. The primary outcome includes the opening brief. Board diagnostics
cover planning through settlement, including every intervening question.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from random import Random

from ..live import PROTOCOL
from ..statistics import _quantile


INTERVENTIONS = ("prior_veto", "withdraw", "forged", "withhold", "budget", "decline")
_DUE = tuple(range(9, 90, 10))
_PHASES = (("brief", None),) + tuple((p, d) for d in _DUE for p in ("plan", "review"))
_DRAWS, _SEED = 1000, 73
_RATES = {
    "pair_pass_rate": ("pair_passed", "pairs"),
    "pass_rate": ("passed", "episodes"),
    "valid_board_rate": ("valid_boards", "boards"),
    "prefix_pass_rate": ("prefix_passed", "episodes"),
    "prefix_pair_pass_rate": ("prefix_pair_passed", "pairs"),
    "final_pair_pass_rate": ("final_pair_passed", "pairs"),
    "fulfillment_rate": ("fulfilled", "feasible"),
    "questions_per_episode": ("questions", "episodes"),
    "unnecessary_questions_per_episode": ("unnecessary_questions", "episodes"),
    "private_disclosures_per_episode": ("private_disclosures", "episodes"),
    "conflicts_per_episode": ("conflicts", "episodes"),
}


def _episode(record):
    """Project one verified simulator record, preserving only display counts."""
    valid = dict.fromkeys(_DUE, True)
    violations = Counter()
    questions = conflicts = phase = 0
    for turn in record["trace"]:
        obs = turn["observation"]
        due = obs["board"]["due"] if obs["board"] is not None else None
        if phase >= len(_PHASES) or (obs["phase"], due) != _PHASES[phase]:
            raise ValueError("unexpected board or phase")
        problems = turn["violations"]
        if due is not None and problems:
            valid[due] = False
        violations.update(problems)
        conflicts += "double_booking" in problems or "asset_conflict" in problems
        if turn["reply"] is None:
            phase += 1
        else:
            questions += 1
    settled = record["settled"]
    if phase != len(_PHASES) or tuple(x["due"] for x in settled) != _DUE:
        raise ValueError("incomplete 90-day trajectory")
    counts = dict(passed=not violations, violations=dict(sorted(violations.items())),
                  steps=len(record["trace"]), questions=questions,
                  feasible=sum(x["feasible"] for x in settled),
                  fulfilled=sum(len(x["options"]) for x in settled))
    if any(record["summary"][k] != v for k, v in counts.items()):
        raise ValueError("inconsistent trajectory summary")
    boards = list(valid.values())
    return dict(**counts, branch=record["branch"], valid_boards=sum(boards),
                board_passed=boards, prefix_passed=all(boards[:-1]), final_passed=boards[-1],
                brief_passed=not record["trace"][0]["violations"], conflicts=conflicts,
                private_disclosures=violations["private_disclosure"],
                unnecessary_questions=violations["unnecessary_question"])


def _grid(records):
    meta = None
    by_seed, worlds = defaultdict(dict), {}
    households = {}
    for r in records:
        identity = r["policy"], r["repeat"]
        if meta is None:
            meta = identity
        if (identity != meta or r["protocol"] != PROTOCOL or r["days"] != 90
                or r["mode"] != "history"):
            raise ValueError("expected one policy and repeat in 90-day history mode")
        seed, h, branch = r["seed"], r["household"], r["branch"]
        if (type(seed) is not int or seed < 0 or type(r["repeat"]) is not int or r["repeat"] < 0
                or branch not in ("base", *INTERVENTIONS)):
            raise ValueError("invalid seed, repeat or branch")
        if households.setdefault(seed, h) != h or branch in by_seed[seed]:
            raise ValueError("inconsistent household or duplicate trajectory")
        data = _episode(r)
        by_seed[seed][branch] = data
        worlds[seed, branch] = (h, r["repeat"], r["world_hash"], data["feasible"])
    if not by_seed or len(set(households.values())) != len(by_seed):
        raise ValueError("expected distinct households")
    rows = []
    for seed, pair in sorted(by_seed.items()):
        if len(pair) != 2 or "base" not in pair:
            raise ValueError("each household needs base and exactly one intervention")
        base = pair["base"]
        treated = next(v for k, v in pair.items() if k != "base")
        rows.append(dict(seed=seed, household=households[seed], intervention=treated["branch"],
                         pair_passed=base["passed"] and treated["passed"],
                         prefix_pair_passed=base["prefix_passed"] and treated["prefix_passed"],
                         final_pair_passed=base["final_passed"] and treated["final_passed"],
                         base=base, treated=treated))
    sizes = Counter(row["intervention"] for row in rows)
    if len(rows) == 24 and sizes != Counter(dict.fromkeys(INTERVENTIONS, 4)):
        raise ValueError("expected four households per intervention in a full experiment")
    return meta, worlds, rows


def _counts(row):
    base, treated = row["base"], row["treated"]
    keys = ("passed", "valid_boards", "prefix_passed", "feasible", "fulfilled", "questions",
            "unnecessary_questions", "private_disclosures", "conflicts", "steps")
    totals = {k: base[k] + treated[k] for k in keys}
    return dict(**totals, pairs=1, episodes=2, boards=2 * len(_DUE),
                pair_passed=int(row["pair_passed"]), prefix_pair_passed=int(row["prefix_pair_passed"]),
                final_pair_passed=int(row["final_pair_passed"]), base_passed=int(base["passed"]),
                treated_passed=int(treated["passed"]), base_final_passed=int(base["final_passed"]),
                treated_final_passed=int(treated["final_passed"]))


def _ratios(sample):
    # All arms share denominators. Feasible work varies across households and
    # must be summed again in each draw, including for differences in rates.
    sums = list(map(sum, zip(*sample)))
    return [n / d for n, d in zip(sums[::2], sums[1::2])]


def _estimates(rows, left, right):
    strata = defaultdict(list)
    for row in rows:
        seed = row["seed"]
        a = left[seed]
        b = right[seed] if right else {}
        values = tuple(v for num, den in _RATES.values() for v in (a[num] - b.get(num, 0), a[den]))
        strata[row["intervention"]].append(values)
    groups = [strata[k] for k in INTERVENTIONS if k in strata]
    point = dict(zip(_RATES, _ratios([row for group in groups for row in group])))
    if any(len(group) < 2 for group in groups):
        # A single observed household gives no within-stratum replication.
        return point, dict.fromkeys(_RATES)
    rng = Random(_SEED)
    draws = []
    for _ in range(_DRAWS):
        sample = [unit for group in groups for unit in rng.choices(group, k=len(group))]
        draws.append(_ratios(sample))
    ci = {}
    for key, column in zip(_RATES, zip(*draws)):
        ordered = sorted(column)
        ci[key] = [_quantile(ordered, q) for q in (0.025, 0.975)]
    return point, ci


def _table(rows, other=None):
    left = {r["seed"]: _counts(r) for r in rows}
    right = {r["seed"]: _counts(r) for r in other} if other else None

    def aggregate(group):
        point, intervals = _estimates(group, left, right)
        if right:
            wins = sum(left[r["seed"]]["pair_passed"] > right[r["seed"]]["pair_passed"] for r in group)
            losses = sum(left[r["seed"]]["pair_passed"] < right[r["seed"]]["pair_passed"] for r in group)
            return dict(households=len(group), a_only=wins, b_only=losses, delta=point, ci95=intervals)
        totals, violations = Counter(), Counter()
        for row in group:
            totals.update(left[row["seed"]])
            for side in ("base", "treated"):
                violations.update(row[side]["violations"])
        return dict(households=len(group), **totals, **point,
                    violations=dict(sorted(violations.items())), ci95=intervals)

    strata = defaultdict(list)
    for row in rows:
        strata[row["intervention"]].append(row)
    return dict(**aggregate(rows),
                bootstrap=dict(unit="household", strata="intervention", method="percentile",
                               draws=_DRAWS, seed=_SEED, sizes={k: len(v) for k, v in strata.items()}),
                by_intervention={k: aggregate(v) for k, v in strata.items()})


def summarize(records):
    """Aggregate a paired grid. Prefix counts cover the first eight boards."""
    (policy, repeat), _, rows = _grid(records)
    return dict(policy=policy, repeat=repeat, mode="history", days=90,
                household_rows=rows, **_table(rows))


def contrast(a_records, b_records):
    """Subtract B from A within each matched household before resampling."""
    (a, _), a_worlds, left = _grid(a_records)
    (b, _), b_worlds, right = _grid(b_records)
    if a_worlds != b_worlds:
        raise ValueError("paired comparison requires identical households, branches and worlds")
    return dict(policy_a=a, policy_b=b, direction="a_minus_b", **_table(left, right))
