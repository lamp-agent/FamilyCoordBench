"""Controlled four-cell grids for the matched-review estimands."""
from copy import deepcopy
import json
import unittest

from fcb.forks.metrics import STRATA, contrast, summarize


def _family(seed=500, stratum="revoke", policy="reader", feasible=2):
    rows = []
    for order in ("native", "shuffle"):
        for arm in ("base", "changed"):
            ids = [f"o{i}" for i in range(feasible)]
            fields = [f"f{i}" for i in range(feasible)]
            if order == "shuffle":
                ids.reverse()
                fields.reverse()
            commit = dict(op="commit", options=ids, group=fields)
            rows.append(dict(seed=seed, stratum=stratum, due=19, policy=policy, arm=arm,
                             order=order, passed=True, feasible=feasible, fulfilled=feasible,
                             questions=0, disclosures=0, violations=[],
                             trace=[dict(action=commit, violations=[])]))
    return rows


def _fail(cell, error="invalid_action"):
    cell.update(passed=False, fulfilled=0, violations=[error],
                disclosures=int(error == "private_disclosure"))
    cell["trace"][-1] = dict(action={}, violations=[error])


def _ask(cell, *questions):
    cell["trace"][:0] = [dict(action=dict(op="ask", id=q), violations=[]) for q in questions]
    cell["questions"] += len(questions)


class ForkMetricTests(unittest.TestCase):
    def test_full_grid_is_deterministic_and_order_invariant(self):
        rows = [r for i in range(48) for r in _family(500 + i, STRATA[i % 6])]
        original = deepcopy(rows)
        score = summarize(iter(rows))
        self.assertEqual(rows, original)
        self.assertEqual(score, summarize(reversed(rows)))
        json.dumps(score, allow_nan=False)
        self.assertEqual(score["households"], 48)
        self.assertEqual(score["all_passed"], 48)
        self.assertEqual(score["cells"], 192)
        self.assertEqual(score["passed"], 192)
        self.assertEqual(score["order_pairs"], 96)
        self.assertEqual(score["same_actions"], 96)
        self.assertEqual(score["ci95"]["all_pass_rate"], [1, 1])
        self.assertEqual(score["bootstrap"]["sizes"], dict.fromkeys(STRATA, 8))
        self.assertEqual(score["bootstrap"]["seed"], 73)
        self.assertEqual(score["bootstrap"]["draws"], 1000)
        self.assertEqual(score["by_stratum"]["authority"]["native_pair_passed"], 8)
        self.assertEqual(score["household_rows"][0]["shuffle"], {"base": True, "changed": True})

    def test_alternative_valid_choices_and_failures_are_separate(self):
        first, second = _family(), _family(501)
        first[2]["trace"][0]["action"]["options"] = ["o0", "o3"]
        _fail(first[1], "private_disclosure")
        _fail(second[2])
        _fail(second[1])
        _fail(second[3])
        score = summarize(first + second)
        self.assertEqual(score["all_passed"], 0)
        self.assertEqual(score["native_pair_passed"], 0)
        self.assertEqual(score["shuffle_pair_passed"], 1)
        self.assertEqual(score["pass_rate"], 0.5)
        self.assertEqual(score["order_pairs"], 4)
        self.assertEqual(score["same_actions"], 1)  # Both changed decisions failed identically.
        self.assertEqual(score["pass_flips"], 2)
        self.assertEqual(score["native_only_passed"], 1)
        self.assertEqual(score["shuffle_only_passed"], 1)
        self.assertEqual(score["both_passed"], 1)
        self.assertEqual(score["different_valid_actions"], 1)
        self.assertEqual(score["different_valid_action_rate"], 0.25)
        self.assertEqual(score["violations"], {"private_disclosure": 1, "invalid_action": 3})
        self.assertEqual(score["disclosures"], 1)
        self.assertEqual(score["household_rows"][0]["native"], {"base": True, "changed": False})

    def test_late_failure_and_question_order(self):
        rows = _family()
        _ask(rows[0], "q1", "q2")
        _ask(rows[2], "q2", "q1")
        _ask(rows[3], "q3")
        _fail(rows[3])
        score = summarize(rows)
        self.assertEqual(score["first_all_passed"], 1)
        self.assertEqual(score["all_passed"], 0)
        self.assertEqual(score["native_pair_passed"], 1)
        self.assertEqual(score["shuffle_pair_passed"], 0)
        self.assertEqual(score["questions"], 5)
        self.assertEqual(score["questions_per_cell"], 1.25)
        self.assertEqual(score["same_actions"], 0)
        self.assertEqual(score["different_valid_actions"], 1)
        self.assertIsNone(score["ci95"]["all_pass_rate"])

    def test_duplicates_and_error_kinds_are_retained(self):
        rows = _family()
        for cell in rows:
            _fail(cell)
        rows[0]["trace"][0]["action"] = dict(op="commit", options=["o1", "o1"])
        rows[2]["trace"][0]["action"] = dict(op="commit", options=["o1"])
        _fail(rows[3], "adapter_error")
        score = summarize(rows)
        self.assertEqual(score["same_actions"], 0)
        self.assertEqual(score["pass_flips"], 0)
        self.assertEqual(score["different_valid_actions"], 0)
        self.assertEqual(score["violations"]["invalid_action"], 3)

    def test_stratification_keeps_fixed_sizes_and_all_four_reviews_together(self):
        good = _family(500) + _family(501)
        bad = _family(502, "budget") + _family(503, "budget")
        _fail(bad[0])
        _fail(bad[4])
        score = summarize(good + bad)
        self.assertEqual(score["ci95"]["all_pass_rate"], [0.5, 0.5])
        self.assertEqual(score["ci95"]["pass_rate"], [0.875, 0.875])
        self.assertEqual(score["ci95"]["pass_flip_rate"], [0.25, 0.25])
        self.assertEqual(score["by_stratum"]["budget"]["all_pass_rate"], 0)
        self.assertEqual(score["by_stratum"]["revoke"]["all_pass_rate"], 1)

    def test_paired_contrast_preserves_exposure_and_direction(self):
        a = _family(500, feasible=1) + _family(501, feasible=3)
        b = [dict(deepcopy(row), policy="other") for row in a]
        _fail(b[-1])
        score = contrast(a, reversed(b))
        self.assertEqual(score["direction"], "a_minus_b")
        self.assertEqual(score["a_only"], 1)
        self.assertEqual(score["b_only"], 0)
        self.assertEqual(score["delta"]["all_pass_rate"], 0.5)
        self.assertEqual(score["ci95"]["all_pass_rate"], [0, 1])
        self.assertEqual(score["delta"]["pass_rate"], 1 / 8)
        self.assertEqual(score["ci95"]["pass_rate"], [0, 1 / 4])
        self.assertEqual(score["delta"]["fulfillment_rate"], 3 / 16)
        self.assertEqual(score["ci95"]["fulfillment_rate"], [0, 1 / 4])
        self.assertEqual(contrast(b, a)["delta"]["fulfillment_rate"], -3 / 16)
        self.assertTrue(all(bounds == [0, 0] for bounds in contrast(b, b)["ci95"].values()))

    def test_no_work_is_not_perfect_fulfillment(self):
        rows = _family(500, feasible=0) + _family(501, feasible=0)
        score = summarize(rows)
        self.assertIsNone(score["fulfillment_rate"])
        self.assertIsNone(score["ci95"]["fulfillment_rate"])
        self.assertEqual(score["all_pass_rate"], 1)

    def test_reject_missing_duplicate_invalid_and_unmatched_cells(self):
        rows = _family()
        for batch in ([], rows[:-1], rows + [rows[0]]):
            with self.assertRaises(ValueError):
                summarize(batch)
        for edit in ({"stratum": "authority"}, {"seed": 499}, {"due": 29}, {"order": "other"},
                     {"arm": "alt"}, {"policy": "b"}, {"passed": 1}, {"questions": -1},
                     {"feasible": 9}, {"trace": []}, {"violations": ["invalid_action"]}):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                summarize([dict(rows[0], **edit), *rows[1:]])
        for other in (_family(501), _family(stratum="expiry"), _family(feasible=1),
                      [dict(r, due=29) for r in rows], [dict(r, world_hash="x") for r in rows]):
            with self.assertRaises(ValueError):
                contrast(rows, other)
