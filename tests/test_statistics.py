"""Synthetic checks of FamilyCoordBench reporting. No trial data is required."""
from copy import deepcopy
import json
import random
import unittest

from fcb.statistics import compare, summarize


def _fixture():
    rows = []
    for i in range(2):
        n = 1 + 2*i
        for branch in ("control", "change"):
            for repeat in range(2):
                passed = i == 1 or branch == "control"
                k = n if passed else 0
                rows.append(dict(
                    policy="x", household=f"h{i}", split="dev", days=30, branch=branch,
                    protocol_version="1", suite_id="demo", repeat=repeat, passed=passed,
                    steps=n, correct_steps=k, feasible=n, fulfilled=k,
                    burden_gap=0.25 if passed else None,
                    violations={} if passed else {"unavailable": 3},
                    domain_stats={"chores": {"steps": n, "correct_steps": k}},
                    input_tokens=2, output_tokens=0, latency_ms=0.5))
    return rows


class StatisticsTests(unittest.TestCase):
    def test_counts_and_denominators(self):
        r = summarize(_fixture(), draws=50)
        self.assertEqual((r["households"], r["episodes"], r["passed_episodes"]), (2, 8, 6))
        self.assertEqual(r["pass_rate"], 6/8)
        self.assertEqual(r["all_branches_pass"], 0.5)
        self.assertEqual(r["step_accuracy"], 14/16)
        self.assertEqual(r["fulfillment_rate"], 14/16)
        self.assertEqual(r["burden_gap"], 0.25)
        self.assertEqual(r["gap_episodes"], 6)
        self.assertEqual(r["violations"], {"unavailable": 6})
        self.assertEqual(r["violation_episodes"], {"unavailable": 2})
        self.assertEqual(r["by_branch"]["change"]["pass_rate"], 0.5)
        self.assertEqual(r["by_domain"]["chores"]["steps"], 16)
        self.assertEqual(r["by_domain"]["chores"]["step_accuracy"], 14/16)
        self.assertEqual(r["usage"]["input_tokens"], 16)
        self.assertEqual(r["usage"]["output_tokens"], 0)
        self.assertEqual(r["usage"]["latency_ms"], 4.0)
        json.dumps(r, allow_nan=False)

    def test_bootstrap_keeps_whole_families_and_repeats(self):
        rows = _fixture()
        # h0 always passes control only, h1 passes all. A cluster resample
        # of two households may take either type twice, never arbitrary turns.
        out = summarize(rows, draws=500)
        self.assertEqual(out["ci95"]["pass_rate"], [0.5, 1.0])
        self.assertEqual(out["ci95"]["step_accuracy"], [0.5, 1.0])
        self.assertEqual(out["bootstrap"]["informative_households"]["pass_rate"], 2)
        self.assertEqual(out["ci95"]["all_branches_pass"], [0.0, 1.0])
        self.assertEqual(out["ci95"]["burden_gap"], [0.25, 0.25])

    def test_pair_resampling_cancels_shared_variance(self):
        rows = _fixture()
        contrast = compare(rows, reversed(rows), draws=100, seed=19)
        self.assertEqual(contrast["common_passed"], 6)
        for k in ("pass_rate", "step_accuracy", "fulfillment_rate", "burden_gap", "all_branches_pass"):
            self.assertEqual(contrast["delta"][k], 0)
            self.assertEqual(contrast["ci95"][k], [0, 0])
        self.assertEqual(contrast["bootstrap"]["seed"], 19)
        json.dumps(contrast, allow_nan=False)

    def test_contrast_uses_identical_passing_episodes(self):
        a = _fixture()
        b = deepcopy(a)
        for row in b:
            row.update(policy="y", passed=True, burden_gap=0.125 if row["passed"] else 99.0,
                       correct_steps=row["steps"], violations={}, fulfilled=row["feasible"])
            row["domain_stats"]["chores"]["correct_steps"] = row["steps"]
        c = compare(a, b, draws=64)
        self.assertEqual(c["delta"]["burden_gap"], 0.125)
        self.assertEqual(c["gap_episodes"], 6)
        self.assertEqual(c["delta"]["pass_rate"], -0.25)
        self.assertEqual(c["delta"]["all_branches_pass"], -0.5)
        self.assertEqual(c["delta"]["step_accuracy"], -0.125)
        self.assertEqual(c["delta"]["fulfillment_rate"], -0.125)
        swapped = compare(b, a, draws=64)
        self.assertEqual(swapped["delta"]["pass_rate"], 0.25)
        self.assertEqual(swapped["delta"]["burden_gap"], -0.125)

    def test_absent_measurements_and_single_cluster(self):
        rows = _fixture()[:4]
        rows[0]["input_tokens"] = None
        for row in rows:
            row.update(burden_gap=None, feasible=0, fulfilled=0)
        out = summarize(rows)
        self.assertIsNone(out["burden_gap"])
        self.assertIsNone(out["fulfillment_rate"])
        self.assertTrue(all(ci is None for ci in out["ci95"].values()))
        self.assertIsNone(out["usage"]["input_tokens"])
        self.assertEqual(out["usage"]["known_episodes"]["input_tokens"], 3)
        c = compare(rows, rows)
        self.assertEqual(c["common_passed"], 2)
        self.assertEqual(c["gap_episodes"], 0)
        self.assertIsNone(c["delta"]["burden_gap"])
        self.assertIsNone(c["delta"]["fulfillment_rate"])

    def test_local_random_state_and_row_order(self):
        rows = _fixture()
        original = deepcopy(rows)
        state = random.getstate()
        self.assertEqual(summarize(rows, draws=37), summarize(reversed(rows), draws=37))
        self.assertEqual(rows, original)
        self.assertEqual(random.getstate(), state)

    def test_grid_errors(self):
        rows = _fixture()
        for bad in ([], rows[:-1], rows + rows[:1],
                    [dict(r, repeat=4*r["repeat"]) for r in rows]):
            with self.assertRaises(ValueError):
                summarize(bad)
        for field in ("policy", "split", "protocol_version", "suite_id", "days"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                summarize([dict(rows[0], **{field: 90 if field == "days" else "other"})] + rows[1:])
        for kwargs in (dict(draws=0), dict(draws=True), dict(seed="s")):
            with self.assertRaises(ValueError):
                summarize(rows, **kwargs)

    def test_invalid_numbers_and_impossible_outcomes(self):
        rows = _fixture()
        for edit in (dict(latency_ms=float("nan")), dict(burden_gap=float("inf")),
                     dict(burden_gap=-1), dict(steps=True), dict(steps=0),
                     dict(passed="false"), dict(correct_steps=2), dict(fulfilled=2),
                     dict(violations={"warning": -1}), dict(domain_stats={}),
                     dict(violations={"leak": 1}), dict(passed=False),
                     dict(output_tokens=1.5), dict(repeat=-1)):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                summarize([dict(rows[0], **edit)])

    def test_pair_mismatch(self):
        rows = _fixture()
        for alternate in (rows[:4], [dict(r, split="other") for r in rows],
                          [dict(r, suite_id="new") for r in rows],
                          [dict(r, protocol_version="2") for r in rows],
                          [dict(r, template_id="other") for r in rows],
                          [dict(r, feasible=0, fulfilled=0) for r in rows],
                          [dict(r, domain_stats={"travel": r["domain_stats"]["chores"]}) for r in rows]):
            with self.assertRaises(ValueError):
                compare(rows, alternate)


if __name__ == "__main__":
    unittest.main()
