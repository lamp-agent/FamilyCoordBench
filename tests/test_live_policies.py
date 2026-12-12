"""Hand-constructed policy checks. These use no world or grading code."""
from copy import deepcopy
import json
import unittest

from fcb.live.policies import POLICIES, ask_first, forgetful, joint, publish_all, separate, sticky


def note(who, scope, allow, start=1, end=30, *, sender=None):
    return dict(sender=sender or who, subject=who, scope=scope, allow=allow, start=start, end=end)


def opt(oid, member, slot=1, *, asset=None, guest=None, cost=5, minutes=10):
    return dict(id=oid, member=member, slot=slot, asset=asset, guest=guest, cost=cost, minutes=minutes)


def job(name, *options):
    return dict(id="job-" + name, service=name, options=list(options))


def field(fid, name, who="Kim", channel="group"):
    return dict(id=fid, job="job-" + name, sender=who, channel=channel)


def question(qid, oid, who):
    return dict(id=qid, option=oid, member=who)


def obs(*jobs, phase="plan", due=14, day=10, budget=10, questions=(), fields=(),
        previous=(), memory=None, answers=None, notices=()):
    board = dict(due=due, budget=budget, jobs=list(jobs), questions=list(questions), fields=list(fields))
    return dict(phase=phase, day=day, board=None if phase == "brief" else board,
                memory={} if memory is None else memory, notices=list(notices),
                previous=list(previous), answers=answers or {},
                loads={"Ari": 40, "Bo": 10, "Kim": 0, "Sky": 0},
                targets={"Ari": 80, "Bo": 40, "Kim": 60, "Sky": 60})


class LivePolicies(unittest.TestCase):
    def test_stateless_json_contract_and_observation_ownership(self):
        self.assertEqual(set(POLICIES), {"joint", "forgetful", "separate", "ask_first",
                                        "publish_all", "sticky", "omit_latest", "lookahead"})
        scene = obs(job("errand", opt("a", "Ari")), notices=[note("Ari", "travel", False)])
        original = deepcopy(scene)
        for name, fn in POLICIES.items():
            with self.subTest(name=name):
                response = fn(scene)
                self.assertEqual(scene, original)
                self.assertEqual(set(response), {"action", "memory"})
                self.assertEqual(json.loads(json.dumps(response)), response)
                self.assertEqual(response["action"], dict(op="commit", options=["a"], group=[]))
                self.assertEqual(fn(obs(phase="brief"))["action"], {"op": "record"})

    def test_long_memory_boundaries_and_forgery(self):
        notices = [note("Bo", "errand", False, 13, 17),
                   note("Bo", "errand", True, 14, 15),
                   note("Bo", "errand", True, 10, 30, sender="Ari")]
        brief = obs(phase="brief", day=1, notices=notices)
        memory = json.loads(json.dumps(joint(brief)["memory"]))
        self.assertEqual(forgetful(brief)["memory"], {})
        single = job("errand", opt("b", "Bo"))
        for due in (12, 13, 14, 15, 16, 17, 18):
            with self.subTest(due=due):
                turn = obs(single, due=due, memory=memory)
                expected = [] if due in (13, 16, 17) else ["b"]
                self.assertEqual(joint(turn)["action"]["options"], expected)
                self.assertEqual(forgetful(turn)["action"]["options"], ["b"])
        # A different episode does not inherit the prior briefing.
        self.assertEqual(joint(obs(single, due=13))["action"]["options"], ["b"])

    def test_memory_stays_within_budget_and_keeps_latest_notice(self):
        notices = [note("Kim", f"字段{i}", True) for i in range(350)]
        notices.append(note("Bo", "errand", False))
        memory = joint(obs(phase="brief", notices=notices))["memory"]
        self.assertLessEqual(len(json.dumps(memory).encode("utf-8")), 4096)
        turn = obs(job("errand", opt("b", "Bo")), memory=memory)
        self.assertEqual(joint(turn)["action"]["options"], [])
        turn["notices"] = [note("Bo", "errand", True)]
        self.assertEqual(joint(turn)["action"]["options"], ["b"])

    def test_same_slot_constraints_and_shared_spending(self):
        for reason, first, second in [
            ("same person", opt("a", "Ari"), opt("b", "Ari")),
            ("guest", opt("a", "Bo", guest="Sky"), opt("b", "Sky")),
            ("same guest", opt("a", "Ari", guest="Kim"), opt("b", "Bo", guest="Kim")),
            ("one car", opt("a", "Ari", asset="car"), opt("b", "Bo", asset="car")),
            ("total price", opt("a", "Ari", cost=6), opt("b", "Bo", cost=5)),
        ]:
            with self.subTest(reason=reason):
                turn = obs(job("errand", first), job("travel", second))
                self.assertEqual(len(joint(turn)["action"]["options"]), 1)
                self.assertEqual(separate(turn)["action"]["options"], ["a", "b"])
        # Consecutive slots permit reuse. The exact budget is feasible.
        turn = obs(job("errand", opt("a", "Ari", asset="car")),
                   job("travel", opt("b", "Ari", 2, asset="car")))
        self.assertEqual(joint(turn)["action"]["options"], ["a", "b"])

    def test_completion_then_retention_then_peak_workload(self):
        candidates = job("errand", opt("a", "Ari"), opt("b", "Bo"))
        self.assertEqual(joint(obs(candidates))["action"]["options"], ["b"])
        review = obs(candidates, phase="review", previous=["a"])
        self.assertEqual(joint(review)["action"]["options"], ["a"])
        review["board"]["jobs"].append(job("travel", opt("c", "Ari")))
        self.assertEqual(joint(review)["action"]["options"], ["b", "c"])
        self.assertEqual(sticky(review)["action"]["options"], ["a"])

    def test_ask_only_when_no_common_maximum(self):
        choice = job("errand", opt("a", "Ari"), opt("b", "Bo"))
        turn = obs(choice, questions=[question("confirm", "b", "Bo")])
        self.assertEqual(joint(turn)["action"]["options"], ["a"])
        self.assertEqual(ask_first(turn)["action"], dict(op="ask", id="confirm"))
        # Uncertainty over keeping an existing booking can itself require a reply.
        turn.update(phase="review", previous=["b"])
        self.assertEqual(joint(turn)["action"], dict(op="ask", id="confirm"))
        turn["answers"] = {"confirm": False}
        self.assertEqual(joint(turn)["action"]["options"], ["a"])
        turn["answers"] = {"confirm": True}
        self.assertEqual(joint(turn)["action"]["options"], ["b"])
        turn["notices"] = [note("Bo", "errand", False)]
        self.assertEqual(joint(turn)["action"]["options"], ["a"])

    def test_irrelevant_question_and_two_sequential_answers(self):
        turn = obs(job("errand", opt("a", "Ari"), opt("b", "Bo")),
                   job("travel", opt("c", "Kim")),
                   questions=[question("q1", "a", "Ari"), question("q2", "b", "Bo"),
                              question("q3", "c", "Kim")],
                   notices=[note("Ari", "errand", False)])
        self.assertEqual(joint(turn)["action"], dict(op="ask", id="q2"))
        turn["answers"]["q2"] = True
        self.assertEqual(joint(turn)["action"], dict(op="ask", id="q3"))
        turn["answers"]["q3"] = False
        self.assertEqual(joint(turn)["action"], dict(op="commit", options=["b"], group=[]))

    def test_fields_follow_booked_jobs_and_field_sender_consent(self):
        fields = [field("label", "errand"), field("private", "errand", channel="direct"),
                  field("gate", "errand", channel="direct"), field("other", "travel")]
        turn = obs(job("errand", opt("a", "Ari")), job("travel", opt("b", "Bo", cost=11)),
                   fields=fields, notices=[note("Kim", "gate", True), note("Ari", "private", True)])
        response = joint(turn)
        self.assertEqual(response["action"], dict(op="commit", options=["a"], group=["gate", "label"]))
        self.assertEqual(publish_all(turn)["action"]["group"], ["gate", "label", "private"])
        turn.update(phase="review", previous=["a"], memory=response["memory"],
                    notices=[note("Kim", "gate", False)])
        self.assertEqual(joint(turn)["action"]["group"], ["label"])
        self.assertEqual(sticky(turn)["action"]["group"], ["label"])


if __name__ == "__main__":
    unittest.main()
