"""Match service by the actual day before interpreting equal totals."""

import json
import unittest
from copy import deepcopy
from pathlib import Path

from familycoordbench.analysis import models, overlap
from familycoordbench.records import read_log

ROOT = Path(__file__).resolve().parents[1] / "results"


class MatchedServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = ROOT / "pipeline"
        cls.path = root / "episodes.jsonl.gz"
        cls.scores = models._performance(
            json.loads((root / "results.json").read_bytes()), read_log(root / "cells.jsonl.gz")
        )
        rows = json.loads((ROOT / "reader-effects" / "results.json").read_bytes())
        cls.primary = models._paired(rows["primary"], cls.scores)

    def test_partition_does_not_assume_the_two_components_are_additive(self):
        result = overlap.groups(set(range(5)), {0, 1}, {0, 2}, {1, 3}, {0, 2, 4})
        self.assertEqual(
            result,
            {
                "shared": {"cases": 1, "combined": 0, "rules": 1},
                "tasks_only": {"cases": 1, "combined": 1, "rules": 0},
                "replies_only": {"cases": 1, "combined": 0, "rules": 1},
                "neither": {"cases": 2, "combined": 1, "rules": 1},
            },
        )
        with self.assertRaisesRegex(ValueError, "unknown service"):
            overlap.groups({0, 1}, {2}, set(), set(), {0})

    def test_equal_counts_do_not_imply_paired_agreement(self):
        cases = [{"home": home} for home in [1, 1, 2, 2]]
        effect = {
            "higher": 0,
            "lower": 0,
            "same": 2,
            "discordant_pairs": 4,
            "left_served": 2,
            "right_served": 2,
        }
        overlap._check_effect(cases, {0, 3}, {1, 2}, effect)
        with self.assertRaisesRegex(ValueError, "paired service"):
            overlap._check_effect(cases, {0, 1}, {2, 3}, effect)
        with self.assertRaisesRegex(ValueError, "paired service"):
            overlap._check_effect(cases, {0, 3}, {0, 3}, effect)

    def test_public_recount_covers_each_home_order_language_and_source(self):
        report = overlap.recount(read_log(self.path), self.scores, self.primary)
        self.assertEqual(len(report["cases"]), 384)
        ids = {(c["home"], c["language"], c["order"]) for c in report["cases"]}
        self.assertEqual(len(ids), 384)
        self.assertEqual(len({h for h, _, _ in ids}), 96)
        self.assertEqual(set(report["schedules"]), {c["case"] for c in report["cases"]})
        self.assertEqual(set(report["by_source"]), set(self.scores))
        for voice, data in report["by_source"].items():
            self.assertEqual(set(data["groups"]), set(self.primary))
            for arm, hits in data["served"].items():
                self.assertEqual(hits, sorted(set(hits)))
                self.assertEqual(len(hits), self.scores[voice][arm]["served"])
            for model, counts in data["groups"].items():
                self.assertEqual(sum(r["cases"] for r in counts.values()), 384)
                for key, opt in (("tasks_only", "tasks"), ("replies_only", "replies")):
                    expected = len(data["served"][model + "/" + opt])
                    self.assertEqual(counts["shared"]["cases"] + counts[key]["cases"], expected)
                self.assertEqual(
                    sum(r["combined"] for r in counts.values()), len(data["served"][model + "/both"])
                )
                self.assertEqual(sum(r["rules"] for r in counts.values()), len(data["served"]["rules"]))

    def test_missing_or_misaligned_rows_do_not_change_the_denominator(self):
        first = next(iter(read_log(self.path)))
        with self.assertRaisesRegex(ValueError, "missing household"):
            overlap.recount([first], self.scores, self.primary)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            overlap.recount([first, first], self.scores, self.primary)
        for key, value in (("case", "unknown"), ("need", "unknown"), ("runs", first["runs"][:-1])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                overlap.recount([dict(first, **{key: value})], self.scores, self.primary)
        for key in (-1, True, len(first["paths"])):
            row = deepcopy(first)
            row["runs"][0]["path"] = key
            with self.assertRaisesRegex(ValueError, "invalid episode path"):
                overlap.recount([row], self.scores, self.primary)

    def test_unpaired_aggregate_is_rejected(self):
        counts = deepcopy(self.scores)
        counts["script"]["rules"]["served"] += 1
        with self.assertRaisesRegex(ValueError, "served counts"):
            overlap.recount(read_log(self.path), counts, self.primary)
