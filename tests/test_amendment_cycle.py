"""Public readings and held-out amendment predictions."""

import json
import unittest
from collections import Counter
from dataclasses import asdict, replace
from itertools import permutations
from unittest.mock import patch

from familycoordbench.experiments import amendment_cycle as cycle
from familycoordbench.households.catalog import seeds

MENU = ("4 books", "6 books", "8 books")
TITLE = "Collect the books."


def observation(n, minute, choices=MENU):
    return {
        "minute": minute,
        "language": "en",
        "task": {
            "task": TITLE,
            "choices": list(choices),
            "detail": f"Each of the {n} readers needs two books.",
        },
    }


class CycleForecasts(unittest.TestCase):
    def test_visible_text_only_and_permuted_menus(self):
        for order in permutations(MENU):
            raw = observation(2, 0, order)
            reading = cycle._read(raw)
            raw.update(seed=123, future="8 books", members=[{"style": "precise"}])
            raw["task"].update(id="hidden-template", correct=1, revision="6 books")
            self.assertEqual(cycle._read(raw), reading)
            raw["task"]["choices"].clear()
            self.assertEqual(
                asdict(reading),
                {"task": TITLE, "choices": MENU, "option": "4 books"},
            )
            self.assertEqual(
                cycle.predict(reading, [("6 books", "8 books")]), "6 books"
            )

    def test_only_reset_and_wait_to_review_are_needed(self):
        class PublicOnly:
            def reset(self):
                return observation(3, 0)

            def step(self, action):
                if action != {"op": "wait", "minutes": 14}:
                    raise AssertionError("unexpected interaction")
                return observation(4, 14, MENU[::-1]), False

        with patch.object(cycle, "HouseholdEnv", return_value=PublicOnly()) as env:
            opening, revised = cycle._observe(42, "en")
        env.assert_called_once_with(42, 1, last="amend", language="en")
        self.assertEqual((opening.option, revised), ("6 books", "8 books"))
        with self.assertRaises(ValueError):
            cycle._read(observation(9, 0))

    def test_all_three_edges_missing_and_conflicting_evidence(self):
        a, b, _ = MENU
        for first, second, third in permutations(MENU):
            evidence = [(first, second)]
            for start, expected in ((first, second), (second, third), (third, first)):
                opening = cycle.Reading(TITLE, MENU, start)
                self.assertEqual(cycle.predict(opening, evidence), expected)
                self.assertEqual(
                    cycle.predict(opening, [*evidence, (third, first)]), expected
                )
                self.assertIsNone(cycle.predict(opening, []))
                self.assertIsNone(cycle.predict(opening, [*evidence, (third, second)]))
        with self.assertRaises(ValueError):
            cycle.predict(cycle.Reading(TITLE, MENU, a), [(b, b)])

    def test_target_review_changes_score_without_changing_prediction(self):
        a, b, c = MENU
        opening = cycle.Reading(TITLE, MENU, a)
        for actual in (b, c):
            panel = {
                1: (opening, actual),
                2: (replace(opening, option=c), a),
                3: (replace(opening, task="Other"), c),
                4: (replace(opening, choices=(a, c, "9 books")), c),
            }
            with (
                patch.object(cycle, "_panels", return_value=[("en", "dev", panel)]),
                patch.object(cycle, "predict", wraps=cycle.predict) as predictor,
            ):
                report = cycle.report()
            self.assertEqual(predictor.call_args_list[0].args, (opening, [(c, a)]))
            row = report["rows"][0]
            self.assertEqual(row["reference_households"], 1)
            self.assertEqual(row["prediction"], b)
            self.assertEqual(row["correct"], actual == b)
            self.assertEqual(
                report["summary"]["en"]["dev"]["accuracy"], float(actual == b)
            )
            for unique in report["rows"][2:]:
                self.assertIsNone(unique["prediction"])
                self.assertIsNone(unique["correct"])

    def test_separate_languages_and_splits_never_supply_missing_references(self):
        opening = cycle.Reading(TITLE, MENU, MENU[0])
        with (
            patch.object(
                cycle, "seeds", side_effect=lambda s: (1,) if s == "dev" else (2,)
            ),
            patch.object(cycle, "_observe", return_value=(opening, MENU[1])),
        ):
            report = cycle.report()
        self.assertEqual(len(report["rows"]), 4)
        for row in report["rows"]:
            self.assertEqual(row["reference_households"], 0)
            stats = report["summary"][row["language"]][row["split"]]
            self.assertEqual(
                stats, {"households": 1, "covered": 0, "correct": 0, "accuracy": None}
            )

    def test_public_cohort_and_report_match_forecasts(self):
        report = cycle.report()
        self.assertEqual(json.loads(json.dumps(report, allow_nan=False)), report)
        predictions = cycle.forecast()
        self.assertEqual(
            set(predictions), {(h, lang) for h in seeds() for lang in ("zh", "en")}
        )
        self.assertEqual(len(report["rows"]), len(predictions))

        def group(row):
            return row["language"], row["split"], row["task"], frozenset(row["choices"])

        sizes = Counter(group(row) for row in report["rows"])
        pending = predictions.copy()
        for row in report["rows"]:
            self.assertEqual(row["reference_households"], sizes[group(row)] - 1)
            guess = pending.pop((row["home"], row["language"]))
            self.assertEqual(guess, row["prediction"])
            if row["home"] == 1104:
                self.assertEqual(row["reference_households"], 0)
                self.assertIsNone(guess)
                self.assertIsNone(row["correct"])
            else:
                self.assertNotEqual(guess, row["initial"])
                self.assertEqual(guess, row["revised"])
                self.assertIn(guess, row["choices"])
                self.assertIs(row["correct"], True)
        self.assertEqual(pending, {})
        for lang in ("zh", "en"):
            for split, homes, n in (("dev", 80, 80), ("transfer", 40, 39)):
                self.assertEqual(
                    report["summary"][lang][split],
                    {"households": homes, "covered": n, "correct": n, "accuracy": 1.0},
                )
