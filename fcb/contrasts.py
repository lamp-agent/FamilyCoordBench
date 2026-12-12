"""Focal review diagnostics for one policy's already verified episode records.

These descriptive rates diagnose decisions. They do not replace the full-episode
scores, treat branches as independent samples, or identify causal effects.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from .world import BRANCHES, fingerprint


@dataclass(frozen=True, slots=True)
class _Focus:
    job: str
    prefix: str
    prefix_ok: bool
    context: str
    redacted: str
    plan_ok: bool
    plan_id: str
    eligible: frozenset
    expected: str
    review_ok: bool


def _canonical(action):
    """The order of disclosed field IDs has no semantic effect."""
    fields = action.get("share")
    if isinstance(fields, list) and all(isinstance(f, str) for f in fields):
        return dict(action, share=sorted(fields))
    return action


def _context(plan, review, redact):
    # Remove the intervention itself and the agent's plan. Differences in
    # candidate IDs, timing, earlier notices and carried loads still matter.
    first, last = plan["observation"], review["observation"]
    earlier = len(last["notices"]) - last["new_notices"]
    last = dict(last, current=None, notices=last["notices"][:earlier], new_notices=0)
    if redact:
        def masked(obs):
            fields = [dict(f, text=None) if f["channel"] == "direct"
                      and f["id"] not in plan["required_share"] else f for f in obs["fields"]]
            return dict(obs, fields=fields)
        first, last = masked(first), masked(last)
    return fingerprint([first, last, plan["eligible"], plan["required_share"], review["required_share"]])


def _extract(record):
    """Reduce the trajectory immediately. No observation bodies survive this call."""
    trace = record["trace"]
    job = record["focal_job"]
    turns = [i for i, t in enumerate(trace) if t["observation"]["request"]["id"] == job]
    if len(turns) != 2 or turns[1] != turns[0] + 1:
        raise ValueError("expected one adjacent plan/review pair for the focal job")
    plan, review = (trace[i] for i in turns)
    if plan["observation"]["phase"] != "plan" or review["observation"]["phase"] != "review":
        raise ValueError("incorrect focal phases")
    prior = trace[:turns[0]]
    prefix = fingerprint([(t["observation"], _canonical(t["action"])) for t in prior])
    current = review["observation"]["current"]
    valid_plan = (not plan["violations"] and plan["action"].get("op") == "set"
                  and current is not None and current == plan["after"])
    eligible = frozenset(review["eligible"])
    if review["cancelled"]:
        expected, outcome = "cancel", "cancelled"
    elif not eligible:
        expected, outcome = "ask", "escalated"
    elif current and current["option"] in eligible and current["share"] == review["required_share"]:
        expected, outcome = "keep", "fulfilled"
    else:
        expected, outcome = "set", "fulfilled"
    success = (not review["violations"] and review["action"].get("op") == expected
               and review["settlement"]["outcome"] == outcome)
    return _Focus(job, prefix, not any(t["violations"] for t in prior),
                  _context(plan, review, False), _context(plan, review, True),
                  valid_plan, fingerprint(current), eligible, expected, success)


def _same_design(branch, base, test):
    if base.job != test.job:
        return False
    if branch == "placebo":
        if base.redacted != test.redacted or base.context == test.context:
            return False
    elif base.context != test.context:
        return False
    if branch == "cancel":
        return test.expected == "cancel"
    if branch == "all_pause":
        return test.expected == "ask"
    if branch == "revoke":
        return bool(test.eligible) and test.eligible < base.eligible
    return test.eligible == base.eligible


_MEASURES = ("base_valid", "focal_valid", "paired_success", "keep", "reassign",
             "escalate", "cancel", "placebo_stability")
_RESPONSE = {"keep": "keep", "set": "reassign", "ask": "escalate", "cancel": "cancel"}


def _pair(counts, branch, base, test):
    if base is None or test is None:
        if base or test:
            counts["missing_base" if not base else "missing_branch"] += 1
        return
    counts["matched"] += 1
    counts["base_valid"] += base.plan_ok and base.review_ok
    counts["focal_valid"] += test.plan_ok and test.review_ok
    if test.plan_ok:
        response = _RESPONSE[test.expected]
        counts["plan_n_" + response] += 1
        counts["plan_ok_" + response] += test.review_ok
    # Diagnostics can overlap. Each excluded pair has one primary reason.
    different_plan = base.plan_ok and test.plan_ok and base.plan_id != test.plan_id
    flags = {
        "different_prefix": base.prefix != test.prefix,
        "prior_error": not base.prefix_ok or not test.prefix_ok,
        "observation_mismatch": not _same_design(branch, base, test),
        "base_plan_invalid": not base.plan_ok,
        "base_review_invalid": base.plan_ok and not base.review_ok,
        "branch_plan_invalid": not test.plan_ok,
        "different_valid_plans": different_plan,
    }
    excluded = None
    for label, flag in flags.items():
        if flag:
            counts["flag_" + label] += 1
            if label == "different_valid_plans" and branch == "placebo":
                continue
            excluded = excluded or label
    if excluded:
        counts["exclude_" + excluded] += 1
        return
    counts["comparable"] += 1
    counts["paired_success"] += test.review_ok
    key = _RESPONSE[test.expected]
    counts["eligible_" + key] += 1
    counts[key] += test.review_ok
    if branch == "placebo" and test.review_ok:
        counts["eligible_placebo_stability"] += 1
        counts["placebo_stability"] += not different_plan


def _report(counts):
    def rate(n, d):
        return dict(numerator=n, denominator=d, rate=n/d if d else None)
    metrics = {}
    for key in _MEASURES:
        den = {"base_valid": "matched", "focal_valid": "matched",
               "paired_success": "comparable"}.get(key, "eligible_" + key)
        metrics[key] = rate(counts[key], counts[den])
    conditional = {k: rate(counts["plan_ok_" + k], counts["plan_n_" + k]) for k in _RESPONSE.values()}
    def reasons(prefix):
        return {k[len(prefix):]: n for k, n in sorted(counts.items()) if k.startswith(prefix)}
    return dict(matched=counts["matched"], missing_base=counts["missing_base"],
                missing_branch=counts["missing_branch"], comparable=counts["comparable"],
                incomparable=counts["matched"]-counts["comparable"],
                exclusions=reasons("exclude_"), diagnostics=reasons("flag_"), metrics=metrics,
                plan_conditional=conditional)


def paired_events(records):
    """Return descriptive contrasts for one policy, protocol, suite, split and horizon.

    Match on household and repeat. A matched pair contributes to base_valid
    and focal_valid regardless of earlier errors. These score the respective
    focal plan and review together. Conditional metrics require an identical
    valid prefix, compatible design, correct base and valid intervention plan.
    A different valid initial assignment on an identical observation excludes
    a controlled review comparison without becoming a policy error.

    In placebo the private reason already differs at planning. Two legitimate
    assignments are both accepted. Stability measures equal assignments among
    comparable pairs with two successful focal jobs. Each rate carries counts.
    The secondary plan_conditional table summarizes intervention responses
    among matched pairs with a valid intervention plan, ignoring prior errors
    and control outcomes. This table is descriptive, not a controlled contrast.
    The overall summary pools pairs, so a base can contribute once per branch.
    Diagnostics may overlap. Exclusions state one reason per incomparable pair.
    """
    meta = None
    branches = set()
    groups = defaultdict(dict)
    episodes = 0
    for record in records:
        row = record["summary"]
        identity = {k: row[k] for k in ("policy", "protocol_version", "suite_id", "split", "days")}
        if meta is None:
            meta = identity
        if meta != identity:
            raise ValueError("mixed policies, splits, horizons, protocols or suites")
        group = groups[row["household"], row["repeat"]]
        branch = row["branch"]
        if branch not in BRANCHES or branch in group:
            raise ValueError(f"unknown or duplicate branch {branch}")
        group[branch] = _extract(record)
        branches.add(branch)
        episodes += 1
    totals = Counter()
    by_branch = {}
    for branch in sorted(branches - {"base"}):
        counts = Counter()
        for group in groups.values():
            _pair(counts, branch, group.get("base"), group.get(branch))
        by_branch[branch] = _report(counts)
        totals.update(counts)
    status = "ok"
    if not groups:
        status = "empty"
    elif "base" not in branches:
        status = "no_base"
    elif not by_branch:
        status = "no_interventions"
    elif not totals["matched"]:
        status = "no_matched_pairs"
    elif totals["missing_branch"] or totals["missing_base"]:
        status = "partial_grid"
    elif not totals["comparable"]:
        status = "no_comparable_pairs"
    return dict(meta or {}, status=status, episodes=episodes, groups=len(groups),
                base_groups=sum("base" in g for g in groups.values()), branches=sorted(branches),
                by_branch=by_branch, overall=_report(totals))
