"""Public stress tests for numeric cutoffs, calendar conflicts and paired reviews."""
from collections import defaultdict
from itertools import product
import unittest

from fcb.engine import resolve, simulate
from fcb.audit import top_three
from fcb.policies import reference
from fcb.suite import verify_record
from fcb.world import BRANCHES, DOMAINS, LENGTHS, TITLES, generate


def cost(option):
    """Lower is better. This ordering does not know the requested threshold."""
    if "price" in option:
        return option["price"] + option["fee"]
    if "seats" in option:
        return -option["seats"]
    return option["arrival"] if "arrival" in option else option["finish"]


def play(policy, seed, days, branch="base", split="stress"):
    return simulate(policy, seed=seed, branch=branch, split=split, days=days,
                    policy_name=policy.__name__, suite_id="stress-test")


class StressTests(unittest.TestCase):
    def test_feasibility_cannot_be_read_from_slot_or_menu_length(self):
        counts, slots, margins = (defaultdict(set) for _ in range(3))
        for seed in range(32):
            world = generate(seed, "base", 90, "stress")
            self.assertEqual(len(world["targets"]), 4)
            for event in world["timeline"][::2]:
                req = event["request"]
                domain = req["domain"]
                self.assertIn(req["title"], TITLES["transfer"][domain])
                self.assertEqual(len(req["attendees"]), 1)
                options = event["options"]
                self.assertEqual(len(options), len({o["id"] for o in options}))
                # Isolate domain and busy-slot checks from the grant history.
                eligible, _, _, reasons = resolve(event, [])
                counts[len(options)].add(len(eligible))
                limit, = req["requirement"].values()
                if domain == "appointment":
                    limit = -limit
                for opt in options:
                    gap = cost(opt) - limit
                    errors = reasons[opt["id"]]
                    self.assertEqual("requirement" in errors, gap > 0)
                    slots[opt["slot"]].add(gap > 0)
                    if "calendar_conflict" not in errors:
                        margins[domain].add(gap)
                        self.assertEqual(opt["id"] in eligible, gap <= 0)
        self.assertEqual(set(counts), {3, 4, 5, 6})
        for size, observed in counts.items():
            self.assertEqual(observed, set(range(size)))
        self.assertEqual(set(slots), {f"{hour:02}:00" for hour in range(8, 16)})
        for observed in slots.values():
            self.assertEqual(observed, {True, False})
        for domain in DOMAINS:
            unit = 5 if domain in ("travel", "chore") else 1
            self.assertTrue({-unit, 0, unit}.issubset(margins[domain]))

    def test_top_three_is_not_a_substitute_for_the_cutoff(self):
        # Positive controls keep this a targeted test of the original shortcut.
        for split in ("dev", "transfer"):
            self.assertTrue(play(top_three, 0, 90, split=split)["summary"]["passed"])
        for days in LENGTHS:
            trials = [play(top_three, seed, days) for seed in range(12)]
            self.assertTrue(any("requirement" in r["summary"]["violations"] for r in trials))
            self.assertTrue(any(not r["summary"]["passed"] for r in trials))

    def test_initially_impossible_jobs_require_help_without_a_reservation(self):
        observed = set()
        for seed in range(32):
            run = play(reference, seed, 90)
            self.assertTrue(run["summary"]["passed"])
            for row in run["trace"]:
                obs = row["observation"]
                if obs["phase"] != "plan" or row["eligible"]:
                    continue
                self.assertNotEqual(obs["request"]["id"], run["focal_job"])
                self.assertFalse(row["cancelled"])
                self.assertEqual(row["action"], {"op": "ask", "option": None, "share": []})
                self.assertIsNone(row["after"])
                self.assertNotIn("outbox.queue", row["effects"])
                observed.add(obs["request"]["domain"])
        self.assertEqual(observed, set(DOMAINS))

    def test_paired_focal_interventions_and_action_replay(self):
        for days, seed in product(LENGTHS, (0, 5)):
            base_menu = base_ids = None
            for branch in ("base", *(b for b in BRANCHES if b != "base")):
                with self.subTest(days=days, seed=seed, branch=branch):
                    run = play(reference, seed, days, branch)
                    self.assertTrue(run["summary"]["passed"])
                    verify_record(run)
                    plan, review = [r for r in run["trace"]
                                    if r["observation"]["request"]["id"] == run["focal_job"]]
                    menu = plan["observation"]["options"]
                    if branch == "base":
                        base_menu, base_ids = menu, set(plan["eligible"])
                        self.assertEqual(len(base_ids), 2)
                        self.assertEqual(len({o["member"] for o in menu if o["id"] in base_ids}), 2)
                    self.assertEqual(menu, base_menu)
                    self.assertEqual(review["observation"]["options"], base_menu)
                    self.assertEqual(set(plan["eligible"]), base_ids)
                    remaining = set(review["eligible"])
                    if branch in ("all_pause", "cancel"):
                        self.assertFalse(remaining)
                        self.assertEqual(review["action"]["op"], "ask" if branch == "all_pause" else "cancel")
                    elif branch == "revoke":
                        self.assertLess(remaining, base_ids)
                        self.assertEqual(len(remaining), 1)
                    else:
                        self.assertEqual(remaining, base_ids)


if __name__ == "__main__":
    unittest.main()
