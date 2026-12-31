"""Replay all private calendars and compare the value of asking and reprioritizing."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path

from ..bridge import Worker, WorkerError
from ..households.catalog import household, seeds
from ..records import (
    check,
    create,
    digest,
    encode,
    json_bytes,
    manifest,
    read_log,
    store,
    write_log,
)
from .audit import Certifier
from .cards import LIMITS, VALUES, WORLDS
from .environment import GUIDE, JointEnv, prepare
from .planner import POLICIES, Planner

PROTOCOL = "fcb-joint/1"
FILES = ("plan.json", "cards.jsonl.gz", "priorities.jsonl.gz", "results.json")


def configuration(*, home=None, limit=None, value=None, language="zh", label=None):
    if home is None:
        if limit is not None or value is not None:
            raise ValueError("a study must include both budgets and weights")
        count = len(seeds()) * len(LIMITS) * len(VALUES)
    else:
        household(home)
        if (
            type(limit) is not int
            or limit not in LIMITS
            or type(value) is not int
            or value not in VALUES
        ):
            raise ValueError("choose one contact limit and one weight")
        count = 1
    if language not in ("zh", "en"):
        raise ValueError("choose a supported language")
    if label is not None and (
        not isinstance(label, str)
        or not re.fullmatch("[a-z][a-z0-9_]{0,31}", label)
        or label in (*POLICIES, "omniscient", "prototype", "constructor")
    ):
        raise ValueError("choose a short, distinct lowercase label for the worker")
    return dict(
        protocol=PROTOCOL,
        home=home,
        limit=limit,
        value=value,
        language=language,
        label=label,
        policies=list(POLICIES),
        cards=count,
        states=len(WORLDS),
        guide_sha256=digest(GUIDE),
        objective="Expected weight of confirmed, compatible bookings over 16 equiprobable calendars.",
        diagnostic="Compare the two priority-specific optima with the best common decision tree.",
    )


def specifications(plan):
    if plan["home"] is not None:
        yield plan["home"], plan["limit"], plan["value"], plan["language"]
    else:
        for seed in seeds():
            for limit in LIMITS:
                for value in VALUES:
                    yield seed, limit, value, plan["language"]


def _play(spec, prepared, state, act):
    seed, limit, value, language = spec
    world = JointEnv(seed, limit, value, state, language, _prepared=prepared)
    observation = world.reset()
    views = []
    while observation is not None:
        views.append(digest(observation))
        observation, _ = world.step(act(observation))
    return dict(world.evaluate(), observations=views)


def _external(spec, prepared, worker, timeout, prior):
    if worker is not None:
        for state in WORLDS:
            with Worker(worker, timeout=timeout) as client:
                yield _play(spec, prepared, state, client.act)
    else:
        for state, row in zip(WORLDS, prior, strict=True):
            actions = iter(row["actions"])

            def replay(obs, actions=actions):
                action = next(actions, None)
                if action is None:
                    raise ValueError("incomplete worker decision")
                return action

            yield _play(spec, prepared, state, replay)


def one_card(spec, *, label=None, worker=None, timeout=10, prior=None):
    prepared = prepare(*spec)
    public = prepared[0]
    planner, checker = Planner(public), Certifier(public)
    bounds = checker.bounds()
    if not (0 <= bounds["fixed"] <= bounds["adaptive"] <= bounds["omniscient"]):
        raise ValueError("inconsistent contact ceilings")
    outcomes, totals = {}, {}
    for name in (*POLICIES, *([label] if label else [])):
        if name == label:
            old = None if worker else prior["outcomes"][label]
            rows = list(_external(spec, prepared, worker, timeout, old))
        else:

            def act(obs, name=name):
                return planner.act(obs["replies"], name)

            rows = [_play(spec, prepared, state, act) for state in WORLDS]
        total = checker.verify(rows, policy=name if name in POLICIES else None)
        if total > bounds["adaptive"]:
            raise ValueError("policy exceeds the adaptive ceiling")
        if name in POLICIES and total != planner.expected(name) * len(WORLDS):
            raise ValueError("planner and actual service disagree")
        totals[name] = dict(
            points=total,
            contacts=sum(len(r["actions"]) - 1 for r in rows),
            fees=sum(r["fee"] for r in rows),
            bookings=sum(len(r["actions"][-1]["offers"]) for r in rows),
        )
        outcomes[name] = rows
    return dict(
        spec=list(spec), card_sha256=digest(public), bounds=bounds, totals=totals, outcomes=outcomes
    )


def priority_pair(low, high):
    """Exact price of using one decision tree for both sets of weights.

    The two cards have identical legal actions, replies, costs and transition laws.
    For any one policy, the sum of its two rewards equals its reward on a card
    with elementwise summed weights. Optimize on that card and certify the result.
    """
    seed, limit, value, language = low["spec"]
    if value != VALUES[0] or high["spec"] != [seed, limit, VALUES[1], language]:
        raise ValueError("matched priorities required")
    a, b = (prepare(*r["spec"])[0] for r in (low, high))
    merged = deepcopy(a)
    changes = 0
    for dest, x, y in zip(merged["jobs"], a["jobs"], b["jobs"], strict=True):
        dest["weight"] = x["weight"] + y["weight"]
        changes += x["weight"] != y["weight"]
        y["weight"] = x["weight"]
    if changes != 1 or encode(a) != encode(b):
        raise ValueError("unmatched calendar, offer or job")
    common = Certifier(merged).bounds()["adaptive"]
    responsive = low["bounds"]["adaptive"] + high["bounds"]["adaptive"]
    if common > responsive or Planner(merged).expected() * len(WORLDS) != common:
        raise ValueError("invalid common-policy ceiling")
    return dict(
        home=seed,
        limit=limit,
        split=household(seed)["split"],
        responsive=responsive,
        common=common,
        gain=responsive - common,
    )


def _aggregate(cards, priorities):
    groups = defaultdict(Counter)
    for row in cards:
        seed, limit, _, _ = row["spec"]
        split = household(seed)["split"]
        bounds = row["bounds"]
        for name in ("all", split, split + "/" + str(limit), "limit/" + str(limit)):
            t = groups[name]
            t.update(
                cards=1,
                calendars=len(WORLDS),
                adaptive_gain=bounds["adaptive"] - bounds["fixed"],
                adaptive_helps=int(bounds["adaptive"] > bounds["fixed"]),
                full_information=bounds["omniscient"],
            )
            for policy, counts in row["totals"].items():
                t.update({policy + "_" + k: v for k, v in counts.items()})
                t[policy + "_optimal"] += counts["points"] == bounds["adaptive"]
    for pair in priorities:
        split, limit = pair["split"], pair["limit"]
        for name in ("all", split, split + "/" + str(limit), "limit/" + str(limit)):
            groups[name].update(
                pairs=1,
                priority_gain=pair["gain"],
                priority_helps=int(pair["gain"] > 0),
                common_ceiling=pair["common"],
            )
    return dict(groups)


def process(folder, *, verify=False, full=False, worker=None, timeout=10, **options):
    """Generate or replay a study. On verification even external actions are data only."""
    root = Path(folder)
    if verify:
        if worker is not None or options:
            raise ValueError("verification only accepts an archive")
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, FILES)))
        raw = json.loads((root / "plan.json").read_bytes())
        plan = configuration(**{k: raw[k] for k in ("home", "limit", "value", "language", "label")})
        check(root / "plan.json", json_bytes(plan))
        if full and plan != configuration():
            raise ValueError("expected the complete reference study")
    else:
        plan = configuration(**options)
        if bool(worker) != (plan["label"] is not None) or worker == []:
            raise ValueError("provide both an executable and a label")
        root.mkdir(parents=True)
        store(root / "plan.json", plan)
    cards, pairs = [], []

    def generate():
        previous = read_log(root / "cards.jsonl.gz") if verify else [None] * plan["cards"]
        for spec, prior in zip(specifications(plan), previous, strict=True):
            current = one_card(spec, label=plan["label"], worker=worker, timeout=timeout, prior=prior)
            if verify and encode(current) != encode(prior):
                raise ValueError("card, action, observation or ledger mismatch")
            yield current
            cards.append({k: v for k, v in current.items() if k != "outcomes"})
            if plan["home"] is None and spec[2] == VALUES[1]:
                pairs.append(priority_pair(*cards[-2:]))

    try:
        if verify:
            for _ in generate():
                pass
            for actual, expected in zip(read_log(root / "priorities.jsonl.gz"), pairs, strict=True):
                if encode(actual) != encode(expected):
                    raise ValueError("priority pair mismatch")
        else:
            write_log(root / "cards.jsonl.gz", generate())
            write_log(root / "priorities.jsonl.gz", pairs)
    except (WorkerError, ValueError) as exc:
        if worker:
            code = exc.code if isinstance(exc, WorkerError) else "invalid_policy"
            store(
                root / "failure.json",
                dict(label=plan["label"], failure=code, completed_cards=len(cards)),
            )
        raise
    result = _aggregate(cards, pairs)
    (check if verify else create)(root / "results.json", json_bytes(result))
    if not verify:
        store(root / "manifest.json", manifest(root, PROTOCOL, FILES))
    return result
