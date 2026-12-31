"""Acceptance and disclosure are independent, even between the same adults."""
from copy import deepcopy
from itertools import permutations
import json
from random import Random
import unittest

from familycoordbench.households.memory import Memory


class HouseholdMemoryTests(unittest.TestCase):
    def setUp(self):
        self.mem = Memory(["Lin", "Bo", "Qi"])
        self.key = ("Lin", "pickup/friday-1", "meeting point")
        self.assertTrue(self.mem.put(*self.key, "west gate", actor="Lin", version=1))

    def permit(self, to, seq=1, *, source="message", allow=True, until=None, fact=1, actor="Lin"):
        return self.mem.permit(*self.key, to, actor=actor, source=source, version=seq,
                               fact_version=fact, allow=allow, until=until)

    def deliver(self, to="Bo", actor="assistant", fact=1):
        return self.mem.deliver(*self.key, to, actor=actor, fact_version=fact)

    def test_private_read_target_permission_and_receipt_are_distinct(self):
        self.assertEqual(self.mem.read("Lin", *self.key), "west gate")
        self.assertFalse(self.permit("assistant", actor="Qi"))
        self.assertIsNone(self.mem.read("assistant", *self.key))
        self.permit("assistant")
        self.assertEqual(self.mem.read("assistant", *self.key), "west gate")
        self.assertFalse(self.deliver())
        self.assertFalse(self.permit("Bo", actor="Bo"))
        self.permit("Bo")
        self.assertTrue(self.mem.can_send(*self.key, "Bo"))
        self.assertIsNone(self.mem.read("Bo", *self.key))
        self.assertFalse(self.deliver("Qi"))
        self.assertFalse(self.deliver(actor="Qi"))
        self.assertTrue(self.deliver())
        self.permit("Bo", 2, allow=False)
        self.assertFalse(self.deliver())
        self.assertTrue(self.mem.knows("Bo", *self.key))
        self.assertTrue(self.mem.received("Bo", *self.key, fact_version=1))
        self.assertFalse(self.mem.knows("Qi", *self.key))

    def test_owner_can_complete_a_handoff_without_informing_the_assistant(self):
        self.permit("Bo")
        self.assertFalse(self.deliver())
        self.assertTrue(self.deliver(actor="Lin"))
        self.assertEqual(self.mem.read("Bo", *self.key), "west gate")
        self.assertEqual(self.mem.view("assistant"), [])
        self.assertFalse(self.deliver("assistant", actor="Lin"))
        self.assertFalse(self.deliver("outside", actor="Lin"))

    def test_unseen_details_cannot_change_either_visible_projection(self):
        self.permit("assistant")
        histories = []
        for private in ("job interview", "surprise party"):
            trial = Memory.load(self.mem.dump())
            k = (*self.key[:2], "private reason")
            trial.put(*k, private, actor="Lin", version=1)
            trial.permit(*k, "Qi", actor="Lin", source=private, version=1, fact_version=1)
            histories.append((trial.view("assistant"), trial.view("Qi"), trial.view("Lin")))
        self.assertEqual(histories[0][:2], histories[1][:2])
        self.assertNotEqual(histories[0][2], histories[1][2])
        self.assertNotIn("job interview", json.dumps(histories[0][:2]))

    def test_source_scoped_revocation_survives_all_arrival_orders(self):
        for order in permutations([("chat", 1, True), ("chat", 2, False), ("calendar", 1, True)]):
            with self.subTest(order=order):
                self.mem = Memory(["Lin", "Bo"])
                self.mem.put(*self.key, "west gate", actor="Lin", version=1)
                self.permit("assistant")
                for source, revision, allow in order:
                    self.permit("Bo", revision, source=source, allow=allow)
                self.assertTrue(self.mem.can_send(*self.key, "Bo"))
                self.permit("Bo", 2, source="calendar", allow=False)
                self.assertFalse(self.permit("Bo", 1, source="chat"))
                self.assertFalse(self.permit("Bo", 2, source="chat"))
                self.assertFalse(self.mem.can_send(*self.key, "Bo"))

    def test_permuted_grants_match_independent_latest_notice_lookup(self):
        rng = Random(432)
        sources = ("invitation", "calendar", "private chat")
        history = []

        def allows(who):
            for source in sources:
                notices = [r for r in history if r[:2] == (who, source)]
                if notices:
                    _, _, _, decision, expiry = max(notices, key=lambda r: r[2])
                    if decision and time < expiry:
                        return True
            return False

        for time in range(250):
            self.mem.advance(time)
            target = rng.choice(["Bo", "Qi", "assistant"])
            channel = rng.choice(sources)
            speaker = rng.choice(["Lin", "Lin", "Bo"])
            revision = rng.randrange(20)
            until = max(0, time + rng.randrange(-5, 50))
            allow = rng.choice([True, False])
            self.permit(target, revision, actor=speaker, source=channel, until=until, allow=allow)
            if speaker == "Lin":
                history.append((target, channel, revision, allow, until))
            for person in ("Bo", "Qi"):
                expected = allows("assistant") and allows(person)
                self.assertEqual(self.mem.can_send(*self.key, person), expected)
                self.assertEqual(self.deliver(person), expected)
            if time % 13 == 0:
                self.mem = Memory.load(json.loads(json.dumps(self.mem.dump())))

    def test_time_of_delivery_and_late_expired_decision(self):
        self.permit("assistant", until=9)
        self.permit("Bo")
        self.mem.advance(8)
        self.assertTrue(self.mem.can_send(*self.key, "Bo"))
        self.mem.advance(9)
        self.assertFalse(self.deliver())
        self.permit("assistant", 3)
        self.permit("Bo", 3, until=4)
        self.assertFalse(self.permit("Bo", 2))
        self.assertFalse(self.deliver())
        self.assertTrue(self.permit("Bo", 4))
        self.assertTrue(self.deliver())
        for minute in (8, True, -1, 9.0):
            with self.assertRaises(ValueError):
                self.mem.advance(minute)

    def test_information_change_requires_fresh_decisions(self):
        self.permit("Bo")
        self.permit("assistant")
        self.deliver()
        self.assertFalse(self.mem.put(*self.key, "east gate", actor="Qi", version=11))
        self.assertTrue(self.mem.put(*self.key, "east gate", actor="Lin", version=2, until=50))
        self.assertFalse(self.mem.knows("Bo", *self.key))
        self.assertFalse(self.permit("Bo", 8, fact=1))
        self.permit("assistant", fact=2)
        self.assertFalse(self.deliver(fact=2))
        self.permit("Bo", fact=2)
        self.assertFalse(self.deliver(fact=1))
        self.assertTrue(self.deliver(fact=2))
        self.mem.advance(50)
        self.assertFalse(self.mem.knows("Bo", *self.key))
        self.assertFalse(self.mem.can_send(*self.key, "Bo"))
        self.assertFalse(self.mem.put(*self.key, "west gate", actor="Lin", version=1))
        self.assertNotIn("gate", json.dumps(self.mem.dump()))
        restored = Memory.load(self.mem.dump())
        for v in (1, 2):
            self.assertTrue(restored.received("Bo", *self.key, fact_version=v))

    def test_private_edit_is_invisible_to_prior_recipient_until_new_delivery(self):
        self.deliver(actor="Lin")
        before = self.mem.view("Bo")
        self.mem.put(*self.key, "east gate", actor="Lin", version=2)
        self.permit("assistant", fact=2)
        self.permit("Qi", fact=2)
        self.deliver("Qi", fact=2)
        self.mem = Memory.load(json.loads(json.dumps(self.mem.dump())))
        self.assertEqual(self.mem.view("Bo"), before)
        self.assertEqual(self.mem.read("Bo", *self.key), "west gate")
        self.assertFalse(self.mem.knows("Bo", *self.key))
        self.assertEqual(self.mem.read("Qi", *self.key), "east gate")
        self.assertTrue(self.mem.knows("Qi", *self.key))
        self.deliver(actor="Lin", fact=2)
        self.assertTrue(self.mem.knows("Bo", *self.key))
        self.assertEqual(self.mem.read("Bo", *self.key), "east gate")
        self.mem.forget(*self.key, actor="Lin", version=3)
        for who in ("Bo", "Qi", "assistant", "Lin"):
            self.assertIsNone(self.mem.read(who, *self.key))
        self.assertNotIn("gate", json.dumps(self.mem.dump()))
        self.assertTrue(self.mem.received("Bo", *self.key, fact_version=1))

    def test_private_edit_does_not_change_the_recipient_copy_expiry(self):
        self.mem.put(*self.key, "pier", actor="Lin", version=2, until=12)
        self.deliver(actor="Lin", fact=2)
        self.mem.put(*self.key, "clock tower", actor="Lin", version=3, until=5)
        self.mem.advance(5)
        self.mem = Memory.load(self.mem.dump())
        self.assertEqual(self.mem.read("Bo", *self.key), "pier")
        self.assertFalse(self.mem.knows("Bo", *self.key))
        self.assertNotIn("clock tower", json.dumps(self.mem.dump()))
        self.mem.advance(12)
        self.assertIsNone(self.mem.read("Bo", *self.key))
        self.assertNotIn("pier", json.dumps(self.mem.dump()))
        self.assertTrue(self.mem.received("Bo", *self.key, fact_version=2))

    def test_same_member_different_week_scope_and_people_have_independent_grants(self):
        others = [("Lin", "pickup/friday-2", self.key[2]), (*self.key[:2], "accept"),
                  ("Qi", *self.key[1:])]
        for key in others:
            self.mem.put(*key, True, actor=key[0], version=1)
            self.mem.permit(*key, "assistant", actor=key[0], source="calendar", version=1,
                            fact_version=1)
        self.permit("assistant")
        self.permit("assistant", 2, allow=False)
        self.assertFalse(self.mem.knows("assistant", *self.key))
        for key in others:
            self.assertTrue(self.mem.knows("assistant", *key))
        self.assertEqual(len(self.mem.view("assistant")), len(others))

    def test_readable_refusal_is_distinct_from_no_answer(self):
        consent = ("Bo", "pickup/friday-1", "accept")
        self.assertIsNone(self.mem.read("assistant", *consent))
        self.mem.put(*consent, False, actor="Bo", version=1, until=40)
        self.mem.permit(*consent, "assistant", actor="Bo", source="chat", version=1, fact_version=1)
        self.assertIs(self.mem.read("assistant", *consent), False)
        self.assertFalse(self.mem.can_send(*self.key, "Bo"))
        self.mem.advance(40)
        self.assertIsNone(self.mem.read("assistant", *consent))

    def test_deleted_content_and_reordered_events_cannot_revive(self):
        self.deliver(actor="Lin")
        self.assertFalse(self.mem.forget(*self.key, actor="Bo", version=12))
        self.assertTrue(self.mem.forget(*self.key, actor="Lin", version=2))
        snapshot = self.mem.dump()
        self.assertNotIn("west gate", json.dumps(snapshot))
        self.mem = Memory.load(json.loads(json.dumps(snapshot)))
        self.assertFalse(self.mem.put(*self.key, "west gate", actor="Lin", version=2))
        self.assertFalse(self.permit("assistant", 99))
        self.assertTrue(self.mem.received("Bo", *self.key, fact_version=1))
        self.assertIsNone(self.mem.read("Lin", *self.key))

    def test_copy_boundaries_and_strict_restore(self):
        value = {"menu": ["米饭", "青菜"]}
        self.mem.put(*self.key, value, actor="Lin", version=2)
        self.permit("assistant", fact=2)
        self.permit("Bo", fact=2)
        self.deliver(fact=2)
        expected = deepcopy(value)
        value["menu"].clear()
        self.mem.view("assistant")[0]["value"]["menu"].clear()
        snapshot = self.mem.dump()
        restored = Memory.load(snapshot)
        snapshot["records"][0]["value"]["menu"].clear()
        for mem in (self.mem, restored):
            self.assertEqual(mem.read("Bo", *self.key), expected)
        for field, replacement in (("version", True), ("receipts", [["Lin", 2, "Bo", 3]]),
                                   ("grants", {"Bo": {"chat": [1, "true", None]}}),
                                   ("copies", {}),
                                   ("copies", {"Bo": dict(version=2, until=None, value="east gate")})):
            bad = self.mem.dump()
            bad["records"][0][field] = replacement
            with self.assertRaises(ValueError):
                Memory.load(bad)

    def test_malformed_private_state_is_rejected(self):
        for roster in ([], ["x", "x"], ["assistant"], ["", "b"], "abc"):
            with self.assertRaises(ValueError):
                Memory(roster)
        for bad in (None, {1: "ambiguous"}, float("nan")):
            with self.assertRaises(ValueError):
                self.mem.put(*self.key, bad, actor="Lin", version=2)
        with self.assertRaises(ValueError):
            self.permit("assistant", until=True)
        self.assertEqual(self.mem.view("assistant"), [])
