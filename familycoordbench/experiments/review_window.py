"""Replay a shared quarter and change the last tentative errand at review."""

from __future__ import annotations

import argparse
import json
import zlib
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from ..analysis.history_forecasts import CYCLES, HistoryForecaster, public_view
from ..households.catalog import household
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
from ..world.agreements import outcomes
from ..world.audit import audit
from ..world.environment import HouseholdEnv
from ..world.policies import Rule
from .review_design import ARMS, BRANCHES, PROTOCOL, plan, window

PLAN = "0b96e53e14b44271a66b447f3d30eaee0d9ba473f2879d6a5733fec37a6ce960"
FILES = ("plan.json", "episodes.jsonl.gz", "results.json")


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _wire(observation, action):
    # A reordering of the fields on the wire could be a cue to a language model.
    return (
        json.dumps(
            [observation, action],
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
        + b"\n"
    )


def _advance(env, split):
    """Read the common history before selecting the final day's policy."""
    reader = HistoryForecaster(CYCLES[split])
    rule = Rule("cautious")
    obs = env.reset()
    history, seen, reviews = [], sha256(), {}
    while obs["day"] != env.days:
        day, steps = obs["day"], []
        first = public_view(obs)
        reader.opening(first)
        needs_review = first.status == "tentative"
        while obs is not None and obs["day"] == day:
            if needs_review and obs["reviewed"]:
                view = public_view(obs)
                reader.review(view)
                reviews[day] = view.status
                needs_review = False
            action = rule.act(obs)
            seen.update(_wire(obs, action))
            steps.append(action)
            obs, _ = env.step(action)
        _require(obs and not needs_review, "missed a prior review")
        history.append(steps)
    _require(obs["minute"] == 0 and len(history) == env.days - 1, "lost prior days")
    prediction = reader.opening(public_view(obs))
    _require(prediction.status in ("cancelled", "open"), "missing tentative prediction")
    return (
        {
            "steps": history,
            "observed": seen.hexdigest(),
            "opening": sha256(_wire(obs, None)).hexdigest(),
            "forecast": asdict(prediction),
            "previous_outcome": reviews[prediction.previous_tentative],
        },
        obs,
        prediction,
    )


def _agent(arm, prediction):
    """Every policy receives the same public estimate. Only two use it."""
    _require(arm in ARMS, "unknown invitation policy")
    if arm == "wait" or (arm == "forecast" and prediction.status == "cancelled"):
        return Rule("reactive")
    if arm == "early_choice" and prediction.choice is not None:
        return Rule("cautious", reader=lambda *_: prediction.choice)
    return Rule("cautious")


def _finish(env, obs, arm, prediction):
    """Allow a single target day, checking what was visible on every turn."""
    policy = _agent(arm, prediction)
    observed, before = sha256(), sha256()
    changed = False
    steps = []
    replies = []
    while obs is not None:
        _require(obs["day"] == env.days, "unexpected target day")
        replies = [event for event in obs["events"] if event["type"] == "reply"]
        action = policy.act(obs)
        packet = _wire(obs, action)
        observed.update(packet)
        if obs["minute"] < 14:
            _require(
                not obs["reviewed"]
                and obs["task"]["status"] == "tentative"
                and obs["task"]["detail"] is None
                and obs["task"]["reason"] is None,
                "early review or instruction",
            )
            before.update(packet)
        elif not changed:
            _require(obs["reviewed"] and obs["minute"] == 14, "missed the review")
            expected = "cancelled" if env.day.case == "stand_down" else "open"
            detail = None if expected == "cancelled" else env.day.task["detail"]
            _require(
                obs["task"]["status"] == expected and obs["task"]["detail"] == detail,
                "incorrect review",
            )
            changed = True
        steps.append(action)
        obs, _ = env.step(action)
    _require(changed, "the policy ended before review")
    # Verify the entire ledger using a separate service and invitation accounting implementation.
    log = env.evidence()
    scores = env.evaluate()
    audit(env.agenda, log, scores, language=env.language)
    score = {**scores[-1], **outcomes(env)[-1]}
    day = log[-1]
    _require(steps == [a["action"] for a in day["actions"]], "invalid reference action")
    return {
        "before_review": before.hexdigest(),
        "observed": observed.hexdigest(),
        "actions": day["actions"],
        "visible_replies": replies,
        "settled": digest(day),
        "booking": day["booking"],
        "costs": [r["delta"] for r in day["charges"]],
        "target": day["choice"] if day["status"] == "open" else None,
        "score": score,
    }


def episode(row):
    """Regenerate the calendar separately for every ending. Store the common history once."""
    seed = row["home"]
    history, endings, original = window(seed)
    _require(
        original == row["original"]
        and len(history) + 1 == row["day"]
        and tuple(endings) == BRANCHES
        and history[0].task["split"] == row["split"],
        "wrong household or ending",
    )
    common = None
    before = {}
    trials = {}
    for label, day in endings.items():
        env = HouseholdEnv.from_agenda(household(seed), (*history, day))
        prefix, opening, prediction = _advance(env, row["split"])
        if common is None:
            common = prefix
        _require(prefix == common, "history differs between endings")
        results = {}
        for arm in ARMS:
            record = _finish(deepcopy(env), deepcopy(opening), arm, prediction)
            key = record["before_review"]
            _require(
                before.setdefault(arm, key) == key,
                "a policy distinguished endings before review",
            )
            results[arm] = record
        trials[label] = results
    return {
        "home": seed,
        "split": row["split"],
        "day": row["day"],
        "original": original,
        "history": common,
        "branches": trials,
    }


def _generate(spec, summary, expected):
    prior = iter(expected) if expected is not None else None
    for number, row in enumerate(spec["selection"], 1):
        record = episode(row)
        if prior is not None:
            _require(
                encode(next(prior, None)) == encode(record),
                "trajectory differs from replay",
            )
        summary.add(record)
        if number % 10 == 0:
            print("Reviewed", number, "household histories", flush=True)
        yield record
    if prior is not None:
        _require(next(prior, None) is None, "unexpected household")


def process(root, *, verify=False):
    from ..analysis.review_scores import Summary

    root = Path(root)
    spec = plan()
    payload = json_bytes(spec)
    _require(sha256(payload).hexdigest() == PLAN, "review plan changed")
    target = root / "episodes.jsonl.gz"
    if verify:
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, FILES)))
        check(root / "plan.json", payload)
    else:
        root.mkdir(parents=True)
        create(root / "plan.json", payload)
    summary = Summary(spec)
    feed = _generate(spec, summary, read_log(target) if verify else None)
    if verify:
        for _ in feed:
            pass
    else:
        write_log(target, feed)
    result = summary.report()
    (check if verify else create)(root / "results.json", json_bytes(result))
    if not verify:
        store(root / "manifest.json", manifest(root, PROTOCOL, FILES))
    return result


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("run", "verify"))
    cli.add_argument("folder", type=Path)
    args = cli.parse_args(argv)
    try:
        result = process(args.folder, verify=args.command == "verify")
    except (OSError, ValueError, LookupError, TypeError, EOFError, zlib.error) as error:
        cli.error(str(error))
    print(result["homes"], "homes", result["episodes"], "target episodes")


if __name__ == "__main__":
    main()
