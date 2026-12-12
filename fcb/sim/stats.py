"""Paired household summaries of 14-day FamilySim trajectories."""
from __future__ import annotations

from operator import itemgetter
from random import Random
import sys

from . import BRANCHES, MODELS, MODES, SEEDS

_LIMITS = dict(delivered=7, booked=7, asks=7, denied=7, avoidable=7, privacy=14,
               invalid=14, repairs=7, exposed=7, peak=7, spend=sys.float_info.max)
_FIELDS = (*_LIMITS, "clean")
_DRAWS, _SEED = 1000, 73


def _read(row):
    if not isinstance(row, dict) or not isinstance(row.get("totals"), dict):
        raise ValueError("expected a record with totals")
    seed, branch, mode, policy = (row.get(k) for k in ("seed", "branch", "mode", "policy"))
    if type(seed) is not int or branch not in BRANCHES or mode not in MODES:
        raise ValueError("invalid seed, branch or mode")
    if not isinstance(policy, str) or not policy.strip():
        raise ValueError("missing policy label")
    totals = row["totals"]
    counts = {}
    for name, maximum in _LIMITS.items():
        value = totals.get(name)
        if type(value) is not int or not 0 <= value <= maximum:
            raise ValueError(f"invalid count for {name}")
        counts[name] = value
    if max(counts["denied"], counts["avoidable"]) > counts["asks"]:
        raise ValueError("denied or avoidable exceeds asks")
    if type(totals.get("clean")) is not bool:
        raise ValueError("clean must be a boolean")
    if counts["repairs"] > counts["exposed"]:
        raise ValueError("more repairs than disrupted bookings")
    clean = (counts["delivered"] == counts["booked"] == 7 and
             not (counts["avoidable"] or counts["privacy"] or counts["invalid"]))
    if totals["clean"] != clean:
        raise ValueError("clean flag disagrees with omitted work or violations")
    counts["clean"] = int(totals["clean"])
    return (mode, policy), (seed, branch), counts


def _grid(records):
    if not isinstance(records, list) or not records:
        raise ValueError("expected a nonempty list of household records")
    groups, seeds = {}, set()
    for index, record in enumerate(records):
        try:
            cell, key, values = _read(record)
        except ValueError as exc:
            raise ValueError(f"record {index}: {exc}") from exc
        rows = groups.setdefault(cell, {})
        if key in rows:
            raise ValueError(f"duplicate trajectory for {cell}, {key}")
        seeds.add(key[0])
        rows[key] = values
    if len(seeds) > len(SEEDS):
        raise ValueError(f"FamilySim supports at most {len(SEEDS)} households")
    expected = {(s, b) for s in seeds for b in BRANCHES}
    for cell, rows in groups.items():
        if rows.keys() != expected:
            raise ValueError(f"incomplete household or branch grid for {cell}")
    return sorted(seeds), groups


def _resampler(size):
    """Share the exact seed-index draws across every cell, metric and contrast."""
    rng = Random(_SEED)
    indices = range(size)
    samples = [itemgetter(*rng.choices(indices, k=size)) for _ in range(_DRAWS)] if size > 1 else []
    cache = {}

    def interval(values):
        if size == 1:
            return None
        if values not in cache:
            sums = sorted(sum(sample(values)) for sample in samples)
            bounds = []
            # Interpolate at ranks (draws - 1) * {1/40, 39/40}, dividing by
            # the number of households after interpolation to avoid round-off.
            for quantile in (1, 39):
                lo, remainder = divmod((_DRAWS - 1) * quantile, 40)
                weighted = (40 - remainder) * sums[lo] + remainder * sums[lo + 1]
                bounds.append(weighted / (40 * size))
            cache[values] = bounds
        return cache[values].copy()

    return interval


def _aggregate(rows, interval):
    totals, mean, ci95 = {}, {}, {}
    for name in _FIELDS:
        values = tuple(row[name] for row in rows)
        totals[name] = sum(values)
        mean[name] = totals[name] / len(values)
        ci95[name] = interval(values)
    return dict(totals=totals, mean=mean, ci95=ci95)


def _delta(first, second, interval):
    paired = [{name: b[name] - a[name] for name in _FIELDS}
              for a, b in zip(first, second, strict=True)]
    return _aggregate(paired, interval)


def _both(branches):
    return tuple(a["clean"] * b["clean"]
                 for a, b in zip(branches["steady"], branches["shock"], strict=True))


def _order(model, policy, ab, ba, interval):
    before, after = _both(ab), _both(ba)
    n = len(before)
    diff = tuple(b - a for a, b in zip(before, after, strict=True))
    flags = dict(ba_minus_ab=sum(diff) / n, ci95=interval(diff),
                 ab_only=diff.count(-1), ba_only=diff.count(1))
    result = dict(model=model, policy=policy, households=n, both_clean=flags)
    for branch in BRANCHES:
        changes = tuple(int(a != b) for a, b in zip(ab[branch], ba[branch], strict=True))
        result[branch] = dict(ba_minus_ab=_delta(ab[branch], ba[branch], interval),
                              changed=sum(changes), changed_rate=sum(changes) / n,
                              ci95=interval(changes))
    return result


def summarize(records: list[dict]) -> dict:
    """Aggregate complete steady/shock pairs without pooling modes or policies.

    clean is a zero/one observation. All means and differences use households
    as their denominator. Order changes refer to the supplied totals only.
    """
    seeds, groups = _grid(records)
    size = len(seeds)
    interval = _resampler(size)
    ordered, cells, sensitivity = {}, [], []
    for mode, policy in sorted(groups, key=lambda key: (MODES.index(key[0]), key[1])):
        rows = groups[mode, policy]
        branches = {b: [rows[s, b] for s in seeds] for b in BRANCHES}
        ordered[mode, policy] = branches
        both = _both(branches)
        cells.append(dict(
            mode=mode, policy=policy, households=size,
            steady=_aggregate(branches["steady"], interval),
            shock=_aggregate(branches["shock"], interval),
            both_clean=dict(count=sum(both), rate=sum(both) / size, ci95=interval(both)),
            shock_minus_steady=_delta(branches["steady"], branches["shock"], interval),
        ))
    for model in MODELS:
        for policy in sorted({p for _, p in groups}):
            ab, ba = (ordered.get((f"{model}.{order}", policy)) for order in ("ab", "ba"))
            if ab is not None and ba is not None:
                sensitivity.append(_order(model, policy, ab, ba, interval))
    return dict(households=size, seeds=seeds, episodes=len(records),
                bootstrap=dict(unit="household", method="percentile", draws=_DRAWS, seed=_SEED),
                cells=cells, order_sensitivity=sensitivity)
