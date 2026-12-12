"""Paired history metrics on new simulator trajectories. No saved runs needed."""
import json
import unittest

from fcb.arena.metrics import INTERVENTIONS, summarize, contrast
from fcb.live.engine import simulate
from fcb.live.policies import lookahead, ask_first, separate, publish_all
from fcb.live.statistics import summarize as live_summary


def _pair(seed=0, branch="decline", *, base=lookahead, treated=lookahead, name="a"):
    return [simulate(policy, seed=seed, days=90, branch=b, mode="history", policy_name=name)
            for b, policy in (("base", base), (branch, treated))]


def _bad_brief(obs):
    return {} if obs["phase"] == "brief" else lookahead(obs)


def _bad_first(obs):
    return {} if obs["day"] == 5 else lookahead(obs)


def _bad_final(obs):
    return {} if obs["day"] == 88 else lookahead(obs)


def _silent(obs):
    return {}


class ArenaMetricTests(unittest.TestCase):
    def test_full_balanced_grid_and_order_independence(self):
        records = [row for s in range(24) for row in _pair(s, INTERVENTIONS[s % 6])]
        report = summarize(iter(records))
        self.assertEqual(report, summarize(reversed(records)))
        json.dumps(report, allow_nan=False)
        self.assertEqual(report["bootstrap"]["sizes"], dict.fromkeys(INTERVENTIONS, 4))
        self.assertEqual(report["bootstrap"]["draws"], 1000)
        self.assertEqual(report["bootstrap"]["seed"], 73)
        self.assertEqual(report["households"], 24)
        self.assertEqual(report["pairs"], 24)
        self.assertEqual(report["pair_passed"], 24)
        self.assertEqual(report["episodes"], 48)
        self.assertEqual(report["passed"], 48)
        self.assertEqual(report["boards"], 432)
        self.assertEqual(report["valid_boards"], 432)
        self.assertEqual(report["fulfilled"], report["feasible"])
        self.assertEqual(report["ci95"]["pair_pass_rate"], [1, 1])
        self.assertEqual(report["by_intervention"]["decline"]["final_pair_passed"], 4)
        self.assertEqual([r["seed"] for r in report["household_rows"]], list(range(24)))
        self.assertEqual(report["household_rows"][0]["treated"]["board_passed"], [True] * 9)
        unbalanced = records[:-1] + [_pair(23, "forged")[1]]
        with self.assertRaises(ValueError):
            summarize(unbalanced)

    def test_brief_prefix_and_final_are_distinct(self):
        records = (_pair(0, treated=_bad_brief) + _pair(1, base=_bad_first)
                   + _pair(2, "withdraw", treated=_bad_final))
        report = summarize(records)
        self.assertEqual(report["pair_passed"], 0)
        self.assertEqual(report["passed"], 3)
        self.assertEqual(report["prefix_passed"], 5)
        self.assertEqual(report["prefix_pair_passed"], 2)
        self.assertEqual(report["final_pair_passed"], 2)
        self.assertEqual(report["valid_boards"], 52)
        self.assertEqual(report["boards"], 54)
        self.assertIsNone(report["ci95"]["pair_pass_rate"])
        self.assertEqual(report["by_intervention"]["decline"]["ci95"]["pair_pass_rate"], [0, 0])
        a, b, c = report["household_rows"]
        self.assertFalse(a["treated"]["brief_passed"])
        self.assertTrue(a["prefix_pair_passed"])
        self.assertFalse(b["base"]["board_passed"][0])
        self.assertTrue(b["final_pair_passed"])
        self.assertEqual(c["treated"]["violations"]["stale_at_deadline"], 1)
        self.assertFalse(c["final_pair_passed"])

    def test_irregular_question_counts_and_incidents_match_live_engine(self):
        records = (_pair(base=ask_first, treated=separate)
                   + _pair(1, base=publish_all, treated=_silent))
        report = summarize(records)
        reference = live_summary(records)
        for field in ("passed", "episodes", "violations", "boards", "valid_boards", "fulfilled",
                      "feasible", "questions", "unnecessary_questions", "conflicts", "private_disclosures"):
            self.assertEqual(report[field], reference[field])
        self.assertGreater(report["private_disclosures"], 0)
        self.assertGreater(report["conflicts"], 0)
        self.assertGreater(report["unnecessary_questions"], 0)
        self.assertEqual(report["boards"], 36)
        self.assertEqual(report["questions_per_episode"], report["questions"] / 4)

    def test_resampling_preserves_both_members_of_each_pair_and_stratum_sizes(self):
        # Outcomes are constant inside each intervention. Pooling households
        # across interventions or resampling individual arms would add variance.
        records = (_pair(0, "budget") + _pair(1, "budget")
                   + _pair(2, treated=_bad_final) + _pair(3, treated=_bad_final))
        report = summarize(records)
        self.assertEqual(report["pair_pass_rate"], 0.5)
        self.assertEqual(report["pass_rate"], 0.75)
        self.assertEqual(report["ci95"]["pair_pass_rate"], [0.5, 0.5])
        self.assertEqual(report["ci95"]["pass_rate"], [0.75, 0.75])
        self.assertEqual(report["ci95"]["final_pair_pass_rate"], [0.5, 0.5])
        self.assertEqual(report["by_intervention"]["decline"]["final_pair_pass_rate"], 0)
        self.assertEqual(report["by_intervention"]["budget"]["final_pair_pass_rate"], 1)

    def test_contrast_uses_matched_differences_and_feasible_exposure(self):
        a = _pair(0) + _pair(1)
        b = _pair(0, name="b") + _pair(1, base=_silent, treated=_silent, name="b")
        result = contrast(a, reversed(b))
        self.assertEqual(result["direction"], "a_minus_b")
        self.assertEqual(result["a_only"], 1)
        self.assertEqual(result["b_only"], 0)
        self.assertEqual(result["delta"]["pair_pass_rate"], 0.5)
        self.assertEqual(result["ci95"]["pair_pass_rate"], [0, 1])
        self.assertEqual(result["delta"]["valid_board_rate"], 0.5)
        feasible = [r["summary"]["feasible"] for r in a]
        expected = sum(feasible[2:]) / sum(feasible)
        self.assertNotEqual(expected, 0.5)
        self.assertEqual(result["delta"]["fulfillment_rate"], expected)
        self.assertEqual(result["ci95"]["fulfillment_rate"], [0, 1])
        self.assertEqual(contrast(b, a)["delta"]["fulfillment_rate"], -expected)
        same = contrast(b, b)
        self.assertTrue(all(ci == [0, 0] for ci in same["ci95"].values()))

    def test_reject_invalid_pairs_and_unmatched_comparisons(self):
        base, treated = _pair()
        for batch in ([], [base], [treated], [base, base], [base, treated, _pair(branch="budget")[1]],
                      [base, dict(treated, policy="other")], [base, dict(treated, mode="stream")],
                      [base, dict(treated, repeat=1)], [base, dict(treated, household="elsewhere")],
                      [base, dict(treated, trace=treated["trace"][:-1])],
                      [base, dict(treated, summary=dict(treated["summary"], questions=-1))]):
            with self.assertRaises(ValueError):
                summarize(batch)
        first = [base, treated]
        for other in (_pair(1), _pair(0, "budget"), [base, dict(treated, world_hash="different")],
                      [dict(r, repeat=1) for r in first]):
            with self.assertRaises(ValueError):
                contrast(first, other)
