"""Anonymous selection and conditional handoff checks on small public fixtures."""

from __future__ import annotations

import json
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from familycoordbench.experiments import forecast as study
from familycoordbench.experiments import runtime
from familycoordbench.records import digest, json_bytes, manifest, read_log, write_log
from tests.test_recovery_policy import fake_backend


def cards(*homes):
    with patch.object(study, "seeds", return_value=homes):
        return list(study.cases())


class ForecastSelection(unittest.TestCase):
    def test_surviving_cost_ties_and_conflicting_maxima(self):
        conflict, aligned, _ = cards(1000)
        self.assertTrue(conflict["conflict"])
        self.assertFalse(aligned["conflict"])
        self.assertEqual(
            conflict["values"],
            {
                "m0": {"clean": 4, "agreed_clean": 4},
                "m2": {"clean": 7, "agreed_clean": 7},
                "m3": {"clean": 9, "agreed_clean": 0},
            },
        )
        # When the only low-cost member leaves, the remaining two now tie at the minimum.
        case = cards(1002)[1]
        self.assertEqual(case["costs"], {"m0": 1, "m1": 1, "m2": 0})
        self.assertEqual(case["values"]["m0"], {"clean": 7, "agreed_clean": 6})
        self.assertEqual(case["values"]["m1"], {"clean": 9, "agreed_clean": 6})
        self.assertEqual(case["values"]["m2"], {"clean": 4, "agreed_clean": 4})
        self.assertFalse(case["conflict"])
        with self.assertRaises(ValueError):
            study.solve({"a": 6, "b": 2, "c": 2}, {"a": 0, "b": 0, "c": 1})

    def test_goal_is_the_only_wording_change_and_menus_hide_identity(self):
        case = cards(1000)[0]
        for lang in study.LANGUAGES:
            original, people = study.render(case, lang, "clean", "original")
            other, _ = study.render(case, lang, "agreed_clean", "original")
            self.assertEqual(original[0], other[0])
            a, b = original[1].splitlines(), other[1].splitlines()
            self.assertNotEqual(a[0], b[0])
            self.assertEqual(a[1:], b[1:])
            for key in ("1000", "m0", "m2", "m3", "dev", "conflict", "clean", "agreed_clean"):
                self.assertNotIn(key, " ".join(original))
            visible = {"weights": case["weights"], "costs": case["costs"]}
            self.assertEqual(study.render(visible, lang, "clean", "original"), (original, people))
            rotated, order = study.render(case, lang, "clean", "rotate")
            self.assertEqual(order, people[1:] + people[:1])
            for line, risk in zip(rotated[1].splitlines()[1:], (30, 10, 60), strict=True):
                self.assertIn(f"{risk}%", line)
        for invalid in ("", "AB", "D", None):
            with self.assertRaises(ValueError):
                study.select(case, Mock(choose=Mock(return_value=invalid)))

    def test_pair_by_person_and_objective_instead_of_letter(self):
        def select_by_risk(prompt, labels):
            goal, *menu = prompt[1].splitlines()
            agreed = goal in {goals["agreed_clean"] for goals in study.GOALS.values()}
            wanted = "30%" if agreed else "10%"
            return next(k for k, line in zip(labels, menu, strict=True) if wanted in line)

        answers = study.select(cards(1000)[0], Mock(choose=select_by_risk))
        table = {"targets": {t: {} for t in study.TARGETS}, "forecasts": 0, "pairs": {}}
        study._add(table, answers)
        order = table["pairs"]["order"]
        target = table["pairs"]["target"]
        self.assertEqual((order["changed_letter"], order["changed_member"]), (4, 0))
        self.assertEqual((target["changed_member"], target["both_optimal"]), (4, 4))
        self.assertEqual((target["clean_delta"], target["agreed_clean_delta"]), (-8, 28))
        for goal in study.TARGETS:
            total = table["targets"][goal]["all"]
            self.assertEqual((total["gap"], total["optimal"], total["weight"]), (0, 4, 40))
        with self.assertRaises(ValueError):
            study._add(table, answers[:-1] + [answers[0]])

    def test_nomination_preserves_public_observation_and_real_weights(self):
        case = cards(1002)[2]
        weights = case["weights"]
        env = study.task.environment(1002, 12, "after", "m0", "zh")
        obs = study.task.present(env.reset(), weights)
        original = deepcopy(obs)
        self.assertEqual(study.Commit("m1").act(obs), {"op": "ask", "who": "m1"})
        self.assertEqual(obs, original)
        for who in weights:
            group = study.execute(case, who)
            self.assertEqual(len(group["branches"]), 6)
            self.assertGreater(group["histories"], 0)
            for branch in group["branches"]:
                start = branch["turns"][0]
                self.assertEqual(start["observation"], digest(original))
                self.assertEqual(start["action"], {"op": "ask", "who": who})
                self.assertEqual(branch["metrics"]["clean"], int(who != branch["withdrawn"]))
        with self.assertRaises(ValueError):
            study.execute(case, "stranger")

    def test_branch_disagreement_and_premature_information_fail(self):
        case = cards(1000)[0]
        play = study.task.play

        def changed(*args, **kwargs):
            row = play(*args, **kwargs)
            row["metrics"]["agreed_clean"] ^= 1
            return row

        with (
            patch.object(study.task, "play", side_effect=changed),
            self.assertRaisesRegex(ValueError, "branch disagrees"),
        ):
            study.execute(case, "m0")

        def leaked(*args, **kwargs):
            row = play(*args, **kwargs)
            if row["withdrawn"] == "m2":
                row["turns"][0]["observation"] = "0" * 64
            return row

        with (
            patch.object(study.task, "play", side_effect=leaked),
            self.assertRaisesRegex(ValueError, "hidden event"),
        ):
            study.execute(case, "m0")


class ForecastArchive(unittest.TestCase):
    def test_repeated_visible_problem_can_point_to_different_people(self):
        a, b, _ = cards(1001)
        first = study.select(a, Mock(choose=Mock(return_value="A")))[1]
        second = study.select(b, Mock(choose=Mock(return_value="A")))[0]
        self.assertEqual(first["prompt"], second["prompt"])
        self.assertNotEqual(first["who"], second["who"])
        self.assertEqual(first["credit"], second["credit"])

    def test_offline_archive_and_corruption(self):
        backend = fake_backend()
        with (
            TemporaryDirectory() as folder,
            redirect_stdout(StringIO()),
            patch.object(study, "seeds", return_value=(1000, 1001)),
            patch.object(study, "MODELS", ("qwen05",)),
            patch.object(runtime, "_load_gguf", return_value=backend),
        ):
            root = Path(folder) / "test"
            with patch.object(study.task, "play", side_effect=AssertionError("premature play")):
                plan = study.prepare(root)
                self.assertEqual((plan["forecasts"], plan["conflicting_forecasts"]), (6, 1))
                self.assertEqual(plan["validation_branches"], 108)
                with self.assertRaises(FileNotFoundError):
                    study.finalize(root, verify=False)
                study.collect(root, "qwen05")
                path = root / "qwen05" / "decisions.jsonl"
                records = path.read_bytes().splitlines(keepends=True)
                self.assertEqual(len(records), 36)
                self.assertEqual(backend[0].eval.call_count, 36)
                path.write_bytes(b"".join(records[:-1]))
                with self.assertRaisesRegex(ValueError, "missing inference"):
                    study.finalize(root, verify=False)
                study.collect(root, "qwen05")
                self.assertEqual(backend[0].eval.call_count, 37)
            with patch.object(study.task, "play", wraps=study.task.play) as play:
                data = study.finalize(root, verify=False)
                self.assertEqual(play.call_count, 108)
            report = data["qwen05"]
            self.assertEqual((report["cost"]["decisions"], report["cost"]["reused"]), (48, 12))
            self.assertEqual(report["conflict"]["pairs"]["target"]["both_optimal"], 0)
            self.assertEqual(report["all"]["pairs"]["order"]["changed_member"], 24)
            self.assertEqual(report["all"]["targets"]["clean"]["all"]["credit"], 160)
            self.assertEqual(study.finalize(root, verify=True), data)
            with self.assertRaises(ValueError):
                study.collect(root, "qwen05")
            paths = root / "branches.jsonl.gz"
            groups = list(read_log(paths))
            self.assertEqual(len(groups), 18)
            groups[0]["branches"][0]["metrics"]["clean"] ^= 1
            paths.unlink()
            write_log(paths, groups)
            index = root / "manifest.json"
            files = json.loads(index.read_bytes())["sha256"]
            index.write_bytes(json_bytes(manifest(root, study.PROTOCOL, files)))
            with self.assertRaisesRegex(ValueError, "differs from simulated replay"):
                study.finalize(root, verify=True)
