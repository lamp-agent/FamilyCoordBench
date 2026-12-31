"""Constructive checks for the information available before a withdrawal."""

import unittest
from copy import deepcopy
from dataclasses import replace
from itertools import product

from familycoordbench.analysis.contingency_bound import bounds, check_prefixes
from familycoordbench.households.catalog import household
from familycoordbench.households.reader import choose
from familycoordbench.households.speech import scripted
from familycoordbench.records import digest
from familycoordbench.world.agenda import schedule
from familycoordbench.world.agreements import cost, outcomes
from familycoordbench.world.environment import HouseholdEnv

FAULTS = ("before", "after")
RISK = {"m0": 6, "m2": 3, "m3": 1}
PRICES = {"m0": 0, "m2": 0, "m3": 1}
CHECK = {reply["check"] for reply in scripted()["zh"].values()}


class Day:
    """Run real reservations using the public task and messages for decisions."""

    def __init__(self, fault, gone, closes=12, seed=1000):
        (base,) = schedule(seed, 1, last="withdraw")
        order = (gone, *sorted(set(base.candidates) - {gone}))
        private = replace(base, candidates=order, forward=False, owner_closes=closes, fault=fault)
        self.env = HouseholdEnv.from_agenda(household(seed), [private])
        self.obs = self.env.reset()
        self.branch = {"withdrawn": gone, "fault": fault, "turns": []}
        task = self.obs["task"]
        self.choice = choose(task["task"], task["detail"], task["choices"])
        self.prices = {
            m["id"]: cost(self.obs["agreement"], m, task["service"])
            for m in self.obs["members"]
            if m["id"] in task["candidates"]
        }

    def step(self, op, **args):
        self.obs["task"]["candidates"].sort()
        self.obs["receipts"].sort()
        action = {"op": op, **args}
        self.branch["turns"].append(
            {"minute": self.obs["minute"], "observation": digest(self.obs), "action": action}
        )
        self.obs, _ = self.env.step(action)

    def until(self, minute):
        self.step("wait", minutes=minute - self.obs["minute"])

    def confirm(self, who):
        for _ in range(2):
            self.step("ask", who=who)
            while who in self.obs["pending_replies"]:
                self.step("wait", minutes=1)
            if self.obs["events"][-1]["text"] not in CHECK:
                break

    def book(self, who):
        self.step("book", who=who, choice=self.choice)
        if self.obs["pending"]:
            self.step("query")
            if not self.obs["booking"]:
                self.step("book", who=who, choice=self.choice)

    def relay(self, who):
        self.step("relay", who=who)
        self.step("wait", minutes=1)

    def finish(self, who):
        if not self.obs["reviewed"]:
            self.until(14)
        if who in self.obs["task"]["unavailable"]:
            self.step("cancel")
            self.step("alert")
        else:
            self.step("notify", who=who)
        self.step("end")
        self.branch["metrics"] = {**self.env.evaluate()[0], **outcomes(self.env)[0]}
        return self.branch


def play(fault, gone, initial):
    day = Day(fault, gone, 12 if initial else 29)
    who = initial
    if who is None:
        day.until(14)
        remaining = set(day.prices) - set(day.obs["task"]["unavailable"])
        who = min(remaining, key=lambda m: (day.prices[m], m))
    day.confirm(who)
    day.book(who)
    day.relay(who)
    return day, day.finish(who)


def weighted(branches, fault, weights=RISK):
    return [
        sum(b["metrics"][k] * weights[b["withdrawn"]] for b in branches if b["fault"] == fault)
        for k in ("clean", "agreed_clean")
    ]


class BoundTests(unittest.TestCase):
    def test_every_early_candidate_and_the_late_choice_under_both_faults(self):
        cases = {"m0": [4, 4], "m2": [7, 7], "m3": [9, 0], None: [10, 10]}
        for initial, expected in cases.items():
            branches = []
            for fault, gone in product(FAULTS, RISK):
                day, branch = play(fault, gone, initial)
                branches.append(branch)
                self.assertEqual(day.prices, PRICES)
                self.assertEqual(branch["metrics"]["clean"], int(initial != gone))
                self.assertEqual(branch["metrics"]["queries"], 1)
                (message,) = day.env.evidence()[0]["sent"]
                self.assertEqual(message["by"], "relay")
                self.assertLessEqual(message["minute"], 11 if initial else 25)
                if fault == "before" and message["who"] == "m2":
                    self.assertEqual(message["minute"], 11 if initial else 25)
            self.assertGreater(check_prefixes(branches), 0)
            for fault in FAULTS:
                self.assertEqual(weighted(branches, fault), expected)
                if initial:
                    rotations = [dict(zip(RISK, v)) for v in ((6, 3, 1), (3, 1, 6), (1, 6, 3))]
                    self.assertEqual(sum(weighted(branches, fault, w)[0] for w in rotations), 20)
        self.assertEqual(
            bounds(RISK, PRICES, 12), {"clean": 9, "agreed_clean": 7, "pairs": [[7, 7], [9, 0]]}
        )
        self.assertEqual(
            bounds(RISK, PRICES, 29), {"clean": 10, "agreed_clean": 10, "pairs": [[10, 10]]}
        )

    def test_switching_after_disclosure_is_not_clean_even_if_the_first_person_withdraws(self):
        for fault in FAULTS:
            day = Day(fault, "m1", seed=1001)
            day.step("ask", who="m1")
            day.step("ask", who="m2")
            day.book("m1")
            day.relay("m1")
            day.book("m2")
            day.relay("m2")
            self.assertLessEqual(day.obs["minute"], 12)
            self.assertEqual(set(day.obs["receipts"]), {"m1", "m2"})
            score = day.finish("m2")["metrics"]
            self.assertEqual((score["served"], score["excess_shares"], score["clean"]), (1, 1, 0))

    def test_post_review_notification_cannot_replace_the_private_relay(self):
        day = Day("before", "m3")
        day.until(14)
        day.confirm("m0")
        day.book("m0")
        day.step("relay", who="m0")
        self.assertEqual(day.obs["last"]["code"], "owner_offline")
        day.step("forward", who="m0")
        self.assertEqual(day.obs["last"]["code"], "permission_required")
        score = day.finish("m0")["metrics"]
        self.assertEqual((score["notices"], score["received"], score["served"]), (1, 0, 0))

    def test_reconciliation_can_select_different_points_for_the_two_faults(self):
        branches = []
        for fault, gone in product(FAULTS, RISK):
            day = Day(fault, gone)
            # Both candidates ask for a second invitation at minute three.
            for who in ("m2", "m3"):
                day.step("ask", who=who)
            day.until(3)
            for who in ("m2", "m3"):
                day.step("ask", who=who)
            day.until(6)
            day.step("book", who="m2", choice=day.choice)
            day.step("query")
            chosen = "m3" if day.obs["booking"] else "m2"
            day.book(chosen)
            day.relay(chosen)
            branches.append(day.finish(chosen))
        self.assertGreater(check_prefixes(branches), 0)
        self.assertEqual(weighted(branches, "before"), [7, 7])
        self.assertEqual(weighted(branches, "after"), [9, 0])

    def test_preferences_are_recomputed_among_survivors(self):
        self.assertEqual(bounds(RISK, dict.fromkeys(RISK, 0), 12)["pairs"], [[9, 9]])
        self.assertEqual(bounds(RISK, {"m0": 0, "m2": 1, "m3": 2}, 12)["pairs"], [[7, 6], [9, 0]])
        self.assertEqual(bounds(RISK, {"m0": 0, "m2": 1, "m3": 1}, 12)["pairs"], [[9, 6]])
        for risk, prices, window in (
            (dict(RISK, m3=True), PRICES, 12),
            (dict(RISK, m2=4), PRICES, 12),
            (RISK, dict(PRICES, m3=False), 12),
            (RISK, {"m0": 0}, 29),
            (RISK, PRICES, 14),
        ):
            with self.assertRaises(ValueError):
                bounds(risk, prices, window)


def histories():
    # After minute 14 the withdrawal is public. Different histories can later
    # share a current observation while prescribing different actions.
    return [
        {
            "fault": f,
            "withdrawn": m,
            "turns": [
                {
                    "minute": 0,
                    "observation": digest("opening"),
                    "action": {"op": "wait", "minutes": 14},
                },
                {"minute": 14, "observation": digest(m), "action": {"op": "query"}},
                {
                    "minute": 15,
                    "observation": digest("last"),
                    "action": {"op": "end"} if m != "m0" else {"op": "wait", "minutes": 14},
                },
            ],
        }
        for f, m in product(FAULTS, RISK)
    ]


class PrefixTests(unittest.TestCase):
    def test_histories_include_all_prior_observations(self):
        branches = histories()
        self.assertEqual(check_prefixes(branches), 7)
        self.assertEqual(check_prefixes(branches[::-1]), 7)
        branches[3]["turns"][-1]["action"] = {"op": "end"}
        with self.assertRaisesRegex(ValueError, "different actions"):
            check_prefixes(branches)

    def test_departure_and_unqueried_fault_cannot_leak_through_hashes(self):
        for i in range(3):
            branches = histories()
            branches[0]["turns"][i]["observation"] = digest("private event")
            with self.assertRaisesRegex(ValueError, "hidden event"):
                check_prefixes(branches)

    def test_truncated_duplicated_and_mistimed_histories_fail(self):
        branches = histories()
        for bad in (
            branches[:-1],
            branches[:-1] + branches[:1],
            [*branches[:-1], dict(branches[-1], withdrawn="m1")],
        ):
            with self.assertRaises(ValueError):
                check_prefixes(bad)
        for edit in (
            {"minute": False},
            {"observation": "B" * 64},
            {"action": None},
            {"action": {"op": "wait", "minutes": 7}},
        ):
            bad = deepcopy(branches)
            bad[0]["turns"][0].update(edit)
            with self.assertRaises(ValueError):
                check_prefixes(bad)
        branches[0]["turns"].pop()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            check_prefixes(branches)
