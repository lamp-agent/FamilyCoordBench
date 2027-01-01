"""Check the repeated forecast prompts independently of household counts."""

import json
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from familycoordbench.analysis import forecast_pairs as pairs
from familycoordbench.records import read_log

ROOT = Path(__file__).resolve().parents[1] / "results"


class MenuTests(unittest.TestCase):
    def test_same_forecast_different_objectives(self):
        card = pairs.menu([6, 3, 1], [0, 0, 1])
        self.assertTrue(card["conflict"])
        self.assertEqual(card["credit"], [[4, 7, 9], [4, 7, 0]])
        self.assertEqual(card["optimal"], ["C", "B"])
        with self.assertRaises(ValueError):
            pairs.menu([5, 3, 1], [0, 0, 1])

    def test_ties_and_menu_order(self):
        row = pairs.menu([6, 3, 1], [0, 1, 1])
        self.assertEqual(row["optimal"], ["C", "BC"])
        self.assertFalse(row["conflict"])
        other = pairs.menu([3, 1, 6], [1, 1, 0])
        self.assertEqual(other["optimal"], ["B", "AB"])
        for left, right in zip(row["credit"], other["credit"], strict=True):
            self.assertEqual(left[1:] + left[:1], right)

    def test_repeated_menus_change_the_weight_but_not_the_number_of_different_answers(self):
        first = pairs.menu([6, 3, 1], [0, 0, 1])
        first.update(uses=20, choices={"trial": "CB"})
        other = pairs.menu([1, 6, 3], [1, 0, 0])
        other.update(uses=5, choices={"trial": "AA"})
        official = {
            "objectives": {"pairs": 25, "changed_member": 20, "both_optimal": 20},
            "targets": {
                "clean": {"credit": 225, "ceiling": 225},
                "agreed_clean": {"credit": 140, "ceiling": 175},
            },
        }
        result = pairs.summarize([first, other], "trial", official)
        self.assertEqual(result, {"pairs": 2, "changed_member": 1, "both_optimal": 1})
        official["targets"]["clean"]["credit"] -= 1
        with self.assertRaisesRegex(ValueError, "credit"):
            pairs.summarize([first, other], "trial", official)


@unittest.skipUnless((ROOT / "model-report.json").is_file(), "requires the complete measurement archive")
class ForecastRecountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        report = json.loads((ROOT / "model-report.json").read_bytes())["tools"]
        cls.official = report["forecast"]
        cls.data = report["forecast_pairs"]

    def test_prompts_and_weighted_outcomes_cover_the_published_design(self):
        self.assertEqual(pairs.analyze(ROOT / "forecast", self.official), self.data)
        rows = self.data["menus"]
        self.assertEqual(len(rows), 42)
        self.assertEqual(len({v for row in rows for v in row["prompts"]}), 84)
        self.assertEqual(sum(row["uses"] for row in rows), 1440)
        conflicts = [r for r in rows if r["conflict"]]
        self.assertEqual(Counter(r["language"] for r in conflicts), {"en": 6, "zh": 6})
        self.assertEqual(sum(r["uses"] for r in conflicts), 144)
        self.assertEqual({r["uses"] for r in conflicts}, {5, 6, 7, 17, 20})
        for alias, report in self.official.items():
            switches = [r for r in conflicts if len(set(r["choices"][alias])) == 2]
            self.assertEqual(len(switches), self.data["unique"]["conflict"][alias]["changed_member"])
            self.assertEqual(
                sum(r["uses"] for r in switches), report["conflict"]["objectives"]["changed_member"]
            )

    def test_mismatched_or_duplicate_recipient_is_an_error(self):
        row = next(iter(read_log(ROOT / "forecast" / "selections.jsonl.gz")))
        with (
            patch.object(pairs, "read_log", return_value=[row, row]),
            self.assertRaisesRegex(ValueError, "repeated"),
        ):
            pairs.analyze(ROOT / "forecast", self.official)
        row["choices"][0]["who"] = "other"
        with (
            patch.object(pairs, "read_log", return_value=[row]),
            self.assertRaisesRegex(ValueError, "menu"),
        ):
            pairs.analyze(ROOT / "forecast", self.official)
