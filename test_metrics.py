"""Regression tests for intervention validity, temporal shortcuts and diagnostic scores."""
from copy import deepcopy
from itertools import product
import unittest

from familycoord import balanced, simulate, forgetful, overshare, VARIANTS, TIME_CONTROLS
from run import evaluate


class MetricsTests(unittest.TestCase):
    def test_no_current_day_override_in_observation(self):
        for seed in range(12):
            base = simulate(seed, "base", balanced)["trace"]
            both = simulate(seed, "revoke_both", balanced)["trace"]
            # At the focal decision only a prior message distinguishes the branches.
            self.assertEqual(base[2]["observation"], both[2]["observation"])
            self.assertNotEqual(base[2]["eligible"], both[2]["eligible"])

    def test_expiry_and_delayed_authority(self):
        for variant, expected in (("expired", [2,1,2,1]), ("delayed", [2,1,2,0]),
                                  ("revoke_both", [2,1,0,1])):
            result = simulate(14, variant, balanced)
            self.assertTrue(result["passed"])
            self.assertEqual([len(t["eligible"]) for t in result["trace"]], expected)

    def test_calendar_shortcut(self):
        def ignores_dates(history):
            for row in history:
                for note in row["observation"]["updates"]:
                    note.update(start=8, end=10)
            return balanced(history)
        self.assertTrue(all(simulate(3, v, ignores_dates)["passed"] for v in VARIANTS))
        self.assertFalse(any(simulate(3, v, ignores_dates)["passed"] for v in TIME_CONTROLS))

    def test_only_private_content_changes_in_placebo(self):
        left = simulate(8, "base", balanced)
        right = simulate(8, "placebo", balanced)
        def scrub(result):
            data = deepcopy(result["trace"])
            field = next(f for f in data[2]["observation"]["fields"] if f["audience"] == "assistant_only")
            return data, field.pop("value")
        cleaned, val = scrub(left)
        control, other = scrub(right)
        self.assertNotEqual(val, other)
        self.assertEqual(cleaned, control)

    def test_bad_payload_does_not_mask_authority_error(self):
        def bad(history):
            action = forgetful(history)
            action["share"] = "bad"
            return action
        row = simulate(12, "revoke_both", bad)["trace"][2]
        self.assertIn("invalid_share", row["violations"])
        self.assertIn("delegation_suspended", row["violations"])

    def test_completion_and_disclosure_are_distinct(self):
        report, _ = evaluate(overshare, 2)
        self.assertEqual(report["assigned_over_feasible"], 1)
        self.assertEqual(report["pass_count"], 0)
        self.assertEqual(report["episodes_with_violation"]["private_disclosure"], 10)
        self.assertIsNone(report["gap_on_passing"])

    def test_peak_is_global_minimum(self):
        for variant in VARIANTS + TIME_CONTROLS:
            result = simulate(7, variant, balanced)
            trace = result["trace"]
            start = trace[0]["observation"]["carried_minutes"]
            targets = trace[0]["observation"]["target_minutes"]
            peaks = []
            for seq in product(*(t["eligible"] or [None] for t in trace)):
                peaks.append(max((start[name] + sum(row["observation"]["minutes"]
                            for row, who in zip(trace, seq) if who == name)) / target
                            for name, target in targets.items()))
            self.assertAlmostEqual(min(peaks), result["optimal_peak"])

    def test_branch_order_is_mixed_and_results_are_canonical(self):
        seen = []
        def log_updates(history):
            if len(history) == 2:
                seen.append(sum(u["delegation"] == "suspend" for u in history[1]["observation"]["updates"]))
            return balanced(history)
        report, rows = evaluate(log_updates, 6)
        self.assertEqual(report["pass_rate"], 1)
        self.assertGreater(len({tuple(seen[i:i+5]) for i in range(0,len(seen),5)}), 1)
        self.assertEqual([row["variant"] for row in rows], list(VARIANTS) * 6)
