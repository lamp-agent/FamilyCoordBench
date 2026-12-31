"""Matched case differences with households as independent sampling units."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from functools import lru_cache
import math
from random import Random


_KEYS = ("home", "split", "arm", "case")
_SPLITS = ("dev", "transfer")


def _label(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("expected a nonempty label")
    return value


def _number(value):
    try:
        if type(value) in (int, float) and math.isfinite(value):
            return value
    except OverflowError:
        pass
    raise ValueError("expected a finite number")


def _match(rows, a, b, metric, split):
    if _label(a) == _label(b) or _label(metric) in _KEYS:
        raise ValueError("choose distinct arms and a measurement field")
    if split is not None and split not in _SPLITS:
        raise ValueError("unknown split")
    try:
        rows = iter(rows)
    except TypeError:
        raise ValueError("expected an iterable of records") from None
    ownership, seen, cases = {}, set(), defaultdict(dict)
    for i, row in enumerate(rows):
        if not isinstance(row, Mapping) or type(row.get("home")) is not int:
            raise ValueError(f"row {i} needs an integer home")
        home, group = row["home"], row.get("split")
        if group not in _SPLITS or ownership.setdefault(home, group) != group:
            raise ValueError(f"invalid or conflicting split for home {home}")
        arm, case = _label(row.get("arm")), _label(row.get("case"))
        key = home, case, arm
        if key in seen:
            raise ValueError(f"duplicate observation at {key}")
        seen.add(key)
        if metric not in row:
            raise ValueError(f"missing {metric} in row {i}")
        for field, value in row.items():
            if field not in _KEYS:
                _number(value)
        if arm in (a, b) and (split is None or split == group):
            cases[home, case][arm] = row[metric]
    if not cases:
        raise ValueError("no observations for this contrast")
    if split is None and len(set(ownership.values())) > 1:
        raise ValueError("select a single split")
    grouped = defaultdict(list)
    for (home, case), pair in sorted(cases.items()):
        if len(pair) != 2:
            raise ValueError(f"unmatched case {case} for home {home}")
        grouped[home].append(_number(pair[a] - pair[b]))
    return ownership[next(iter(grouped))], grouped, len(cases)


def _mean(values):
    try:
        return math.fsum(values) / len(values)
    except OverflowError:
        # The mean may fit even when the sum overflows.
        scale = max(abs(x) for x in values)
        return math.fsum(x / scale for x in values) / len(values) * scale


def _quantile(ordered, p):
    k = (len(ordered) - 1) * p
    lo, hi = ordered[int(k)], ordered[math.ceil(k)]
    weight = k - int(k)
    if lo < 0 < hi:
        return lo * (1 - weight) + hi * weight
    return lo + weight * (hi - lo)


def _draws(n, reps, seed):
    rng = Random(seed)
    pool = tuple(range(n))
    for _ in range(reps):
        yield tuple(rng.choices(pool, k=n))


@lru_cache(maxsize=4)
def _indices(n, reps, seed):
    # Only resampling indices are shared across metrics.
    return tuple(_draws(n, reps, seed))


def _interval(values, reps, seed):
    n = len(values)
    if n < 2:
        return None
    if values.count(values[0]) == n:
        return [values[0], values[0]]
    draw = _indices if reps <= 5000 and n * reps <= 500_000 else _draws
    means = sorted(_mean([values[i] for i in sample]) for sample in draw(n, reps, seed))
    return [_quantile(means, p) for p in (0.025, 0.975)]


def _sign_p(wins, losses):
    n = wins + losses
    # Keep the binomial counts as integers until the final division.
    term = tail = 1
    for k in range(1, min(wins, losses) + 1):
        term = term * (n + 1 - k) // k
        tail += term
    return min(1.0, 2 * tail / (1 << n))


def contrast(rows, a, b, metric, *, split=None, reps=2000, seed=73):
    """Average A minus B over cases within each home, then equally over homes."""
    if type(reps) is not int or reps < 2 or type(seed) is not int:
        raise ValueError("expected at least two draws and an integer seed")
    split, grouped, pairs = _match(rows, a, b, metric, split)
    values = [_mean(grouped[home]) for home in sorted(grouped)]
    n = len(values)
    wins = sum(x > 0 for x in values)
    losses = sum(x < 0 for x in values)
    return dict(a=a, b=b, metric=metric, split=split, households=n, pairs=pairs,
                mean=_mean(values), median=_quantile(sorted(values), 0.5),
                ci95=_interval(values, reps, seed), wins=wins, ties=n - wins - losses,
                losses=losses, sign_p=_sign_p(wins, losses), reps=reps, seed=seed)


def numerator(value, days):
    """Recover a day count from the exact mean emitted by the study."""
    if type(days) is not int or days <= 0:
        raise ValueError("expected a positive number of days")
    count = round(_number(value) * days)
    if count / days != value:
        raise ValueError("observation does not have the specified denominator")
    return count


def rate_contrast(rows, a, b, metric, days, *, split=None, counts=False):
    """Pair integers before dividing. Complementary day-count changes can cancel exactly."""
    selected = []
    for row in rows:
        value = row[metric]
        if counts and type(value) is not int:
            raise ValueError("integer counts required")
        selected.append(dict(row, **{metric: value if counts else numerator(value, days)}))
    if type(days) is not int or days <= 0:
        raise ValueError("expected a positive number of days")
    result = contrast(selected, a, b, metric, split=split)
    for key in ("mean", "median"):
        result[key] /= days
    if result["ci95"] is not None:
        result["ci95"] = [x/days for x in result["ci95"]]
    return result


def holm(pvalues):
    """Holm-adjust one prespecified family, preserving list order or mapping keys."""
    if isinstance(pvalues, Mapping):
        keys = [_label(k) for k in pvalues]
        values = [pvalues[k] for k in keys]
    elif isinstance(pvalues, (list, tuple)):
        keys, values = None, pvalues
    else:
        raise ValueError("expected a list of p-values or a named mapping")
    if not values or any(not 0 <= _number(p) <= 1 for p in values):
        raise ValueError("expected a nonempty family of p-values in [0, 1]")
    size = len(values)
    adjusted = [0.0] * size
    largest = 0.0
    for rank, i in enumerate(sorted(range(size), key=values.__getitem__)):
        largest = max(largest, (size - rank) * values[i])
        adjusted[i] = min(1.0, largest)
    return adjusted if keys is None else dict(zip(keys, adjusted))
