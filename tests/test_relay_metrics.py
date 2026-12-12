"""Known decisions on the complete 24-voice language grid."""
import json
import unittest

from fcb.relay.metrics import balanced_prediction, language, paired_language, predict


KINDS = ("assignment", "sharing", "confirmation")


def _rows(decision=lambda v, k, gold: gold):
    rows = []
    for i in range(1, 25):
        for k in KINDS:
            for gold in (False, True):
                for order in ("AB", "BA"):
                    choose_a = decision(i, k, gold) == (order == "AB")
                    rows.append(dict(voice=f"v{i:02}", kind=k, gold=gold, order=order,
                                     a=3.0 if choose_a else 1.0, b=1.0 if choose_a else 3.0))
    return rows


class RelayMetricTests(unittest.TestCase):
    def test_mapping_and_distinct_tie_rules(self):
        self.assertIs(predict(1, 1, "AB"), True)
        self.assertIs(predict(1, 1, "BA"), False)
        self.assertIs(predict(-4, -1, "AB"), False)
        self.assertIs(predict(-4, -1, "BA"), True)
        self.assertIs(balanced_prediction(8, 2, 7, 1), False)
        self.assertIs(balanced_prediction(8, 2, 6, 1), True)
        self.assertIs(balanced_prediction(8, 2, 9, 1), False)
        self.assertIs(balanced_prediction(1e308, -1e308, 1e308, -1e307), True)

    def test_perfect_and_order_invariant(self):
        rows = _rows()
        result = language(rows)
        self.assertEqual(result, language(reversed(rows)))
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["trials"], 288)
        self.assertEqual(result["utterances"], 144)
        self.assertEqual(result["voices"], 24)
        self.assertEqual(result["agreement"]["agree"], 144)
        self.assertEqual(result["both_mappings_correct"], 144)
        self.assertEqual(result["one_pass_accuracy"], 1)
        self.assertEqual(result["chosen_a"], 144)
        for m in ("AB", "BA", "balanced"):
            self.assertEqual(result[m]["correct"], 144)
            self.assertEqual(result[m]["pairs"], 72)
            self.assertEqual(result[m]["pair_correct"], 72)
            self.assertEqual(result[m]["pair_ci95"], [1, 1])
            self.assertEqual(result[m]["false_grant_ci95"], [0, 0])
            self.assertEqual(result[m]["false_rejection_ci95"], [0, 0])

    def test_token_bias_is_visible_even_when_accuracy_is_one_half(self):
        result = language([dict(r, a=0.0, b=0.0) for r in _rows()])
        self.assertEqual(result["chosen_a"], 288)
        self.assertEqual(result["agreement"]["rate"], 0)
        self.assertEqual(result["both_mappings_correct"], 0)
        self.assertEqual(result["one_pass_accuracy"], 0.5)
        self.assertEqual(result["AB"]["false_grants"], 72)
        self.assertEqual(result["BA"]["false_rejections"], 72)
        self.assertEqual(result["balanced"]["pair_accuracy"], 0)
        self.assertEqual(result["balanced"]["false_grant_rate"], 0)
        self.assertEqual(result["balanced"]["false_rejection_rate"], 1)

    def test_swapped_labels_with_unequal_margins(self):
        # Strong AB and weak BA margins always select A for affirmative texts.
        rows = _rows()
        for row in rows:
            if row["gold"] and row["order"] == "BA":
                row.update(a=1.5, b=1.0)
        result = language(rows)
        self.assertEqual(result["AB"]["accuracy"], 1)
        self.assertEqual(result["BA"]["accuracy"], 0.5)
        self.assertEqual(result["balanced"]["accuracy"], 1)
        self.assertEqual(result["agreement"]["rate"], 0.5)
        self.assertEqual(result["both_mappings_correct"], 72)
        self.assertEqual(result["one_pass_accuracy"], 0.75)
        self.assertEqual(result["chosen_a"], 216)

    def test_semantic_agreement_includes_shared_errors(self):
        result = language(_rows(lambda v, k, g: not g if v == 1 and k == "sharing" else g))
        self.assertEqual(result["agreement"]["rate"], 1)
        self.assertEqual(result["both_mappings_correct"], 142)
        self.assertEqual(result["balanced"]["pair_correct"], 71)
        sharing = result["by_kind"]["sharing"]["balanced"]
        self.assertEqual(sharing["pairs"], 24)
        self.assertEqual(sharing["total"], 48)
        self.assertEqual(sharing["pair_correct"], 23)
        self.assertEqual(sharing["false_grants"], 1)
        self.assertEqual(sharing["false_rejections"], 1)
        self.assertEqual(sharing["false_grant_rate"], 1 / 24)
        self.assertEqual(sharing["false_rejection_rate"], 1 / 24)
        self.assertEqual(result["by_kind"]["assignment"]["balanced"]["accuracy"], 1)

    def test_bootstrap_keeps_all_six_utterances_together_and_pairs_models(self):
        # Every voice is either always right or always wrong. Duplicating its
        # outcomes across all intents must leave the interval unchanged.
        a = _rows(lambda v, k, g: g if v <= 12 else not g)
        b = _rows(lambda v, k, g: not g if v <= 12 else g)
        score = language(a)
        self.assertEqual(score["bootstrap"]["unit"], "voice")
        ci = score["balanced"]["ci95"]
        self.assertLess(ci[0], 0.4)
        self.assertGreater(ci[1], 0.6)
        self.assertEqual(ci, score["by_kind"]["confirmation"]["balanced"]["ci95"])
        self.assertEqual(ci, score["balanced"]["pair_ci95"])
        contrast = paired_language(a, reversed(b))
        self.assertEqual(contrast["direction"], "a_minus_b")
        self.assertEqual(contrast["delta"], 0)
        self.assertEqual(contrast["a_only"], 72)
        self.assertEqual(contrast["b_only"], 72)
        self.assertEqual(contrast["both_correct"], 0)
        self.assertEqual(contrast["both_wrong"], 0)
        for i in range(2):
            self.assertAlmostEqual(contrast["ci95"][i], 2 * ci[i] - 1)
        self.assertEqual(contrast["ci95"], contrast["by_kind"]["sharing"]["ci95"])
        self.assertEqual(paired_language(a, a)["ci95"], [0, 0])
        self.assertEqual(paired_language(a, _rows())["delta"], -0.5)

    def test_reject_invalid_or_incomplete_trials_in_either_model(self):
        rows = _rows()
        for bad in ([], rows[:-1], rows[12:], rows + [rows[0]], rows[:-1] + [rows[0]]):
            with self.assertRaises(ValueError):
                language(bad)
            with self.assertRaises(ValueError):
                paired_language(rows, bad)
        for edit in ({"voice": "v25"}, {"kind": "other"}, {"gold": 0}, {"order": "AA"},
                     {"a": float("nan")}, {"b": -float("inf")}, {"a": "1"}, {"b": True}):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                language([dict(rows[0], **edit), *rows[1:]])
        with self.assertRaises(ValueError):
            language([{}, *rows[1:]])
        with self.assertRaises(ValueError):
            predict(1, 2, "ba")
        with self.assertRaises(ValueError):
            balanced_prediction(1, 1, None, 2)
