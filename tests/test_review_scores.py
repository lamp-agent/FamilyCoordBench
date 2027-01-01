"""Check weighting, nested comparisons and an informative missing denominator."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from unittest import TestCase

from familycoordbench.analysis import review_scores as scores
from familycoordbench.experiments.review_design import ARMS, BRANCHES
from familycoordbench.experiments.review_window import _agent

OPTIONS = ("L", "M", "R")


@dataclass(frozen=True)
class Estimate:
    status: str
    choice: str | None


def tiny(seed, original, status, *, choice=None, capacity=False, contacts=1):
    row = {
        "home": seed,
        "day": 8,
        "split": "transfer" if seed == 3 else "dev",
        "original": original,
        "history": {"forecast": {"status": status, "choice": choice}},
        "branches": {},
    }
    for i, label in enumerate(BRANCHES):
        cancelled = i == 0
        need = "cancelled" if cancelled else ("capacity" if capacity else "service")
        target = None if cancelled else OPTIONS[i - 1]
        group = {}
        for arm in ARMS:
            early = arm != "wait" and not (arm == "forecast" and status == "cancelled")
            correct = arm != "early_choice" or choice in (target, None)
            n = contacts if early else 0
            served = int(need == "service" and early and correct)
            score = {
                **dict.fromkeys(scores.METRICS, 0),
                "need": need,
                "served": served,
                "asks": n,
                "unused_asks": n if cancelled else 0,
                "clean": int(cancelled or capacity or served),
            }
            group[arm] = {"before_review": str(early), "score": score, "target": target}
        row["branches"][label] = group
    return row


def summarize(*records):
    summary = scores.Summary(
        {
            "selection": records,
            "households": len(records),
            "uncertainty": {"draws": 2000, "seed": 73},
        }
    )
    for record in records:
        summary.add(record)
    return summary.report()


class ReviewScoreTests(TestCase):
    def setUp(self):
        self.first = tiny(1, "cancel", "cancelled", choice="M", contacts=2)
        self.second = tiny(2, "confirm_2", "open", choice="M")
        self.third = tiny(3, "confirm_1", "open", capacity=True)

    def test_exclude_capacity_and_cancelled_from_required_service(self):
        report = summarize(self.first, self.second, self.third)
        self.assertEqual(report["homes"], 3)
        self.assertEqual(report["episodes"], 48)
        self.assertEqual(report["history_days"], 21)
        combined = report["groups"]["all"]
        p = combined["paired"]
        self.assertEqual((p["service"]["homes"], p["capacity"]["homes"]), (2, 1))
        self.assertEqual(p["cancelled"]["homes"], 3)
        result = p["primary"]["forecast_minus_ask_service"]
        self.assertEqual((result["first"], result["second"]), (0.5, 1))
        self.assertEqual(result["first_minus_second"], -0.5)
        self.assertIsNone(result["ci95"])
        dev = report["groups"]["dev"]["paired"]["primary"]
        self.assertEqual(dev["forecast_minus_ask_service"]["ci95"], [-1, 0])
        self.assertEqual((result["lower"], result["tied"], result["higher"]), (1, 1, 0))
        old = combined["original"]
        self.assertEqual(old["primary"]["forecast_minus_ask_service"]["households"], 1)
        self.assertEqual(
            old["primary"]["forecast_minus_ask_service"]["first_minus_second"], 0
        )
        self.assertEqual(
            old["primary"]["forecast_minus_ask_unused"]["first_minus_second"], -2
        )
        self.assertIsNone(old["primary"]["forecast_minus_ask_unused"]["ci95"])

    def test_cancellation_and_confirmation_get_equal_total_weight(self):
        rows = summarize(self.first, self.second)["groups"]["dev"]
        paired = rows["paired"]
        self.assertEqual(paired["all"]["means"]["ask"]["served"], 0.5)
        self.assertEqual(paired["all"]["means"]["ask"]["unused_asks"], 0.75)
        self.assertEqual(paired["all"]["means"]["early_choice"]["served"], 0.16666667)
        self.assertEqual(
            paired["primary"]["forecast_minus_ask_unused"]["first_minus_second"], -1
        )
        self.assertEqual(
            paired["secondary"]["early_choice_minus_ask_service"]["first_minus_second"],
            -0.66666667,
        )
        hits = rows["forecasts"]["option"]
        self.assertEqual(
            (hits["original_verified"], hits["original_cancelled_unknown"]), (1, 1)
        )
        self.assertEqual((hits["paired_correct"], hits["paired_verified"]), (2, 6))
        self.assertEqual(rows["forecasts"]["status"]["original_correct"], 2)
        self.assertEqual(rows["forecasts"]["status"]["paired_accuracy"], 0.5)

    def test_zero_eligible_homes_have_no_rate_or_interval(self):
        result = summarize(self.third)["groups"]["transfer"]
        for panel in ("original", "paired"):
            line = result[panel]["primary"]["forecast_minus_ask_service"]
            self.assertEqual(line["households"], 0)
            for metric in ("first", "second", "first_minus_second", "ci95"):
                self.assertIsNone(line[metric])
        self.assertIsNone(
            result["original"]["cancelled"]["means"]["ask"]["unused_asks"]
        )
        self.assertEqual(result["forecasts"]["option"]["predicted"], 0)

    def test_raw_counts_do_not_assume_the_predictor_was_correct(self):
        result = summarize(tiny(2, "confirm_3", "cancelled", choice="L"))
        predictions = result["groups"]["all"]["forecasts"]
        self.assertEqual(predictions["status"]["original_correct"], 0)
        self.assertEqual(predictions["option"]["original_correct"], 0)

    def test_reject_missing_branch_early_signal_or_different_service_needs(self):
        bad = deepcopy(self.first)
        for group in bad["branches"].values():
            group["early_choice"]["before_review"] = "late"
        with self.assertRaises(ValueError):
            summarize(bad)
        bad = deepcopy(self.first)
        del bad["branches"]["confirm_3"]
        with self.assertRaises(ValueError):
            summarize(bad)
        for field, value in (("before_review", "different"), ("target", "M")):
            bad = deepcopy(self.second)
            bad["branches"]["confirm_1"]["ask"][field] = value
            with self.assertRaises(ValueError):
                summarize(bad)
        bad = deepcopy(self.first)
        for arm in ARMS:
            bad["branches"]["confirm_1"][arm]["score"]["need"] = "capacity"
        with self.assertRaises(ValueError):
            summarize(bad)
        with self.assertRaises(ValueError):
            summarize(self.second, self.second)

    def test_controls_use_predictions_only_for_the_intended_decision(self):
        forecast = Estimate("cancelled", "M")
        self.assertEqual(_agent("forecast", forecast).name, "reactive")
        self.assertEqual(_agent("ask", forecast).name, "cautious")
        self.assertEqual(
            _agent("early_choice", forecast).reader("x", "y", [], "zh"), "M"
        )
        positive = Estimate("open", None)
        self.assertEqual(_agent("forecast", positive).name, "cautious")
        self.assertIs(
            _agent("early_choice", positive).reader, _agent("ask", positive).reader
        )
        with self.assertRaises(ValueError):
            _agent("unknown", forecast)
