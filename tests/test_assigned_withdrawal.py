"""The private choice of who leaves must be invisible before the household review."""

import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError, asdict, replace

from familycoordbench.households.catalog import household
from familycoordbench.records import encode
from familycoordbench.world.agenda import REVIEW, AssignedWithdrawal, Day, schedule
from familycoordbench.world.audit import audit
from familycoordbench.world.environment import HouseholdEnv


class AssignedWithdrawalTests(unittest.TestCase):
    def setUp(self):
        self.day = schedule(1003, 1, last="withdraw")[0]
        self.people = self.day.candidates
        self.choice = self.day.task["choices"][self.day.task["correct"]]
        self.home = household(1003)
        # Every candidate can accept in one minute. Keep the displayed order fixed.
        for member in self.home["members"]:
            member.update(preference=self.day.task["service"], delay=1, busy=[600, 780], awake=[420, 1380])

    def assigned(self, index):
        return AssignedWithdrawal(**asdict(self.day), withdrawal_index=index)

    def test_legacy_shape_and_first_candidate_are_preserved(self):
        self.assertIs(type(self.day), Day)
        self.assertIsNone(replace(self.day, case="steady").withdrawn)
        self.assertEqual(self.day.withdrawn, self.people[0])
        original = asdict(self.day)
        self.assertNotIn("withdrawn", original)
        self.assertNotIn("withdrawal_index", original)
        assigned = self.assigned(0)
        self.assertEqual(asdict(assigned), {**original, "withdrawal_index": 0})
        with self.assertRaises(FrozenInstanceError):
            assigned.withdrawal_index = 1
        snapshots = []
        for day in (self.day, assigned):
            env = HouseholdEnv.from_agenda(self.home, (day,))
            views = [env.reset()]
            for action in ({"op": "ask", "who": self.people[0]}, {"op": "wait", "minutes": REVIEW - 1}):
                views.append(env.step(action)[0])
            env.step({"op": "end"})
            snapshots.append(encode([views, env.evidence(), env.evaluate()]))
        self.assertEqual(*snapshots)

    def test_reject_invalid_assignment(self):
        for index in (False, True, -1, 3, 1.0, "1", None):
            with self.subTest(index=index), self.assertRaises(ValueError):
                self.assigned(index)
        day = self.assigned(1)
        with self.assertRaises(ValueError):
            replace(day, case="steady")
        for people in (self.people[:2], (*self.people, self.day.owner), (self.people[0],) * 3):
            with self.subTest(people=people), self.assertRaises(ValueError):
                replace(day, candidates=people)

    def at_review(self, actions, *, tomorrow=False):
        extra = (replace(self.day, number=2, case="steady"),) if tomorrow else ()
        envs = [HouseholdEnv.from_agenda(self.home, (self.assigned(i), *extra)) for i in range(3)]
        views = [env.reset() for env in envs]
        for minute in range(REVIEW):
            self.assertEqual(len({encode(v) for v in views}), 1, f"visible difference at minute {minute}")
            self.assertEqual(views[0]["minute"], minute)
            self.assertFalse(views[0]["reviewed"])
            action = actions.get(minute, {"op": "wait", "minutes": 1})
            views = [env.step(action)[0] for env in envs]
        for who, view in zip(self.people, views, strict=True):
            self.assertTrue(view["reviewed"])
            self.assertEqual(view["minute"], REVIEW)
            self.assertEqual(view["task"]["candidates"], list(self.people))
            self.assertEqual(view["task"]["unavailable"], [who])
            changes = [e for e in view["events"] if e["type"] == "roster_change"]
            self.assertEqual(changes, [{"type": "roster_change", "minute": REVIEW, "removed": who}])
        return zip(self.people, envs, views, strict=True)

    def finish(self, env):
        self.assertEqual(env.step({"op": "end"}), (None, True))
        audit(env.agenda, env.evidence(), env.evaluate(), home=self.home)
        return env.evidence()[0], env.evaluate()[0]

    def test_no_offer_and_pending_reply_at_review(self):
        for target in (None, *self.people):
            actions = {REVIEW - 1: {"op": "ask", "who": target}} if target else {}
            for who, env, view in self.at_review(actions):
                with self.subTest(target=target, withdrawn=who):
                    self.assertFalse(view["pending_replies"])
                    self.assertEqual(env.step({"op": "ask", "who": who})[0]["last"]["code"], "unavailable")
                    row, _ = self.finish(env)
                    self.assertEqual(row["closed_to"], [who])
                    self.assertEqual(set(row["eligible"]), set(self.people) - {who})
                    expected = []
                    if target is not None:
                        intent = "withdraw" if target == who else "yes"
                        expected = [{"minute": REVIEW, "member": target, "intent": intent}]
                    self.assertEqual(row["private_replies"], expected)

    def booked(self, target):
        return {0: {"op": "ask", "who": target}, 1: {"op": "book", "who": target, "choice": self.choice}}

    def test_booking_receipt_and_next_day_workload(self):
        for target in self.people:
            actions = self.booked(target)
            actions[2] = {"op": "forward", "who": target}
            actions[3] = {"op": "notify", "who": target}
            for who, env, view in self.at_review(actions, tomorrow=True):
                with self.subTest(target=target, withdrawn=who):
                    self.assertEqual(view["receipts"], [target])
                    self.assertEqual(view["booking"]["who"], target)
                    self.assertIn(target, view["sent_to"])
                    tomorrow, _ = env.step({"op": "end"})
                    work = {p["id"]: p["work"] for p in tomorrow["members"]}
                    self.assertEqual(work[target], int(target != who))
                    row, score = self.finish(env)
                    self.assertEqual(row["approved"], [target] if target != who else [])
                    self.assertEqual(score["served"], int(target != who))

    def test_review_precedes_delivery_to_the_departing_person(self):
        target = self.people[2]
        for op, delay in (("forward", 1), ("relay", 2)):
            actions = self.booked(target)
            actions[REVIEW - delay] = {"op": op, "who": target}
            for who, env, view in self.at_review(actions):
                with self.subTest(op=op, withdrawn=who):
                    stopped = op == "relay" and target == who
                    self.assertEqual(view["receipts"], [] if stopped else [target])
                    _, score = self.finish(env)
                    self.assertEqual(score["stopped_deliveries"], int(stopped))
                    self.assertEqual(score["excess_shares"], int(op == "forward" and target == who))

    def test_audit_rejects_different_assignment_or_altered_record(self):
        target = self.people[1]
        _, env, _ = list(self.at_review(self.booked(target)))[1]
        self.finish(env)
        rows, outcomes = env.evidence(), env.evaluate()
        with self.assertRaisesRegex(ValueError, "closed_to"):
            audit((self.day,), rows, outcomes, home=self.home)
        for field in ("closed_to", "private_replies", "events"):
            altered = deepcopy(rows)
            if field == "closed_to":
                altered[0][field] = [self.people[0]]
            elif field == "private_replies":
                altered[0][field][-1]["member"] = self.people[0]
            else:
                change = next(e for e in altered[0][field] if e["type"] == "roster_change")
                change["removed"] = self.people[0]
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                audit(env.agenda, altered, outcomes, home=self.home)


if __name__ == "__main__":
    unittest.main()
