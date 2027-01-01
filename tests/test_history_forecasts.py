"""Observation-only history controls and independent scoring after day 90."""

from __future__ import annotations

import json
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from dataclasses import FrozenInstanceError, asdict, replace
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.analysis import history_forecasts as hf
from familycoordbench.households import catalog

MENU = ("4 books", "6 books", "8 books")


def opening(day, n=None):
    return hf.PublicView(
        day,
        0,
        "en",
        "tentative" if n is None else "open",
        "Collect the books.",
        MENU,
        None if n is None else f"Each of the {n} readers needs two books.",
    )


def resolution(day, n=None, minute=14):
    return replace(
        opening(day, n), status="cancelled" if n is None else "open", minute=minute
    )


class Forecasts(unittest.TestCase):
    def test_projected_view_has_no_answer_identifiers_or_roster(self):
        raw = {
            "day": 1,
            "minute": 0,
            "language": "en",
            "seed": 123,
            "members": ["someone"],
            "future": "cancelled",
            "task": {
                "task": "Collect the books.",
                "choices": list(MENU),
                "detail": None,
                "status": "tentative",
                "owner": "m0",
                "correct": 2,
                "id": "catalog-id",
            },
        }
        view = hf.public_view(raw)
        raw["task"]["choices"][0] = "changed"
        self.assertEqual(view, opening(1))
        self.assertEqual(
            set(asdict(view)),
            {"day", "minute", "language", "status", "title", "choices", "detail"},
        )
        with self.assertRaises(ValueError):
            hf.HistoryForecaster(1).opening(raw)

    def test_identical_prefix_all_continuations_and_late_observation(self):
        reader = hf.HistoryForecaster(1)
        reader.opening(opening(1, 2))  # Initially open days need no review.
        reader.opening(opening(2))
        reader.review(resolution(2, 3, minute=17))
        for result in (None, 2, 3, 4):
            branch = deepcopy(reader)
            forecast = branch.opening(opening(3))
            branch.review(resolution(3, result))
            self.assertEqual(
                forecast,
                hf.Prediction(
                    "cancelled", "8 books", 2, ((1, "4 books"), (2, "6 books"))
                ),
            )
            with self.assertRaises(FrozenInstanceError):
                forecast.status = "open"

    def test_excludes_cancellations_amendments_and_repeated_answers(self):
        for result in (None, 2):
            reader = hf.HistoryForecaster(1)
            reader.opening(opening(1, 2))
            reader.review(
                resolution(1, 4)
            )  # Replacement differs from the initial instruction.
            reader.opening(opening(2))
            reader.review(resolution(2, result))
            forecast = reader.opening(opening(3))
            self.assertIsNone(forecast.choice)
            self.assertEqual(forecast.status, "open" if result is None else "cancelled")
            self.assertNotIn((1, "8 books"), forecast.prior_choices)
            self.assertEqual(len(forecast.prior_choices), 1 if result is None else 2)

    def test_only_a_matching_ordered_menu_in_the_third_rotation(self):
        for changed in (
            replace(opening(3), title="Different"),
            replace(opening(3), choices=MENU[::-1]),
        ):
            reader = hf.HistoryForecaster(1)
            reader.opening(opening(1, 2))
            reader.opening(opening(2, 3))
            self.assertIsNone(reader.opening(changed).choice)
        reader = hf.HistoryForecaster(2)
        reader.opening(opening(1, 2))
        reader.opening(opening(2, 3))
        self.assertIsNone(reader.opening(opening(3)).choice)
        reader.review(resolution(3))
        for day in range(4, 7):
            reader.opening(opening(day, 2))
        self.assertFalse(reader.opening(opening(7)).prior_choices)

    def test_reset_and_observation_order(self):
        reader = hf.HistoryForecaster(10)
        for day in range(1, 15):
            reader.opening(opening(day, 3))
        reader.opening(opening(15))
        with self.assertRaises(ValueError):
            reader.opening(opening(16))
        with self.assertRaises(ValueError):
            reader.review(resolution(15, 2, minute=13))
        reader.review(resolution(15, 2, minute=28))
        self.assertIsNone(reader.opening(opening(16)).status)
        with self.assertRaises(ValueError):
            reader.review(resolution(17))
        with self.assertRaises(ValueError):
            hf.HistoryForecaster(10).opening(resolution(1))
        with self.assertRaises(ValueError):
            hf.HistoryForecaster(10).opening(replace(opening(1), detail="leaked"))

    def test_real_public_events_verify_denominators_and_audit(self):
        with patch.object(hf, "audit", wraps=hf.audit) as audited:
            report = hf._report(
                {"dev": [1002], "transfer": [catalog.seeds("transfer")[0]]}
            )
        self.assertEqual(audited.call_count, 4)
        for group in report["by_language"].values():
            self.assertEqual(group["all"]["days"], 180)
            for split in ("dev", "transfer"):
                total = group[split]
                self.assertEqual(
                    (total["tentative"], total["confirmed"], total["cancelled"]),
                    (12, 6, 6),
                )
                self.assertEqual(
                    total["status"],
                    {"predictions": 6, "correct": 6, "coverage": 0.5, "accuracy": 1.0},
                )
                c = total["choice"]
                self.assertEqual(
                    c["predictions"], c["verified"] + c["cancelled_unknown"]
                )
                self.assertEqual(c["correct"], c["verified"])
        for row in report["households"]:
            for event in row["events"]:
                self.assertTrue(
                    all(d < event["day"] for d, _ in event["prior_choices"])
                )
                if event["reviewed"] == "cancelled":
                    self.assertIsNone(event["confirmed_choice"])
            if row["home"] == 1002:
                events = {e["day"]: e for e in row["events"]}
                self.assertEqual([d for d, _ in events[42]["prior_choices"]], [12, 27])
                self.assertIsNotNone(events[42]["choice"])
                self.assertEqual(events[42]["choice"], events[42]["confirmed_choice"])
                self.assertIsNotNone(events[43]["choice"])
                self.assertIsNone(events[43]["confirmed_choice"])

    def test_forecasts_precede_wait_and_only_public_views_reach_the_reader(self):
        order = []

        class Recorder(hf.HistoryForecaster):
            def opening(self, view):
                order.append(("opening", type(view), view.minute))
                return super().opening(view)

            def review(self, view):
                order.append(("review", type(view), view.minute))
                super().review(view)

        class Clock(hf.HouseholdEnv):
            def step(self, action):
                order.append(action["op"])
                return super().step(action)

            def evidence(self):
                order.append("evidence")
                return super().evidence()

        with (
            patch.object(hf, "HouseholdEnv", Clock),
            patch.object(hf, "HistoryForecaster", Recorder),
        ):
            hf._episode(1002, "dev", "zh")
        day = [
            ("opening", hf.PublicView, 0),
            "wait",
            ("review", hf.PublicView, 14),
            "end",
        ]
        self.assertEqual(order, day * 90 + ["evidence"])

    def test_wrong_prediction_is_scored_not_replaced_by_actual_review(self):
        original = hf.HistoryForecaster.opening

        def wrong(reader, view):
            prediction = original(reader, view)
            if prediction.status:
                prediction = replace(
                    prediction,
                    status="open" if prediction.status == "cancelled" else "cancelled",
                )
            if prediction.choice:
                other = next(k for k in view.choices if k != prediction.choice)
                prediction = replace(prediction, choice=other)
            return prediction

        with patch.object(hf.HistoryForecaster, "opening", wrong):
            result = hf._summary([hf._episode(1002, "dev", "en")])
        self.assertEqual(result["status"]["predictions"], 6)
        self.assertGreater(result["choice"]["verified"], 0)
        for field in ("status", "choice"):
            self.assertEqual(result[field]["accuracy"], 0.0)

    def test_no_answer_after_cancellation_and_no_denominator(self):
        event = {
            "status": None,
            "reviewed": "cancelled",
            "choice": "4 books",
            "confirmed_choice": None,
        }
        total = hf._summary([{"events": [event]}])
        self.assertIsNone(total["status"]["accuracy"])
        self.assertIsNone(total["choice"]["accuracy"])
        self.assertIsNone(total["choice"]["confirmed_coverage"])
        self.assertEqual(total["choice"]["cancelled_unknown"], 1)

    def test_cli_recomputes_and_detects_an_edited_event(self):
        original = hf._report

        def tiny(cohort):
            self.assertEqual([len(cohort[k]) for k in ("dev", "transfer")], [80, 40])
            return original({"dev": [1002]})

        with (
            TemporaryDirectory() as tmp,
            redirect_stdout(StringIO()),
            patch.object(hf, "_report", tiny),
        ):
            path = Path(tmp) / "history" / "report.json"
            hf.main(["--out", str(path)])
            hf.main(["--verify", str(path)])
            with self.assertRaisesRegex(ValueError, "new output"):
                hf.run(path)
            data = json.loads(path.read_bytes())
            data["households"][0]["events"][0]["choice"] = "changed"
            path.write_bytes(hf.json_bytes(data))
            with self.assertRaisesRegex(ValueError, "differs from replay"):
                hf.run(path, verify=True)
