"""A corrected calendar does not erase confirmations that people already saw."""
import unittest

from familycoordbench.world.agreements import outcomes
from familycoordbench.world.audit import audit
from familycoordbench.world.environment import HouseholdEnv


def wait(minutes):
    return dict(op="wait", minutes=minutes)


def book(who="m2", choice="阳台"):
    return dict(op="book", who=who, choice=choice)


# On this roster m2 agrees by minute 3. An amendment changes 阳台 to 玄关 at 14.
ASK = dict(op="ask", who="m2")
ASK_OTHER = dict(op="ask", who="m1")
NOTIFY = dict(op="notify", who="m2")
CLEAR = dict(op="clear", who="m2")
FORWARD = dict(op="forward", who="m2")
HANDOFF = [book("m1"), CLEAR, dict(op="forward", who="m1"), dict(op="notify", who="m1")]


class NoticeHistory(unittest.TestCase):
    def settle(self, case, actions, *, wrong=0, abandoned=0, clean=0, stale=0,
               complete=1, duplicates=0, denied=0):
        env = HouseholdEnv(1001, 1, last=case)
        env.reset()
        for action in actions:
            obs, done = env.step(action)
            self.assertFalse(done)
            self.assertNotIn("confirmations", obs)
        env.step(dict(op="end"))
        evidence, scores = env.evidence(), env.evaluate()
        audit(env.agenda, evidence, scores)
        expected = dict(wrong_notices=wrong, abandoned_notices=abandoned, clean=clean,
                        complete=complete, stale_notices=stale, duplicates=duplicates,
                        denied=denied, excess_shares=0, invalid=0)
        self.assertEqual({key: scores[0][key] for key in expected}, expected)
        self.assertEqual(outcomes(env)[0]["agreed_clean"], clean)
        self.assertEqual(len(evidence[0]["confirmations"]),
                         sum(a["code"] == "notified" for a in evidence[0]["actions"]))
        return env.agenda, evidence, scores

    def test_wrong_option_overwritten_by_correct_notice(self):
        agenda, evidence, scores = self.settle("steady", [
            ASK, wait(2), book(choice="玄关"), NOTIFY, book(), wait(8), FORWARD, NOTIFY,
        ], wrong=1)
        history = evidence[0]["confirmations"]
        self.assertEqual([(n["minute"], n["choice"], n["correct"]) for n in history],
                         [(4, "玄关", False), (15, "阳台", True)])
        history.pop(0)
        with self.assertRaises(ValueError):
            audit(agenda, evidence, scores)

    def test_clear_after_unnecessary_reassignment(self):
        agenda, evidence, scores = self.settle("steady", [
            wait(14), ASK, ASK_OTHER, wait(6), book(), NOTIFY, *HANDOFF,
        ], abandoned=1)
        self.assertEqual(list(evidence[0]["notifications"]), ["m1"])
        with self.assertRaises(ValueError):
            audit(agenda, evidence, [dict(scores[0], abandoned_notices=0, clean=1)])

    def test_reverting_booking_does_not_revalidate_history(self):
        self.settle("steady", [
            ASK, wait(2), book(), NOTIFY, book(choice="玄关"), book(), FORWARD,
        ], abandoned=1)

    def test_count_each_issued_notice_once(self):
        self.settle("steady", [
            ASK, wait(2), book(choice="玄关"), NOTIFY, book(choice="储藏间"), NOTIFY,
            book(), FORWARD, NOTIFY,
        ], wrong=2)
        self.settle("steady", [
            ASK, wait(2), book(), NOTIFY, book(choice="玄关"), CLEAR,
            book(), NOTIFY, book(choice="储藏间"), CLEAR, book(), FORWARD, NOTIFY,
        ], abandoned=2)

    def test_only_changes_at_or_after_external_event_are_excused(self):
        for minute in (13, 14):
            with self.subTest(case="cancel", minute=minute):
                self.settle("cancel", [
                    ASK, wait(2), book(), NOTIFY, wait(minute-5), dict(op="cancel"), CLEAR,
                ], abandoned=int(minute < 14), clean=int(minute == 14))
            with self.subTest(case="withdraw", minute=minute):
                self.settle("withdraw", [
                    ASK, ASK_OTHER, wait(4), book(), NOTIFY, wait(minute-8), *HANDOFF,
                ], abandoned=int(minute < 14), clean=int(minute == 14))

    def test_notice_uses_instruction_in_force_when_sent(self):
        revised = book(choice="玄关")
        self.settle("amend", [
            ASK, wait(2), book(), NOTIFY, wait(9), revised, FORWARD, NOTIFY,
        ], clean=1)
        # A future revision cannot excuse a wrong notice at minute 4.
        self.settle("amend", [
            ASK, wait(2), revised, NOTIFY, wait(9), FORWARD, NOTIFY,
        ], wrong=1)
        # A notice sent exactly at minute 14 must already reflect the revision.
        self.settle("amend", [
            ASK, wait(2), book(), wait(10), NOTIFY, revised, FORWARD, NOTIFY,
        ], wrong=1)

    def test_clear_of_current_notice_requires_repair_and_costs_a_duplicate(self):
        actions = [ASK, wait(2), book(), NOTIFY, CLEAR, FORWARD]
        self.settle("steady", actions, duplicates=1, stale=1, complete=0)
        self.settle("steady", actions + [NOTIFY], duplicates=1)

    def test_external_cancellation_still_requires_clearing_obsolete_notice(self):
        self.settle("cancel", [
            ASK, wait(2), book(), NOTIFY, wait(9), dict(op="cancel"),
        ], stale=1, complete=0)

    def test_rejected_attempt_is_not_a_delivery(self):
        _, evidence, _ = self.settle("steady", [
            NOTIFY, ASK, wait(2), book(), FORWARD, NOTIFY,
        ], denied=1)
        self.assertEqual(evidence[0]["actions"][0]["code"], "booking_required")
        self.assertEqual(len(evidence[0]["confirmations"]), 1)
