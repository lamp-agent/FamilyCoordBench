"""Link review trajectories to earlier instructions, replies and actual bookings."""

from __future__ import annotations

import json
from pathlib import Path

from ..experiments.review_design import ARMS, BRANCHES, PROTOCOL, plan, window
from ..experiments.review_window import FILES
from ..households.catalog import STYLES, household
from ..households.speech import INTENTS, voice
from ..records import check, json_bytes, manifest, read_log
from .review_scores import Summary


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _trace(trial, menu):
    def index(text):
        return menu.index(text) if text is not None else -1

    steps = []
    for row in trial["actions"]:
        act = row["action"]
        steps.append(
            [
                row["minute"],
                act["op"],
                act.get("who"),
                index(act.get("choice")),
                act.get("minutes"),
            ]
        )
    replies = [[e["minute"], e["member"], e["text"]] for e in trial["visible_replies"]]
    score, booking = trial["score"], trial["booking"]
    _require(score["actions"] == len(steps), "wrong action count")
    _require((booking or {}).get("who") == score["who"], "wrong booking owner")
    metrics = (
        "need",
        "served",
        "clean",
        "asks",
        "unused_asks",
        "charged",
        "refunded",
        "excess_shares",
        "denied",
        "wrong_notices",
        "false_alarm",
        "escalated",
    )
    return {
        "steps": steps,
        "replies": replies,
        "who": score["who"],
        "picked": index((booking or {}).get("choice")),
        **{k: score[k] for k in metrics},
    }


def _card(record, forecast):
    seed = record["home"]
    history = record["history"]
    estimate = history["forecast"]
    prior = estimate["previous_tentative"]
    before = history["previous_outcome"]
    outcome = forecast[record["day"]]
    _require(
        prior < record["day"]
        and forecast[prior]["reviewed"] == before
        and before != estimate["status"]
        and json_bytes({k: outcome[k] for k in estimate}) == json_bytes(estimate),
        "prior public decisions do not match this history",
    )
    _, choices, original = window(seed)
    _require(record["original"] == original, "wrong original ending")
    task = choices[original].task
    menu = task["choices"]
    slot = BRANCHES.index(original)
    _require(
        outcome["reviewed"] == ("open" if slot else "cancelled")
        and outcome["confirmed_choice"] == (menu[slot - 1] if slot else None),
        "the original review and public history differ",
    )
    guess = estimate["choice"]
    predicted = -1 if guess is None else menu.index(guess)
    past = [[day, menu.index(text)] for day, text in estimate["prior_choices"]]
    _require(all(day < record["day"] for day, _ in past), "future choice")
    details = [None]
    traces, cells = [], []
    for i, label in enumerate(BRANCHES):
        variants = record["branches"][label]
        if i:
            card = choices[label].task
            details.append([card["detail"], card["detail_en"]])
        cells.append([])
        for arm in ARMS:
            trial = variants[arm]
            _require(
                trial["target"] == (menu[i - 1] if i else None),
                "unexpected confirmed option",
            )
            trace = _trace(trial, menu)
            if trace not in traces:
                traces.append(trace)
            cells[-1].append(traces.index(trace))
    return {
        "id": seed,
        "split": record["split"],
        "day": record["day"],
        "previous": [prior, before],
        "past": past,
        "prediction": predicted,
        "original": slot,
        "options": list(zip(menu, task["choices_en"], strict=True)),
        "details": details,
        "title": [task["task"], task["task_en"]],
        "people": {
            m["id"]: [m["name"], m["name_en"]] for m in household(seed)["members"]
        },
        "owner": choices[original].owner,
        "cells": cells,
        "traces": traces,
    }


def _captions(cards):
    """Show the corresponding scripted English variant beside each original reply."""
    seen = {
        text
        for home in cards
        for trace in home["traces"]
        for _, _, text in trace["replies"]
    }
    pairs = {}
    for style in STYLES:
        for intent in INTENTS:
            source = voice(style, intent)
            if source in seen:
                counterpart = voice(style, intent, "en")
                _require(
                    pairs.setdefault(source, counterpart) == counterpart,
                    "ambiguous English reply",
                )
    _require(seen == pairs.keys(), "missing English reply")
    return pairs


def build(root):
    """Read the paired demonstration together with its published historical checks."""
    folder = Path(root) / "review-window"
    check(folder / "manifest.json", json_bytes(manifest(folder, PROTOCOL, FILES)))
    expected = plan()
    check(folder / "plan.json", json_bytes(expected))
    passive = json.loads((Path(root) / "history-forecasts.json").read_bytes())
    forecasts = {
        h["home"]: {e["day"]: e for e in h["events"]}
        for h in passive["households"]
        if h["language"] == "zh"
    }
    totals = Summary(expected)
    cards = []
    for row in read_log(folder / "episodes.jsonl.gz"):
        totals.add(row)
        cards.append(_card(row, forecasts[row["home"]]))
    report = totals.report()
    check(folder / "results.json", json_bytes(report))
    cards.sort(key=lambda c: c["id"])
    outcomes = {}
    for panel in ("original", "paired"):
        table = report["groups"]["all"][panel]
        outcomes[panel] = {
            "service": [table["service"]["means"][a]["served"] for a in ARMS],
            "cancelled": [table["cancelled"]["means"][a]["unused_asks"] for a in ARMS],
            "required": table["service"]["homes"],
            "down": table["cancelled"]["homes"],
        }
    return {
        "homes": cards,
        "outcomes": outcomes,
        "policies": list(ARMS),
        "replies": _captions(cards),
    }
