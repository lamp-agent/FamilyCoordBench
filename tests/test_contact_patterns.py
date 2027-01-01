"""Supplementary controls preserve the original second-contact protocol."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from familycoordbench.analysis import contact_patterns as p
from familycoordbench.records import json_bytes, read_log, write_log

RESULTS = Path(__file__).resolve().parents[1] / "results"


class PatternTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = p.report(RESULTS / "second-contact")

    def test_visible_start_gap_rule_ignores_end_times_prices_and_resources(self):
        data = self.report
        self.assertEqual(
            (RESULTS / "contact-patterns.json").read_bytes(), json_bytes(data)
        )
        totals = data["start_gap"]["totals"]
        self.assertEqual(totals["all"]["correct"], 1698)
        self.assertEqual(totals["all"]["stable"], 340)
        self.assertEqual(
            [totals[k]["perfect_homes"] for k in ("dev", "transfer", "all")], [6, 6, 12]
        )
        row = next(
            m
            for m in read_log(RESULTS / "second-contact/menus.jsonl.gz")
            if (m["home"], m["timing"], m["order"]) == (1014, "change", "ABC")
        )
        text = row["prompt"][1]
        self.assertEqual(p.shortcut(text, use_gap=False), "C")
        self.assertEqual(p.shortcut(text), "B")
        modified = text.replace("20:25", "20:30").replace("20:00", "20:05")
        modified = modified.replace("共用钥匙", "无需物品").replace("花费 16", "花费 1")
        self.assertEqual(p.shortcut(modified), "B")

    def test_roles_payoffs_and_weighting_are_distinct_from_family_identity(self):
        data = self.report
        for axis, counts, overlap in (
            ("base", (10, 7, 7), 14),
            ("complete", (20, 10, 12), 4),
        ):
            item = data[axis]
            self.assertEqual(
                (
                    item["distinct"],
                    item["by_split"]["dev"],
                    item["by_split"]["transfer"],
                ),
                counts,
            )
            self.assertEqual(len(item["matched_transfer_homes"]), overlap)
            self.assertEqual(len(item["by_home"]), 34)
        self.assertEqual(data["base"]["largest"], 16)
        # Rebuild the weighting contrast from the original per-home files.
        source = json.loads((RESULTS / "second-contact/controls.json").read_bytes())
        fixed = {r["home"]: r["basic_points"] for r in source["fixed"]["households"]}
        groups = {}
        for r in source["owner_rank"]["households"]:
            if r["split"] == "transfer":
                key = data["base"]["by_home"][str(r["home"])]
                groups.setdefault(key, []).append(
                    (r["basic_points"] - fixed[r["home"]]) / 384
                )
        actual = next(
            r
            for r in data["sensitivity"]
            if r["policy"] == "owner_rank" and r["split"] == "transfer"
        )
        self.assertAlmostEqual(actual["per_home"], sum(map(sum, groups.values())) / 17)
        self.assertAlmostEqual(
            actual["per_pattern"], sum(sum(v) / len(v) for v in groups.values()) / 7
        )
        self.assertGreater(actual["per_home"], 0)
        self.assertLess(actual["per_pattern"], 0)

    def test_incomplete_archive_is_rejected(self):
        with TemporaryDirectory() as temp:
            out = Path(temp)
            row = next(read_log(RESULTS / "second-contact/menus.jsonl.gz"))
            write_log(out / "menus.jsonl.gz", [row])
            with self.assertRaisesRegex(ValueError, "frozen"):
                p.report(out)
