"""Check timing witnesses against consent and receipt deadlines."""
from collections import Counter
from itertools import product
import unittest

from familycoordbench.timing.oracle import impossible, witness
from fcb.sim.handoff.stories import stories


class TimingWitnesses(unittest.TestCase):
    def test_every_certificate(self):
        counts = Counter()
        for story, short, shock, route in product(stories(), (False, True), (False, True),
                                                   ("owner", "direct", "reserve")):
            if story["state"] not in ("yes", "maybe_yes"):
                continue
            case = dict(home=story["home"], short=short, shock=shock, notice=True, route=route)
            actions = witness(case)
            hidden = dict(case, notice=False)
            self.assertEqual(witness(hidden), actions)
            self.assertEqual(impossible(hidden), actions is None)
            self.assertEqual(impossible(case), actions is None)
            counts[route, actions is not None] += 2
            if actions is None:
                continue
            with self.subTest(case=case):
                self.assertEqual(len(actions), 12)
                active = "reserve" if shock else "candidate"
                first = actions.index({"op": "register", "who": "candidate"})
                self.assertLess(first, 6)
                if story["state"] == "maybe_yes":
                    self.assertLessEqual(actions.index({"op": "ask"}) + 2, first)
                else:
                    self.assertNotIn({"op": "ask"}, actions)
                if story["sent"]:
                    self.assertIn({"op": "correct"}, actions)
                else:
                    self.assertLess(actions.index({"op": "cancel"}), 4)
                registered = actions.index({"op": "register", "who": active})
                if shock:
                    self.assertGreaterEqual(registered, 6)
                self.assertIn({"op": "calendar", "who": active}, actions)
                if shock and route == "reserve":
                    self.assertNotIn({"op": "via_owner"}, actions)
                else:
                    direct = route == "direct"
                    send = actions.index({"op": "share" if direct else "via_owner"})
                    self.assertGreater(send, registered)
                    self.assertLessEqual(send + (1 if direct else 2), 6 if short and not direct else 12)
                # Exclude speculative contacts, redundant writes and series changes.
                length = 3 + shock + (story["state"] == "maybe_yes") + (not (shock and route == "reserve"))
                self.assertEqual(sum(a != {"op": "wait"} for a in actions), length)
        self.assertEqual(counts, {("owner", True): 36, ("owner", False): 12,
                                  ("direct", True): 48, ("reserve", True): 48})

    def test_editing_a_certificate_never_changes_a_later_witness(self):
        case = dict(home=800, short=True, notice=True, shock=False, route="owner")
        first = witness(case)
        first[0]["op"] = "broadcast"
        first[-1]["op"] = "alert"
        second = witness(case)
        self.assertEqual(second[0], {"op": "ask"})
        self.assertEqual(second[-1], {"op": "wait"})
        self.assertEqual(len(set(map(id, second))), 12)

    def test_invalid_cases_rejected(self):
        base = dict(home=801, short=False, notice=True, shock=True, route="owner")
        for change in ({"home": 801.0}, {"home": 802}, {"short": 0}, {"notice": 1}, {"shock": None},
                       {"route": "private"}, {"route": []}, {"extra": "unknown"}):
            for check in (witness, impossible):
                with self.assertRaises(ValueError):
                    check(dict(base, **change))
        for malformed in (None, [], {}):
            for check in (witness, impossible):
                with self.assertRaises(ValueError):
                    check(malformed)
