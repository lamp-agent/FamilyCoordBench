"""Independent fee screening, text replay and corrupt-archive checks."""

from __future__ import annotations

import gzip
import json
import re
import subprocess
import sys
import unittest
from collections import Counter, defaultdict
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools import check_contact_fees as check

SOURCE = (
    Path(__file__).resolve().parents[1]
    / "results"
    / "second-contact"
    / "menus.jsonl.gz"
)
SCRIPT = Path(check.__file__).resolve()
TIMINGS = ("original", "end", "start", "both", "shifted")
PHASES = ("base", "change", "same")


def archive(path, rows):
    with gzip.open(path, "wb") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False).encode() + b"\n")


class FeeCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, cls.menus = check.rebuild(SOURCE)
        with gzip.open(SOURCE, "rb") as stream:
            cls.source = {row["id"]: row for row in map(json.loads, stream)}

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.plan_file = self.root / "plan.json"
        self.menu_file = self.root / "menus.jsonl.gz"
        self.write_plan(self.plan)

    def write_plan(self, data):
        self.plan_file.write_text(json.dumps(data), encoding="utf-8")

    def compare(self):
        return check.compare(self.root, self.plan, self.menus)

    def cli(self, source=SOURCE):
        return subprocess.run(
            [
                sys.executable,
                "-B",
                "-I",
                "-S",
                str(SCRIPT),
                str(source),
                str(self.root),
            ],
            capture_output=True,
            check=False,
            timeout=30,
        )

    def test_public_population_and_identifiers(self):
        self.assertEqual(self.plan["protocol"], "fcb-contact-fees/1")
        self.assertEqual(self.plan["households"], 12)
        self.assertEqual(len(self.plan["screened"]), 32)
        self.assertEqual(self.plan["tables"], 20)
        self.assertEqual(self.plan["menus"], 1800)
        self.assertEqual(self.plan["path_count"], 14400)
        self.assertEqual(
            self.plan["dispositions"],
            {"no_budget": 50, "tied": 104, "both_stay": 154, "eligible": 32},
        )
        self.assertEqual(
            check.digest(self.plan["screened"]),
            "4f1b39ada73e94de9f59f57e1d5e19fe294bb24e26176c6e1626dc100d22fb14",
        )
        self.assertEqual(
            self.plan["shift_counts"],
            {
                "endpoint": 1245,
                "reused": 20,
                "tied": 264,
                "third_person": 58,
                "still_switches": 5208,
                "eligible": 885,
            },
        )
        shifts = self.plan["shifts"]
        self.assertEqual(len(shifts), 27)
        self.assertEqual(sum(item["eligible"] for item in shifts.values()), 885)
        self.assertEqual(
            check.digest(shifts),
            "c4071df59b9bfc23629f890a7665fbf712694d343ba88c120f07a23a2194799e",
        )
        self.assertEqual(
            self.plan["cross_counts"],
            {
                "invalid": 1998,
                "endpoint": 1213,
                "tied": 294,
                "other": 3937,
                "eligible": 238,
            },
        )
        selected = self.plan["selection"]
        self.assertLess(selected.keys(), shifts.keys())
        self.assertEqual(sum(item["eligible"] for item in selected.values()), 238)
        self.assertEqual(
            check.digest(selected),
            "16769fecca74fff66be6fcda232113a9bd5990e0cf32d5fb66e8f91cf459c3f8",
        )
        self.assertEqual(
            self.plan["menus_sha256"],
            "e4cf948eb78d958d3325cf9f12172b166cfd28ce1b4d9c9f1c9066d9286af2b2",
        )
        self.assertEqual(
            Counter(m["split"] for m in self.menus), {"dev": 1080, "transfer": 720}
        )
        self.assertEqual(len(set(self.source) & {m["id"] for m in self.menus}), 120)

    def test_every_display_has_five_timings_and_three_prices(self):
        cells = {
            (m["source_id"], m["timing"], m["phase"], m["order"]): m for m in self.menus
        }
        self.assertEqual(len(cells), 1800)
        for sid, selected in self.plan["selection"].items():
            source = self.source[sid]
            shift = self.plan["shifts"][sid]
            self.assertEqual(source["order"], "ABC")
            self.assertNotEqual(selected["end_job"], selected["start_job"])
            for edit in (selected, shift):
                self.assertIn(abs(edit["minutes"]), range(1, 21))
                self.assertEqual(
                    {k: edit[k] for k in ("home", "change", "same")},
                    self.plan["screened"][sid],
                )
            for perm in permutations("ABC"):
                order = "".join(perm)
                base = cells[sid, "original", "base", order]
                self.assertEqual(self.source[base["id"]]["prompt"], base["prompt"])
                self.assertEqual(
                    base["people"],
                    {k: source["people"][v] for k, v in zip("ABC", perm, strict=True)},
                )
                tops = {t: [] for t in TIMINGS}
                for phase in PHASES:
                    job = selected.get(phase, 0)
                    before = base["prompt"][1].splitlines()
                    if job:
                        before[job] = before[job].replace("花费 0，", "花费 1，")
                    for timing in TIMINGS:
                        row = cells[sid, timing, phase, order]
                        self.assertEqual(row["job"], job)
                        self.assertEqual(row["people"], base["people"])
                        self.assertEqual(row["owns"], base["owns"])
                        self.assertEqual(row["prompt"][0], base["prompt"][0])
                        self.assertEqual(row["id"] in self.source, row is base)
                        self.assert_schedule(before, row, selected, shift)
                        top = check.winner(row["utilities"])
                        self.assertIsNotNone(top)
                        tops[timing].append(top)
                a, b, c = tops["original"]
                self.assertEqual(a, c)
                self.assertNotEqual(a, b)
                self.assertEqual(tops["end"], tops["start"])
                self.assertIn(tops["end"], (tops["original"], tops["both"]))
                for timing in ("both", "shifted"):
                    self.assertIn(tops[timing], ([b, b, a], [b, b, b]))

    def assert_schedule(self, before, row, selected, shift):
        after = row["prompt"][1].splitlines()
        timing = row["timing"]
        self.assertEqual(before[:1] + before[4:], after[:1] + after[4:])
        for job in (1, 2, 3):
            target = check.reader._job(before[job])
            times = []
            for slot, (start, end) in enumerate(target.windows):
                if timing in ("end", "both") and job == selected["end_job"]:
                    end += selected["minutes"]
                if timing in ("start", "both") and job == selected["start_job"]:
                    start -= selected["minutes"]
                if timing == "shifted" and (job, slot) == (
                    shift["shift_job"],
                    shift["slot"],
                ):
                    start += shift["minutes"]
                    end += shift["minutes"]
                self.assertTrue(5 <= end - start <= 75)
                times.append((start, end))
            self.assertEqual(
                check.reader._job(after[job]), target._replace(windows=tuple(times))
            )
        self.assertEqual(
            check.touching(check.windows(before)), check.touching(check.windows(after))
        )

    def test_every_table_requires_both_endpoints_and_task_specific_fees(self):
        # A collision is two identical masked questions with different answers.
        # Keep the exact option order and all text unrelated to the masked field.
        tables = defaultdict(list)
        for row in self.menus:
            tables[row["source_id"], row["order"]].append(row)
        self.assertEqual(len(tables), 120)
        lookup = defaultdict(lambda: defaultdict(Counter))
        for key, rows in tables.items():
            answers = defaultdict(lambda: defaultdict(set))
            for row in rows:
                text = row["prompt"][1]
                top = check.winner(row["utilities"])
                for field, view in (
                    ("starts", lambda match: match[1]),
                    ("ends", lambda match: match[2]),
                    (
                        "durations",
                        lambda match: str(
                            check.reader._minute(match[2])
                            - check.reader._minute(match[1])
                        ),
                    ),
                ):
                    masked, count = re.subn(check.reader.WINDOW, view, text)
                    self.assertEqual(count, 6)
                    answers[field][masked].add(top)
                    lookup[field][masked][top] += 1
                fees = sum(map(int, re.findall(r"花费 ([0-9]+)，", text)))
                masked = re.sub(r"花费 [0-9]+，", "花费 ?，", text)
                answers["total_fee"][masked, fees].add(top)
                lookup["total_fee"][masked, fees][top] += 1
            for field, groups in answers.items():
                self.assertTrue(any(len(v) > 1 for v in groups.values()), (key, field))
        # Fit one letter per distinct masked question across all displays.
        self.assertEqual(
            {
                field: sum(max(counts.values()) for counts in groups.values())
                for field, groups in lookup.items()
            },
            {"starts": 1596, "ends": 1596, "durations": 1596, "total_fee": 1416},
        )

    def test_scores_come_from_the_text_not_recorded_properties(self):
        sid = "c2b44a049187478c1a5f80d0234c785035a7e3816e37423c2cec7d2890b9bf9f"
        source = dict(self.source[sid], utilities={"A": 999}, owns={})
        reason, selected = check.screen(source)
        self.assertEqual(reason, "eligible")
        self.assertEqual(selected, {"home": 1014, "change": 1, "same": 2})
        shift = check.choose_shift(source, selected, set(self.source), Counter())
        cross = check.choose_cross(source, selected, Counter())
        self.assertEqual(shift, self.plan["shifts"][sid])
        self.assertEqual(cross, self.plan["selection"][sid])
        variants = {
            (m["timing"], m["phase"]): m
            for m in check.present(source, cross, shift)
            if m["order"] == "ABC"
        }
        for (timing, phase), row in variants.items():
            self.assertEqual(row["owns"], {"A": 3, "B": 4, "C": 2})
            self.assertEqual(
                row["utilities"],
                {
                    "A": 4,
                    "B": {"both": 10, "shifted": 8}.get(timing, 6),
                    "C": 4 if phase == "change" else 7,
                },
            )

    def test_either_modified_tie_overrides_the_disposition(self):
        source = self.source[next(iter(self.plan["selection"]))]
        a, b = {"A": 3, "B": 2, "C": 1}, {"A": 2, "B": 3, "C": 1}
        tied = {"A": 3, "B": 3, "C": 1}
        for one, two, status in (
            (tied, b, "tied"),
            (b, tied, "tied"),
            (a, a, "both_stay"),
            (b, b, "both_change"),
        ):
            with patch.object(
                check.reader, "scores", side_effect=[a, one, two]
            ) as calls:
                self.assertEqual(check.screen(source), (status, None))
                self.assertEqual(calls.call_count, 3)

    def test_shift_rejections_have_the_declared_priority(self):
        for after, status in (
            (("C", "A", None), "tied"),
            ("CAA", "third_person"),
            ("BAB", "still_switches"),
            ("AAA", "eligible"),
            ("BBA", "eligible"),
        ):
            with self.subTest(after=after):
                self.assertEqual(
                    check.classify_shift(tuple("ABA"), tuple(after)), status
                )

    def test_cross_accepts_only_the_two_interaction_patterns_with_unique_winners(self):
        x, y, z = tuple("ABA"), tuple("BBA"), tuple("BBB")
        for end, start, both, expected in (
            (x, x, y, "eligible"),
            (x, x, z, "eligible"),
            (y, y, y, "eligible"),
            (z, z, z, "eligible"),
            (x, y, y, "other"),
            (y, z, y, "other"),
            (y, y, z, "other"),
            (x, x, x, "other"),
            (x, x, tuple("BBC"), "other"),
        ):
            with self.subTest(end=end, start=start, both=both):
                self.assertEqual(check.classify_cross(x, end, start, both), expected)
        for timing in range(4):
            for phase in range(3):
                rows = [x, y, z, x]
                rows[timing] = tuple(None if i == phase else v for i, v in enumerate(x))
                self.assertEqual(check.classify_cross(*rows), "tied")

    def test_touching_is_specific_to_both_slots_and_excludes_the_same_job(self):
        original = {(1, 0): (1, 2), (1, 1): (2, 3), (2, 0): (2, 4)}
        shifted = {**original, (2, 0): (3, 5)}
        self.assertEqual(check.touching(original), {((1, 0), (2, 0))})
        self.assertEqual(check.touching(shifted), {((1, 1), (2, 0))})

    def test_isolated_cli_accepts_extra_plan_metadata(self):
        self.write_plan({**self.plan, "extra": True})
        archive(self.menu_file, self.menus)
        outcome = self.cli()
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        report = json.loads(outcome.stdout)
        self.assertEqual(report["questions"], 1800)
        self.assertEqual(report["screened"], 32)
        self.assertEqual(report["shifts"], 27)
        self.assertEqual(report["tables"], 20)
        self.assertEqual(report["shift_counts"], self.plan["shift_counts"])
        self.assertEqual(report["cross_counts"], self.plan["cross_counts"])
        self.assertEqual(report["winners"], {"A": 600, "B": 600, "C": 600})

    def test_plan_provenance_selection_and_counts_are_exact(self):
        for key, value in (
            ("protocol", "v2"),
            ("source_plan_sha256", "0" * 64),
            ("source_menus_sha256", "0" * 64),
            ("screened", self.plan["selection"]),
            ("shifts", self.plan["screened"]),
            ("selection", {}),
            ("dispositions", {**self.plan["dispositions"], "both_change": 0}),
            ("shift_counts", {**self.plan["shift_counts"], "no_stay": 0}),
            ("cross_counts", {**self.plan["cross_counts"], "other": 3936}),
            ("tables", 20.0),
            ("path_count", 14399),
            ("labels", "BAC"),
            ("orders", []),
            ("menus_sha256", "1" * 64),
        ):
            self.write_plan({**self.plan, key: value})
            with self.subTest(key=key), self.assertRaisesRegex(check.Mismatch, key):
                self.compare()
        self.plan_file.write_text('{"labels":"ABC","labels":"ABC"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.compare()

    def test_reject_unknown_fields_wrong_scores_and_invalid_order(self):
        first = self.menus[0]
        scores = dict(first["utilities"])
        worst = min(scores, key=scores.get)
        scores[worst] -= 1
        for bad in (
            {**first, "utilities": scores},
            {**first, "extra": 0},
            {**first, "job": float(first["job"])},
            {**first, "timing": "other"},
            {**first, "first": "other"},
            {**first, "source_id": "x"},
            {**first, "prompt": ["system", "private-example"]},
            self.menus[1],
        ):
            archive(self.menu_file, [bad])
            with self.assertRaisesRegex(check.Mismatch, "line 1"):
                self.compare()

    def test_reject_missing_extra_and_changed_source_data(self):
        for bad, expected in (
            (self.menus[:-1], "missing"),
            (self.menus + self.menus[:1], "extra"),
        ):
            archive(self.menu_file, bad)
            with self.assertRaisesRegex(check.Mismatch, expected):
                self.compare()
        source = list(self.source.values())
        archive(self.menu_file, source[1:] + source[:1])
        with self.assertRaisesRegex(check.Mismatch, "source archive"):
            check.rebuild(self.menu_file)
        outcome = self.cli(self.menu_file)
        self.assertNotEqual(outcome.returncode, 0)
        self.assertIn(b"unexpected source archive", outcome.stderr)
        self.assertNotIn(b"Traceback", outcome.stderr)
        self.assertNotIn(str(self.root).encode(), outcome.stderr)
