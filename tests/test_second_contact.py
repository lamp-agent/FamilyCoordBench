"""Matched first replies, independent calendar certification and public answer replay."""

from __future__ import annotations

import json
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.second_contact import answer
from familycoordbench.analysis import second_contact as a
from familycoordbench.experiments import contacts, runtime
from familycoordbench.experiments import second_contact as sc
from familycoordbench.records import digest, encode, json_bytes, write_log
from tests.test_recovery_policy import fake_backend
from tools import read_contact_menus as reader

ROOT = Path(__file__).resolve().parents[1] / "results" / "second-contact"


class SecondContactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec, cls.menus, cls.paths, cls.controls = sc.validate(ROOT)

    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)

    def test_all_calendars_and_an_independent_solver_with_no_metadata(self):
        self.assertEqual(len(self.paths), 204)
        self.assertEqual(
            sum(len(rows) for case in self.paths for rows in case["branches"].values()),
            9792,
        )
        self.assertEqual(self.spec["path_count"], 9792)
        self.assertEqual(len(self.spec["support"]["eligible"]), 34)
        self.assertEqual(
            sum(p["pairs"] for p in self.spec["support"]["eligible"].values()), 1182
        )
        self.assertEqual(
            reader.verify(ROOT / "menus.jsonl.gz")["winners"], dict.fromkeys("ABC", 680)
        )
        questions = list(sc.questions(self.menus))
        ids = [m["id"] for m in questions]
        self.assertEqual(len(set(ids)), 2040)
        self.assertEqual(ids, sorted(ids))
        for question in questions:
            self.assertEqual(set(question), {"id", "prompt", "labels"})
            self.assertEqual(question["labels"], "ABC")
            self.assertEqual(question["prompt"][0], contacts.SYSTEM)
            self.assertEqual(question["id"], digest(question["prompt"]))

    def test_only_one_line_changes_and_order_tracks_real_people(self):
        rows = {a.key(m): m for m in self.menus}
        for item in self.menus:
            home, panel, value, reply, timing, order = a.key(item)
            lines = item["prompt"][1].splitlines()
            self.assertEqual(len(lines), 8)
            variations = (
                [(4, "base")]
                if timing != "base"
                else [
                    (1, "high" if panel == "low" else "low"),
                    (2, 5 - value),
                    (3, a.REPLIES[1 - a.REPLIES.index(reply)]),
                ]
            )
            for i, new in variations:
                k = list(a.key(item))
                k[i] = new
                other = rows[tuple(k)]
                self.assertEqual(item["people"], other["people"])
                other_lines = other["prompt"][1].splitlines()
                differences = [
                    n
                    for n, (x, y) in enumerate(zip(lines, other_lines, strict=True))
                    if x != y
                ]
                self.assertEqual(len(differences), 1)
                (j,) = differences
                self.assertIn(j, {1: (5, 6, 7), 2: (1, 2, 3), 3: (4,), 4: (1, 2, 3)}[i])
                if i == 1:
                    x, y = [
                        text.split("：")[1].split(" / ")
                        for text in (lines[j], other_lines[j])
                    ]
                    self.assertEqual(sum(m != n for m, n in zip(x, y, strict=True)), 1)
                elif i == 2:
                    self.assertEqual(
                        lines[j].replace(f"{value} 分，花费", f"{new} 分，花费"),
                        other_lines[j],
                    )
                elif i == 4:
                    # One pair of endpoints moves by the same positive offset.
                    delay = self.spec["support"]["eligible"][str(home)]["delay"]
                    self.assertEqual(j, int(delay[timing][1:]) + 1)
                    self.assertEqual(
                        lines[j].split(" 或 ")[0], other_lines[j].split(" 或 ")[0]
                    )

                    def times(line):
                        pairs = line.split(" 或 ")[1].rstrip("。").split("–")
                        return [60 * int(x[:2]) + int(x[3:]) for x in pairs]

                    self.assertEqual(
                        [
                            x - y
                            for x, y in zip(
                                times(lines[j]), times(other_lines[j]), strict=True
                            )
                        ],
                        [delay["minutes"]] * 2,
                    )
            original = rows[home, panel, value, reply, timing, "ABC"]
            self.assertEqual(original["prompt"][1].splitlines()[:5], lines[:5])
            for x, y in zip(order, "ABC", strict=True):
                for name in ("people", "periods", "utilities", "profile", "owns"):
                    self.assertEqual(original[name][x], item[name][y])

    def test_shortcuts_and_points_use_their_own_denominators(self):
        limits = self.spec["accuracy_bounds"]
        self.assertEqual(
            [limits[k]["correct"] for k in ("reply", "value", "panel", "reply_value")],
            [204, 204, 172, 204],
        )
        self.assertEqual({r["perfect_homes"] for r in limits.values()}, {0})
        self.assertEqual({r["decisions"] for r in limits.values()}, {272, 340})
        self.assertEqual(limits["timing"]["correct"], 306)
        for name, expected in {
            "first_letter": (0, 680, 0, 136, 71160),
            "fixed": (0, 1500, 0, 408, 80400),
            "assume_unavailable": (0, 1494, 0, 408, 80280),
            "most_available": (0, 1150, 0, 284, 77884),
            "profile_rank": (0, 1557, 234, 345, 79932),
            "owner_rank": (0, 1656, 252, 384, 80832),
            "original_times": (0, 1836, 408, 408, 81720),
            "conditional": (34, 2040, 408, 408, 82800),
        }.items():
            groups = self.controls[name]["totals"]
            self.assertEqual([groups[s]["homes"] for s in a.SPLITS], [17, 17])
            total = groups["all"]
            self.assertEqual(
                tuple(
                    total[k]
                    for k in (
                        "perfect_homes",
                        "correct",
                        "switch_both_correct",
                        "stay_both_correct",
                        "points",
                    )
                ),
                expected,
            )
            self.assertEqual((total["switch_pairs"], total["stay_pairs"]), (408, 408))
            self.assertEqual(
                (total["conditions"], total["decisions"], total["calendars"]),
                (340, 2040, 16320),
            )
            self.assertEqual(total["points"] + total["regret"], total["ceiling"])
        changes = a.comparisons(self.controls, ["conditional"])
        self.assertEqual([entry["households"] for entry in changes], [17, 17])
        self.assertAlmostEqual(
            sum(entry["mean"] for entry in changes) / 2, 1728 / 13056
        )

    def test_one_changed_letter_breaks_one_condition_and_one_home(self):
        letters = list(a.control_choices(self.menus, "conditional"))
        letters[0] = "BCA"["ABC".index(letters[0])]
        stats = a.summarize(self.menus, letters)["totals"]["all"]
        self.assertEqual(
            (stats["perfect_homes"], stats["correct"], stats["stable"]), (33, 2039, 339)
        )
        self.assertEqual(
            [stats[f"{o}_perfect_homes"] for o in a.ORDERS], [33] + [34] * 5
        )
        with self.assertRaises(ValueError):
            a.summarize(self.menus[1:], letters[1:])
        with self.assertRaises(ValueError):
            a.summarize(self.menus, letters[:-1])
        with self.assertRaises(ValueError):
            a.summarize([self.menus[0], *self.menus], ["A", *letters])
        with self.assertRaises(ValueError):
            a.winner({"utilities": {"A": 1, "B": 1, "C": 0}})

    def test_calendar_writes_have_to_match_certificates(self):
        card = deepcopy(self.paths[0])
        first = next(iter(card["branches"]))
        card["branches"][first][0]["points"] += 1
        with self.assertRaisesRegex(ValueError, "points"):
            sc._replay(
                card, dict.fromkeys(a.REPLIES, first), sc.Certifier(card["card"])
            )

    def test_public_answer_validation_and_independent_order(self):
        output = self.folder / "answers.jsonl"
        raw = [
            encode({"id": q["id"], "choice": "A"}) + b"\n"
            for q in sc.questions(self.menus)
        ]
        output.write_bytes(b"".join(raw[::-1]))
        with patch.object(
            sc,
            "validate",
            return_value=(self.spec, self.menus, self.paths, self.controls),
        ):
            result = sc.evaluate(ROOT, output)
        self.assertEqual(result["mode"], "public_answers")
        self.assertEqual(result["totals"], self.controls["first_letter"]["totals"])
        for wrong in (
            b"",
            raw[1],
            raw[0].replace(b'"A"', b'"AB"'),
            raw[0].replace(b'"A"', b"0"),
            raw[0].replace(b'"A"', b'"C","choice":"A"'),
            b" " * 4097,
            raw[0].replace(b'{"choice"', b'{"score":1,"choice"'),
        ):
            output.write_bytes(wrong + b"".join(raw[1:]))
            with self.assertRaises(ValueError):
                sc._answers(self.menus, output)

    def test_example_uses_only_exported_prompt_and_letters(self):
        source = self.folder / "questions.jsonl"
        target = self.folder / "replies.jsonl"
        source.write_bytes(
            b"".join(encode(m) + b"\n" for m in sc.questions(self.menus))
        )
        answer(source, target)
        self.assertEqual(
            sc._answers(self.menus, target),
            list(a.control_choices(self.menus, "most_available")),
        )
        with self.assertRaises(FileExistsError):
            answer(source, target)

    def test_replaying_paths_rejects_mutation_and_extra_rows(self):
        grids = [self.spec, self.menus, self.paths, self.controls]
        with patch.object(sc, "design", return_value=grids):
            sc.prepare(self.folder / "panel")
            for path, rows in (
                ("menus.jsonl.gz", self.menus),
                ("paths.jsonl.gz", self.paths),
            ):
                target = self.folder / "panel" / path
                original = target.read_bytes()
                target.unlink()
                write_log(target, (*rows, rows[0]))
                with self.assertRaises(ValueError):
                    sc.validate(self.folder / "panel")
                target.write_bytes(original)

    def test_synthetic_backend_resume_and_unsealed_study(self):
        selected = {
            next(m["home"] for m in self.menus if m["split"] == s) for s in a.SPLITS
        }
        menus = [m for m in self.menus if m["home"] in selected]
        paths = [p for p in self.paths if p["home"] in selected]
        reference = a.summarize(menus, a.control_choices(menus, "fixed"))
        design = ({"fixture": "second"}, menus, paths, {"fixed": reference})
        output = self.folder / "test"
        model = "qwen05"
        with (
            patch.object(sc, "design", return_value=design),
            patch.object(sc, "MODELS", (model,)),
            patch.object(runtime, "_load_gguf", return_value=fake_backend()),
            redirect_stdout(StringIO()),
        ):
            sc.prepare(output)
            sc.collect(output, model)
            log = output / model / "decisions.jsonl"
            raw = log.read_bytes().splitlines(keepends=True)
            self.assertEqual(len(raw), 120)
            log.write_bytes(b"".join(raw[:17]))
            with self.assertRaisesRegex(ValueError, "missing inference"):
                sc.finalize(output, verify=False)
            self.assertFalse((output / "results.json").exists())
            sc.collect(output, model)
            sealed = sc.finalize(output, verify=False)
            report = sealed["policies"][model]
            self.assertEqual(report["cost"]["calls"], 120)
            self.assertEqual(report["totals"]["all"]["correct"], 40)
            self.assertEqual(sc.finalize(output, verify=True), sealed)
            with self.assertRaisesRegex(ValueError, "unsealed"):
                sc.collect(output, model)
            rows = log.read_bytes().splitlines(keepends=True)
            self.assertEqual(rows[:17], raw[:17])
            log.write_bytes(b"".join(rows[::-1]))
            (output / "manifest.json").write_bytes(json_bytes(sc._manifest(output)))
            with self.assertRaisesRegex(ValueError, "schedule"):
                sc.finalize(output, verify=True)
            self.assertEqual(json.loads((output / "results.json").read_bytes()), sealed)
