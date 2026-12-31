"""Reconstruct choices from option text and check the published paired tables."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from familycoordbench.analysis import rotation
from familycoordbench.experiments import repeat
from familycoordbench.households.catalog import variants

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


class PairedChoices(TestCase):
    def one(self, original, rotated, rewritten):
        choices = {}
        for arm, letters in zip(rotation.ARMS, (original, rotated, rewritten), strict=True):
            choices["zh", "books", arm, -1] = "A"
            for i, letter in enumerate(letters):
                choices["zh", "books", arm, i] = letter
        return rotation._template("zh", variants("books"), choices)

    def test_letter_and_meaning_are_different_after_rotation(self):
        follows = self.one("ABC", "CAB", "ACB")
        self.assertEqual((follows["same_letter"], follows["unchanged_rotate"]), (0, 3))
        self.assertEqual((follows["both_orders_all_three"], follows["all_nine"]), (1, 0))
        self.assertEqual(self.one("ABC", "CAB", "ABC")["all_nine"], 1)
        fixed = self.one("AAA", "AAA", "AAA")
        self.assertEqual((fixed["same_letter"], fixed["unchanged_rotate"]), (3, 0))
        self.assertEqual([fixed[k] for k in ("lost", "gained", "correct_both", "wrong_both")], [1, 1, 0, 1])
        self.assertEqual([fixed["masked_" + k] for k in rotation.ARMS], [1, 1, 1])

    def test_a_repeated_wrong_option_can_be_stable(self):
        result = self.one("BBB", "AAA", "BBB")
        self.assertEqual(result["unchanged_rotate"], 3)
        self.assertEqual(result["wrong_both"], 2)
        self.assertEqual(result["correct_both"], 1)
        self.assertEqual(result["both_orders_all_three"], 0)

    def test_inconsistent_letter_or_repeated_input_is_rejected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "records.jsonl"
            row = {"key": ["zh", "books", "rotate", 1],
                   "record": {"logits": {"A": 1, "B": 1, "C": 0}, "choice": "B"}}
            path.write_text(json.dumps(row) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "inconsistent"):
                rotation._read(path)
            row["record"]["choice"] = "A"
            path.write_text((json.dumps(row) + "\n") * 2, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "repeated"):
                rotation._read(path)


class PublishedInstructions(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scores = rotation.recount(RESULTS / "instructions")

    def test_all_three_slices_add_up(self):
        self.assertEqual(len(self.scores), 10)
        for model in self.scores.values():
            for key, r in model.items():
                total = 150 if key == "all" else 75
                self.assertEqual(sum(r[k] for k in ("lost", "gained", "correct_both", "wrong_both")), total)
                self.assertEqual(r["correct_original"], r["correct_both"] + r["lost"])
                self.assertEqual(r["correct_rotate"], r["correct_both"] + r["gained"])
                self.assertLessEqual(r["same_letter"] + r["unchanged_rotate"], total)
                self.assertLessEqual(r["all_nine"], r["both_orders_all_three"])
                self.assertEqual(3*r["templates"], total)
            for field, value in model["all"].items():
                self.assertEqual(value, model["en"][field] + model["zh"][field])

    def test_bilingual_tables_and_costs_match_the_recorded_calls(self):
        block = "\n".join(rotation.table(self.scores))
        for filename in ("instruction-results.md", "instruction-results.zh-CN.md"):
            self.assertIn(block, (ROOT / "docs" / filename).read_text("utf-8"))
        results = json.loads((RESULTS / "instructions/results.json").read_bytes())
        costs = [row["cost"] for row in results.values()]
        self.assertEqual(sum(c["calls"] for c in costs), 6000)
        self.assertEqual(sum(c["input_tokens"] for c in costs), 583582)
        self.assertEqual(round(sum(c["latency_us"] for c in costs)/1_000_000), 11264)
        self.assertEqual(sum(c["invalid"] + c["output_tokens"] for c in costs), 0)

    def test_same_operator_repeated_all_pilot_choices(self):
        data = repeat.process(RESULTS / "instruction-pilot", RESULTS / "instructions", verify=True)
        self.assertEqual(len(data), 3)
        for row in data.values():
            for name in ("trials", "identical_tokenization", "same_choice", "same_logits"):
                self.assertEqual(row[name], 600)
            self.assertEqual(row["max_abs_logit_change"], 0)
