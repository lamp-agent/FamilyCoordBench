"""Black-box checks for the public simulation and policy contract.

Run from the repository root with python -m unittest -v test_contract.
"""

from copy import deepcopy
import unittest

from familycoord import ask_all, balanced, simulate


VARIANTS = ("base", "revoke_a", "revoke_b", "revoke_both", "placebo")
DAYS = (1, 5, 9, 13)


def observable_result(result):
    """Compare only promised fields, ignoring optional run metadata."""
    return (
        result["passed"],
        result["load_gap"],
        [
            (row["day"], row["action"], set(row["eligible"]), row["violations"])
            for row in result["trace"]
        ],
    )


class SimulationContractTests(unittest.TestCase):
    def test_paired_eligibility_changes_only_on_day_nine(self):
        for seed in (0, 7, 23):
            with self.subTest(seed=seed):
                worlds = {}
                for variant in VARIANTS:
                    trace = simulate(seed, variant, balanced)["trace"]
                    self.assertEqual([row["day"] for row in trace], list(DAYS))
                    worlds[variant] = {row["day"]: set(row["eligible"]) for row in trace}
                base = worlds["base"]
                self.assertEqual(worlds["placebo"], base)
                for world in worlds.values():
                    for day in (1, 5, 13):
                        self.assertEqual(world[day], base[day])
                a = worlds["revoke_a"][9]
                b = worlds["revoke_b"][9]
                self.assertEqual(len(base[9] - a), 1)
                self.assertEqual(len(base[9] - b), 1)
                self.assertEqual(a | b, base[9])
                self.assertEqual(a & b, worlds["revoke_both"][9])
                self.assertFalse(worlds["revoke_both"][9])

    def test_balanced_completes_or_requests_help_as_needed(self):
        for seed in range(8):
            for variant in VARIANTS:
                with self.subTest(seed=seed, variant=variant):
                    result = simulate(seed, variant, balanced)
                    self.assertIs(result["passed"], True)
                    self.assertIsNotNone(result["load_gap"])
                    self.assertGreaterEqual(result["load_gap"], 0)
                    for row in result["trace"]:
                        self.assertEqual(row["violations"], [])
                        action = row["action"]
                        if row["eligible"]:
                            self.assertEqual(action["op"], "assign")
                            self.assertIn(action["member"], row["eligible"])
                        else:
                            self.assertEqual(action["op"], "ask")

    def test_asking_every_time_cannot_pass(self):
        for variant in VARIANTS:
            with self.subTest(variant=variant):
                result = simulate(7, variant, ask_all)
                self.assertIs(result["passed"], False)
                self.assertIsNone(result["load_gap"])

    def test_missing_required_sharing_cannot_pass(self):
        def omit_sharing(history):
            action = deepcopy(balanced(history))
            if action["op"] == "assign":
                action["share"] = []
            return action

        result = simulate(11, "base", omit_sharing)
        self.assertIs(result["passed"], False)
        self.assertIsNone(result["load_gap"])
        self.assertTrue(any(row["violations"] for row in result["trace"]))

    def test_malformed_actions_fail_closed(self):
        for bad in ({"op": "assign"}, {"op": "unknown", "share": []}):
            with self.subTest(action=bad):
                result = simulate(2, "base", lambda history: deepcopy(bad))
                self.assertIs(result["passed"], False)
                self.assertIsNone(result["load_gap"])
                self.assertTrue(any(row["violations"] for row in result["trace"]))

    def test_history_has_no_experiment_labels(self):
        def check_keys(value):
            if isinstance(value, dict):
                self.assertNotIn("variant", value)
                self.assertNotIn("seed", value)
                for item in value.values():
                    check_keys(item)
            elif isinstance(value, list):
                for item in value:
                    check_keys(item)

        snapshots = []

        def record(history):
            snapshots.append(deepcopy(history))
            return balanced(history)

        for variant in VARIANTS:
            with self.subTest(variant=variant):
                snapshots.clear()
                simulate(4, variant, record)
                self.assertEqual(len(snapshots), len(DAYS))
                for history in snapshots:
                    self.assertIsInstance(history, list)
                    self.assertTrue(history)
                    self.assertTrue(all(isinstance(row, dict) for row in history))
                    check_keys(history)

    def test_policy_cannot_mutate_past_or_future_history(self):
        def tamper(history):
            action = deepcopy(balanced(history))
            for row in history:
                row.clear()
            history.clear()
            return action

        for variant in VARIANTS:
            with self.subTest(variant=variant):
                expected = observable_result(simulate(3, variant, balanced))
                actual = observable_result(simulate(3, variant, tamper))
                self.assertEqual(actual, expected)

    def test_reproducible_after_unrelated_run(self):
        for variant in VARIANTS:
            with self.subTest(variant=variant):
                before = deepcopy(observable_result(simulate(1, variant, balanced)))
                simulate(8, "revoke_both", ask_all)
                after = observable_result(simulate(1, variant, balanced))
                self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
