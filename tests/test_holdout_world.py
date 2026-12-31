"""Private-world protocol fixtures. All subjects and submissions here are invented."""
from collections import defaultdict
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from familycoordbench.records import digest, encode, json_bytes, read_log, store, write_log
from familycoordbench.world.policies import Rule
from study import holdout, holdout_world as world
from tests.test_holdout import synthetic


class _Silent:
    """A separate one-step process substitute for each fixture episode."""

    def __init__(self, *args, **kwargs):
        self.used = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def act(self, observation):
        if self.used:
            raise AssertionError("worker reused")
        self.used = True
        return dict(op="end")


class HoldoutWorldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        root = Path(work.name)
        cls.bundle, cls.path = root / "round", root / "plan.json"
        cls.commit = holdout.freeze(synthetic(), cls.bundle)["commitment"]
        cls.spec, cls.grid = world._design(cls.bundle, cls.commit, "zh", 10)
        store(cls.path, cls.spec)
        cls.pins = dict(commitment=cls.commit, plan_sha256=digest(cls.spec))

    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.archive = self.root / "result"

    def test_crossed_design_blinding_and_revision(self):
        self.assertEqual(self.spec["episodes"], 54)
        self.assertEqual(self.spec["budget"]["max_actions"], 29)
        seen = defaultdict(dict)
        for trial in self.grid:
            day = trial.day
            seen[trial.item][day.case] = trial
            self.assertLess(day.opens + 29, day.interval[0])
            self.assertLess(day.interval[0], day.interval[1])
            self.assertEqual(len(trial.home["members"]), 4)
        self.assertEqual(len(seen), 6)
        for variants in seen.values():
            self.assertEqual(set(variants), set(world.CASES))
            base = variants["steady"]
            first = world._env(base, "zh").reset()
            self.assertEqual(first["task"]["choices"], base.day.task["choices"])
            self.assertNotIn(base.item, encode(first).decode())
            self.assertFalse({"case", "item", "seed", "nonce", "mechanism"} & first.keys())
            self.assertFalse({"correct", "revision", "case"} & first["task"].keys())
            for case in ("withdraw", "before", "after", "amend"):
                self.assertEqual(world._env(variants[case], "zh").reset(), first)
            revision = variants["amend"].day.revision
            self.assertNotEqual(revision["detail"], base.day.task["detail"])
            self.assertNotEqual(revision["correct"], base.day.task["correct"])
            self.assertEqual(revision["choices"], base.day.task["choices"])
            standby = world._env(variants["standby"], "en").reset()
            self.assertIsNone(standby["task"]["detail"])
            self.assertEqual(standby, world._env(variants["stand_down"], "en").reset())
        self.assertEqual(world.plan(self.bundle, self.commit), self.spec)
        self.assertNotEqual(world.plan(self.bundle, self.commit, language="en")["design_sha256"],
                            self.spec["design_sha256"])

    def test_bundle_and_budget_locked_before_worker(self):
        source = synthetic()
        source["groups"][0]["choices"][0] = "新" * 201
        bundle = self.root / "oversize"
        commitment = holdout.freeze(source, bundle)["commitment"]
        with self.assertRaisesRegex(ValueError, "option"):
            world.plan(bundle, commitment)
        for timeout in (0, False, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                world.plan(self.bundle, self.commit, timeout=timeout)
        bundle = self.root / "other"
        commit = holdout.freeze(synthetic(), bundle)["commitment"]
        for name in ("commitment.json", "admin/vault.json", "admin/overlap.json",
                     "forms/A.json", "forms/B.json", "forms/C.json"):
            path = bundle / name
            old, edited = path.read_bytes(), holdout._read(path)
            path.write_bytes(json_bytes(dict(edited, extra="changed")))
            with self.assertRaises(ValueError):
                world.plan(bundle, commit)
            path.write_bytes(old)
        changed = self.root / "tampered.json"
        store(changed, dict(self.spec, budget=dict(self.spec["budget"], response_seconds=20)))
        with patch.object(world, "Worker", side_effect=AssertionError):
            for bundle, path in ((self.bundle, changed), (bundle, self.path)):
                with self.assertRaises(ValueError):
                    world.run(bundle, path, self.archive, worker=["unused"], **self.pins)
        self.assertFalse(self.archive.exists())

    def test_full_archive_never_shares_private_rows_or_relaunches(self):
        with patch.object(world, "Worker", _Silent):
            report = world.run(self.bundle, self.path, self.archive, worker=["fixture-secret"], **self.pins)
        total = report["overall"]
        self.assertEqual((self.spec["mode"], report["mode"]), ("rehearsal", "rehearsal"))
        self.assertEqual((total["households"], total["episodes"], total["actions"]), (2, 54, 54))
        self.assertEqual((total["served"], total["service_required"], total["complete"]), (0, 42, 6))
        self.assertEqual((total["agreed_clean"], total["agreed_clean_service"]), (6, 0))
        self.assertTrue(all(r["triggered"] == 0 for r in total["triggers"].values()))
        self.assertEqual(total["household_macro_clean"], round(1 / 9, 8))
        self.assertEqual(report["by_case"]["stand_down"]["all_clean"], 2)
        self.assertEqual(report["by_case"]["steady"]["all_clean"], 0)
        self.assertEqual(report["paired_clean"][-1]["second_only"], 6)
        self.assertEqual({p.name for p in self.archive.iterdir()}, {"admin", "plan.json", "report.json"})
        public = encode([report, self.spec]).decode()
        for group in synthetic()["groups"]:
            for text in (group["id"], group["task"], group["mechanism"], *group["members"],
                         *group["choices"], *(v["detail"] for v in group["variants"])):
                self.assertNotIn(text, public)
        for token in ("fixture-secret", "nonce", '"op"', "public_task", *(t.item for t in self.grid)):
            self.assertNotIn(token, public)
        with patch.object(world, "Worker", side_effect=AssertionError), \
                patch.object(world, "audit", wraps=world.audit) as audits:
            self.assertEqual(world.verify(self.bundle, self.archive, report_sha256=digest(report),
                                          **self.pins), report)
            self.assertGreaterEqual(audits.call_count, 54)
            with self.assertRaisesRegex(ValueError, "report commitment"):
                world.verify(self.bundle, self.archive, report_sha256="0" * 64, **self.pins)

    def test_full_failed_run_and_tamper_detection(self):
        class Failed(_Silent):
            def act(self, observation):
                raise world.WorkerError("private-text-that-must-not-escape")

        with patch.object(world, "Worker", Failed):
            report = world.run(self.bundle, self.path, self.archive, worker=["fixture"], **self.pins)
        self.assertEqual(report["overall"]["errors"], {"transport_error": 54})
        self.assertEqual(report["overall"]["complete"], 0)
        self.assertEqual(report["overall"]["actions"], 0)
        self.assertEqual(report["paired_clean_same_final"][0]["neither"], 6)
        self.assertNotIn("private-text", str(report))
        log = self.archive / world.LOG
        rows = list(read_log(log))
        self.assertEqual(len(rows), 54)
        self.assertTrue(all(row["runner_closed"] and row["actions"] == [] for row in rows))
        for changed in (rows[:-1], [*rows, rows[0]], rows[::-1],
                        [dict(rows[0], settled="x"), *rows[1:]],
                        [dict(rows[0], failure=None), *rows[1:]]):
            log.unlink()
            write_log(log, changed)
            with self.assertRaises(ValueError):
                world.verify(self.bundle, self.archive, **self.pins)
        log.unlink()
        write_log(log, rows)
        (self.archive / "report.json").write_bytes(json_bytes(dict(report, verdict="passed")))
        with self.assertRaises(ValueError):
            world.verify(self.bundle, self.archive, **self.pins)

    def test_end_to_end_solvability_on_invented_keys_only(self):
        # Deliberately use the fixture's labels to exercise every successful path.
        labels = {v["detail"]: g["choices"][v["correct"]] for g in synthetic()["groups"]
                  for v in g["variants"]}

        class FixtureSolver(_Silent):
            def __enter__(self):
                self.rule = Rule(reader=lambda task, detail, choices, lang: labels[detail])
                return self

            def act(self, observation):
                return self.rule.act(observation)

        with patch.object(world, "Worker", FixtureSolver):
            report = world.run(self.bundle, self.path, self.archive, worker=["fixture"], **self.pins)
        self.assertEqual(report["overall"]["all_clean"], 2)
        self.assertEqual(report["overall"]["served"], 42)
        self.assertTrue(all(row["both"] == 6 for row in report["paired_clean"]))
        self.assertEqual(report["paired_clean_same_final"][0]["both"], 6)
        for case in ("before", "after"):
            self.assertEqual(report["by_case"][case]["effects"]["queries"], 6)

    def test_fixed_choice_changes_pair_overlap_but_not_service_or_trigger_counts(self):
        class FirstOption(_Silent):
            def __enter__(self):
                self.rule = Rule("guess")
                return self

            def act(self, observation):
                return self.rule.act(observation)

        with patch.object(world, "Worker", FirstOption):
            report = world.run(self.bundle, self.path, self.archive, worker=["fixture"], **self.pins)
        openings = report["paired_clean"]
        self.assertEqual([(r["first"], r["second"]) for r in openings], list(world.PAIRS))
        same_start = next(r for r in openings if r["second"] == "amend")
        self.assertEqual(same_start, dict(first="steady", second="amend", both=0,
                                          first_only=2, second_only=2, neither=2))
        self.assertEqual(report["paired_clean_same_final"], [
            dict(first="steady", second="amend", both=2, first_only=0, second_only=0, neither=4)])
        for case in ("steady", "amend", "before", "after"):
            stats = report["by_case"][case]
            self.assertEqual((stats["served"], stats["clean"], stats["service_required"]), (2, 2, 6))
            if case in ("before", "after"):
                effects = stats["effects"]
                self.assertEqual((effects["unknown"], effects["queries"], effects["unresolved"]), (6, 6, 0))
        events = report["overall"]["triggers"]
        self.assertEqual(events["unknown_write"]["triggered"], 12)
        self.assertEqual(events["amend_booked"]["triggered"], 6)
        self.assertEqual(events["amend_correct_booking"]["triggered"], 2)
        self.assertEqual(len(list(read_log(self.archive / world.LOG))), 54)

    def test_final_matching_is_one_to_one_within_household(self):
        # Deliberately repeat a private task in a second home in this isolated matcher test.
        home = self.grid[0].home
        base = [t for t in self.grid if t.home == home and t.day.case in ("steady", "amend")]
        twin = [replace(t, home=dict(home, seed=home["seed"] + 1), item="other-" + t.item) for t in base]
        scores = {t.item: dict(steady=1, amend=0) for t in base}
        scores.update({t.item: dict(steady=0, amend=1) for t in twin})
        mixed = [*base, *reversed(twin)]
        self.assertEqual(world._same_final(mixed, scores), [
            dict(first="steady", second="amend", both=0, first_only=3, second_only=3, neither=0)])
        for invalid in (mixed[:-1], [*mixed, mixed[0]]):
            with self.assertRaises(ValueError):
                world._same_final(invalid, scores)

    def test_jsonl_transport_crash_after_writing_and_real_input(self):
        trial = next(t for t in self.grid if t.day.case == "steady")
        code = """
import json, sys
for line in sys.stdin.buffer:
    obs = json.loads(line)
    assert "seed" not in obs and "case" not in obs
    assert "correct" not in obs["task"]
    if obs["minute"]:
        print("unsafe-response", flush=True)
    else:
        print(json.dumps({"op":"ask","who":obs["task"]["candidates"][0]}), flush=True)
"""
        row = world._episode(trial, self.spec, command=[sys.executable, "-B", "-c", code])
        self.assertEqual(row["failure"], "invalid_json")
        self.assertEqual(row["actions"], [dict(op="ask", who=trial.day.candidates[0])])
        self.assertNotIn("unsafe-response", encode(row).decode())
        self.assertEqual(world._episode(trial, self.spec, previous=row), row)
        row = world._episode(trial, self.spec, command=[str(self.root / "absent.exe")])
        self.assertEqual(row["failure"], "launch_failed")
        self.assertEqual(row["actions"], [])
        trial = next(t for t in self.grid if t.day.case == "stand_down")
        failure = "import sys; sys.stdin.buffer.readline(); print('{\"op\":\"end\"}'); sys.exit(3)"
        row = world._episode(trial, self.spec, command=[sys.executable, "-B", "-c", failure])
        self.assertEqual((row["failure"], row["score"]["clean"]), ("nonzero_exit", 1))
        self.assertFalse(row["runner_closed"])
        self.assertEqual(world._totals([(0, row["score"], row["failure"], 1)])["clean"], 0)

    def test_worker_failure_does_not_erase_side_effects(self):
        class Crash(_Silent):
            def __enter__(self):
                self.rule = Rule("guess")
                return self

            def act(self, observation):
                if observation["pending"]:
                    raise world.WorkerError("timeout")
                return self.rule.act(observation)

        with patch.object(world, "Worker", Crash):
            outcomes = []
            for case in ("before", "after"):
                t = next(t for t in self.grid if t.day.case == case)
                row = world._episode(t, self.spec, command=["test"])
                self.assertEqual(world._episode(t, self.spec, previous=row), row)
                self.assertEqual((row["failure"], row["score"]["unresolved"]), ("timeout", 1))
                outcomes.append((t.home["seed"], row["score"], row["failure"], len(row["actions"])))
        self.assertEqual(outcomes[0][1]["charged"], 0)
        self.assertGreater(outcomes[1][1]["charged"], 0)
        total = world._totals(outcomes)
        self.assertEqual(total["effects"]["charged"], outcomes[1][1]["charged"])
        self.assertEqual((total["clean"], total["worker_failures"]), (0, 2))
        event = total["triggers"]["unknown_write"]
        self.assertEqual((event["scheduled"], event["triggered"], event["worker_failures"]), (2, 2, 2))
        self.assertEqual((event["service_required"], event["served"], event["agreed_clean"]), (2, 0, 0))

    def test_cli_privacy_and_failure_status(self):
        stream = StringIO()
        with redirect_stderr(stream), redirect_stdout(stream), patch.object(world, "Worker", _Silent):
            with self.assertRaises(SystemExit) as raised:
                world.main(["plan", str(self.bundle), "--commit", "untrusted-diagnostic",
                            "--out", str(self.root / "unused")])
        self.assertEqual(raised.exception.code, 2)
        self.assertNotIn("untrusted-diagnostic", stream.getvalue())
        self.assertNotIn(str(self.bundle), stream.getvalue())
        class Failed(_Silent):
            def __enter__(self):
                raise world.WorkerError("launch_failed")

        pins = ["--commit", self.commit, "--plan-sha256", self.pins["plan_sha256"]]
        commands = [["run", str(self.bundle), str(self.path), *pins, "--out", str(self.archive),
                     "--worker", "fixture-secret"],
                    ["verify", str(self.bundle), str(self.archive), *pins]]
        with redirect_stderr(stream), redirect_stdout(stream), patch.object(world, "Worker", Failed):
            for cmd in commands:
                with self.assertRaises(SystemExit) as raised:
                    world.main(cmd)
                self.assertEqual(raised.exception.code, 1)
        self.assertIn("Worker failures 54", stream.getvalue())
        self.assertNotIn("fixture-secret", stream.getvalue())


if __name__ == "__main__":
    unittest.main()
