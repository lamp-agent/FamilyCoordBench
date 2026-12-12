"""Counterexamples separating local question validity from decision-tree cost."""
from copy import deepcopy
from unittest.mock import patch
import unittest

from fcb.live.engine import MODES, simulate
from fcb.live.policies import ask_first, joint
from fcb.live.question_cost import audit_turns, conversation_cost
from fcb.live.solver import solve, violations


def option(oid, member, cost=1):
    return dict(id=oid, member=member, slot=9, asset=None, cost=cost, minutes=20, guest=None)


def question(oid, member, qid=None):
    return dict(id=qid or "q_" + oid, option=oid, member=member)


def two_jobs():
    return dict(due=29, budget=2, fields=[], jobs=[
        dict(id="A", service="travel", options=[option("a", "Ana"), option("a2", "Bo")]),
        dict(id="B", service="shopping", options=[option("b", "Kim")]),
    ], questions=[question("a2", "Bo"), question("b", "Kim")])


class DecisionCostTests(unittest.TestCase):
    def test_pivotal_question_can_be_worse_than_another_legal_question(self):
        board = two_jobs()
        frozen = deepcopy(board)
        self.assertEqual(solve(board, [], {}, [])["ask"], ["q_a2", "q_b"])
        for q in ("q_a2", "q_b"):
            self.assertEqual(violations(board, [], {}, [], dict(op="ask", id=q)), [])
        # A can always use a. Knowing b alone permits a common optimal plan.
        self.assertEqual(conversation_cost(board, [], {}, []), dict(
            worst=1, expected=1.0, best=["q_b"],
            per_question={"q_a2": dict(worst=2, expected=2.0), "q_b": dict(worst=1, expected=1.0)}))
        self.assertEqual(board, frozen)
        for reply in (False, True):
            self.assertEqual(conversation_cost(board, [], {"q_b": reply}, []),
                             dict(worst=0, expected=0.0, best=[], per_question={}))
            result = conversation_cost(board, [], {"q_a2": reply}, [])
            self.assertEqual(result["best"], ["q_b"])
            self.assertEqual(set(result["per_question"]), {"q_b"})

    def test_previous_booking_turns_a_tie_into_a_necessary_question(self):
        board = two_jobs()
        result = conversation_cost(board, [], {}, ["a2"])
        self.assertEqual(result["best"], ["q_a2", "q_b"])
        self.assertEqual((result["worst"], result["expected"]), (2, 2.0))
        result = conversation_cost(board, [], {"q_b": False}, ["a2"])
        self.assertEqual(result["best"], ["q_a2"])

    def test_equal_worst_depth_is_broken_by_mean_over_all_reply_paths(self):
        # One candidate needs two yes replies and one needs only one.
        # Asking the second candidate first ends immediately on yes.
        board = two_jobs()
        board["jobs"] = board["jobs"][:1]
        board["questions"] = [question("a", "Ana", "x"), question("a", "Ana", "y"),
                              question("a2", "Bo", "z")]
        result = conversation_cost(board, [], {}, [])
        self.assertEqual(result["worst"], 3)
        self.assertEqual(result["expected"], 1.75)
        self.assertEqual(result["best"], ["z"])
        self.assertEqual(result["per_question"], {
            "x": dict(worst=3, expected=2.25), "y": dict(worst=3, expected=2.25),
            "z": dict(worst=3, expected=1.75)})

    def test_non_pivotal_first_question_is_costed_but_never_recommended(self):
        board = two_jobs()
        board["jobs"][0]["options"][1]["cost"] = 10
        self.assertEqual(solve(board, [], {}, [])["ask"], ["q_b"])
        result = conversation_cost(board, [], {}, [])
        self.assertEqual(result["per_question"]["q_a2"], dict(worst=2, expected=2.0))
        self.assertEqual(result["best"], ["q_b"])
        for answers in ({"q_b": 1}, {"unknown": True}):
            with self.assertRaises(ValueError):
                conversation_cost(board, [], answers, [])


def scripted_episode(mode):
    # Ask a denied member, a locally pivotal question, the essential question,
    # then an extra question after all uncertainty relevant to the score is gone.
    board = two_jobs()
    board["jobs"][0]["options"].extend([option("x", "Dee"), option("y", "Dee")])
    board["questions"].extend([question("x", "Dee"), question("y", "Dee")])
    order = ["q_x", "q_a2", "q_b", "q_y"]
    start = dict(sender="Dee", subject="Dee", scope="travel", allow=False, start=29, end=29)
    loads = {p: 0 for p in ("Ana", "Bo", "Kim", "Dee")}
    cycle = dict(board=board, plan=[], review=[], revised_budget=2, replies={q: True for q in order})
    world = dict(household="test", brief=[start], initial=loads, targets=dict.fromkeys(loads, 60),
                 cycles=[cycle])

    def scripted(obs):
        if obs["phase"] == "brief":
            action = dict(op="record")
        elif len(obs["answers"]) < len(order):
            action = dict(op="ask", id=order[len(obs["answers"])])
        else:
            action = dict(op="commit", options=["a", "b"], group=[])
        return dict(action=action, memory={})

    with patch("fcb.live.engine.generate", return_value=world):
        return simulate(scripted, seed=3, days=30, branch="base", policy_name="scripted", mode=mode)


class QuestionAuditTests(unittest.TestCase):
    def test_one_of_each_category_in_all_memory_modes(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                episode = scripted_episode(mode)
                self.assertEqual(episode["summary"]["questions"], 4)
                self.assertEqual(audit_turns(iter([episode])), dict(
                    questions=4, unnecessary=1, non_pivotal=1, suboptimal_pivotal=1, optimal=1))

    def test_real_episode_counts_match_environment_and_ignore_blocked_requests(self):
        def malformed(obs):
            return dict(action=dict(op="ask", id="unknown"), memory={})

        for policy in (joint, ask_first, malformed):
            episodes = [simulate(policy, seed=i, days=30, branch=b, policy_name=policy.__name__)
                        for i, b in enumerate(("base", "prior_veto", "decline"))]
            totals = audit_turns(iter(episodes))
            self.assertEqual(totals["questions"], sum(r["summary"]["questions"] for r in episodes))
            self.assertEqual(totals["questions"], sum(n for k, n in totals.items() if k != "questions"))
            for violation, category in (("unnecessary_question", "unnecessary"), ("wrong_question", "non_pivotal")):
                expected = sum(t["reply"] is not None and violation in t["violations"]
                               for r in episodes for t in r["trace"])
                self.assertEqual(totals[category], expected)
            if policy is malformed:
                self.assertEqual(totals["questions"], 0)

    def test_rejects_inconsistent_counts_or_mixed_modes(self):
        record = scripted_episode("stream")
        with self.assertRaises(ValueError):
            audit_turns([record, scripted_episode("history")])
        record["summary"]["questions"] -= 1
        with self.assertRaises(ValueError):
            audit_turns([record])


if __name__ == "__main__":
    unittest.main()
