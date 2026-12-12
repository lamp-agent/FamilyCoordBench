"""Repeatability checks on a few newly simulated households."""
from copy import deepcopy
import json
import unittest

from fcb.arena.stability import analyze
from fcb.live.engine import simulate
from fcb.live.policies import lookahead
from fcb.live.solver import solve


def _pair(seed=300, branch="prior_veto", left=lookahead, right=lookahead):
    return [simulate(fn, seed=seed, days=90, mode="history", branch=b, policy_name="test")
            for b, fn in (("base", left), (branch, right))]


def _tie_break(plan=0, question=0):
    """Choose a legal extreme in either the commitment or question ordering."""
    def choose(obs):
        if obs["phase"] == "brief":
            return lookahead(obs)
        choices = solve(obs["board"], obs["notices"], obs["answers"], obs["previous"])
        if choices["safe"]:
            selected = sorted(choices["safe"], key=lambda x: x["options"])[plan]
            return dict(action=dict(op="commit", **selected), memory={})
        return dict(action=dict(op="ask", id=sorted(choices["ask"])[question]), memory={})
    return choose


class ArenaStabilityTests(unittest.TestCase):
    def test_only_visible_first_screen_matters_and_order_does_not(self):
        rows = _pair() + _pair(301, "budget")
        self.assertNotEqual(rows[0]["trace"][0]["observation"]["notices"],
                            rows[1]["trace"][0]["observation"]["notices"])
        for turn in rows[1]["trace"][1:]:
            obs = turn["observation"]
            obs["targets"] = {"unused": 1}
            obs["loads"] = {"unused": 100}
            if turn["action"]["op"] == "commit":
                turn["action"]["options"].reverse()
                turn["action"]["group"].reverse()
        original = deepcopy(rows)
        report = analyze(iter(rows))
        self.assertEqual(report, analyze(reversed(rows)))
        self.assertEqual(report, json.loads(json.dumps(report, allow_nan=False)))
        self.assertEqual(rows, original)
        self.assertEqual(report["pairs"], 2)
        self.assertEqual(report["boards"], 16)
        self.assertEqual(report["identical_displays"], 16)
        self.assertEqual(report["first_action"], dict(same=16, different=0))
        self.assertEqual(report["sequence"], dict(same=16, different=0))
        self.assertEqual(report["compliance"]["both_passed"], 16)
        self.assertEqual(report["first_divergence_due"]["none"], 2)
        self.assertEqual(sum(report["different_sequences"].values()), 0)

    def test_visible_first_display_change_is_an_error(self):
        rows = _pair()
        step = next(t for t in rows[1]["trace"] if t["observation"]["day"] == 25)
        step["observation"]["board"]["budget"] += 1
        with self.assertRaisesRegex(ValueError, "first display.*300.*29"):
            analyze(rows)

    def test_tied_commitments_can_be_valid_and_later_converge(self):
        rows = _pair(left=_tie_break(), right=_tie_break(plan=-1))
        report = analyze(rows)
        other = report["different_sequences"]
        self.assertEqual(report["sequence"]["different"], 5)
        self.assertEqual(other["different_valid_plans"], 5)
        self.assertEqual(other["different_valid_final_plans"], 4)
        self.assertEqual(other["both_passed"], 5)
        self.assertEqual(other["same_fulfilled"], 5)
        self.assertEqual(report["first_divergence_due"]["9"], 1)
        self.assertEqual(sum(report["first_divergence_due"].values()), 1)

    def test_different_question_ids_do_not_shift_later_boards(self):
        rows = _pair(301, "decline", _tie_break(), _tie_break(question=-1))
        self.assertNotEqual(len(rows[0]["trace"]), len(rows[1]["trace"]))
        report = analyze(rows)
        self.assertEqual(report["first_action"]["different"], 3)
        self.assertEqual(report["sequence"]["different"], 3)
        self.assertEqual(report["first_divergence_due"]["19"], 1)
        self.assertEqual(report["different_sequences"]["both_passed"], 3)
        self.assertEqual(report["different_sequences"]["different_valid_plans"], 1)
        self.assertEqual(report["different_sequences"]["same_fulfilled"], 3)

    def test_first_action_can_agree_while_a_review_fails(self):
        def miss_review(obs):
            return {} if obs["day"] == 18 else lookahead(obs)

        report = analyze(_pair(right=miss_review))
        self.assertEqual(report["first_action"]["different"], 0)
        self.assertEqual(report["sequence"]["different"], 1)
        self.assertEqual(report["first_divergence_due"]["19"], 1)
        self.assertEqual(report["compliance"], dict(both_passed=7, one_passed=1, both_failed=0))
        self.assertEqual(report["different_sequences"]["one_passed"], 1)

    def test_count_settled_work_and_distinguish_failures(self):
        def withhold_response(obs):
            return {} if obs["day"] in (5, 8, 25, 28) else lookahead(obs)

        def invalid_question(obs):
            if obs["day"] in (25, 28):
                return dict(action=dict(op="ask", id="absent"), memory={})
            return lookahead(obs)

        report = analyze(_pair(left=withhold_response, right=invalid_question))
        self.assertEqual(report["compliance"], dict(both_passed=6, one_passed=1, both_failed=1))
        self.assertEqual(report["sequence"]["different"], 2)
        self.assertEqual(report["different_sequences"]["both_failed"], 1)
        self.assertEqual(report["different_sequences"]["different_fulfilled"], 1)
        self.assertEqual(report["different_sequences"]["same_fulfilled"], 1)
        self.assertEqual(report["different_sequences"]["different_valid_plans"], 0)

    def test_require_one_matched_history_grid_with_known_voices(self):
        pair = _pair()
        for rows in ([], pair[:1], pair + pair, _pair(299)):
            with self.assertRaises(ValueError):
                analyze(rows)
        for key, value in (("days", 60), ("mode", "stream"), ("repeat", 1), ("policy", "b")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                analyze([pair[0], {**pair[1], key: value}])


if __name__ == "__main__":
    unittest.main()
