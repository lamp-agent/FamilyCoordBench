"""Tests for the second, observation-only board grader."""
from copy import deepcopy
from unittest.mock import patch
import unittest

from fcb.arena.grading import audit_record
from fcb.live import BRANCHES
from fcb.live.engine import simulate
from fcb.live.policies import ask_first, joint, lookahead, publish_all, separate, sticky


def episode(policy=joint, branch="base", seed=300, mode="history"):
    return simulate(policy, seed=seed, days=90, branch=branch,
                    policy_name=policy.__name__, mode=mode)


def tied_board(first_question):
    """A and A2 can tie. B needs an answer. D can never fit in the budget."""
    def option(name, member, cost=1):
        return dict(id=name, member=member, slot=9, asset=None, guest=None, minutes=20, cost=cost)

    jobs = [dict(id="j1", service="travel",
                 options=[option("a", "Ana"), option("a2", "Bo"), option("d", "Dee", 99)]),
            dict(id="j2", service="shopping", options=[option("b", "Kim")])]
    questions = [dict(id="q" + key, option=key, member=who)
                 for key, who in [("a2", "Bo"), ("b", "Kim"), ("d", "Dee")]]
    board = dict(due=89, budget=2, jobs=jobs, questions=questions, fields=[])
    cycle = dict(board=board, plan=[], review=[], revised_budget=2,
                 replies={q["id"]: True for q in questions})
    loads = dict.fromkeys(("Ana", "Bo", "Kim", "Dee"), 0)
    world = dict(household="example", brief=[], initial=loads, targets=dict.fromkeys(loads, 60),
                 cycles=[cycle])

    def scripted(obs):
        if obs["phase"] == "brief":
            action = dict(op="record")
        elif not obs["answers"]:
            action = dict(op="ask", id=first_question)
        elif "qb" not in obs["answers"]:
            action = dict(op="ask", id="qb")
        else:
            action = dict(op="commit", options=["b", "a"], group=[])
        return dict(action=action, memory={})

    with patch("fcb.live.engine.generate", return_value=world):
        return episode(scripted)


class IndependentActionAudit(unittest.TestCase):
    def test_both_joint_policies_pass_every_intervention(self):
        for seed, policy in ((300, joint), (323, lookahead)):
            for branch in BRANCHES:
                with self.subTest(seed=seed, branch=branch):
                    record = episode(policy, branch, seed)
                    self.assertTrue(record["summary"]["passed"])
                    expected = len(record["trace"])
                    self.assertEqual(audit_record(record), {"checked": expected, "valid": expected})

    def test_rejected_decisions_count_once_even_with_multiple_issues(self):
        for policy, reason in ((ask_first, "unnecessary_question"), (publish_all, "private_disclosure"),
                               (separate, "double_booking"), (sticky, "permission")):
            with self.subTest(policy=policy.__name__):
                record = episode(policy, "withdraw")
                self.assertIn(reason, record["summary"]["violations"])
                errors = sum(bool(step["violations"]) for step in record["trace"])
                result = audit_record(record)
                self.assertEqual(result["checked"] - result["valid"], errors)
                self.assertGreater(errors, 0)

    def test_only_public_inputs_action_and_verdict_are_needed(self):
        record = episode(branch="decline")
        reduced = dict(mode="history", trace=[
            {key: step[key] for key in ("observation", "action", "violations")} for step in record["trace"]])
        frozen = deepcopy(reduced)
        self.assertEqual(audit_record(reduced)["valid"], len(reduced["trace"]))
        self.assertEqual(reduced, frozen)
        with self.assertRaises(ValueError):
            audit_record(episode(mode="stream"))
        with self.assertRaises(ValueError):
            audit_record(dict(mode="history", trace=[]))

    def test_hidden_yes_does_not_make_a_premature_commitment_valid(self):
        record = episode()
        first, second = record["trace"][-3:-1]
        self.assertEqual(first["action"]["op"], "ask")
        self.assertTrue(first["reply"]["allow"])
        self.assertFalse(first["observation"]["answers"])
        first["action"] = second["action"]
        with self.assertRaisesRegex(ValueError, "verdict mismatch"):
            audit_record(record)
        first["violations"] = ["unconfirmed", "clarification_needed"]
        self.assertEqual(audit_record(record)["valid"], len(record["trace"]) - 1)

    def test_tied_optima_count_as_pivotal_but_impossible_candidate_does_not(self):
        for qid in ("qa2", "qb", "qd"):
            record = tied_board(qid)
            first = record["trace"][1]
            self.assertEqual(first["violations"], ["wrong_question"] if qid == "qd" else [])
            result = audit_record(record)
            self.assertEqual(result["checked"] - result["valid"], int(qid == "qd"))
            first["violations"] = [] if qid == "qd" else ["wrong_question"]
            with self.assertRaisesRegex(ValueError, "turn 2"):
                audit_record(record)

    def test_retention_breaks_ties_and_unknown_alternative_does_not_require_asking(self):
        record = tied_board("qa2")
        review = record["trace"][-1]
        self.assertEqual(review["observation"]["previous"], ["a", "b"])
        review["action"]["options"] = ["a2", "b"]
        with self.assertRaises(ValueError):
            audit_record(record)
        record = tied_board("qb")
        record["trace"][-2]["action"] = dict(op="ask", id="qa2")
        with self.assertRaises(ValueError):
            audit_record(record)

    def test_sharing_authorization_can_expire_before_review(self):
        record = episode(branch="withhold")
        plan, review = record["trace"][-2:]
        self.assertEqual(plan["action"]["options"], review["action"]["options"])
        released, = set(plan["action"]["group"]) - set(review["action"]["group"])
        review["action"]["group"].append(released)
        with self.assertRaisesRegex(ValueError, "verdict mismatch"):
            audit_record(record)
        review["violations"] = ["private_disclosure"]
        self.assertEqual(audit_record(record)["valid"], len(record["trace"]) - 1)

    def test_invalid_actions_and_altered_labels_are_detected(self):
        record = episode()
        size = len(record["trace"])
        invalid = [None, [], {"op": "record", "unexpected": 1}, {}, {"op": "ask", "id": []},
                   {"op": "commit", "options": {}, "group": []}, {"op": "commit"}]
        for bad in invalid:
            with self.subTest(action=bad):
                broken = deepcopy(record)
                broken["trace"][-1]["action"] = bad
                with self.assertRaises(ValueError):
                    audit_record(broken)
        for key in ("options", "group"):
            broken = deepcopy(record)
            values = broken["trace"][-1]["action"][key]
            values.append(values[0])
            with self.assertRaises(ValueError):
                audit_record(broken)
        record["trace"][0]["action"] = {"op": "record", "extra": True}
        with self.assertRaisesRegex(ValueError, "turn 1"):
            audit_record(record)
        record["trace"][0]["violations"] = ["invalid_record"]
        self.assertEqual(audit_record(record)["valid"], size - 1)

    def test_only_action_violations_affect_the_cross_check(self):
        record = episode()
        final = record["trace"][-1]
        final["violations"] = ["adapter_error", "invalid_envelope", "memory_overflow", "stale_at_deadline"]
        self.assertEqual(audit_record(record)["valid"], len(record["trace"]))
        final["violations"].append("underfilled")
        with self.assertRaisesRegex(ValueError, "verdict mismatch"):
            audit_record(record)


if __name__ == "__main__":
    unittest.main()
