"""Household-level review forecasts, service, contact costs and paired uncertainty."""

from __future__ import annotations

from collections import Counter
from math import fsum
from statistics import mean

from ..experiments.review_design import ARMS, BRANCHES, PROTOCOL, SPLITS
from .paired import _interval

# Give each home equal weight after averaging its target branches.
METRICS = (
    "complete",
    "clean",
    "agreed_clean",
    "served",
    "asks",
    "unused_asks",
    "pings",
    "charged",
    "refunded",
    "denied",
    "excess_shares",
    "wrong_notices",
    "abandoned_notices",
    "false_alarm",
    "right_option",
    "owner_calls",
    "actions",
    "duty_minutes",
)


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _average(values):
    values = list(values)
    return round(fsum(values) / len(values), 8) if values else None


def _difference(pairs, settings):
    values = [first - second for first, second in pairs]
    ci = _interval(values, settings["draws"], settings["seed"]) if settings else None
    return {
        "households": len(values),
        "first": _average(first for first, _ in pairs),
        "second": _average(second for _, second in pairs),
        "first_minus_second": _average(values),
        "ci95": [round(x, 8) for x in ci] if ci else None,
        "higher": sum(x > 0 for x in values),
        "tied": values.count(0),
        "lower": sum(x < 0 for x in values),
    }


def _home(item):
    trials = item["branches"]
    _require(set(trials) == set(BRANCHES), "missing or unknown ending")
    for group in trials.values():
        _require(set(group) == set(ARMS), "missing or unknown policy")
    facts = {}
    for label, group in trials.items():
        needs = {row["score"]["need"] for row in group.values()}
        targets = {row["target"] for row in group.values()}
        _require(len(needs) == len(targets) == 1, "policies faced different tasks")
        facts[label] = (needs.pop(), targets.pop())
    _require(facts["cancel"] == ("cancelled", None), "cancellation differs")
    active = [facts[b] for b in BRANCHES[1:]]
    status = {need for need, _ in active}
    options = {target for _, target in active}
    _require(
        len(status) == 1
        and status <= {"service", "capacity"}
        and None not in options
        and len(options) == 3,
        "inconsistent service or missing instruction",
    )
    forecast = item["history"]["forecast"]
    _require(
        forecast["status"] in ("open", "cancelled")
        and (forecast["choice"] is None or forecast["choice"] in options),
        "invalid forecast",
    )
    for arm in ARMS:
        _require(
            len({group[arm]["before_review"] for group in trials.values()}) == 1,
            "early history differs across endings",
        )
    for group in trials.values():
        _require(
            group["ask"]["before_review"] == group["early_choice"]["before_review"],
            "early choice changed contact behavior before review",
        )
        baseline = group["ask"] if forecast["status"] == "open" else group["wait"]
        _require(
            group["forecast"] == baseline, "invitation control changed another action"
        )
        if forecast["choice"] is None:
            _require(group["early_choice"] == group["ask"], "fallback action changed")
    original = item["original"]
    _require(original in facts, "missing original")
    return {
        "home": item["home"],
        "split": item["split"],
        "day": item["day"],
        "original": original,
        "forecast": forecast["status"],
        "predicted_option": forecast["choice"],
        "original_option": facts[original][1],
        "service": active[0][0] == "service",
        "options": [target for _, target in active],
        "scores": {
            label: {arm: group[arm]["score"] for arm in ARMS}
            for label, group in trials.items()
        },
    }


def _metrics(row, arm, endings):
    return {k: mean(row["scores"][label][arm][k] for label in endings) for k in METRICS}


def _panel(rows, paired, settings):
    """Condition primary metrics on observed need, with one contribution per home."""
    service, cancelled, capacity, combined = [], [], [], []
    for row in rows:
        original = row["original"]
        confirmed = paired or original != "cancel"
        if confirmed:
            active = {
                arm: _metrics(row, arm, BRANCHES[1:] if paired else [original])
                for arm in ARMS
            }
            (service if row["service"] else capacity).append(active)
        if paired or not confirmed:
            down = {arm: _metrics(row, arm, ["cancel"]) for arm in ARMS}
            cancelled.append(down)
        if paired:
            combined.append(
                {
                    arm: {k: (active[arm][k] + down[arm][k]) / 2 for k in METRICS}
                    for arm in ARMS
                }
            )
        else:
            combined.append(active if confirmed else down)

    def measures(homes):
        return {
            "homes": len(homes),
            "means": {
                arm: {k: _average(home[arm][k] for home in homes) for k in METRICS}
                for arm in ARMS
            },
        }

    def paired_metric(homes, arm, metric):
        return _difference(
            [(h[arm][metric], h["ask"][metric]) for h in homes], settings
        )

    return {
        "primary": {
            "forecast_minus_ask_service": paired_metric(service, "forecast", "served"),
            "forecast_minus_ask_unused": paired_metric(
                cancelled, "forecast", "unused_asks"
            ),
        },
        "secondary": {
            "wait_minus_ask_service": paired_metric(service, "wait", "served"),
            "early_choice_minus_ask_service": paired_metric(
                service, "early_choice", "served"
            ),
        },
        "all": measures(combined),
        "service": measures(service),
        "cancelled": measures(cancelled),
        "capacity": measures(capacity),
    }


def _predictions(rows):
    predicted = [r for r in rows if r["predicted_option"] is not None]
    verified = [r for r in predicted if r["original"] != "cancel"]

    def status_match(row, label):
        need = row["scores"][label]["ask"]["need"]
        return int((need == "cancelled") == (row["forecast"] == "cancelled"))

    return {
        "status": {
            "predicted": len(rows),
            "original_correct": sum(status_match(r, r["original"]) for r in rows),
            "paired_accuracy": _average(
                (
                    status_match(r, "cancel")
                    + mean(status_match(r, b) for b in BRANCHES[1:])
                )
                / 2
                for r in rows
            ),
        },
        "option": {
            "predicted": len(predicted),
            "original_verified": len(verified),
            "original_correct": sum(
                r["predicted_option"] == r["original_option"] for r in verified
            ),
            "original_cancelled_unknown": len(predicted) - len(verified),
            "paired_verified": len(predicted) * 3,
            "paired_correct": sum(
                opt == r["predicted_option"] for r in predicted for opt in r["options"]
            ),
        },
    }


class Summary:
    def __init__(self, spec):
        self.spec = spec
        self.rows = []

    def add(self, episode):
        _require(len(self.rows) < len(self.spec["selection"]), "extra household")
        expected = self.spec["selection"][len(self.rows)]
        _require(
            all(
                episode[k] == expected[k] for k in ("home", "split", "day", "original")
            ),
            "household differs from plan",
        )
        self.rows.append(_home(episode))

    def report(self):
        _require(
            len({r["home"] for r in self.rows})
            == len(self.rows)
            == self.spec["households"],
            "missing or repeated household",
        )
        groups = {}
        for split in ("all", *SPLITS):
            rows = [r for r in self.rows if split == "all" or split == r["split"]]
            # The registered resampling units are homes within one split.
            settings = None if split == "all" else self.spec["uncertainty"]
            groups[split] = {
                "homes": len(rows),
                "endings": dict(Counter(r["original"] for r in rows)),
                "forecasts": _predictions(rows),
                "original": _panel(rows, False, settings),
                "paired": _panel(rows, True, settings),
            }
        return {
            "protocol": PROTOCOL,
            "homes": len(self.rows),
            "episodes": len(self.rows) * len(ARMS) * len(BRANCHES),
            "history_days": sum(r["day"] - 1 for r in self.rows),
            "groups": groups,
        }
