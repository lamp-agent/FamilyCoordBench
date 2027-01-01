"""Exercise choice scoring, paired unit weights, calendar bindings and public inputs."""

from __future__ import annotations

import json
import unittest
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from copy import deepcopy
from dataclasses import replace
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.second_contact import answer
from familycoordbench.analysis import contact_fees as metrics
from familycoordbench.analysis.second_contact import SPLITS, winner
from familycoordbench.experiments import contact_fees as study
from familycoordbench.experiments import fee_cards, runtime
from familycoordbench.experiments.contact_panel import _answers
from familycoordbench.records import digest, json_bytes, read_log
from tests.test_recovery_policy import fake_backend

ROOT = Path(__file__).resolve().parents[1] / "results" / "contact-fees"


class FeeStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = study.PANEL.validate(ROOT)
        cls.plan, cls.menus, cls.paths, cls.controls = cls.data
        cls.answers = [winner(r) for r in cls.menus]

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.panel = replace(study.PANEL, design=lambda: self.data)

    def test_design_reconstructs_and_accounts_for_pilots_and_shared_questions(self):
        self.assertEqual(
            digest(self.plan),
            "f4c1a05bbba67867211bd3c54ef43d95aad87c20539ddd225fcc8e646684615e",
        )
        self.assertEqual(self.plan["path_count"], 300 * 3 * 16)
        self.assertEqual(len(self.plan["screened"]), 32)
        for name, size, eligible, qhash in (
            (
                "shift",
                27,
                885,
                "c4071df59b9bfc23629f890a7665fbf712694d343ba88c120f07a23a2194799e",
            ),
            (
                "cross",
                20,
                238,
                "16769fecca74fff66be6fcda232113a9bd5990e0cf32d5fb66e8f91cf459c3f8",
            ),
        ):
            counts = self.plan[name + "_counts"]
            self.assertEqual(sum(counts.values()), 7680)
            self.assertEqual(counts["eligible"], eligible)
            picks = self.plan["shifts" if name == "shift" else "selection"]
            self.assertEqual(len(picks), size)
            self.assertEqual(digest(picks), qhash)
        pilot = self.plan["pilot"]
        self.assertEqual(pilot["per_home_complete"], 11 / 12)
        self.assertEqual(
            (
                pilot["maximum_without_clocks"],
                pilot["correct"],
                pilot["charged_correct"],
            ),
            (552, 552, 384),
        )
        moved = self.plan["translation_pilot"]
        self.assertEqual(
            moved["menus_sha256"],
            "a7935ea5e46648b18ff343d14016f229a6033de2d30c9030d9cda745a1776109",
        )
        self.assertEqual(moved["spacing"]["correct"], 954)
        self.assertEqual(moved["spacing_and_first_reply"]["correct"], 972)
        ids = [r["id"] for r in self.menus]
        self.assertEqual(ids, sorted(set(ids)))
        second = {
            r["id"] for r in read_log(ROOT.parent / "second-contact" / "menus.jsonl.gz")
        } & set(ids)
        self.assertEqual(len(second), 120)
        self.assertEqual(
            second,
            {
                r["id"]
                for r in self.menus
                if r["timing"] == "original" and r["phase"] == "base"
            },
        )
        boundary = {
            r["id"]
            for r in read_log(ROOT.parent / "contact-boundary" / "menus.jsonl.gz")
        } & set(ids)
        self.assertEqual(len(boundary), 36)
        self.assertEqual(len(boundary & second), 6)

    def test_each_mask_has_an_explicit_limit_and_public_lookup_can_still_win(self):
        masks = self.plan["timing_masks"]
        for name, limit in (
            ("none", 1446),
            ("starts", 1596),
            ("ends", 1596),
            ("lengths", 1596),
            ("gaps", 1596),
            ("total", 1596),
            ("mod5", 1758),
            ("mod10", 1800),
            ("mod15", 1800),
        ):
            self.assertEqual(masks[name]["maximum_correct"], limit)
            conflicts = (
                120 if not name.startswith("mod") else (18 if name == "mod5" else 0)
            )
            self.assertEqual(masks[name]["tables_with_conflicting_labels"], conflicts)
        tables = defaultdict(lambda: defaultdict(set))
        for r in self.menus:
            _, masked, _ = metrics.masked_prompt(r["prompt"])
            self.assertEqual(
                metrics.pilot_rule(masked), metrics.pilot_rule(r["prompt"][1])
            )
            if r["phase"] != "base":
                key = r["source_id"], r["order"]
                hidden = r["prompt"][1].replace("花费 1，", "花费 0，")
                tables[key][hidden].add(winner(r))
        self.assertEqual(len(tables), 120)
        for group in tables.values():
            self.assertEqual(len(group), 5)
            self.assertEqual(max(map(len, group.values())), 2)

    def test_reference_points_check_all_compatible_calendars(self):
        checks = {
            "conditional": (1800, 600, 300, 53400),
            "ends_only": (1596, 480, 232, 52344),
            "first_letter": (600, 72, 0, 42896),
            "lengths_only": (1596, 477, 234, 52524),
            "masked_clocks": (1446, 390, 290, 51408),
            "most_available": (885, 108, 45, 48120),
            "pilot_rule": (1302, 318, 300, 50832),
            "price_role": (1218, 234, 300, 50256),
            "spacing_rule": (1476, 408, 300, 51624),
            "start_gap": (750, 30, 300, 46320),
            "starts_only": (1596, 480, 232, 52344),
            "total_only": (1416, 216, 300, 51864),
            "unpriced": (1416, 216, 300, 50928),
        }
        self.assertEqual(set(checks), set(self.controls))
        for name, expected in checks.items():
            data = self.controls[name]
            total = data["totals"]["all"]
            self.assertEqual(
                tuple(
                    total[k] for k in ("correct", "triples_correct", "stable", "points")
                ),
                expected,
            )
            self.assertEqual(
                [
                    total[k]
                    for k in ("tables", "sources", "homes", "conditions", "calendars")
                ],
                [120, 20, 12, 300, 14400],
            )
            self.assertEqual(
                [total[k] for k in ("joint_change", "both_flat", "moved_flat")],
                [84, 84, 84],
            )
            self.assertEqual(total["points"] + total["regret"], 53400)
            self.assertEqual(
                total["tables_correct"], 120 if name == "conditional" else 0
            )
            self.assertEqual(data["totals"]["dev"]["homes"], 7)
            self.assertEqual(data["totals"]["transfer"]["homes"], 5)

    def test_balanced_score_matches_hand_count_of_switches_and_stays(self):
        reference = self.controls["conditional"]["totals"]["all"]
        for axis, switch, stay in (
            ("fee", 384, 816),
            ("start", 204, 516),
            ("end", 204, 516),
            ("move", 204, 156),
        ):
            self.assertEqual(reference[axis + "_switch_pairs"], switch)
            self.assertEqual(reference[axis + "_stay_pairs"], stay)
            self.assertEqual(reference[axis + "_switch_changed"], switch)
            self.assertEqual(reference[axis + "_stay_changed"], 0)
        for policy, expected in (
            ("first_letter", 1 / 6),
            ("conditional", 1),
            ("spacing_rule", 0.6473834325396826),
        ):
            data = self.controls[policy]
            total = 0
            for h in data["households"]:
                for stem in ("fee", "start", "end", "move"):
                    for effect in ("switch", "stay"):
                        key = stem + "_" + effect
                        total += h[key + "_correct"] / h[key + "_pairs"]
            self.assertAlmostEqual(total / 96, data["per_home"]["all"]["balanced"])
            self.assertAlmostEqual(total / 96, expected, places=5)

    def test_a_miss_counts_more_in_a_home_with_one_scenario_than_with_four(self):
        for home, denominator in [(1078, 24), (1080, 6)]:
            choices = self.answers.copy()
            i = next(i for i, r in enumerate(self.menus) if r["home"] == home)
            choices[i] = "BCA"["ABC".index(choices[i])]
            result = study._score(self.menus, self.paths, choices)
            totals = result["totals"]["all"]
            self.assertEqual(
                (totals["correct"], totals["tables_correct"], totals["perfect_homes"]),
                (1799, 119, 11),
            )
            self.assertEqual((totals["stable"], totals["triples_correct"]), (299, 599))
            self.assertAlmostEqual(
                result["per_home"]["all"]["complete"], 1 - 1 / (12 * denominator)
            )
            differences = metrics.comparisons(
                {**self.controls, "trial": result}, ["trial"]
            )
            self.assertEqual([r["households"] for r in differences], [7, 7, 7, 5, 5, 5])
            self.assertTrue(
                all(r["reps"] == 2000 and r["seed"] == 73 for r in differences)
            )

    def test_q_and_a_round_trip_has_no_construction_columns(self):
        inputs, answers, score = (
            self.folder / n for n in ("q.jsonl", "a.jsonl", "score.json")
        )
        with redirect_stdout(StringIO()) as console:
            self.panel.main("fee", ["questions", str(ROOT), "--out", str(inputs)])
            rows = [json.loads(line) for line in inputs.read_bytes().splitlines()]
            self.assertEqual(len(rows), 1800)
            self.assertTrue(
                all(
                    set(r) == {"id", "prompt", "labels"}
                    and r["labels"] == "ABC"
                    and r["id"] == digest(r["prompt"])
                    for r in rows
                )
            )
            answer(inputs, answers)
            self.panel.main(
                "fee", ["score", str(ROOT), str(answers), "--out", str(score)]
            )
        self.assertIn("0 of 120 fee sets correct", console.getvalue())
        report = json.loads(score.read_bytes())
        self.assertEqual(report["totals"], self.controls["most_available"]["totals"])
        self.assertEqual(
            report["choices_sha256"], digest(_answers(self.menus, answers))
        )
        self.assertEqual(report["plan_sha256"], digest(self.plan))
        self.assertEqual(len(report["comparisons"]), 6)
        self.assertEqual(report["mode"], "public_answers")

    def test_incomplete_or_incoherent_tables_fail(self):
        with self.assertRaisesRegex(ValueError, "incomplete fee"):
            metrics.summarize(self.menus[1:], self.answers[1:])
        with self.assertRaisesRegex(ValueError, "repeated"):
            metrics.summarize([*self.menus, self.menus[0]], [*self.answers, "A"])
        changed = dict(self.menus[0], split="other")
        with self.assertRaisesRegex(ValueError, "split"):
            metrics.summarize([changed, *self.menus[1:]], self.answers)
        with self.assertRaisesRegex(ValueError, "selection"):
            metrics.summarize(self.menus, ["AB", *self.answers[1:]])
        with self.assertRaisesRegex(ValueError, "first reply"):
            metrics.summarize(
                [dict(self.menus[0], reply="other"), *self.menus[1:]], self.answers
            )

    def test_even_unused_branches_must_match_the_question(self):
        original = self.paths[0]
        first, second, *_ = original["branches"]
        for field, value in (("reply", "other"), ("job", 99), ("home", -1)):
            with self.assertRaisesRegex(ValueError, "different first reply"):
                study._score(
                    self.menus,
                    [dict(original, **{field: value}), *self.paths[1:]],
                    self.answers,
                )
        altered = deepcopy(original)
        altered["branches"][first] = altered["branches"][second]
        with self.assertRaisesRegex(ValueError, "different contact"):
            study._score(self.menus, [altered, *self.paths[1:]], self.answers)
        with self.assertRaisesRegex(ValueError, "repeated"):
            study._score(self.menus, [original, *self.paths], self.answers)
        with self.assertRaisesRegex(ValueError, "bookings"):
            study._score(self.menus, self.paths[1:], self.answers)

    def test_task_terms_cover_all_offers_and_shift_keeps_slot_identity(self):
        record = next(
            r for r in self.paths if r["timing"] == "original" and r["phase"] == "base"
        )
        card = record["card"]
        paid = next(
            i
            for i, j in enumerate(card["jobs"], 1)
            if any(o["fee"] for o in card["offers"] if o["job"] == j["id"])
        )
        with self.assertRaisesRegex(ValueError, "free"):
            fee_cards._charge(card, paid)
        with self.assertRaisesRegex(ValueError, "slots"):
            fee_cards.move(card, 1, 2, 5)
        self.assertIsNone(fee_cards.move(card, 1, 0, 180))
        self.assertEqual(
            Counter(r["reply"] for r in self.paths),
            {"one_slot": 30, "unavailable": 270},
        )

    def test_seal_and_replay_use_actual_choice_order(self):
        keys = {
            next(r["source_id"] for r in self.menus if r["split"] == s) for s in SPLITS
        }
        menus = [r for r in self.menus if r["source_id"] in keys]
        paths = [r for r in self.paths if r["source_id"] in keys]
        reference = metrics.summarize(
            menus, metrics.control_choices(menus, "total_only")
        )
        subset = ({"fixture": "fees"}, menus, paths, {"total_only": reference})
        panel = replace(self.panel, design=lambda: subset, models=("qwen05",))
        root = self.folder / "fixture"
        panel.prepare(root)
        with (
            patch.object(runtime, "_load_gguf", return_value=fake_backend()),
            redirect_stdout(StringIO()),
        ):
            panel.collect(root, "qwen05")
        out = panel.finalize(root, verify=False)
        self.assertEqual(out["policies"]["qwen05"]["cost"]["calls"], 180)
        self.assertEqual(panel.finalize(root, verify=True), out)
        path = root / "qwen05" / "decisions.jsonl"
        path.write_bytes(
            b"".join(reversed(path.read_bytes().splitlines(keepends=True)))
        )
        (root / "manifest.json").write_bytes(json_bytes(panel._manifest(root)))
        with self.assertRaisesRegex(ValueError, "schedule"):
            panel.finalize(root, verify=True)
