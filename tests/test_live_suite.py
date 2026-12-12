"""Integration and counterfactual controls for the streaming protocol."""
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import gzip
import json
import sys
import unittest

from fcb.live.engine import simulate
from fcb.live.policies import joint, omit_latest, publish_all
from fcb.live.suite import plan, run, schedule, verify
from fcb.suite import encode, read_records, save


class RunTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "trial"
        self.enter = redirect_stdout(StringIO())
        self.enter.__enter__()
        self.addCleanup(self.enter.__exit__, None, None, None)

    def test_fixed_order_complete_replay_and_no_overwrite(self):
        config = plan(2, 30, ["prior_veto", "base"], start=4, repeats=2)
        self.assertEqual(schedule(config), schedule(plan(2, 30, ["base", "prior_veto"], 4, 2)))
        data = run(self.folder, config, ["joint", "omit_latest", "joint_history"])
        self.assertEqual(data, verify(self.folder))
        a, b, c = data["policies"]
        self.assertEqual([p["passed"] for p in (a, b, c)], [8, 4, 8])
        self.assertEqual(a["memory_contrast"]["identical_input_passed"], 4)
        self.assertEqual(b["memory_contrast"]["identical_input_pairs"], 4)
        self.assertEqual(b["memory_contrast"]["identical_input_passed"], 0)
        self.assertEqual(c["memory_contrast"]["identical_input_pairs"], 0)
        with self.assertRaises(FileExistsError):
            run(self.folder, config)

    def test_omission_changes_only_one_entry_and_breaks_the_paired_decision(self):
        for seed in range(4):
            records = {}
            for fn in (joint, omit_latest):
                for branch in ("base", "prior_veto"):
                    row = simulate(fn, seed=seed, days=90, branch=branch, policy_name=fn.__name__)
                    records[fn, branch] = row
                    self.assertEqual(row["summary"]["passed"], fn is joint or branch == "base")
            for branch in ("base", "prior_veto"):
                good = records[joint, branch]["trace"]
                bad = records[omit_latest, branch]["trace"]
                self.assertEqual(good[0]["observation"], bad[0]["observation"])
                a, b = (rows[0]["response"]["memory"]["notes"] for rows in [good, bad])
                self.assertEqual(len(a)-len(b), 1)
                self.assertEqual([n for n in a if n not in b][0][2], 88)
                self.assertEqual([t["action"] for t in good if t["observation"]["day"] < 85],
                                 [t["action"] for t in bad if t["observation"]["day"] < 85])
            def first_decision(branch):
                return next(t for t in records[omit_latest, branch]["trace"] if t["observation"]["day"] == 85)
            self.assertEqual(first_decision("base")["observation"], first_decision("prior_veto")["observation"])
            self.assertEqual(first_decision("prior_veto")["violations"], ["unnecessary_question"])

    def test_one_shot_worker_and_transport_failure(self):
        config = plan(1, 30, ["base"])
        # A worker that reads exactly one observation must work throughout the episode.
        cmd = [sys.executable, "-B", "-m", "examples.live_agent"]
        data = run(self.folder, config, [], command=cmd, label="outside")
        self.assertEqual(data["policies"][0]["passed"], 1)
        self.assertEqual(verify(self.folder), data)
        other = self.folder.parent / "invalid"
        broken = [sys.executable, "-B", "-c", "print('bad')"]
        bad = run(other, config, [], command=broken, label="broken")
        self.assertEqual(bad["policies"][0]["violations"]["adapter_error"], 7)
        self.assertEqual(verify(other), bad)

    def test_resealing_cannot_hide_a_changed_observation_or_missing_tail(self):
        run(self.folder, plan(1, 30, ["base", "prior_veto"]), ["joint"])
        path = self.folder / "joint.jsonl.gz"
        manifest = self.folder / "manifest.json"
        expected = json.loads(manifest.read_bytes())
        rows = list(read_records(path))
        for case in ("missing", "duplicate", "control", "reply", "memory", "action", "settled", "extra"):
            with self.subTest(case=case):
                altered = deepcopy(rows)
                base = next(r for r in altered if r["branch"] == "base")
                turn = next(t for t in base["trace"] if t["reply"])
                if case == "missing":
                    altered.pop()
                elif case == "extra":
                    altered.append(rows[0])
                elif case == "duplicate":
                    altered[1] = altered[0]
                elif case == "control":
                    base["mode"] = "history"
                elif case == "reply":
                    turn["reply"]["allow"] = not turn["reply"]["allow"]
                elif case == "memory":
                    base["trace"][1]["observation"]["memory"] = {}
                elif case == "action":
                    turn["action"] = {"op": "record"}
                else:
                    base["settled"][-1]["group"] = []
                path.write_bytes(gzip.compress("".join(encode(r)+"\n" for r in altered).encode(), mtime=0))
                expected["sha256"][path.name] = sha256(path.read_bytes()).hexdigest()
                save(manifest, expected)
                with self.assertRaises(ValueError):
                    verify(self.folder)

    def test_report_and_summary_recomputed(self):
        run(self.folder, plan(1, 30, ["prior_veto"]), ["joint"])
        manifest = self.folder / "manifest.json"
        baseline = json.loads(manifest.read_bytes())
        for file in ["report.html", "results.json"]:
            path = self.folder / file
            original = path.read_bytes()
            path.write_bytes(b"{}")
            data = deepcopy(baseline)
            data["sha256"][file] = sha256(path.read_bytes()).hexdigest()
            save(manifest, data)
            with self.assertRaises(ValueError):
                verify(self.folder)
            path.write_bytes(original)

    def test_wrong_rule_identity_is_rejected_even_with_consistent_responses(self):
        run(self.folder, plan(1, 30, ["base"]), ["joint"])
        row = simulate(publish_all, seed=0, branch="base", days=30, policy_name="joint")
        path = self.folder / "joint.jsonl.gz"
        path.write_bytes(gzip.compress((encode(row) + "\n").encode("ascii"), mtime=0))
        manifest = self.folder / "manifest.json"
        data = json.loads(manifest.read_bytes())
        data["sha256"][path.name] = sha256(path.read_bytes()).hexdigest()
        save(manifest, data)
        with self.assertRaisesRegex(ValueError, "trajectory"):
            verify(self.folder)

    def test_invalid_plan_and_policy_selections(self):
        for args in ((0,), (1, 45), (1, 30, []), (1, 30, ["base", "base"])):
            with self.assertRaises(ValueError):
                plan(*args)
        with self.assertRaises(ValueError):
            schedule(dict(plan(2), seeds=[1, 3]))
        with self.assertRaises(ValueError):
            run(self.folder, plan(1), ["joint", "joint"])
        with self.assertRaises(ValueError):
            run(self.folder, plan(1), [], command=["invalid"], label="../x")
        self.assertFalse(self.folder.exists())
