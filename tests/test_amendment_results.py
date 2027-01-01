"""Paired revision outcomes, conditional booking counts and archive integrity."""

import unittest
from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from examples.amendment_assistant import Assistant, read
from familycoordbench.records import digest, read_log, store
from study import amendment_demo as demo
from study import holdout, holdout_coverage, holdout_preflight
from study import holdout_contrasts as comparisons
from study import holdout_world as world
from tests.test_holdout_world import _Silent


class Practice(_Silent):
    def __init__(self, command, **options):
        super().__init__()
        self.reader = Assistant(keep_first="--keep-first" in command)

    def act(self, observation):
        return self.reader.act(observation)


class Broken(Practice):
    def act(self, observation):
        if observation["reviewed"] and observation["task"]["version"] == 2:
            raise world.WorkerError("timeout")
        return super().act(observation)


class AmendmentResults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.path = Path(temp.name) / "practice"
        with (
            patch.object(holdout.secrets, "token_hex", return_value="0" * 64),
            patch.object(world, "Worker", Practice),
        ):
            cls.summary = demo.practice(cls.path)
        cls.bundle = cls.path / "round"
        cls.pins = {k: cls.summary[k] for k in ("commitment", "plan_sha256")}
        cls.spec, cls.grid = world._load_plan(
            cls.bundle, cls.path / "plan.json", **cls.pins
        )
        cls.changes = defaultdict(dict)
        for t, r in zip(cls.grid, read_log(cls.path / "read" / world.LOG), strict=True):
            if t.condition in world.REVISIONS:
                cls.changes[t.item][t.condition] = r

    def test_visible_clues_and_unknown_requests(self):
        for g in holdout.rehearsal()["groups"]:
            for v in g["variants"]:
                task = {**g, "detail": v["detail"]}
                self.assertEqual(read(task), g["choices"][v["correct"]])
                self.assertIsNone(read({**task, "detail": None}))
                self.assertIsNone(read({**task, "detail": "请稍等。"}))
                self.assertIsNone(read({**task, "task": "另一个问题"}))

    def test_separate_prefixes_and_audited_repair(self):
        for name, expected in (("read", 6), ("keep", 0)):
            counts = self.summary["runs"][name]
            self.assertEqual(counts["episodes"], 72)
            for field in (
                "scheduled",
                "same_prefix",
                "same_correct_booking",
                "acted_after_both",
            ):
                self.assertEqual(counts[field], 6)
            self.assertEqual(counts["pairs_with_failure"], 0)
            for field in ("adapted_both", "both_served", "both_clean", "repaired_both"):
                self.assertEqual(counts[field], expected)
        for a, b in self.changes.values():
            self.assertIn(a, world.REVISIONS)
            self.assertIn(b, world.REVISIONS)
        for pair in self.changes.values():
            a, b = pair.values()
            self.assertEqual(a["prefix_sha256"], b["prefix_sha256"])
            self.assertNotEqual(a["observed"], b["observed"])
            self.assertNotEqual(a["amendment_index"], b["amendment_index"])
            self.assertEqual(a["case"], "amend")

    def test_coverage_matches_both_completed_runs(self):
        coverage = holdout_coverage.analyze(
            self.bundle, self.path / "plan.json", **self.pins
        )
        self.assertEqual(coverage["trial_protocol"], world.AMENDMENTS_PROTOCOL)
        self.assertEqual(coverage["overall"]["service_required"], 60)
        self.assertEqual(len(coverage["by_case"]), 12)
        for name in ("read", "keep"):
            report = holdout._read(self.path / name / "report.json")
            for case, row in coverage["by_case"].items():
                self.assertEqual(row["contested"], report["by_case"][case]["contested"])

    def test_joint_outcomes_use_three_pairs_per_home(self):
        result = holdout._read(self.path / "contrasts.json")
        self.assertEqual(result["protocol"], "fcb-private-contrasts/3")
        comparisons = result["between"]
        self.assertEqual(comparisons["service"]["clean"]["pairs"], 60)
        pair = comparisons["both_revisions"]["clean"]
        self.assertEqual((pair["households"], pair["pairs"]), (2, 6))
        self.assertEqual(pair["counts"]["first_only"], 6)
        self.assertEqual(pair["difference"]["mean"], 1.0)
        rows = result["runs"][0]["conditions"]
        self.assertEqual(len([r for r in rows if r["match"] == "final"]), 3)
        for kind in ("initial", "final"):
            matched = [
                r
                for r in rows
                if (r["first"], r["second"]) == world.REVISIONS and r["match"] == kind
            ]
            self.assertEqual(len(matched), 1)
            self.assertEqual(matched[0]["metrics"]["clean"]["counts"]["both"], 6)

    def test_changed_wire_field_order_changes_prefix_even_with_equal_json_objects(self):
        t = next(t for t in self.grid if t.condition == "amend_1")
        original = self.changes[t.item][t.condition]
        wire = world.wire

        def reverse_keys(observation):
            return wire(dict(reversed(list(observation.items()))))

        with (
            patch.object(world, "wire", side_effect=reverse_keys),
            self.assertRaisesRegex(ValueError, "private episode differs"),
        ):
            world._episode(t, self.spec, previous=original)

    def test_mismatched_early_actions_never_count_as_repairs(self):
        rows = deepcopy(self.changes)
        one = next(iter(rows.values()))["amend_2"]
        one["prefix_sha256"] = "1" * 64
        pair = world._amendment_pairs(rows, 2)
        self.assertEqual(pair["both_clean"], 6)
        self.assertEqual(pair["same_prefix"], 5)
        self.assertEqual(pair["adapted_both"], 5)
        self.assertEqual(pair["repaired_both"], 5)
        with self.assertRaises(ValueError):
            world._amendment_pairs(rows, 1)
        del next(iter(rows.values()))["amend_1"]
        with self.assertRaises(ValueError):
            world._amendment_pairs(rows, 2)

    def test_failures_keep_the_pair_and_the_original_costs(self):
        root = self.path / "broken"
        with patch.object(world, "Worker", Broken):
            report = world.run(
                self.bundle,
                self.path / "plan.json",
                root,
                worker=["practice"],
                **self.pins,
            )
        pair = report["amendment_pairs"]
        self.assertEqual(pair["scheduled"], 6)
        self.assertEqual(pair["pairs_with_failure"], 6)
        self.assertEqual(pair["same_correct_booking"], 6)
        self.assertEqual(pair["acted_after_both"], 0)
        self.assertEqual(pair["both_clean"], 0)
        self.assertGreater(report["by_case"]["amend_1"]["effects"]["charged"], 0)
        result = comparisons.analyze(
            self.bundle,
            self.path / "read",
            **self.pins,
            report_sha256=self.summary["runs"]["read"]["report_sha256"],
            other=root,
            other_report_sha256=digest(report),
        )
        errors = result["between"]["both_revisions"]["worker_failure"]
        self.assertEqual(errors["counts"]["second_only"], 6)

    def test_replay_never_calls_a_worker_and_checks_every_digest(self):
        with patch.object(world, "Worker", side_effect=AssertionError("worker")):
            got = demo.practice(self.path, verify=True, expected=digest(self.summary))
            self.assertEqual(got, self.summary)
            with self.assertRaises(ValueError):
                demo.practice(self.path, verify=True, expected="0" * 64)
            t = next(t for t in self.grid if t.condition == "amend_2")
            original = self.changes[t.item][t.condition]
            for k, bad in (
                ("prefix_sha256", "1" * 64),
                ("amendment_index", 0),
                ("acted_after_review", False),
            ):
                with self.subTest(k=k), self.assertRaises(ValueError):
                    world._episode(t, self.spec, previous={**original, k: bad})

    def test_a_local_swap_would_unbalance_final_pairs_and_is_rejected_in_advance(self):
        item = next(iter(self.changes))
        grid = list(self.grid)
        i, j = [
            k
            for k, t in enumerate(grid)
            if t.item == item and t.condition in world.REVISIONS
        ]
        grid[i], grid[j] = (
            replace(grid[i], day=grid[j].day),
            replace(grid[j], day=grid[i].day),
        )
        with patch.object(world, "_trials", return_value=grid):
            with self.assertRaises(ValueError):
                holdout_preflight.preflight(holdout.rehearsal(), **demo.SETTINGS)
            with self.assertRaises(ValueError):
                world.plan(self.bundle, self.pins["commitment"], **demo.SETTINGS)

    def test_first_position_only_works_with_both_amendments(self):
        path = self.path / "first-plan.json"
        spec = world.plan(self.bundle, self.pins["commitment"], amendments="both")
        store(path, spec)
        root = self.path / "first"
        pins = {**self.pins, "plan_sha256": digest(spec)}
        with patch.object(world, "Worker", Practice):
            report = world.run(self.bundle, path, root, worker=["practice"], **pins)
        self.assertEqual(report["overall"]["episodes"], 60)
        self.assertEqual(report["overall"]["service_required"], 48)
        self.assertEqual(report["amendment_pairs"]["both_clean"], 6)
        info = comparisons.analyze(
            self.bundle, root, **pins, report_sha256=digest(report)
        )
        self.assertEqual(info["withdrawals"], "first")
        self.assertEqual(info["amendments"], "both")
        with self.assertRaises(ValueError):
            comparisons.analyze(
                self.bundle,
                root,
                **pins,
                report_sha256=digest(report),
                other=self.path / "read",
                other_report_sha256=self.summary["runs"]["read"]["report_sha256"],
            )


if __name__ == "__main__":
    unittest.main()
