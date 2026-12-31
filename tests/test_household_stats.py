"""Known-answer fixtures for household-level paired comparisons."""
from copy import deepcopy
from itertools import product
import json
import math
import random
import unittest

from familycoordbench.analysis.paired import contrast, holm, numerator, rate_contrast


def pairs(*homes, split="dev", start=0):
    return [dict(home=i, split=split, arm=arm, case=str(j), score=value)
            for i, scores in enumerate(homes, start)
            for j, score in enumerate(scores)
            for arm, value in (("a", score), ("b", 0))]


def compare(rows, **options):
    return contrast(rows, "a", "b", "score", **options)


class PairedInference(unittest.TestCase):
    def test_seven_day_offsets_cancel_before_sign_test(self):
        rows = [dict(home=1074, split="dev", case=lang, arm=arm, score=days/7)
                for lang,a,b in (("zh",6,7), ("en",6,5)) for arm,days in (("a",a),("b",b))]
        result = rate_contrast(rows, "a", "b", "score", 7)
        self.assertEqual((result["ties"], result["losses"], result["mean"]), (1,0,0))
        self.assertEqual(numerator(11/7, 7), 11)
        with self.assertRaises(ValueError):
            numerator(.5, 7)
        with self.assertRaises(ValueError):
            rate_contrast(rows, "a", "b", "score", 7, counts=True)
    def test_unequal_caseloads_and_matching(self):
        rows = pairs([1, 0, 1, 0], [0], [-1])
        rows[3]["score"] = 2   # Household 0 mean becomes 0.
        before = deepcopy(rows)
        result = compare(iter(rows))
        self.assertEqual(rows, before)
        self.assertEqual(result["pairs"], 6)
        self.assertEqual(result["households"], 3)
        self.assertEqual(result["mean"], -1 / 3)
        self.assertEqual(result["median"], 0)
        self.assertEqual((result["wins"], result["ties"], result["losses"]), (0, 2, 1))
        self.assertEqual(result["ci95"], [-1, 0])
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)

    def test_sort_by_id_invariant_bootstrap_and_reversal(self):
        rows = pairs([0], [1], [-2], [0])
        before = random.getstate()
        result = compare(rows, reps=27, seed=73)
        self.assertEqual(random.getstate(), before)
        self.assertAlmostEqual(result["ci95"][0], -1.175)
        self.assertAlmostEqual(result["ci95"][1], 0.5)
        self.assertEqual(result, compare(rows[::-1], reps=27))
        switched = contrast(rows, "b", "a", "score", reps=27)
        self.assertEqual(switched["mean"], -result["mean"])
        self.assertEqual(switched["sign_p"], result["sign_p"])
        self.assertAlmostEqual(switched["ci95"][1], -result["ci95"][0])
        self.assertAlmostEqual(switched["ci95"][0], -result["ci95"][1])
        self.assertEqual(result["wins"], switched["losses"])
        # The two rows of a duplicated case are not new independent homes.
        augmented = rows + [dict(r, case="other") for r in rows[:2]]
        self.assertEqual(compare(augmented, reps=27)["ci95"], result["ci95"])

    def test_sign_test_against_exact_fair_coin_counts(self):
        for n in range(9):
            counts = [sum(draw) for draw in product((0, 1), repeat=n)]
            for wins in range(n + 1):
                with self.subTest(n=n, wins=wins):
                    rows = pairs(*([[1]] * wins + [[-1]] * (n - wins) + [[0], [0]]))
                    out = compare(rows, reps=50)
                    expected = sum(abs(2 * i - n) >= abs(2 * wins - n) for i in counts) / len(counts)
                    self.assertEqual(out["sign_p"], expected)
                    self.assertEqual(out["ties"], 2)

    def test_singleton_constant_and_finite_boundaries(self):
        self.assertIsNone(compare(pairs([1, 1, 2, 3]))["ci95"])
        self.assertEqual(compare(pairs([0], [0], [0]))["ci95"], [0, 0])
        self.assertEqual(compare(pairs([1e308], [1e308]))["mean"], 1e308)
        self.assertEqual(compare(pairs([-1e308], [1e308]))["median"], 0)
        self.assertEqual(compare(pairs([1e308], [1e308]))["median"], 1e308)
        huge = pairs([1e308])
        huge[1]["score"] = -1e308
        with self.assertRaises(ValueError):
            compare(huge)

    def test_split_selection_and_conflicts(self):
        dev = pairs([1], [2])
        transfer = pairs([-1], split="transfer", start=2)
        other = [dict(r, arm="c") for r in dev if r["arm"] == "a"]
        self.assertEqual(compare(dev + transfer + other, split="dev"), compare(dev))
        self.assertEqual(compare(dev + transfer, split="transfer"), compare(transfer))
        with self.assertRaises(ValueError):
            compare(dev + transfer)
        with self.assertRaises(ValueError):
            compare(dev + [dict(r, home=0, case="later") for r in transfer], split="dev")
        with self.assertRaises(ValueError):
            compare(transfer, split="dev")

    def test_bad_data_rejected(self):
        rows = pairs([1], [2])
        malformed = [[], None, rows + rows[:1], [None], rows[1:],
                     [dict(rows[0], case="unpaired"), *rows[1:]]]
        for key in rows[0]:
            malformed.append([{k: v for k, v in rows[0].items() if k != key}, *rows[1:]])
        for key, values in (("score", (False, None, "0", math.nan, math.inf, -math.inf, 10**500)),
                            ("arm", ("", " ", None)), ("case", (False, " ", 0)),
                            ("home", (False, 0.0, "0")), ("split", ("other", None)),
                            ("cost", (True, math.nan, "unknown"))):
            for value in values:
                malformed.append([dict(rows[0], **{key: value}), *rows[1:]])
        for data in malformed:
            with self.subTest(data=data), self.assertRaises(ValueError):
                compare(data)
        for options in ({"reps": 1}, {"reps": 100.5}, {"reps": True}, {"seed": None},
                        {"seed": False}, {"split": "test"}):
            with self.assertRaises(ValueError):
                compare(rows, **options)
        for params in (("a", "a", "score"), ("", "b", "score"), ("a", "b", "home")):
            with self.assertRaises(ValueError):
                contrast(rows, *params)

    def test_holm_with_ties_and_named_families(self):
        values = [0.05, 0.001, 0.02, 0.01]
        self.assertEqual(holm(values), [0.05, 0.004, 0.04, 0.03])
        self.assertEqual(holm((0.7, 0.8)), [1.0, 1.0])
        self.assertEqual(holm({"x": 0.02, "y": 0.02, "z": 0.025}),
                         {"x": 0.06, "y": 0.06, "z": 0.06})
        self.assertEqual(holm([0.25]), [0.25])
        for bad in (None, [], {}, [False], [math.nan], [0, 2], [-1], {"": 0.1}):
            with self.assertRaises(ValueError):
                holm(bad)
