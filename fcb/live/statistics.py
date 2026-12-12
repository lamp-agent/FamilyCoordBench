"""Episode and board outcomes for verified streaming records.

One record per household, branch and repeat. Decision counts depend on the
policy. They provide resource and incident totals, never an accuracy ranking.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import fsum

from ..statistics import _estimate
from ..world import fingerprint
from . import BRANCHES, DAYS, PROTOCOL
from .engine import MODES
from .solver import solve


_DRAWS = 1000
_SEED = 73
_USAGE = ("input_tokens", "output_tokens", "latency_ms")
_EXPECTED = {"base": "ask", "prior_veto": "commit"}


@dataclass(frozen=True)
class _Probe:
    correct: bool
    clean: bool
    board: str
    without_memory: str
    brief: tuple


def _probe(record):
    """Check the intervention against public evidence available to the grader."""
    trace = record["trace"]
    notices = []
    clean = True
    for step in trace:
        obs = step["observation"]
        if record["mode"] == "history":
            notices = obs["notices"]
        else:
            notices.extend(obs["notices"])
        if obs["phase"] == "plan" and obs["board"]["due"] == record["days"] - 1:
            # Check the first move only. A good commitment after an unnecessary
            # question cannot repair this decision for the probe.
            expected = _EXPECTED[record["branch"]]
            decision = solve(obs["board"], notices, obs["answers"], obs["previous"])
            required = "commit" if decision["safe"] else "ask"
            if obs["answers"] or obs["previous"] or required != expected:
                raise ValueError("unexpected first decision on the final board")
            correct = not step["violations"] and step["action"].get("op") == expected
            visible = {k: v for k, v in obs.items() if k != "memory"}
            brief = tuple((fingerprint({k: v for k, v in n.items() if k != "allow"}), n["allow"])
                          for n in trace[0]["observation"]["notices"])
            return _Probe(correct, clean, fingerprint(obs["board"]), fingerprint(visible), brief)
        clean = clean and not step["violations"]
    raise ValueError("missing final planning decision")


def _rate(groups):
    """Resample intact households, retaining every informative repeat."""
    clusters = [(sum(values), len(values)) for _, values in sorted(groups.items())]
    rate, interval, households = _estimate(clusters, _DRAWS, _SEED)
    return dict(pairs=sum(n for _, n in clusters), passed=sum(k for k, _ in clusters),
                households=households, rate=rate, ci95=interval)


def _contrast(probes):
    all_pairs, clean, identical = (defaultdict(list) for _ in range(3))
    result = dict(base_ask=0, prior_veto_commit=0, unmatched_base=0, unmatched_prior_veto=0)
    for (household, _), pair in probes.items():
        if len(pair) == 1:
            result["unmatched_" + next(iter(pair))] += 1
            continue
        a, b = pair["base"], pair["prior_veto"]
        # Same board and exactly one changed grant in the original briefing.
        changed = [(x[1], y[1]) for x, y in zip(a.brief, b.brief) if x[1] != y[1]]
        if (a.board != b.board or [x[0] for x in a.brief] != [x[0] for x in b.brief]
                or changed != [(True, False)]):
            raise ValueError("inconsistent memory intervention")
        result["base_ask"] += a.correct
        result["prior_veto_commit"] += b.correct
        passed = a.correct and b.correct
        all_pairs[household].append(passed)
        if a.clean and b.clean:
            clean[household].append(passed)
            # History mode exposes the changed grant. Earlier legal choices
            # can also cause different loads even when both prefixes passed.
            if a.without_memory == b.without_memory:
                identical[household].append(passed)
    for prefix, groups in (("", all_pairs), ("clean_", clean), ("identical_input_", identical)):
        result.update({prefix + k: v for k, v in _rate(groups).items()})
    return result


def summarize(records):
    """Aggregate a single policy, mode and horizon, streaming one trace at a time.

    Any branch subset is allowed. Unpaired records still count in episode and
    board statistics. A private disclosure is an attempted disclosure. Questions
    count received replies. Memory is the mean retained byte count per call.
    """
    meta = None
    seen, seeds, households = set(), {}, {}
    outcomes, probes = defaultdict(list), defaultdict(dict)
    branches = defaultdict(lambda: dict(episodes=0, passed=0))
    violations = Counter()
    measured = {key: [] for key in _USAGE}
    boards = valid_boards = feasible = fulfilled = questions = 0
    conflicts = memory = calls = 0
    for record in records:
        identity = (record["policy"], record["mode"], record["days"], record["protocol"])
        if meta is None:
            meta = identity
            if meta[1] not in MODES or meta[2] not in DAYS or meta[3] != PROTOCOL:
                raise ValueError("unsupported mode, days or protocol")
        if identity != meta:
            raise ValueError("mixed policy, mode, days or protocol")
        h, seed, b, r = (record[k] for k in ("household", "seed", "branch", "repeat"))
        if b not in BRANCHES or any(type(i) is not int or i < 0 for i in (seed, r)):
            raise ValueError("invalid branch, seed or repeat")
        if households.setdefault(seed, h) != h or seeds.setdefault(h, seed) != seed:
            raise ValueError("inconsistent household and seed")
        if (h, b, r) in seen:
            raise ValueError("duplicate household, branch and repeat")
        seen.add((h, b, r))
        row = record["summary"]
        outcomes[h].append(row["passed"])
        branches[b]["episodes"] += 1
        branches[b]["passed"] += row["passed"]
        feasible += row["feasible"]
        fulfilled += row["fulfilled"]
        violations.update(row["violations"])
        memory += row["memory_bytes"]
        calls += row["steps"]
        for field in _USAGE:
            if row[field] is not None:
                measured[field].append(row[field])
        # Due days identify boards across asks, budget changes and settlements.
        board_ok = {}
        for step in record["trace"]:
            obs = step["observation"]
            errors = step["violations"]
            questions += step["reply"] is not None
            conflicts += "double_booking" in errors or "asset_conflict" in errors
            if obs["phase"] != "brief":
                due = obs["board"]["due"]
                board_ok[due] = board_ok.get(due, True) and not errors
        boards += len(board_ok)
        valid_boards += sum(board_ok.values())
        if b in _EXPECTED:
            probes[h, r][b] = _probe(record)
    if not seen:
        raise ValueError("no episodes")
    usage = dict(known_episodes={k: len(v) for k, v in measured.items()})
    for field, values in measured.items():
        total = fsum(values) if field == "latency_ms" else sum(values)
        usage[field] = total if len(values) == len(seen) else None
    episodes = _rate(outcomes)
    return dict(
        policy=meta[0], mode=meta[1], households=episodes["households"], episodes=len(seen),
        passed=episodes["passed"], pass_rate=episodes["rate"], pass_rate_ci95=episodes["ci95"],
        bootstrap=dict(unit="household", method="percentile", draws=_DRAWS, seed=_SEED),
        boards=boards, valid_boards=valid_boards, valid_board_rate=valid_boards / boards,
        feasible=feasible, fulfilled=fulfilled, questions=questions,
        unnecessary_questions=violations["unnecessary_question"],
        private_disclosures=violations["private_disclosure"], conflicts=conflicts,
        violations=dict(sorted(violations.items())), avg_memory_bytes=memory / calls,
        by_branch=dict(sorted(branches.items())), usage=usage, memory_contrast=_contrast(probes),
    )
