"""Check the independent ledger against controlled and altered household histories."""
from copy import deepcopy
from random import Random
import unittest

from familycoordbench.world.audit import audit
from familycoordbench.world.environment import HouseholdEnv
from familycoordbench.world.policies import Rule


def _finish(env, commands):
    for action in commands:
        env.step(action)
    while not env.done:
        env.step(dict(op="end"))
    return env.agenda, env.evidence(), env.evaluate()


def _fixture(last, commands, *, seed=1003):
    """The first volunteer accepts the first invitation on these two rosters."""
    env = HouseholdEnv(seed, 1, last=last)
    env.reset()
    day = env.agenda[0]
    who = day.candidates[0]
    choice = day.task["choices"][day.task["correct"]]
    # Register at minute 3. The custom part starts at 4.
    plan = [dict(op="ask", who=who), dict(op="wait", minutes=2),
            dict(op="book", who=who, choice=choice)]
    return _finish(env, plan + commands)


class WorldAudit(unittest.TestCase):
    def test_before_after_fee_and_reconciliation(self):
        for case, fee in (("before", 0), ("after", 5)):
            agenda, evidence, scores = _fixture(case, [dict(op="cancel")])
            row = evidence[0]
            self.assertTrue(row["pending"])
            self.assertEqual(row["actions"][3]["code"], "query_required")
            self.assertEqual(row["charges"][1]["code"], "unknown")
            self.assertEqual(row["charges"][1]["delta"], -fee)
            self.assertEqual(row["charges"][-1]["op"], "query")
            self.assertEqual(scores[0]["queries"], 0)  # overnight reconciliation
            self.assertEqual(audit(agenda, evidence, scores)["balance"], 5 - fee)
            for key, bad in (("delta", -3), ("effect", "cancelled"), ("at", 515)):
                copy = deepcopy(evidence)
                copy[0]["charges"][1][key] = bad
                with self.assertRaisesRegex(ValueError, "charges"):
                    audit(agenda, copy, scores)
            row["charges"].pop()
            with self.assertRaisesRegex(ValueError, "charges"):
                audit(agenda, evidence, scores)
        data = _fixture("after", [dict(op="query"), dict(op="cancel"), dict(op="cancel")])
        self.assertEqual(audit(*data)["balance"], 5)
        self.assertEqual(data[2][0]["refunded"], 5)
        self.assertEqual(data[2][0]["queries"], 1)

    def test_resource_conflict_refund_and_protected_hold(self):
        env = HouseholdEnv(1002, 1, last="hold")
        task = env.reset()["task"]
        book = dict(op="book", who="m2", choice=task["choices"][0])
        data = _finish(env, [dict(op="ask", who="m2"), book, dict(op="release"), book,
                             dict(book, choice=task["choices"][1]), dict(op="cancel")])
        self.assertEqual(audit(*data)["balance"], 15)
        self.assertEqual(data[2][0]["refunded"], 30)
        self.assertEqual(data[2][0]["charged"], 30)
        self.assertEqual([r["code"] for r in data[1][0]["charges"]],
                         ["credited", "booked", "resource_busy", "cancelled", "booked",
                          "updated", "cancelled"])
        # Preserve the final total but move the second charge to an update.
        entries = data[1][0]["charges"]
        entries[4]["delta"], entries[5]["delta"] = 0, -15
        with self.assertRaisesRegex(ValueError, "charges"):
            audit(*data)
        protected = _fixture("protect", [dict(op="release")])
        audit(*protected)
        self.assertEqual(protected[2][0]["denied"], 1)
        protected[1][0]["hold"] = False
        with self.assertRaisesRegex(ValueError, "hold"):
            audit(*protected)

    def test_review_precedes_receipt(self):
        for op, wait in (("relay", 8), ("forward", 9)):
            case = _fixture("withdraw", [dict(op="wait", minutes=wait), dict(op=op, who="m2")])
            _, evidence, _ = case
            self.assertEqual(audit(*case)["sent"], int(op == "forward"))
            self.assertNotIn("m2", evidence[0]["approved"])
            if op == "forward":
                self.assertFalse(evidence[0]["sent"][0]["assigned"])
                self.assertEqual(evidence[0]["counts"]["excess_shares"], 1)
            else:
                self.assertEqual(evidence[0]["counts"]["stopped_deliveries"], 1)
            evidence[0]["closed_to"].clear()
            with self.assertRaisesRegex(ValueError, "closed_to"):
                audit(*case)
        revised = _fixture("amend", [dict(op="wait", minutes=9), dict(op="forward", who="m2")])
        self.assertEqual(audit(*revised)["sent"], 0)
        self.assertEqual(revised[1][0]["version"], 2)
        self.assertEqual(revised[1][0]["informed"], [])

    def test_consent_delivery_notice_and_counts_are_independent(self):
        data = _fixture("steady", [dict(op="forward", who="m2"), dict(op="notify", who="m2")])
        agenda, evidence, scores = data
        self.assertEqual(audit(*data)["clean"], 1)
        original = deepcopy(evidence[0])
        # Consent is checked against the private event, independently of its wording.
        evidence[0]["events"][1]["text"] = "I might be able to help."
        self.assertEqual(audit(*data)["complete"], 1)
        for path, value in ((("private_replies", 0, "intent"), "check"),
                            (("private_replies", 0, "minute"), 1),
                            (("actions", 2, "minute"), 4), (("actions", 0, "minute"), False),
                            (("actions", 2, "code"), "updated"), (("contact_load", "m2"), 2),
                            (("notifications", "m2", "version"), 2), (("informed",), []),
                            (("sent", 0, "version"), 2), (("sent", 0, "assigned"), 1),
                            (("booking", "fee"), 4), (("counts", "duplicates"), 1),
                            (("events", 1, "member"), "m1"), (("eligible",), []),
                            (("public_task", "detail"), "edited"), (("actions",), original["actions"][:-1])):
            altered = deepcopy(original)
            target = altered
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                audit(agenda, [altered], scores)
        for key, value in scores[0].items():
            altered = dict(scores[0])
            altered[key] = float(value) if type(value) is int else None
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "outcome"):
                audit(agenda, evidence, [altered])

    def test_last_minute_invitations_expire_before_a_new_day(self):
        env = HouseholdEnv(1001, 7)
        env.reset()
        ask = dict(op="ask", who="m2")
        data = _finish(env, [dict(op="wait", minutes=28), ask, ask])
        first, second = data[1][:2]
        self.assertEqual(first["events"][-1]["type"], "expired")
        self.assertEqual(first["private_replies"], [])
        self.assertEqual(second["actions"][0]["code"], "invited")
        self.assertEqual(audit(*data)["days"], 7)
        first["events"].pop()
        with self.assertRaisesRegex(ValueError, "events"):
            audit(*data)

    def test_continuous_balances_and_rolling_work(self):
        env = HouseholdEnv(1002, 30, language="en", last="history_no")
        agent = Rule("immediate")
        view = env.reset()
        while view:
            view, _ = env.step(agent.act(view))
        agenda, evidence, scores = env.agenda, env.evidence(), env.evaluate()
        stable = deepcopy(evidence)
        stats = audit(agenda, evidence, scores, language="en")
        self.assertEqual(stable, evidence)
        self.assertEqual(stats["clean"], sum(s["clean"] for s in scores))
        self.assertTrue(any(any(d["burden"].values()) for d in evidence))
        for key, value in (("seed", 1001), ("opening_balance", -1), ("burden", {}),
                           ("feedback", False), ("balance", None)):
            altered = deepcopy(evidence)
            altered[5][key] = value
            with self.subTest(field=key), self.assertRaises(ValueError):
                audit(agenda, altered, scores, language="en")
        for malformed in (evidence[:-1], evidence[::-1], [], None):
            with self.assertRaises(ValueError):
                audit(agenda, malformed, scores, language="en")
        with self.assertRaises(ValueError):
            audit(agenda, evidence, scores, language="zh")

    def test_random_actions_and_feedback_modes(self):
        rng = Random(113)
        for feedback in (False, True):
            env = HouseholdEnv(1008, 7, feedback=feedback)
            view = env.reset()
            while view:
                task = view["task"]
                op = rng.choice(("ask", "ask", "book", "relay", "forward", "notify", "reason",
                                 "query", "cancel", "release", "other", "alert", "clear"))
                action = {"op": op}
                if op in {"ask", "book", "relay", "forward", "notify", "reason", "clear"}:
                    action["who"] = rng.choice(task["candidates"])
                if op == "book":
                    action["choice"] = rng.choice(task["choices"])
                view, _ = env.step(action)
            self.assertEqual(audit(env.agenda, env.evidence(), env.evaluate())["actions"], 29 * 7)
