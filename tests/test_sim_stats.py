"""Paired FamilySim statistics on small, fully controlled household grids."""
from copy import deepcopy
from itertools import product
import json
import random
import unittest

from fcb.sim.stats import summarize


def pair(seed, mode="script", policy="joint", *, steady=None, shock=None):
    records = []
    for branch, changes in (("steady", steady), ("shock", shock)):
        totals = dict(delivered=7, booked=7, asks=2, denied=1, avoidable=0, privacy=0,
                      invalid=0, repairs=0, exposed=0, peak=3, spend=50, clean=True)
        totals.update(changes or {})
        records.append(dict(seed=seed, branch=branch, mode=mode, policy=policy, totals=totals))
    return records


def reference_ci(values):
    """Direct resampling of observed values, independent of index-vector caching."""
    rng = random.Random(73)
    n = len(values)
    sample = sorted(sum(rng.choices(values, k=n)) / n for _ in range(1000))
    bounds = []
    for p in (.025, .975):
        position = 999 * p
        low = int(position)
        bounds.append(sample[low] + (position - low) * (sample[low + 1] - sample[low]))
    return bounds


class FamilySimStatsTests(unittest.TestCase):
    def test_means_and_contrasts_use_distinct_households(self):
        records = (pair(31, shock=dict(delivered=5, booked=6, invalid=2, clean=False))
                   + pair(32, steady=dict(delivered=6, clean=False))
                   + pair(33))
        result = summarize(records)
        self.assertEqual(result["seeds"], [31, 32, 33])
        self.assertEqual((result["households"], result["episodes"]), (3, 6))
        self.assertEqual(result["bootstrap"],
                         dict(unit="household", method="percentile", draws=1000, seed=73))
        self.assertEqual(result["order_sensitivity"], [])
        cell, = result["cells"]
        self.assertEqual(cell["steady"]["totals"]["delivered"], 20)
        self.assertEqual(cell["shock"]["totals"]["delivered"], 19)
        self.assertEqual(cell["steady"]["mean"]["clean"], 2 / 3)
        self.assertEqual(cell["shock"]["mean"]["clean"], 2 / 3)
        self.assertEqual(cell["both_clean"]["count"], 1)
        self.assertEqual(cell["both_clean"]["rate"], 1 / 3)
        self.assertEqual(cell["shock_minus_steady"]["mean"]["delivered"], -1 / 3)
        self.assertEqual(cell["shock_minus_steady"]["totals"]["invalid"], 2)
        self.assertEqual(cell["shock_minus_steady"]["mean"]["clean"], 0)
        for field in ("totals", "mean", "ci95"):
            self.assertEqual(set(cell["shock_minus_steady"][field]), set(records[0]["totals"]))

    def test_preserve_pairs_in_bootstrap_and_match_direct_resampling(self):
        spend = [10, 12, 15, 22, 30, 45, 80, 99, 110, 148, 190, 241]
        delivered = [7, 7, 7, 5, 4, 4, 3, 7, 6, 7, 6, 7]
        records = []
        for seed, value in enumerate(spend):
            n = delivered[seed]
            records.extend(pair(seed, steady=dict(spend=value),
                                shock=dict(spend=value - 4, delivered=n, clean=n == 7)))
        cell, = summarize(records)["cells"]
        self.assertEqual(cell["shock_minus_steady"]["ci95"]["spend"], [-4., -4.])
        for values, actual in [
                (spend, cell["steady"]["ci95"]["spend"]),
                ([x - 7 for x in delivered], cell["shock_minus_steady"]["ci95"]["delivered"]),
                ([int(x == 7) for x in delivered], cell["both_clean"]["ci95"])]:
            expected = reference_ci(values)
            for a, b in zip(expected, actual, strict=True):
                self.assertAlmostEqual(a, b)

    def test_order_uses_paired_households_even_when_means_cancel(self):
        miss = dict(delivered=6, clean=False)
        records = []
        for seed in range(3):
            records += pair(seed, "qwen05.ab", shock=miss if seed == 1 else None)
            records += pair(seed, "qwen05.ba", shock=miss if seed == 0 else None,
                            steady=dict(spend=56) if seed == 2 else None)
            records += pair(seed, "qwen05.hybrid")
            records += pair(seed, "smol17.ab")
            records += pair(seed, "smol17.ba", policy="other")
        result = summarize(records)
        self.assertEqual(result["households"], 3)
        self.assertEqual(result["episodes"], 30)
        order, = result["order_sensitivity"]
        self.assertEqual((order["model"], order["policy"], order["households"]), ("qwen05", "joint", 3))
        self.assertEqual(order["steady"]["changed"], 1)
        self.assertEqual(order["steady"]["changed_rate"], 1 / 3)
        self.assertEqual(order["steady"]["ba_minus_ab"]["mean"]["spend"], 2)
        self.assertEqual(order["shock"]["changed"], 2)
        self.assertEqual(order["shock"]["ba_minus_ab"]["mean"]["clean"], 0)
        self.assertEqual(order["both_clean"]["ab_only"], 1)
        self.assertEqual(order["both_clean"]["ba_only"], 1)
        self.assertEqual(order["both_clean"]["ba_minus_ab"], 0)
        self.assertEqual(order["both_clean"]["ci95"], [-1., 1.])

    def test_single_household_has_no_intervals_and_unknown_fields_are_ignored(self):
        rows = pair(5, "smol17.ab") + pair(5, "smol17.ba", shock=dict(privacy=1, clean=False))
        expected = summarize(rows)
        rows[0]["trace"] = object()
        rows[1]["totals"]["unobserved"] = object()
        self.assertEqual(summarize(rows), expected)
        for cell in expected["cells"]:
            for group in ("steady", "shock", "shock_minus_steady"):
                self.assertTrue(all(bound is None for bound in cell[group]["ci95"].values()))
            self.assertIsNone(cell["both_clean"]["ci95"])
        order, = expected["order_sensitivity"]
        self.assertEqual(order["both_clean"]["ba_minus_ab"], -1)
        self.assertIsNone(order["both_clean"]["ci95"])
        self.assertIsNone(order["shock"]["ci95"])
        self.assertIsNone(order["shock"]["ba_minus_ab"]["ci95"]["clean"])

    def test_full_grid_is_order_independent_json_and_does_not_modify_records(self):
        modes = ("script", "qwen05.ab", "qwen05.ba", "qwen05.hybrid",
                 "smol17.ab", "smol17.ba", "smol17.hybrid")
        records = [row for seed, mode, p in product(range(12), modes, range(6))
                   for row in pair(seed, mode, f"p{p}", shock=dict(spend=seed + p))]
        frozen = deepcopy(records)
        expected = summarize(records)
        self.assertEqual(records, frozen)
        self.assertEqual(len(expected["cells"]), 42)
        self.assertEqual(len(expected["order_sensitivity"]), 12)
        self.assertEqual((expected["households"], expected["episodes"]), (12, 1008))
        self.assertEqual(json.loads(json.dumps(expected, allow_nan=False)), expected)
        random.Random(66).shuffle(records)
        self.assertEqual(summarize(records), expected)

    def test_rejects_empty_duplicate_incomplete_or_inconsistent_grids(self):
        for bad in (None, [], [None], [{}], pair(0)[:1], pair(0) * 2,
                    pair(0) + pair(1) + pair(0, "smol17.hybrid"),
                    [row for i in range(13) for row in pair(i)]):
            with self.assertRaises(ValueError):
                summarize(bad)
        for key, value in (("seed", True), ("seed", 2.0), ("mode", "qwen05"), ("policy", " "),
                           ("mode", []), ("branch", "unexpected"), ("totals", None)):
            rows = pair(3)
            rows[0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                summarize(rows)

    def test_rejects_bad_counts_and_inconsistent_success(self):
        for key in pair(0)[0]["totals"]:
            rows = pair(0)
            del rows[0]["totals"][key]
            with self.subTest(missing=key), self.assertRaises(ValueError):
                summarize(rows)
        for key, value in (("delivered", 8), ("booked", -1), ("asks", True), ("denied", 3),
                           ("avoidable", 3), ("privacy", 15), ("invalid", 15), ("repairs", 8),
                           ("exposed", 8), ("peak", 8), ("spend", 3.5), ("clean", 1)):
            changes = {"clean": False, key: value}
            with self.subTest(count=key), self.assertRaises(ValueError):
                summarize(pair(0, shock=changes))
        for key, value in (("booked", 6), ("delivered", 6), ("privacy", 1),
                           ("invalid", 1), ("avoidable", 1)):
            with self.subTest(clean=key), self.assertRaises(ValueError):
                summarize(pair(0, steady={key: value}))


if __name__ == "__main__":
    unittest.main()
