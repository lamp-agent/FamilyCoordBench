"""Offline integration tests for the frozen plan, CLI, independent replay and review."""
from __future__ import annotations

from copy import deepcopy
import gzip
import hashlib
from itertools import product
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from fcb.suite import check_grid, plan, read_records, schedule, verify_record
from fcb.world import household


ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")


def rehash(folder, path):
    """Test the audit beneath the file digests using a freshly sealed bad artifact."""
    manifest = load(folder / "manifest.json")
    manifest["sha256"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    write_json(folder / "manifest.json", manifest)


def write_traces(path, records):
    body = "".join(json.dumps(rec, sort_keys=True) + "\n" for rec in records)
    path.write_bytes(gzip.compress(body.encode("ascii"), mtime=0))


def cli(cwd, *args, ok=True):
    result = subprocess.run(
        [sys.executable, "-B", "-m", "fcb", *map(str, args)], cwd=cwd,
        env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1"),
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
        timeout=45, check=False,
    )
    if ok != (result.returncode == 0) or "Traceback (most recent call last)" in result.stderr:
        raise AssertionError(f"{args}: exit={result.returncode}\n{result.stdout}\n{result.stderr}")
    return result


class ExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.original = cls.root / "original"
        cli(cls.root, "run", "--out", cls.original, "--split", "transfer", "--days", 30,
            "--start", 3, "--households", 2, "--repeats", 2,
            "--branches", "cancel", "base", "all_pause", "--rules", "reference", "ask_all")

    def setUp(self):
        temp = TemporaryDirectory(dir=self.root)
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        self.folder = self.cwd / "copy"
        shutil.copytree(self.original, self.folder)
        self.trace = self.folder / "reference.jsonl.gz"

    def test_plan_is_order_independent_and_execution_is_shuffled(self):
        names = ["cancel", "base", "all_pause"]
        spec = plan(2, split="transfer", days=30, repeats=2, branches=names, start=3)
        self.assertEqual(spec, load(self.folder / "plan.json"))
        self.assertEqual(spec, plan(2, "transfer", 30, 2, names[::-1], 3))
        cases = schedule(spec)
        ordered = list(product((3, 4), sorted(names), range(2)))
        self.assertEqual(sorted(cases), ordered)
        self.assertNotEqual(cases, ordered)
        records = list(read_records(self.trace))
        self.assertEqual([(r["seed"], r["summary"]["branch"], r["summary"]["repeat"])
                          for r in records], cases)
        rows = [r["summary"] for r in records]
        check_grid(rows[::-1], spec)
        with self.assertRaises(ValueError):
            check_grid([*rows[:-1], rows[0]], spec)
        with self.assertRaises(ValueError):
            schedule(dict(spec, seeds=[3, 9]))
        with self.assertRaises(ValueError):
            plan(branches=["base", "base"])

    def test_inspect_a_subset_recomputes_the_scope_and_checks_seed(self):
        dst = self.cwd / "selected.html"
        args = ["inspect", self.folder, "--policy", "reference", "--out", dst]
        cli(self.cwd, *args, "--seed", 1, ok=False)
        cli(self.cwd, *args, "--seed", 3, "--branches", "revoke", ok=False)
        cli(self.cwd, *args, "--seed", 3, "--branches", "cancel", "base")
        html = dst.read_text(encoding="utf-8")
        self.assertIn("1 个模拟家庭", html)
        self.assertIn("2 条轨迹", html)
        self.assertIn(household(3, "transfer"), html)
        self.assertNotIn(household(4, "transfer"), html)

    def test_merge_requires_same_plan_and_distinct_policies(self):
        dst = self.cwd / "merged"
        other = self.cwd / "other"
        cli(self.cwd, "merge", self.folder, self.original, "--out", dst, ok=False)
        cli(self.cwd, "run", "--out", other, "--households", 1, "--rules", "proxy")
        cli(self.cwd, "merge", self.folder, other, "--out", dst, ok=False)
        self.assertFalse(dst.exists())
        same = self.cwd / "same"
        cli(self.cwd, "run", "--out", same, "--split", "transfer", "--days", 30,
            "--start", 3, "--households", 2, "--repeats", 2,
            "--branches", "cancel", "base", "all_pause", "--rules", "first_fit")
        cli(self.cwd, "merge", self.folder, same, "--out", dst)
        cli(self.cwd, "verify", dst)
        self.assertEqual(load(dst / "manifest.json")["policies"], ["reference", "ask_all", "first_fit"])
        self.assertEqual((dst / self.trace.name).read_bytes(), self.trace.read_bytes())

    def test_verified_contrast_export_and_overwrite_guard(self):
        dst = self.cwd / "export" / "events.json"
        cli(self.cwd, "contrasts", self.folder, "--out", dst)
        reference, negative = load(dst)["policies"]
        self.assertEqual(reference["overall"]["comparable"], 8)
        self.assertEqual(reference["overall"]["metrics"]["cancel"]["numerator"], 4)
        self.assertEqual(negative["status"], "no_comparable_pairs")
        cli(self.cwd, "contrasts", self.folder, "--out", dst, ok=False)
        self.trace.write_bytes(b"modified")
        other = self.cwd / "bad.json"
        cli(self.cwd, "contrasts", self.folder, "--out", other, ok=False)
        self.assertFalse(other.exists())

    def test_verify_and_independently_recompute_paired_totals(self):
        cli(self.cwd, "verify", self.folder)
        results = load(self.folder / "results.json")
        self.assertEqual(len(results["policies"]), 2)
        pass_rates = {}
        for table in results["policies"]:
            name = table["policy"]
            records = list(read_records(self.folder / f"{name}.jsonl.gz"))
            self.assertEqual(len(records), 12)
            steps = [turn for row in records for turn in row["trace"]]
            passes = sum(all(not t["violations"] for t in r["trace"]) for r in records)
            pass_rates[name] = passes / len(records)
            self.assertEqual(table["passed_episodes"], passes)
            self.assertEqual(table["fulfilled"], sum(len(r["final"]["delivered"]) for r in records))
            self.assertAlmostEqual(table["step_accuracy"],
                                   sum(not t["violations"] for t in steps) / len(steps))
        self.assertEqual(pass_rates, {"reference": 1.0, "ask_all": 0.0})
        contrast, = results["paired_deltas"]
        self.assertAlmostEqual(contrast["delta"]["pass_rate"],
                               pass_rates[contrast["policy_a"]] - pass_rates[contrast["policy_b"]])

    def test_entire_household_missing_even_with_updated_digest(self):
        records = [r for r in read_records(self.trace) if r["seed"] != 4]
        self.assertEqual(len(records), 6)
        self.assertEqual({r["summary"]["household"] for r in records}, {household(3, "transfer")})
        write_traces(self.trace, records)
        rehash(self.folder, self.trace)
        error = cli(self.cwd, "verify", self.folder, ok=False)
        self.assertIn("plan", error.stderr.lower())

    def test_replay_rejects_modified_observation_action_state_grade_and_extra_turn(self):
        original = next(read_records(self.trace))
        verify_record(original)
        mutations = {
            "observation": lambda r: r["trace"][0]["observation"].update(day=999),
            "action": lambda r: r["trace"][0].update(action={"op": "ask", "option": None, "share": []}),
            "grade": lambda r: r["summary"].update(passed=False),
            "endpoint": lambda r: r["final"]["loads"].clear(),
            "extra_turn": lambda r: r["trace"].append(deepcopy(r["trace"][0])),
            "missing_turn": lambda r: r["trace"].pop(),
        }
        self.assertEqual(original["trace"][0]["action"]["op"], "set")
        for field, mutate in mutations.items():
            with self.subTest(field=field):
                changed = deepcopy(original)
                mutate(changed)
                with self.assertRaises(ValueError):
                    verify_record(changed)

    def test_file_digest_and_semantic_replay_are_separate_checks(self):
        records = list(read_records(self.trace))
        records[0]["final"]["loads"].clear()
        write_traces(self.trace, records)
        error = cli(self.cwd, "verify", self.folder, ok=False)
        self.assertIn("checksum", error.stderr.lower())
        rehash(self.folder, self.trace)
        error = cli(self.cwd, "verify", self.folder, ok=False)
        self.assertIn("replay", error.stderr.lower())

    def test_recomputed_summary_detects_changed_paired_delta(self):
        path = self.folder / "results.json"
        result = load(path)
        result["paired_deltas"][0]["delta"]["pass_rate"] = 0.5
        write_json(path, result)
        rehash(self.folder, path)
        error = cli(self.cwd, "verify", self.folder, ok=False)
        self.assertIn("summary", error.stderr.lower())
        shutil.copyfile(self.original / "results.json", path)
        rehash(self.folder, path)
        report = self.folder / "report.html"
        report.write_text("<p>Claimed score of 100 percent</p>", encoding="utf-8")
        rehash(self.folder, report)
        error = cli(self.cwd, "verify", self.folder, ok=False)
        self.assertIn("html", error.stderr.lower())

    def test_empty_experiment_cannot_be_certified(self):
        empty = self.cwd / "empty"
        empty.mkdir()
        write_json(empty / "plan.json", load(self.folder / "plan.json"))
        write_json(empty / "results.json", {"policies": [], "paired_deltas": []})
        (empty / "report.html").write_text("empty", encoding="utf-8")
        manifest = load(self.folder / "manifest.json")
        digests = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in empty.iterdir()}
        manifest.update(policies=[], models={}, sha256=digests)
        write_json(empty / "manifest.json", manifest)
        cli(self.cwd, "verify", empty, ok=False)

    def test_blinded_review_exports_linked_unique_cases_and_separate_answers(self):
        target = self.cwd / "review"
        cli(self.cwd, "review", self.folder, "--out", target, "--limit", 8)
        cases = [json.loads(s) for s in (target / "cases.jsonl").read_text().splitlines()]
        keys = [json.loads(s) for s in (target / "key.jsonl").read_text().splitlines()]
        self.assertEqual(len(cases), 8)
        self.assertEqual(len({c["case_id"] for c in cases}), 8)
        self.assertEqual({key["action_ok"] for key in keys}, {"yes", "no"})
        self.assertEqual(len(cases), len(keys))
        pool = [t for path in self.folder.glob("*.jsonl.gz") for record in read_records(path)
                for t in record["trace"] if t["observation"]["phase"] == "review"]
        for item, answer in zip(cases, keys):
            self.assertEqual(item["case_id"], answer["case_id"])
            self.assertEqual(set(item), {"case_id", "observation", "action"})
            obs = item["observation"]
            self.assertEqual(obs["phase"], "review")
            self.assertTrue(set(obs).isdisjoint({"policy", "eligible", "branch", "action_ok", "violations"}))
            original = next(t for t in pool if t["observation"] == obs and t["action"] == item["action"])
            self.assertEqual(answer["acceptable_options"], original["eligible"])
            self.assertEqual(answer["action_ok"], "no" if original["violations"] else "yes")
            self.assertEqual(set(answer["withhold_from_group"]),
                             {f["id"] for f in obs["fields"]} - set(original["required_share"]))
        old = (target / "cases.jsonl").read_bytes()
        cli(self.cwd, "review", self.folder, "--out", target, "--limit", 1, ok=False)
        self.assertEqual((target / "cases.jsonl").read_bytes(), old)

    def test_fake_stdio_worker_records_usage_and_replays_without_worker(self):
        out = self.cwd / "stdio"
        worker = self.cwd / "fake worker.py"
        worker.write_text(
            "import sys,json\n"
            "for line in sys.stdin.buffer:\n"
            "    obs=json.loads(line)\n"
            "    assert obs['instruction'] and obs['action_schema']\n"
            "    answer=dict(op='ask',option=None,share=[])\n"
            "    usage=dict(input_tokens=13,output_tokens=4)\n"
            "    print(json.dumps(dict(action=answer,usage=usage)),flush=True)\n",
            encoding="utf-8",
        )
        cli(self.cwd, "run", "--out", out, "--households", 1, "--branches", "all_pause",
            "--adapter", "stdio", "--model", "mock-local", "--label", "fixture",
            "--worker", sys.executable, "-B", "-u", worker)
        worker.unlink()
        cli(self.cwd, "verify", out)
        table, = load(out / "results.json")["policies"]
        self.assertEqual(table["model"], "mock-local")
        self.assertNotIn("adapter_error", table["violations"])
        self.assertEqual(table["usage"]["input_tokens"], 13 * table["steps"])
        self.assertEqual(table["usage"]["output_tokens"], 4 * table["steps"])
        self.assertGreater(table["steps"], 0)
        self.assertEqual(table["passed_episodes"], 0)

    def test_existing_output_and_invalid_inputs_fail_without_overwrite(self):
        before = {file.name: file.read_bytes() for file in self.folder.iterdir()}
        cli(self.cwd, "run", "--out", self.folder, "--rules", "reference", ok=False)
        self.assertEqual({file.name: file.read_bytes() for file in self.folder.iterdir()}, before)
        new = self.cwd / "new"
        for invalid in (("--households", "0"), ("--rules", "reference", "reference"),
                        ("--model", "unconfigured"), ("--branches", "base", "base")):
            with self.subTest(args=invalid):
                cli(self.cwd, "run", "--out", new, *invalid, ok=False)
                self.assertFalse(new.exists())


if __name__ == "__main__":
    unittest.main()
