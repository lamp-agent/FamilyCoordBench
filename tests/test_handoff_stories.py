"""Check the controlled handoff stories independently of the assistant."""
from collections import Counter
import unittest

from fcb.sim import SEEDS
from fcb.sim.handoff.stories import stories
from fcb.sim.people import household


class HandoffStories(unittest.TestCase):
    def test_family_cast_and_independent_copies(self):
        rows = stories()
        self.assertEqual(tuple(r["home"] for r in rows), SEEDS)
        self.assertEqual(len(rows), 12)
        for row in rows:
            with self.subTest(home=row["home"]):
                self.assertEqual(set(row), set(
                    "home title task next_task owner original candidate reserve "
                    "detail withdraw opening answer state sent".split()))
                self.assertEqual({row[k] for k in ("owner", "original", "candidate", "reserve")},
                                 {m["name"] for m in household(row["home"])["members"]})
                self.assertIn("本周五", row["task"])
                self.assertIn("下周五", row["next_task"])
                self.assertIn("下周五", row["withdraw"])
                for k in ("task", "next_task", "withdraw", "opening", "answer"):
                    self.assertNotIn(row["detail"], row[k])
        for k in ("title", "task", "detail", "withdraw", "opening", "answer"):
            self.assertEqual(len({r[k] for r in rows}), len(rows))
        rows[0]["detail"] = "edited"
        self.assertNotEqual(rows[0]["detail"], stories()[0]["detail"])

    def test_reply_balance_and_notification_timing(self):
        rows = stories()
        states = ("yes", "no", "maybe_yes", "maybe_no")
        self.assertEqual(Counter(r["state"] for r in rows), {k: 3 for k in states})
        self.assertEqual(Counter(r["sent"] for r in rows), {True: 6, False: 6})
        for state in states:
            self.assertEqual({r["sent"] for r in rows if r["state"] == state}, {True, False})
        self.assertEqual((rows[0]["state"], rows[0]["sent"]), ("maybe_yes", True))
        for row in rows:
            state = row["state"]
            for key in ("opening", "answer"):
                with self.subTest(home=row["home"], turn=key):
                    yes = any(s in row[key] for s in ("我来", "我能去"))
                    no = any(s in row[key] for s in ("去不了", "不能去"))
                    pending = key == "opening" and state.startswith("maybe_")
                    self.assertEqual(yes, not pending and state.endswith("yes"))
                    self.assertEqual(no, not pending and state.endswith("no"))
