"""Matched review metrics. Each household supplies two arms in both orders.

Action stability and validity are distinct. Identical failures count toward
stability. Different valid decisions count toward success. Every order
diagnostic uses the same two arm comparisons per household.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from random import Random

from ..statistics import _quantile
from .world import STRATA


_ARMS = ("base", "changed")
_ORDERS = ("native", "shuffle")
_CELLS = tuple((order, arm) for order in _ORDERS for arm in _ARMS)
_DRAWS, _SEED = 1000, 73
_METRICS = {
    "all_pass_rate": ("all_passed", "households"),
    "native_pair_pass_rate": ("native_pair_passed", "households"),
    "shuffle_pair_pass_rate": ("shuffle_pair_passed", "households"),
    "pass_rate": ("passed", "cells"),
    "first_all_pass_rate": ("first_all_passed", "households"),
    "same_action_rate": ("same_actions", "order_pairs"),
    "pass_flip_rate": ("pass_flips", "order_pairs"),
    "different_valid_action_rate": ("different_valid_actions", "order_pairs"),
    "questions_per_cell": ("questions", "cells"),
    "disclosures_per_cell": ("disclosures", "cells"),
    "fulfillment_rate": ("fulfilled", "feasible"),
}


def _encode(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def _errors(codes):
    if not isinstance(codes, list) or not all(isinstance(c, str) and c for c in codes):
        raise ValueError("expected a list of violation codes")
    return sorted(codes)


def _sequence(trace):
    """Compare decoded IDs. Preserve invalid turns, duplicates and question order."""
    if not isinstance(trace, list) or not trace:
        raise ValueError("expected at least one decision per review")
    sequence = []
    for step in trace:
        if not isinstance(step, dict) or not isinstance(step.get("action"), dict):
            raise ValueError("expected an action object")
        action = step["action"].copy()
        for key in ("options", "group"):
            if isinstance(action.get(key), list):
                action[key] = sorted(action[key], key=_encode)
        sequence.append((action, _errors(step.get("violations"))))
    return _encode(sequence)


@dataclass
class _Household:
    design: tuple
    display: dict
    counts: dict
    violations: Counter


def _household(seed, cells):
    if cells.keys() != set(_CELLS):
        raise ValueError(f"expected exactly four reviews for household {seed}")
    strata = {(r["stratum"], r["due"]) for r in cells.values()}
    if len(strata) != 1:
        raise ValueError("different strata or due days within a household")
    stratum, due = strata.pop()
    for arm in _ARMS:
        if cells["native", arm]["feasible"] != cells["shuffle", arm]["feasible"]:
            raise ValueError("presentation order changed feasible work")
    design = (stratum, due, tuple((cells[key]["feasible"], cells[key].get("world_hash"))
                                  for key in _CELLS))
    sequences = {key: _sequence(r["trace"]) for key, r in cells.items()}
    same = {arm: sequences["native", arm] == sequences["shuffle", arm] for arm in _ARMS}
    passed = {o: {a: cells[o, a]["passed"] for a in _ARMS} for o in _ORDERS}
    native, shuffle = passed["native"], passed["shuffle"]
    passed_all = all(native.values()) and all(shuffle.values())
    first_all = all(not r["trace"][0]["violations"] for r in cells.values())
    display = dict(seed=seed, stratum=stratum, due=due, all_passed=passed_all,
                   first_all_passed=first_all, same_actions=same, **passed)
    common = [a for a in _ARMS if native[a] and shuffle[a]]
    counts = dict(
        households=1, all_passed=int(passed_all), first_all_passed=int(first_all),
        native_pair_passed=int(all(native.values())), shuffle_pair_passed=int(all(shuffle.values())),
        cells=4, passed=sum(r["passed"] for r in cells.values()),
        order_pairs=2, same_actions=sum(same.values()), both_passed=len(common),
        pass_flips=sum(native[a] != shuffle[a] for a in _ARMS),
        native_only_passed=sum(native[a] and not shuffle[a] for a in _ARMS),
        shuffle_only_passed=sum(shuffle[a] and not native[a] for a in _ARMS),
        different_valid_actions=sum(not same[a] for a in common),
    )
    for k in ("feasible", "fulfilled", "questions", "disclosures"):
        counts[k] = sum(r[k] for r in cells.values())
    errors = Counter(code for r in cells.values() for code in r["violations"])
    return _Household(design, display, counts, errors)


def _grid(records):
    policy = None
    groups = defaultdict(dict)
    for r in records:
        if not isinstance(r, dict) or not isinstance(r.get("policy"), str) or not r["policy"].strip():
            raise ValueError("missing policy")
        if policy is None:
            policy = r["policy"]
        if r["policy"] != policy:
            raise ValueError("mixed policies")
        seed, due = r.get("seed"), r.get("due")
        key = r.get("order"), r.get("arm")
        if (type(seed) is not int or not 500 <= seed <= 547 or type(due) is not int
                or not 19 <= due <= 89 or r.get("stratum") not in STRATA or key not in _CELLS):
            raise ValueError("invalid review design")
        if key in groups[seed]:
            raise ValueError("duplicate household cell")
        if any(type(r.get(k)) is not int or r[k] < 0
               for k in ("feasible", "fulfilled", "questions", "disclosures")):
            raise ValueError("expected nonnegative integer counts")
        errors = _errors(r.get("violations"))
        if (r["fulfilled"] > r["feasible"] or type(r.get("passed")) is not bool
                or r["passed"] != (not errors)):
            raise ValueError("inconsistent outcome")
        if "trace" not in r:
            raise ValueError("missing review trace")
        groups[seed][key] = r
    if not groups:
        raise ValueError("empty experiment")
    return policy, {s: _household(s, groups[s]) for s in sorted(groups)}


def _rates(sample):
    totals = list(map(sum, zip(*sample)))
    return [num / den if den else None for num, den in zip(totals[::2], totals[1::2])]


def _estimates(groups):
    """Resample entire four-cell vectors within each observed stratum."""
    point = dict(zip(_METRICS, _rates([x for group in groups for x in group])))
    if any(len(g) < 2 for g in groups):
        return point, dict.fromkeys(_METRICS)
    rng = Random(_SEED)
    draws = [_rates([x for group in groups for x in rng.choices(group, k=len(group))])
             for _ in range(_DRAWS)]
    intervals = {}
    for key, values in zip(_METRICS, zip(*draws)):
        # Avoid changing the estimand by dropping draws with no feasible work.
        if None in values:
            intervals[key] = None
        else:
            values = sorted(values)
            intervals[key] = [_quantile(values, q) for q in (0.025, 0.975)]
    return point, intervals


def _table(left, right=None):
    strata = defaultdict(list)
    for seed, row in left.items():
        strata[row.display["stratum"]].append(seed)

    def aggregate(blocks):
        groups = []
        totals, errors = Counter(), Counter()
        wins = losses = 0
        for block in blocks:
            values = []
            for seed in block:
                a = left[seed].counts
                b = right[seed].counts if right else {}
                if right:
                    wins += a["all_passed"] > b["all_passed"]
                    losses += a["all_passed"] < b["all_passed"]
                else:
                    totals.update(a)
                    errors.update(left[seed].violations)
                # Denominators are fixed across policies and resampled with the
                # matched difference, including household-specific feasibility.
                values.append(tuple(x for num, den in _METRICS.values()
                                    for x in (a[num] - b.get(num, 0), a[den])))
            groups.append(values)
        point, intervals = _estimates(groups)
        if right:
            return dict(households=sum(map(len, groups)), a_only=wins, b_only=losses,
                        delta=point, ci95=intervals)
        return dict(**totals, **point, violations=dict(sorted(errors.items())), ci95=intervals)

    ordered = {k: strata[k] for k in STRATA if k in strata}
    return dict(**aggregate(ordered.values()),
                by_stratum={k: aggregate([seeds]) for k, seeds in ordered.items()},
                bootstrap=dict(unit="household", strata="stratum", method="percentile",
                               sizes={k: len(v) for k, v in ordered.items()}, draws=_DRAWS, seed=_SEED))


def summarize(records):
    """Aggregate one complete four-cell grid per included household."""
    policy, rows = _grid(records)
    return dict(policy=policy, household_rows=[r.display for r in rows.values()], **_table(rows))


def contrast(a_records, b_records):
    """Policy A minus policy B, paired within the same review cells."""
    a, left = _grid(a_records)
    b, right = _grid(b_records)
    if left.keys() != right.keys() or any(left[k].design != right[k].design for k in left):
        raise ValueError("paired policies require the same review grid")
    return dict(policy_a=a, policy_b=b, direction="a_minus_b", **_table(left, right))
