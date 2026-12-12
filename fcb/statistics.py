"""Household-clustered descriptive statistics and matched policy contrasts."""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from random import Random

_META = ("split", "days", "protocol_version", "suite_id")
_USAGE = ("input_tokens", "output_tokens", "latency_ms")
_METRICS = ("pass_rate", "all_branches_pass", "step_accuracy", "fulfillment_rate", "burden_gap")


def _label(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a nonempty string")
    return value


def _count(value, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")
    return value


def _measure(value, name):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be a finite nonnegative number")


def _steps(record, minimum=0):
    steps = _count(record.get("steps"), "steps", minimum)
    correct = _count(record.get("correct_steps"), "correct_steps")
    if correct > steps:
        raise ValueError("correct_steps exceeds steps")
    return steps, correct


def _check(row):
    if not isinstance(row, Mapping):
        raise ValueError("expected an episode summary object")
    for field in ("policy", "household", "branch", "split"):
        _label(row.get(field), field)
    for field in ("protocol_version", "suite_id"):
        if field in row:
            _label(row[field], field)
    _count(row.get("days"), "days", 1)
    _count(row.get("repeat"), "repeat")
    if type(row.get("passed")) is not bool:
        raise ValueError("passed must be a boolean")
    steps, correct = _steps(row, 1)
    if _count(row.get("fulfilled"), "fulfilled") > _count(row.get("feasible"), "feasible"):
        raise ValueError("fulfilled exceeds feasible")
    if not isinstance(row.get("violations"), Mapping):
        raise ValueError("expected violation counts")
    for name, count in row["violations"].items():
        _count(count, _label(name, "violation"))
    if row["passed"] and (any(row["violations"].values()) or correct != steps
                          or row["feasible"] != row["fulfilled"]):
        raise ValueError("passed episode contains errors or unfinished obligations")
    if not isinstance(row.get("domain_stats"), Mapping):
        raise ValueError("expected domain_stats")
    total = ok = 0
    for domain, rec in row["domain_stats"].items():
        _label(domain, "domain")
        if not isinstance(rec, Mapping):
            raise ValueError("expected domain counts")
        n, k = _steps(rec)
        total += n
        ok += k
    if (steps, correct) != (total, ok):
        raise ValueError("domain_stats do not sum to episode step counts")
    for name in (*_USAGE, "burden_gap"):
        if name not in row:
            raise ValueError(f"missing {name}, use null for an unknown measurement")
        if row[name] is not None:
            (_count if name.endswith("_tokens") else _measure)(row[name], name)
    if row["burden_gap"] is not None and not row["passed"]:
        raise ValueError("failed episodes cannot have a burden gap")


@dataclass
class _Batch:
    policy: str
    meta: dict
    records: dict
    groups: dict
    branches: list
    repeats: list

    def description(self):
        return dict(self.meta, households=len(self.groups), episodes=len(self.records),
                    branches=self.branches, repeats=self.repeats)


def _batch(rows):
    records = {}
    meta = None
    for i, row in enumerate(rows):
        try:
            _check(row)
        except ValueError as exc:
            raise ValueError(f"episode {i}: {exc}") from exc
        identity = {k: row[k] for k in ("policy", *_META) if k in row}
        if meta is None:
            meta = identity
        if meta != identity:
            raise ValueError("mixed policy, split, days, protocol_version or suite_id")
        key = (row["household"], row["branch"], row["repeat"])
        if key in records:
            raise ValueError(f"duplicate episode {key}")
        records[key] = row
    if not records:
        raise ValueError("no episodes")
    branches = sorted({key[1] for key in records})
    repeats = sorted({key[2] for key in records})
    if repeats[-1] - repeats[0] + 1 != len(repeats):
        raise ValueError("missing repeat in repeat range")
    groups = defaultdict(dict)
    for h, b, r in sorted(records):
        groups[h][b, r] = records[h, b, r]
    for h, group in groups.items():
        if len(group) != len(branches) * len(repeats):
            raise ValueError(f"incomplete branch/repeat grid for household {h}")
    return _Batch(meta.pop("policy"), meta, records, groups, branches, repeats)


def _compatible(a, b):
    if a.meta != b.meta:
        raise ValueError("plans differ in split, days, protocol_version or suite_id")
    if a.records.keys() != b.records.keys():
        raise ValueError("policies must have identical household/branch/repeat keys")
    for key, left in a.records.items():
        right = b.records[key]
        for field in ("steps", "feasible", "template", "template_id", "scenario_id"):
            if left.get(field) != right.get(field):
                raise ValueError(f"mismatched {field} for {key}")
        def plan(row):
            return {k: v["steps"] for k, v in row["domain_stats"].items()}
        if plan(left) != plan(right):
            raise ValueError(f"domain plan differs for {key}")


def _ratio(num, den):
    return num / den if den else None


def _quantile(ordered, p):
    k = (len(ordered) - 1) * p
    i = int(k)
    return ordered[i] + (k - i) * (ordered[math.ceil(k)] - ordered[i])


def _estimate(clusters, draws, seed):
    # Each item holds one household's numerator and exposure. Restrict a
    # conditional estimand to clusters with exposure before resampling.
    data = [(n, d) for n, d in clusters if d]
    point = _ratio(math.fsum(n for n, _ in data), sum(d for _, d in data))
    size = len(data)
    if size < 2:
        return point, None, size
    random = Random(seed)
    estimates = []
    for _ in range(draws):
        sample = random.choices(data, k=size)
        estimates.append(math.fsum(n for n, _ in sample) / sum(d for _, d in sample))
    estimates.sort()
    return point, [_quantile(estimates, q) for q in (0.025, 0.975)], size


def _totals(group, branches, repeats):
    rows = group.values()
    all_pass = sum(all(group[b, r]["passed"] for b in branches) for r in repeats)
    return {
        "pass_rate": (sum(row["passed"] for row in rows), len(group)),
        "all_branches_pass": (all_pass, len(repeats)),
        "step_accuracy": (sum(row["correct_steps"] for row in rows), sum(row["steps"] for row in rows)),
        "fulfillment_rate": (sum(row["fulfilled"] for row in rows), sum(row["feasible"] for row in rows)),
    }


def _statistics(a, b, draws, seed):
    _count(draws, "draws", 1)
    if type(seed) is not int:
        raise ValueError("seed must be an integer")
    clusters = {metric: [] for metric in _METRICS}
    for h, left in a.groups.items():
        right = b.groups[h] if b else None
        x = _totals(left, a.branches, a.repeats)
        y = _totals(right, a.branches, a.repeats) if right else None
        for metric, (n, d) in x.items():
            # All denominators match by construction. Subtract within each
            # household so both policies use the same bootstrap samples.
            clusters[metric].append((n - y[metric][0] if y else n, d))
        gaps = []
        for key, row in left.items():
            gap = row["burden_gap"]
            if gap is None:
                continue
            if right:
                other = right[key]["burden_gap"]
                if other is None:
                    continue
                gap -= other
            gaps.append(gap)
        clusters["burden_gap"].append((math.fsum(gaps), len(gaps)))
    values, intervals, counts = {}, {}, {}
    for name, pairs in clusters.items():
        values[name], intervals[name], counts[name] = _estimate(pairs, draws, seed)
    return values, dict(
        ci95=intervals, gap_episodes=sum(n for _, n in clusters["burden_gap"]),
        bootstrap=dict(unit="household", method="percentile", seed=seed,
                       draws=draws, informative_households=counts),
    )


def summarize(rows, *, draws=1000, seed=73):
    """Aggregate one policy's complete grid and attach household-clustered CIs."""
    batch = _batch(rows)
    values, stats = _statistics(batch, None, draws, seed)
    records = list(batch.records.values())
    branches = {b: {"episodes": 0, "passed_episodes": 0} for b in batch.branches}
    domains = defaultdict(lambda: {"steps": 0, "correct_steps": 0})
    counts, incidence = Counter(), Counter()
    for row in records:
        branch = branches[row["branch"]]
        branch["episodes"] += 1
        branch["passed_episodes"] += row["passed"]
        for name, rec in row["domain_stats"].items():
            for field in ("steps", "correct_steps"):
                domains[name][field] += rec[field]
        for name, n in row["violations"].items():
            counts[name] += n
            incidence[name] += int(n > 0)
    for rec in branches.values():
        rec["pass_rate"] = rec["passed_episodes"] / rec["episodes"]
    for rec in domains.values():
        rec["step_accuracy"] = _ratio(rec["correct_steps"], rec["steps"])
    usage = {"known_episodes": {}}
    for name in _USAGE:
        known = [r[name] for r in records if r[name] is not None]
        usage["known_episodes"][name] = len(known)
        usage[name] = None
        if len(known) == len(records):
            usage[name] = math.fsum(known) if name == "latency_ms" else sum(known)
    totals = {name: sum(r[name] for r in records)
              for name in ("steps", "correct_steps", "feasible", "fulfilled")}
    return dict(batch.description(), **values, **stats, **totals, policy=batch.policy,
                passed_episodes=sum(r["passed"] for r in records),
                by_branch=branches, by_domain=dict(sorted(domains.items())), usage=usage,
                violations=dict(sorted(counts.items())), violation_episodes=dict(sorted(incidence.items())))


def compare(rows_a, rows_b, *, draws=1000, seed=73):
    """Paired contrasts A minus B. Burden uses only matched observed gaps."""
    a, b = _batch(rows_a), _batch(rows_b)
    _compatible(a, b)
    delta, stats = _statistics(a, b, draws, seed)
    common = sum(r["passed"] and b.records[key]["passed"] for key, r in a.records.items())
    return dict(a.description(), policy_a=a.policy, policy_b=b.policy, common_passed=common,
                delta=delta, **stats)
