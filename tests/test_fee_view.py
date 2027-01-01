"""Check each offline fee comparison against the published questions and bookings."""

from __future__ import annotations

import unittest
from copy import deepcopy
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.analysis import contact_fees as analysis
from familycoordbench.analysis import fee_view as view
from familycoordbench.analysis.second_cards import _presentations
from familycoordbench.experiments import contact_panel
from familycoordbench.households.catalog import household, templates
from familycoordbench.records import digest, encode, json_bytes, write_log
from tools.read_contact_menus import scores

ROOT = Path(__file__).resolve().parents[1] / "results"
ARCHIVE = ROOT / "contact-fees"
TIMINGS = ("original", "end", "start", "both", "shifted")


class FeeViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec, cls.menus, cls.paths, cls.controls = view._read(
            ARCHIVE, plan=view.PLAN
        )
        cls.data = view.build(ROOT)
        cls.homes = cls.data["homes"]
        cls.ids = list(_presentations(cls.homes))

    def test_original_questions_and_translations_follow_display_order(self):
        self.assertEqual(self.data["plan"], digest(self.spec))
        self.assertEqual(self.data["questions"], len(self.ids))
        self.assertEqual((len(self.ids), len(set(self.ids))), (1800, 1800))
        self.assertEqual(set(self.ids), {r["id"] for r in self.menus})
        self.assertEqual(self.data["orders"], self.spec["orders"])
        self.assertEqual(len({h["id"] for h in self.homes}), 12)
        sources = sorted((s["home"], k) for k, s in self.spec["selection"].items())
        self.assertEqual(len(sources), 20)
        translations = {t["task"]: t["task_en"] for t in templates()}
        archive = {r["id"]: r for r in self.menus}
        ids = iter(self.ids)
        for (seed, sid), h in zip(sources, self.homes, strict=True):
            self.assertEqual((h["id"], h["source"]), (seed, sid[:8]))
            profile = household(seed)
            self.assertEqual(h["split"], profile["split"])
            self.assertEqual(
                h["people"],
                {m["id"]: [m["name"], m["name_en"]] for m in profile["members"]},
            )
            cross, shift = self.spec["selection"][sid], self.spec["shifts"][sid]
            self.assertEqual(
                h["edit"],
                {
                    "end_job": cross["end_job"],
                    "start_job": cross["start_job"],
                    "minutes": cross["minutes"],
                    "shift_job": shift["shift_job"],
                    "slot": shift["slot"],
                    "shift_minutes": shift["minutes"],
                },
            )
            columns = [0, *sorted([cross["same"], cross["change"]])]
            self.assertEqual([c["job"] for c in h["cases"]], columns * 5)
            for i, case in enumerate(h["cases"]):
                self.assertEqual(
                    set(case), {"tasks", "lines", "options", "reply", "job"}
                )
                for task in case["tasks"]:
                    zh, en = task["title"]
                    self.assertEqual(en, translations[zh])
                    self.assertTrue(en and zh != en)
                for order in self.data["orders"]:
                    menu = archive[next(ids)]
                    self.assertEqual(menu["source_id"], sid)
                    self.assertEqual(menu["first"], h["first"])
                    self.assertEqual(menu["timing"], TIMINGS[i // 3])
                    self.assertEqual(menu["job"], columns[i % 3])
                    self.assertEqual(menu["order"], order)
                    if order == "ABC":
                        self.assertEqual(
                            menu["prompt"],
                            [self.data["system"], "\n".join(case["lines"])],
                        )
                    self.assertEqual(scores(*menu["prompt"]), menu["utilities"])
                    for label, original in zip("ABC", order, strict=True):
                        option = case["options"]["ABC".index(original)]
                        self.assertEqual(menu["people"][label], option["who"])
                        self.assertEqual(
                            menu["utilities"][label],
                            sum(b["points"] for b in option["branches"]),
                        )

    def test_only_the_declared_endpoints_and_fee_can_vary(self):
        for home in self.homes:
            base = home["cases"][0]
            edit = home["edit"]
            for i, case in enumerate(home["cases"]):
                timing = TIMINGS[i // 3]
                self.assertEqual(case["lines"][4:], base["lines"][4:])
                self.assertEqual(case["reply"], base["reply"])
                self.assertEqual(
                    sum(t["fee"] for t in case["tasks"]),
                    home["budget"] + int(case["job"] != 0),
                )
                for j, task in enumerate(case["tasks"], 1):
                    old = base["tasks"][j - 1]
                    self.assertEqual(task["fee"] - old["fee"], int(case["job"] == j))
                    for slot, (a, b) in enumerate(task["slots"]):
                        c, d = old["slots"][slot]
                        expected = (0, 0)
                        if timing in ("end", "both") and j == edit["end_job"]:
                            expected = (0, edit["minutes"])
                        if timing in ("start", "both") and j == edit["start_job"]:
                            expected = (-edit["minutes"], 0)
                        if timing == "shifted" and (j, slot) == (
                            edit["shift_job"],
                            edit["slot"],
                        ):
                            expected = (edit["shift_minutes"],) * 2
                        self.assertEqual((a - c, b - d), expected)

    def test_each_displayed_booking_respects_cost_time_and_both_replies(self):
        count = 0
        for home in self.homes:
            for case in home["cases"]:
                tasks = case["tasks"]
                for option in case["options"]:
                    for branch in option["branches"]:
                        count += 1
                        accepted = {
                            home["first"]: case["reply"],
                            option["who"]: branch["reply"],
                        }
                        plan = branch["plan"]
                        self.assertEqual(len(plan), len({j for j, _, _ in plan}))
                        for j, slot, person in plan:
                            self.assertNotEqual(person, tasks[j]["owner"])
                            self.assertTrue(accepted[person] & (1 << slot))
                        for (j, s, p), (k, t, q) in combinations(plan, 2):
                            a, b = tasks[j], tasks[k]
                            if p == q or a["resource"] == b["resource"] != "none":
                                self.assertLessEqual(a["slots"][s][1], b["slots"][t][0])
                        for field in ("points", "fee"):
                            self.assertEqual(
                                branch[field], sum(tasks[j][field] for j, _, _ in plan)
                            )
                        self.assertLessEqual(branch["fee"], home["budget"])
        self.assertEqual(count, 1800)

    def test_reference_letters_reproduce_full_household_scores(self):
        series = self.data["series"]
        self.assertEqual([s["kind"] for s in series], list(view.REFERENCES))
        for s in series:
            by_id = dict(zip(self.ids, s["letters"], strict=True))
            report = analysis.summarize(
                self.menus, [by_id[m["id"]] for m in self.menus]
            )
            self.assertEqual(report, self.controls[s["kind"]])
            self.assertEqual(s["balanced"], report["per_home"]["all"]["balanced"])
            self.assertEqual(
                s["counts"],
                {
                    key: report["totals"]["all"][key]
                    for key in (
                        "correct",
                        "perfect_homes",
                        "stable",
                        "all_orders_correct",
                        "tables_correct",
                    )
                },
            )

    def test_submission_binds_to_questions_and_rejects_another_score(self):
        choices = list(analysis.control_choices(self.menus, "spacing_rule"))
        lines = [
            encode({"id": m["id"], "choice": letter}) + b"\n"
            for m, letter in zip(self.menus, choices, strict=True)
        ]
        with (
            TemporaryDirectory() as folder,
            patch.object(contact_panel, "open_runtime", side_effect=AssertionError),
        ):
            answers, score = Path(folder) / "answers.jsonl", Path(folder) / "score.json"
            answers.write_bytes(b"".join(reversed(lines)))
            report = view.PANEL.score_choices(
                self.spec, self.menus, self.paths, self.controls, choices
            )
            score.write_bytes(json_bytes(report))
            data = view.build(ROOT, answers=answers, score=score)
            ref = next(s for s in self.data["series"] if s["kind"] == "spacing_rule")
            self.assertEqual(data["series"][-1], dict(ref, kind="submission"))
            self.assertNotIn(answers.name.encode(), encode(data))
            self.assertEqual(data["series"][:-1], self.data["series"])
            answers.write_bytes(b"".join(lines))
            self.assertEqual(view.build(ROOT, answers=answers), data)
            score.write_bytes(json_bytes(dict(report, choices_sha256="0" * 64)))
            with self.assertRaises(ValueError):
                view.build(ROOT, answers=answers, score=score)
            with self.assertRaises(ValueError):
                view.build(ROOT, score=score)
            answers.write_bytes(b"".join(lines[:-1]))
            with self.assertRaises(ValueError):
                view.build(ROOT, answers=answers)

    def test_rejects_changes_to_the_published_design_and_allocations(self):
        with TemporaryDirectory() as folder:
            root = Path(folder) / "contact-fees"
            root.mkdir()
            plan = root / "plan.json"
            plan.write_bytes(json_bytes(dict(self.spec, tables=19)))
            with self.assertRaisesRegex(ValueError, "plan"):
                view.build(folder)
            plan.write_bytes((ARCHIVE / "plan.json").read_bytes())
            menus = root / "menus.jsonl.gz"
            write_log(menus, self.menus[1:])
            paths = root / "paths.jsonl.gz"
            paths.write_bytes((ARCHIVE / paths.name).read_bytes())
            with self.assertRaisesRegex(ValueError, "question"):
                view.build(folder)
            menus.write_bytes((ARCHIVE / menus.name).read_bytes())
            paths.unlink()
            write_log(paths, self.paths[:-1])
            with self.assertRaisesRegex(ValueError, "path"):
                view.build(folder)
            paths.write_bytes((ARCHIVE / paths.name).read_bytes())
            (root / "controls.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "rule outcomes"):
                view.build(folder)

    def test_an_undeclared_second_edit_is_rejected(self):
        home = self.homes[0]
        for field in ("fee", "slots", "options", "branches"):
            case = deepcopy(home["cases"][-1])
            if field == "options":
                case["options"].reverse()
            elif field == "branches":
                case["options"][0]["branches"].reverse()
            elif field == "slots":
                case["tasks"][0]["slots"].reverse()
            else:
                case["tasks"][0]["fee"] += 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                view._check_edit(home["cases"][0], case, "shifted", home["edit"])
