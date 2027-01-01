"""End-to-end checks for matched durations and the six-question estimand."""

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
from familycoordbench.analysis import contact_boundary as metrics
from familycoordbench.analysis.second_contact import ORDERS, REPLIES, SPLITS, winner
from familycoordbench.experiments import boundary_cards as cards
from familycoordbench.experiments import contact_boundary as trial
from familycoordbench.experiments import runtime
from familycoordbench.experiments.contact_panel import _answers, questions
from familycoordbench.records import digest, encode, json_bytes
from tests.test_recovery_policy import fake_backend
from tools import check_contact_boundary as independent
from tools.read_contact_menus import _job

ROOT = Path(__file__).resolve().parents[1] / "results" / "contact-boundary"


class BoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid = trial.PANEL.validate(ROOT)
        cls.plan, cls.menus, cls.paths, cls.controls = cls.grid

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.panel = replace(trial.PANEL, design=lambda: self.grid)

    def test_reconstruct_public_archive_from_visible_chinese_only(self):
        result = independent.verify(cards.ORIGINAL / "menus.jsonl.gz", ROOT)
        self.assertEqual(result["selection_sha256"], digest(self.plan["selection"]))
        self.assertEqual(
            (result["eligible"], result["homes"], result["questions"]), (41, 32, 1152)
        )
        self.assertEqual(result["winners"], dict.fromkeys("ABC", 384))
        self.assertEqual(self.plan["path_count"], 96 * 3 * 16)
        self.assertEqual(self.plan["excluded_homes"], [1061, 1080])
        self.assertEqual(sum(self.plan["dispositions"].values()), 5100)
        self.assertEqual(
            digest(self.plan),
            "ff0683dc190d16505100aaea3c258a6ad6f08678372697e8210be13f8c1cb672",
        )
        self.assertEqual(
            [r["id"] for r in self.menus], sorted({r["id"] for r in self.menus})
        )

    def test_adjacency_and_first_reply_are_the_only_edits(self):
        examples = defaultdict(dict)
        for row in self.menus:
            examples[row["home"], row["order"]][row["phase"], row["reply"]] = row
        more_than_one = set()
        for (home, order), group in examples.items():
            index = self.plan["selection"][str(home)]["job"]
            winners = []
            for reply in REPLIES:
                gap, a, b = (group[phase, reply] for phase in cards.PHASES)
                self.assertEqual(gap["utilities"], a["utilities"])
                self.assertEqual(
                    metrics.projection(gap["prompt"][1], "endpoint_matches"),
                    metrics.projection(b["prompt"][1], "endpoint_matches"),
                )
                earlier = _job(gap["prompt"][1].splitlines()[index])
                self.assertEqual(a["people"], b["people"])
                self.assertEqual(a["prompt"][0], b["prompt"][0])
                ab = [x["prompt"][1].splitlines() for x in (a, b)]
                self.assertEqual(
                    [i for i, (x, y) in enumerate(zip(*ab, strict=True)) if x != y],
                    [index],
                )
                early, late = (_job(lines[index]) for lines in ab)
                self.assertEqual(
                    earlier._replace(
                        windows=tuple((s, e + 1) for s, e in earlier.windows)
                    ),
                    early,
                )
                self.assertEqual(
                    early._replace(windows=tuple((s, e + 1) for s, e in early.windows)),
                    late,
                )
                meet = [
                    (k, s)
                    for k in (1, 2, 3)
                    if k != index
                    for s, _ in _job(ab[0][k]).windows
                    if s in {v for _, v in early.windows}
                ]
                self.assertTrue(meet)
                if len(meet) > 1:
                    more_than_one.add(home)
                winners.append([r["people"][winner(r)] for r in (a, b)])
            self.assertEqual(sorted(len(set(w)) for w in winners), [1, 2])
            self.assertEqual(
                sorted(Counter(w for ws in winners for w in ws).values()), [1, 3]
            )
            for phase in cards.PHASES:
                lines = [group[phase, r]["prompt"][1].splitlines() for r in REPLIES]
                self.assertEqual(
                    [i for i, (x, y) in enumerate(zip(*lines, strict=True)) if x != y],
                    [4],
                )
            self.assertIn(order, ORDERS)
        self.assertEqual(more_than_one, {1086, 1091})

    def test_six_question_units_and_calendar_totals(self):
        for name, row in self.controls.items():
            total = row["totals"]["all"]
            self.assertEqual(
                [
                    total[k]
                    for k in ("tables", "decisions", "conditions", "homes", "calendars")
                ],
                [192, 1152, 192, 32, 9216],
            )
            self.assertEqual(total["repeated_decisions"], 114)
            self.assertEqual(total["additional_decisions"], 1038)
            self.assertEqual(total["points"] + total["regret"], 49872)
            self.assertEqual(total["minute_switch_pairs"], 192)
            self.assertEqual(total["minute_stay_pairs"], 192)
            self.assertEqual(total["gap_stay_pairs"], 384)
            self.assertEqual(total["answer_switch_pairs"], 258)
            self.assertEqual(total["answer_stay_pairs"], 318)
            self.assertEqual(
                total["tables_correct"], 192 if name == "conditional" else 0
            )
            self.assertEqual(total["perfect_homes"], 32 if name == "conditional" else 0)
            if name != "conditional":
                self.assertLessEqual(total["correct"], 960)
            for split, n in (
                ("no_repeated_prompt", 15),
                ("transfer_distinct", 11),
                ("dev", 15),
                ("transfer", 17),
            ):
                self.assertEqual(row["totals"][split]["tables"], n * 6)
        self.assertEqual(
            self.plan["source_repeats_by_phase"], {"gap": 36, "touch": 78, "overlap": 0}
        )
        self.assertEqual(self.plan["patterns"]["distinct"], 16)
        self.assertEqual(self.plan["patterns"]["by_split"], {"dev": 8, "transfer": 12})
        self.assertEqual(len(self.plan["patterns"]["repeated_transfer_homes"]), 6)
        for name, n in {
            "start_gap": 774,
            "owner_rank": 756,
            "most_available": 594,
            "without_minute": 948,
            "without_reply": 894,
            "endpoint_matches": 960,
            "conditional": 1152,
        }.items():
            self.assertEqual(self.controls[name]["totals"]["all"]["correct"], n)

    def test_omitting_the_gap_allows_equality_lookup_to_memorize_every_question(self):
        bounds = self.plan["accuracy_bounds"]
        self.assertEqual(
            bounds["without_gap"],
            {"decisions": 768, "correct": 768, "distinct_inputs": 768},
        )
        for mask, correct in (
            ("phase", 960),
            ("reply", 894),
            ("endpoint_matches", 960),
        ):
            result = bounds[mask]
            self.assertEqual(result["correct"], correct)
            self.assertEqual(result["best_per_table"], 5)
            self.assertEqual(result["tables_with_conflicting_labels"], 192)
            # Explicitly group each table without consulting the bound calculation.
            labels = defaultdict(lambda: defaultdict(set))
            for row in self.menus:
                panel = (row["home"], row["order"])
                view = metrics.projection(row["prompt"][1], mask)
                labels[panel][view].add(winner(row))
            self.assertEqual(len(labels), 192)
            for pairs in labels.values():
                self.assertTrue(any(len(values) > 1 for values in pairs.values()))

    def test_one_bad_choice_breaks_one_table_and_one_home(self):
        answers = [winner(m) for m in self.menus]
        answers[0] = "BCA"["ABC".index(answers[0])]
        outcome = trial._score(self.menus, self.paths, answers)
        all_ = outcome["totals"]["all"]
        self.assertEqual(
            (all_["correct"], all_["tables_correct"], all_["perfect_homes"]),
            (1151, 191, 31),
        )
        self.assertEqual((all_["all_orders_correct"], all_["stable"]), (191, 191))
        intervals = metrics.comparisons(
            {**self.controls, "changed": outcome}, ["changed"]
        )
        self.assertEqual([v["households"] for v in intervals], [15, 15, 17, 17])
        with self.assertRaises(ValueError):
            metrics.summarize(self.menus[1:], answers[1:])
        with self.assertRaises(ValueError):
            metrics.summarize(self.menus, answers + [answers[0]])

    def test_panel_prevents_answer_leakage_and_checks_complete_answers(self):
        out = self.folder / "questions.jsonl"
        target = self.folder / "answers.jsonl"
        rows = list(questions(self.menus))
        self.assertEqual(len(rows), 1152)
        self.assertTrue(
            all(
                set(q) == {"labels", "id", "prompt"}
                and q["labels"] == "ABC"
                and q["id"] == digest(q["prompt"])
                for q in rows
            )
        )
        out.write_bytes(b"".join(encode(q) + b"\n" for q in rows[::-1]))
        answer(out, target)
        self.assertEqual(
            _answers(self.menus, target),
            list(metrics.control_choices(self.menus, "most_available")),
        )
        score = self.panel.evaluate(ROOT, target)
        self.assertEqual(score["totals"], self.controls["most_available"]["totals"])
        self.assertEqual(score["plan_sha256"], digest(self.plan))
        self.assertEqual(score["mode"], "public_answers")

    def test_different_ledger_or_branch_is_rejected(self):
        root = self.folder / "broken"
        self.panel.prepare(root)
        altered = deepcopy(self.paths[0])
        chosen = next(iter(altered["branches"]))
        altered["branches"][chosen][0]["ledger"] = "0" * 64
        modified = replace(
            self.panel,
            design=lambda: (
                self.plan,
                self.menus,
                [altered, *self.paths[1:]],
                self.controls,
            ),
        )
        with self.assertRaisesRegex(ValueError, "calendar paths"):
            modified.validate(root)
        altered["branches"][chosen][0]["points"] += 1
        answers = [
            next(k for k, p in r["people"].items() if p == chosen)
            if r["home"] == altered["home"]
            else "A"
            for r in self.menus
        ]
        with self.assertRaisesRegex(ValueError, "points"):
            trial._score(self.menus, [altered, *self.paths[1:]], answers)

    def test_sealed_decisions_are_replayed_in_prompt_order(self):
        homes = {next(m["home"] for m in self.menus if m["split"] == s) for s in SPLITS}
        menus = [m for m in self.menus if m["home"] in homes]
        paths = [p for p in self.paths if p["home"] in homes]
        ref = metrics.summarize(menus, metrics.control_choices(menus, "without_minute"))
        data = ({"fixture": "boundary"}, menus, paths, {"without_minute": ref})
        panel = replace(self.panel, design=lambda: data, models=("qwen05",))
        root = self.folder / "experiment"
        panel.prepare(root)
        with (
            patch.object(runtime, "_load_gguf", return_value=fake_backend()),
            redirect_stdout(StringIO()),
        ):
            panel.collect(root, "qwen05")
            path = root / "qwen05" / "decisions.jsonl"
            lines = path.read_bytes().splitlines(keepends=True)
            path.write_bytes(b"".join(lines[:7]))
            with self.assertRaisesRegex(ValueError, "missing inference"):
                panel.finalize(root, verify=False)
            panel.collect(root, "qwen05")
        result = panel.finalize(root, verify=False)
        self.assertEqual(result["policies"]["qwen05"]["cost"]["calls"], 72)
        self.assertEqual(result, panel.finalize(root, verify=True))
        self.assertEqual(json.loads((root / "results.json").read_bytes()), result)
        path.write_bytes(b"".join(lines[::-1]))
        (root / "manifest.json").write_bytes(json_bytes(panel._manifest(root)))
        with self.assertRaisesRegex(ValueError, "schedule"):
            panel.finalize(root, verify=True)
