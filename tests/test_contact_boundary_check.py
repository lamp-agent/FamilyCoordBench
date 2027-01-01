"""Public source and temporary independent fixtures for the one-minute check."""

from __future__ import annotations

import gzip
import json
import subprocess
import sys
import unittest
from collections import Counter
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools import check_contact_boundary as check

SOURCE = (
    Path(__file__).resolve().parents[1]
    / "results"
    / "second-contact"
    / "menus.jsonl.gz"
)
SCRIPT = Path(check.__file__).resolve()


def archive(path, rows):
    with gzip.open(path, "wb") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False).encode() + b"\n")


class BoundaryCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with gzip.open(SOURCE) as stream:
            cls.source = [json.loads(line) for line in stream]
        cls.selection, cls.expected = check.rebuild(SOURCE)
        cls.menus = list(cls.expected.values())

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.plan = self.root / "plan.json"
        self.file = self.root / "menus.jsonl.gz"
        self.write_plan(self.selection)

    def write_plan(self, selection):
        self.plan.write_text(
            json.dumps({"protocol": "fcb-contact-boundary/1", "selection": selection}),
            encoding="utf-8",
        )

    def compare(self):
        return check.compare(self.root, self.selection, self.expected)

    def test_screening_population_and_hash_tie_break(self):
        homes = {str(row["home"]) for row in self.source}
        self.assertEqual(homes - self.selection.keys(), {"1061", "1080"})
        self.assertEqual(len(self.selection), 32)
        self.assertEqual(sum(r["eligible"] for r in self.selection.values()), 41)
        self.assertEqual(
            Counter(r["minutes"] for r in self.selection.values()),
            {0: 12, 1: 5, 2: 7, 3: 4, 4: 4},
        )
        self.assertEqual(
            check.digest(self.selection),
            "59a362cbe2f91dc0689e626cf3d5f9c21b4461324dd9065abffb512b8e645062",
        )
        # Both offsets are zero. The smaller tie-break digest belongs to the
        # lexicographically larger source ID, which is also later in the file.
        self.assertEqual(
            self.selection["1086"],
            {
                "source_id": "d03e6c7e2c0025a8536b307e77eb72f33299a76e5f2a90f5b09734d175825ec3",
                "job": 1,
                "minutes": 0,
                "eligible": 2,
            },
        )

    def test_reject_changed_touch_scores_and_a_tie_on_the_other_reply(self):
        for prefix, job, minutes in (("7102a616", 3, 3), ("53f48c0a", 2, 4)):
            row = next(q for q in self.source if q["id"].startswith(prefix))
            answers = {
                q["reply"]: q["prompt"][1].splitlines()[4]
                for q in self.source
                if q["home"] == row["home"]
                and q["panel"] == row["panel"]
                and q["value"] == row["value"]
                and q["timing"] == "base"
                and q["order"] == "ABC"
            }
            self.assertIn((job, minutes), check.delays(row["prompt"][1].splitlines()))
            self.assertIsNone(check.quartet(row, answers, job, minutes))
        self.assertIsNone(check.winner({"A": 7, "B": 8, "C": 8}))

    def test_gap_filter_runs_before_tie_break(self):
        first_pass = check.screen([q for q in self.source if q["order"] == "ABC"])
        self.assertEqual(len(first_pass), 33)
        self.assertEqual(sum(map(len, first_pass.values())), 44)
        excluded = []
        for home, matches in first_pass.items():
            for rank, _, job, items in matches:
                if check.with_gap(items, job) is None:
                    excluded.append((home, job, rank[0]))
        self.assertCountEqual(excluded, [(1020, 2, 3), (1041, 3, 2), (1080, 2, 0)])
        for home, job, minutes in (("1020", 2, 4), ("1041", 3, 3)):
            chosen = self.selection[home]
            self.assertEqual(
                (chosen["job"], chosen["minutes"], chosen["eligible"]),
                (job, minutes, 1),
            )

    def test_directed_handoffs_keep_both_slot_numbers_and_exclude_the_same_task(self):
        lines = [
            "",
            "甲：取书。1 分，花费 0，无需物品，08:00–08:05 或 08:05–08:10。",
            "乙：取票。2 分，花费 0，无需物品，08:05–08:20 或 08:15–08:30。",
            "丙：取货。3 分，花费 0，无需物品，08:10–08:15 或 08:20–08:25。",
        ]
        self.assertEqual(
            check.handoffs(lines),
            {(1, 0, 2, 0), (1, 1, 3, 0), (2, 0, 3, 1), (3, 0, 2, 1)},
        )

    def test_gap_requires_positive_windows_and_all_three_scores_on_both_replies(self):
        quartet = {
            (m["phase"], m["reply"]): m["prompt"]
            for m in self.menus
            if m["home"] == 1000 and m["order"] == "ABC" and m["phase"] != "gap"
        }
        solve = check.scores

        def changed_runner_up(system, user):
            values = solve(system, user)
            if "20:11–20:24" in user and "实际答复：只晚场" in user:
                values["B"] -= 1
            return values

        with patch.object(check, "scores", side_effect=changed_runner_up):
            self.assertIsNone(check.with_gap(quartet, 1))
        system, text = quartet["touch", "unavailable"]
        quartet["touch", "unavailable"] = [
            system,
            text.replace("19:46–20:00", "19:46–19:47"),
        ]
        self.assertIsNone(check.with_gap(quartet, 1))

    def test_each_household_has_six_conditions_in_every_order(self):
        self.assertEqual(len(self.menus), 1152)
        self.assertEqual(
            Counter(m["split"] for m in self.menus), {"dev": 540, "transfer": 612}
        )
        orders = {"".join(a) for a in permutations("ABC")}
        for home in self.selection:
            subset = [m for m in self.menus if str(m["home"]) == home]
            self.assertEqual(len(subset), 36)
            for phase in ("gap", "touch", "overlap"):
                for reply in ("unavailable", "one_slot"):
                    group = [
                        m for m in subset if m["phase"] == phase and m["reply"] == reply
                    ]
                    self.assertEqual({m["order"] for m in group}, orders)
                    self.assertEqual(
                        len({m["people"][check.winner(m["utilities"])] for m in group}),
                        1,
                    )

    def test_alternate_reply_keeps_the_delayed_schedule(self):
        rows = {
            (m["phase"], m["reply"]): m
            for m in self.menus
            if m["home"] == 1000 and m["order"] == "ABC"
        }
        for key, values in {
            ("gap", "one_slot"): [14, 14, 16],
            ("gap", "unavailable"): [6, 4, 7],
            ("touch", "one_slot"): [14, 14, 16],
            ("overlap", "one_slot"): [14, 11, 13],
            ("touch", "unavailable"): [6, 4, 7],
            ("overlap", "unavailable"): [6, 4, 7],
        }.items():
            self.assertEqual([rows[key]["utilities"][k] for k in "ABC"], values)
        g = rows["gap", "unavailable"]["prompt"][1].splitlines()
        a = rows["touch", "unavailable"]["prompt"][1].splitlines()
        b = rows["overlap", "unavailable"]["prompt"][1].splitlines()
        self.assertEqual(g[2:], a[2:])
        self.assertEqual(a[2:], b[2:])
        self.assertIn("19:46–19:59 或 20:11–20:24", g[1])
        self.assertIn("19:46–20:00 或 20:11–20:25", a[1])
        self.assertIn("19:46–20:01 或 20:11–20:26", b[1])
        self.assertIn("20:25", b[3])

    def test_isolated_cli_allows_unrelated_metadata_and_shuffled_rows(self):
        archive(self.file, ({**m, "extra": True} for m in reversed(self.menus)))
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["questions"], 1152)
        self.assertEqual(report["eligible"], 41)
        self.assertEqual(report["winners"], {"A": 384, "B": 384, "C": 384})

    def cli(self):
        return subprocess.run(
            [
                sys.executable,
                "-B",
                "-I",
                "-S",
                str(SCRIPT),
                str(SOURCE),
                str(self.root),
            ],
            capture_output=True,
            check=False,
            timeout=30,
        )

    def test_each_menu_field_is_checked_even_if_the_winner_is_unchanged(self):
        row = self.menus[0]
        for field, value in (
            ("home", row["home"] + 1),
            ("split", "other"),
            ("source_id", "0" * 64),
            ("order", "ACB"),
            ("people", {**row["people"], "A": "other"}),
            ("phase", "overlap"),
            ("reply", "one_slot"),
            ("prompt", [row["prompt"][0], row["prompt"][1] + " "]),
            ("id", "0" * 64),
            ("utilities", {**row["utilities"], "B": 4.0}),
        ):
            with self.subTest(field=field):
                self.assertNotEqual(check.encode(value), check.encode(row[field]))
                archive(self.file, [{**row, field: value}])
                with self.assertRaisesRegex(check.Mismatch, "boundary field|unknown"):
                    self.compare()

    def test_invalid_plan_and_changed_source_fail(self):
        row = self.selection["1000"]
        self.write_plan({**self.selection, "1000": {**row, "job": True}})
        with self.assertRaisesRegex(check.Mismatch, "selection"):
            self.compare()
        self.plan.write_text('{"selection": {}, "selection": {}}', encoding="utf-8")
        with self.assertRaisesRegex(check.Mismatch, "duplicate"):
            self.compare()
        original = self.root / "source.gz"
        archive(original, self.source[1:] + self.source[:1])
        with self.assertRaisesRegex(check.Mismatch, "frozen"):
            check.rebuild(original)

    def test_extra_missing_and_repeated_menus_fail(self):
        for items, reason in (
            (self.menus + self.menus[:1], "extra"),
            (self.menus[:-1], "missing"),
            (self.menus[:1] * 2, "repeated"),
        ):
            archive(self.file, items)
            with self.assertRaisesRegex(check.Mismatch, reason):
                self.compare()
        outcome = self.cli()
        self.assertNotEqual(outcome.returncode, 0)
        self.assertNotIn(str(self.root).encode(), outcome.stderr)
        self.assertNotIn(b"Traceback", outcome.stderr)
