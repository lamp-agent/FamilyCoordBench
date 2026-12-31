"""Service effects, lost replies and independent ledger checks."""
from copy import deepcopy
from itertools import combinations
import json
from random import Random
import unittest

from familycoordbench.households.catalog import templates
from familycoordbench.households.services import ServiceDesk


MEMBERS = ("m0", "m1", "m2", "m3")
CARDS = {t["id"]: t for t in templates()}
SAMPLE = CARDS["instrument"]
REQUEST = dict(op="book", who="m0", choice=SAMPLE["choices"][0])


class HouseholdServices(unittest.TestCase):
    def test_reassign_and_correct_without_new_charge_or_double_refund(self):
        fee = SAMPLE["fee"]
        desk = ServiceDesk(MEMBERS, fee)
        desk.define("lesson", SAMPLE, 120, 155)
        desk.define("next", SAMPLE, 180, 210)
        changed = dict(REQUEST, choice=SAMPLE["choices"][1])

        def apply(key, action, code, balance):
            reply = desk.act(30, key, action)
            self.assertEqual(reply["code"], code)
            self.assertEqual(desk.balance, balance)
            self.assertEqual(reply["booking"], desk.booking(key))

        apply("lesson", REQUEST, "booked", 0)
        apply("lesson", REQUEST, "unchanged", 0)
        apply("lesson", changed, "updated", 0)
        apply("lesson", dict(changed, who="m1"), "updated", 0)
        self.assertEqual(desk.booking("lesson")["who"], "m1")
        apply("next", REQUEST, "budget", 0)
        apply("lesson", dict(op="cancel"), "cancelled", fee)
        apply("lesson", dict(op="cancel"), "absent", fee)
        apply("next", REQUEST, "booked", 0)
        self.assertEqual([r["delta"] for r in desk.journal], [-fee, 0, 0, 0, 0, fee, 0, -fee])

    def test_across_homes_and_back_to_back_calendar_slots(self):
        desk = ServiceDesk(MEMBERS, 200)
        other = ServiceDesk(MEMBERS, 200)
        for d in (desk, other):
            d.define("first", SAMPLE, 100, 150)
        desk.define("next", SAMPLE, 150, 190)
        desk.define("clash", SAMPLE, 149, 159)
        desk.define("a", dict(SAMPLE, resource="none"), 120, 140)
        desk.define("b", dict(SAMPLE, resource="none"), 121, 139)
        self.assertEqual(desk.act(1, "next", REQUEST)["code"], "booked")
        self.assertEqual(desk.act(1, "first", REQUEST)["code"], "booked")
        self.assertEqual(desk.act(1, "clash", REQUEST)["code"], "member_busy")
        self.assertEqual(desk.act(2, "clash", dict(REQUEST, who="m2"))["code"], "resource_busy")
        self.assertEqual(desk.act(2, "a", REQUEST)["code"], "member_busy")
        self.assertEqual(desk.act(2, "a", dict(REQUEST, who="m1"))["code"], "booked")
        self.assertEqual(desk.act(2, "b", dict(REQUEST, who="m2"))["code"], "booked")
        original = desk.view()
        self.assertEqual(desk.act(2, "b", dict(REQUEST, who="m1"))["code"], "member_busy")
        self.assertEqual(original, desk.view())
        self.assertEqual([r["task_id"] for r in desk.view(since=139)["calendar"]], ["first", "a", "next"])
        self.assertEqual([r["task_id"] for r in desk.view(since=150)["calendar"]], ["next"])
        self.assertEqual(other.view(), dict(balance=200, calendar=[], pending=None))

    def test_clock_at_start_is_irreversible_even_with_reassignment(self):
        desk = ServiceDesk(MEMBERS, 50)
        desk.define("t", SAMPLE, 72, 77)
        original = desk.act(71, "t", REQUEST)["booking"]
        for action in (dict(op="cancel"), dict(REQUEST, who="m3"), REQUEST):
            self.assertEqual(desk.act(72, "t", action), dict(ok=False, code="started", booking=None))
        self.assertEqual(desk.act(1420, "t", dict(op="query"))["booking"], original)
        self.assertEqual(desk.balance, 50 - SAMPLE["fee"])
        for time in (71, -1, 1420.0, True):
            with self.assertRaises(ValueError):
                desk.act(time, "t", REQUEST)
        with self.assertRaises(ValueError):
            desk.credit(1419, 5)

    def test_distinct_lost_reply_paths_are_indistinguishable_until_query(self):
        before, after = (ServiceDesk(MEMBERS, SAMPLE["fee"], fault=f) for f in ("before", "after"))
        prefix = []
        for desk in (before, after):
            desk.define("stalled", SAMPLE, 20, 25)
            desk.define("other", SAMPLE, 22, 30)
            desk.define("third", SAMPLE, 30, 40)
            events = [desk.act(0, "stalled", REQUEST)]
            self.assertEqual(events[0], dict(ok=False, code="unknown", booking=None))
            desk.credit(1, 10)
            events.append(desk.act(1, "other", dict(op="query")))
            for key in ("stalled", "other", "third"):
                events.append(desk.act(2, key, REQUEST))
                self.assertEqual(events[-1]["code"], "query_required")
            events.append(desk.act(3, "stalled", {"op": "query", "extra": 0}))
            self.assertEqual(desk.view()["pending"], "stalled")
            events.extend((desk.view(), desk.view(since=24), desk.view(since=25)))
            prefix.append(events)
        self.assertEqual(prefix[0], prefix[1])
        self.assertIsNone(before.booking("stalled"))
        self.assertIsNotNone(after.booking("stalled"))
        self.assertEqual(before.balance - after.balance, SAMPLE["fee"])
        self.assertIsNone(before.act(4, "stalled", dict(op="query"))["booking"])
        self.assertIsNotNone(after.act(4, "stalled", dict(op="query"))["booking"])
        self.assertEqual(before.act(5, "stalled", REQUEST)["code"], "booked")
        self.assertEqual(after.act(5, "stalled", REQUEST)["code"], "unchanged")
        self.assertEqual(before.view(), after.view())
        self.assertEqual(after.view()["balance"], 10)
        self.assertEqual(after.act(6, "other", dict(REQUEST, who="m3"))["code"], "resource_busy")

    def test_per_task_faults_only_advance_on_valid_mutations(self):
        desk = ServiceDesk(MEMBERS, 0, fault="before")
        desk.define("explicit", SAMPLE, 20, 35, fault="after")
        desk.define("suppressed", SAMPLE, 40, 55, fault="none")
        desk.define("default", SAMPLE, 60, 70)
        self.assertEqual(desk.act(0, "explicit", REQUEST)["code"], "budget")
        desk.credit(1, SAMPLE["fee"] * 3)
        self.assertEqual(desk.act(1, "explicit", dict(op="cancel"))["code"], "absent")
        self.assertEqual(desk.act(1, "explicit", dict(REQUEST, who="outsider"))["code"], "invalid")
        self.assertEqual(desk.act(2, "explicit", REQUEST)["code"], "unknown")
        self.assertEqual(desk.view(since=36)["pending"], "explicit")
        self.assertIsNotNone(desk.act(36, "explicit", dict(op="query"))["booking"])
        self.assertEqual(desk.act(36, "explicit", dict(op="cancel"))["code"], "started")
        self.assertEqual(desk.act(36, "suppressed", REQUEST)["code"], "booked")
        self.assertEqual(desk.act(36, "default", REQUEST)["code"], "unknown")
        self.assertIsNone(desk.act(37, "default", dict(op="query"))["booking"])
        self.assertEqual(desk.act(37, "default", REQUEST)["code"], "booked")
        self.assertEqual(desk.balance, 0)

    def test_freeze_price_options_and_do_not_echo_private_context(self):
        card = deepcopy(SAMPLE)
        desk = ServiceDesk(MEMBERS, 30)
        desk.define("task", card, 4, 10, lang="en")
        card["fee"] = 0
        card["choices_en"][0] = "replacement"
        for action in (None, [], {}, dict(REQUEST, fee=0), dict(op="credit", amount=30),
                       dict(op=[]), dict(REQUEST, who=[]), dict(REQUEST, choice=0),
                       dict(REQUEST, choice="replacement"), REQUEST):
            self.assertEqual(desk.act(0, "task", action)["code"], "invalid")
        self.assertEqual(desk.act(0, "unused", REQUEST)["code"], "unknown_task")
        reply = desk.act(1, "task", dict(REQUEST, choice=SAMPLE["choices_en"][2]))
        self.assertTrue(reply["ok"])
        self.assertEqual(reply["booking"]["fee"], SAMPLE["fee"])
        raw = json.dumps([reply, desk.view(), desk.journal], ensure_ascii=False)
        for key in ("detail", "detail_en", "reason", "reason_en"):
            self.assertNotIn(SAMPLE[key], raw)
        reply["booking"]["fee"] = 1000
        desk.view()["calendar"][0]["who"] = "alien"
        desk.booking("task").clear()
        desk.journal[-1]["booking"].clear()
        self.assertEqual(desk.booking("task")["who"], "m0")
        self.assertEqual(desk.journal[-1]["booking"]["fee"], SAMPLE["fee"])

    def test_rejected_environment_input(self):
        for ids in ("m0", [], [""], ["m0", "m0"]):
            with self.assertRaises(ValueError):
                ServiceDesk(ids, 10)
        for amount in (-1, False, 1.0):
            with self.assertRaises(ValueError):
                ServiceDesk(MEMBERS, amount)
        desk = ServiceDesk(MEMBERS, 0)
        for change in (dict(fee=-1), dict(fee=True), dict(resource="unknown"),
                       dict(choices=["a", "a", "b"]), dict(service="none")):
            with self.assertRaises(ValueError):
                desk.define("t", dict(SAMPLE, **change), 4, 8)
        for start, end in ((1, 1), (2, 1), (False, 3), (-1, 1)):
            with self.assertRaises(ValueError):
                desk.define("t", SAMPLE, start, end)
        desk.define("t", SAMPLE, 4, 8)
        with self.assertRaises(ValueError):
            desk.define("t", SAMPLE, 5, 6)

    def test_journal_conserves_budget_and_has_no_overlapping_holds(self):
        rng = Random(641)
        desk = ServiceDesk(MEMBERS, 60)
        catalog = templates()
        for i, task in enumerate(catalog):
            start = 100 + i * 3
            desk.define(str(i), task, start, start + task["duration"], fault=rng.choice(("before", "after", None)))
        for now in range(100):
            desk.credit(now, int(now % 3 == 0))
            i = rng.randrange(len(catalog))
            task = catalog[i]
            for _ in range(2):
                if rng.randrange(3):
                    act = dict(op="book", who=rng.choice(MEMBERS), choice=rng.choice(task["choices"]))
                else:
                    act = dict(op="cancel")
                if desk.act(now, str(i), act)["code"] == "unknown":
                    desk.act(now, str(i), dict(op="query"))
        rows, balance = {}, 60
        for event in desk.journal:
            effect, key = event["effect"], event["task_id"]
            delta = 0
            if effect == "credited":
                delta = int(event["at"] % 3 == 0)
            elif effect == "cancelled":
                delta = rows.pop(key)["fee"]
            elif effect in ("booked", "updated"):
                delta = 0 if key in rows else -catalog[int(key)]["fee"]
                rows[key] = event["booking"]
            balance += delta
            self.assertEqual(delta, event["delta"])
            self.assertGreaterEqual(balance, 0)
        self.assertEqual(balance, desk.balance)
        self.assertEqual(rows, {b["task_id"]: b for b in desk.view()["calendar"]})
        for a, b in combinations(rows.values(), 2):
            if a["start"] < b["end"] and b["start"] < a["end"]:
                self.assertNotEqual(a["who"], b["who"])
                if a["resource"] != "none":
                    self.assertNotEqual(a["resource"], b["resource"])
