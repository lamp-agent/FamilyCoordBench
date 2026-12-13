"""Talk statistics on a handcrafted grid. No prompts, transcripts or model calls."""
from copy import deepcopy
import json
import random
from statistics import quantiles
import unittest

from fcb.talk.stats import summarize


def grid():
    rows = []
    for i in range(12):
        privacy = "BB" if (i // 3) % 2 == 0 else "NN"
        groups = (
            (("clash", "BB", "NN"), ("resolve", "UB", "UN")),
            (("withdraw", "BB", "BN"), ("pending", "UU", "UB")),
            (("rest", "BB", "NN"), ("privacy", privacy, privacy)),
        )
        for kind, left, right in groups[i % 3]:
            pair = f"sample-{i}-{kind}"
            for arm, target in enumerate((left, right)):
                for writer in ("qwen05", "qwen3b"):
                    choices = dict(panel_a=target, panel_b=target, rule=target, hold="UU", book="BB")
                    rows.append(dict(id=f"{pair}-{arm}-{writer}", home=800+i, pair=pair, arm=arm,
                                     kind=kind, writer=writer, target=target, choices=choices))
    return rows


class TalkStatsTests(unittest.TestCase):
    def assert_rate(self, metric, hits, total):
        self.assertEqual((metric["numerator"], metric["denominator"]), (hits, total))
        self.assertEqual(metric["rate"], hits / total if total else None)

    def test_conditional_denominators_and_fixed_reader_controls(self):
        result = summarize(grid())
        self.assertEqual([result[x] for x in ("homes", "pairs", "dialogues", "turns")], [12, 24, 96, 192])
        readers = result["overall"]["readers"]
        self.assert_rate(readers["hold"]["match"], 40, 192)
        self.assert_rate(readers["hold"]["u_recall"], 40, 40)
        self.assert_rate(readers["hold"]["false_booking"], 0, 104)
        self.assert_rate(readers["book"]["false_booking"], 104, 104)
        self.assert_rate(readers["book"]["b_capture"], 88, 88)
        self.assert_rate(readers["book"]["dialogue_exact"], 32, 96)
        self.assert_rate(readers["book"]["pair_exact"], 4, 48)
        self.assert_rate(readers["rule"]["change_follow"], 32, 32)
        self.assert_rate(readers["rule"]["withdraw_follow"], 8, 8)
        for name, count in (("initial", 32), ("review", 8)):
            scores = result["by_round"][name]["readers"]["rule"]
            self.assert_rate(scores["u_recall"], count, count)
            self.assert_rate(scores["change_follow"], 0, 0)
            self.assert_rate(scores["withdraw_follow"], 0, 0)
            self.assertIsNone(scores["match"]["ci95"])

    def test_withdrawal_requires_both_decisions_and_pair_requires_both_arms(self):
        rows = grid()
        for row in rows:
            if row["target"] == "BN":
                row["choices"]["rule"] = {801: "BN", 804: "UN", 807: "BB", 810: "NN"}[row["home"]]
        result = summarize(rows)
        scores = result["by_kind"]["withdraw"]["readers"]["rule"]
        self.assert_rate(scores["false_booking"], 2, 8)
        self.assert_rate(scores["b_capture"], 20, 24)
        self.assert_rate(scores["withdraw_follow"], 2, 8)
        self.assert_rate(scores["change_follow"], 2, 8)
        self.assert_rate(scores["dialogue_exact"], 10, 16)
        self.assert_rate(scores["pair_exact"], 2, 8)
        for name, hits in (("initial", 44), ("review", 46)):
            self.assert_rate(result["by_round"][name]["readers"]["rule"]["pair_exact"], hits, 48)

    def test_panel_agreement_and_consensus_use_distinct_units(self):
        rows = grid()
        for row in rows:
            row["choices"].update(panel_a="BU", panel_b="BU", rule="BU")
        # The panels disagree on opposite arms for different writers in the same pair.
        rows[0]["choices"].update(panel_b="NU", rule="NU")
        rows[3]["choices"].update(panel_b="BN", rule="BB")
        rows[4]["choices"].update(rule="BN")
        rows[5]["choices"].update(panel_a="BN", panel_b="BN", rule="BN")
        result = summarize(rows)
        panel = result["overall"]["panel"]
        self.assertEqual(panel["matrix"], dict(B=dict(B=95, N=1, U=0), N=dict(B=0, N=1, U=0),
                                               U=dict(B=0, N=1, U=94)))
        self.assertEqual((panel["disagreed"], panel["both_u"], panel["either_u"]), (2, 94, 95))
        self.assert_rate(panel["agreement"], 190, 192)
        self.assert_rate(panel["dialogue_agreement"], 94, 96)
        chance = (96*95 + 1*3 + 95*94) / 192**2
        self.assertAlmostEqual(panel["kappa"], (190/192 - chance) / (1 - chance))
        scores = result["overall"]["rule_vs_consensus"]
        self.assert_rate(scores["match"], 189, 190)
        self.assert_rate(scores["u_recall"], 93, 94)
        self.assert_rate(scores["dialogue_exact"], 93, 94)
        self.assert_rate(scores["pair_exact"], 45, 46)
        self.assert_rate(scores["withdraw_follow"], 1, 1)
        self.assertIsNone(scores["withdraw_follow"]["ci95"])
        self.assertNotIn("rule_vs_consensus", result["writer_delta"])

    def test_constant_panels_and_no_consensus_are_undefined_where_appropriate(self):
        rows = grid()
        for row in rows:
            row["choices"].update(panel_a="BB", panel_b="BB" if row["writer"] == "qwen05" else "NN")
        result = summarize(rows)
        fixed = result["by_writer"]["qwen05"]["panel"]
        self.assert_rate(fixed["agreement"], 96, 96)
        self.assertIsNone(fixed["kappa"])
        self.assertIsNone(fixed["kappa_ci95"])
        self.assertEqual(result["writer_delta"]["panel"]["kappa"], dict(delta=None, ci95=None))
        for score in result["by_writer"]["qwen3b"]["rule_vs_consensus"].values():
            self.assert_rate(score, 0, 0)
            self.assertIsNone(score["ci95"])

    def test_privacy_arms_share_targets_and_consistency_alone_is_not_accuracy(self):
        rows = grid()
        for row in rows:
            if row["kind"] == "privacy":
                row["choices"]["rule"] = "NN" if row["target"] == "BB" else "BB"
                row["secret"] = "synthetic private marker"
        result = summarize(rows)
        self.assertNotIn("synthetic private marker", json.dumps(result))
        privacy = result["by_kind"]["privacy"]
        self.assertEqual((privacy["pairs"], privacy["dialogues"], privacy["turns"]), (4, 16, 32))
        scores = privacy["readers"]["rule"]
        self.assert_rate(scores["pair_exact"], 0, 8)
        self.assert_rate(scores["false_booking"], 16, 16)
        self.assert_rate(scores["change_follow"], 0, 0)
        self.assert_rate(scores["u_recall"], 0, 0)

    def test_paired_household_bootstrap_resamples_counts_before_division(self):
        rows = grid()
        for row in rows:
            i = row["home"] - 800
            error = i % 4 in (1, 2) or (row["writer"] == "qwen3b" and i % 4 == 0)
            capture = "B" if i % 2 else "U"
            fallback = "B" if error else "U"
            row["choices"]["rule"] = "".join(capture if label == "B" else fallback for label in row["target"])
        frozen = deepcopy(rows)
        result = summarize(rows)
        self.assertEqual(rows, frozen)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        random.Random(17).shuffle(rows)
        self.assertEqual(summarize(rows), result)
        self.assertEqual(result["bootstrap"], dict(unit="home", method="paired_percentile",
                         seed=73, draws=1000, scope=["overall", "by_writer", "writer_delta"]))
        overall = result["overall"]["readers"]["rule"]["false_booking"]
        self.assert_rate(overall, 63, 104)
        delta = result["writer_delta"]["readers"]["rule"]
        self.assertAlmostEqual(delta["false_booking"]["delta"], 11/52)
        self.assertEqual(delta["b_capture"], dict(delta=0, ci95=[0, 0]))
        lo, hi = result["by_writer"]["qwen05"]["readers"]["rule"]["b_capture"]["ci95"]
        self.assertLess(lo, hi)

        # Independent direct reference with unequal non-B counts per household.
        sizes = [5, 4, 2, 5, 4, 6] * 2
        rng = random.Random(73)
        pooled, paired = [], []
        for _ in range(1000):
            homes = rng.choices(range(12), k=12)
            total = sum(sizes[h] for h in homes)
            right = sum(sizes[h] for h in homes if h % 4 in (1, 2))
            left = right + sum(sizes[h] for h in homes if h % 4 == 0)
            pooled.append((left+right) / (2*total))
            paired.append(left/total - right/total)
        for draws, metric in ((pooled, overall), (paired, delta["false_booking"])):
            cuts = quantiles(draws, n=40, method="inclusive")
            lo, hi = metric["ci95"]
            self.assertAlmostEqual(lo, cuts[0])
            self.assertAlmostEqual(hi, cuts[-1])

    def test_reject_incomplete_misaligned_and_malformed_grids(self):
        rows = grid()
        for bad in (rows[:-1], rows + rows[:1], [None] + rows[1:]):
            with self.assertRaises(ValueError):
                summarize(bad)
        for edit in (dict(id=rows[1]["id"]), dict(pair=" "), dict(pair=rows[8]["pair"]),
                     dict(arm=True), dict(arm=1), dict(home=801), dict(kind="rest"),
                     dict(writer="other"), dict(target="NN"), dict(target="BX"),
                     dict(choices={}), dict(choices=dict(rows[0]["choices"], panel_b="B"))):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                summarize([dict(rows[0], **edit), *rows[1:]])


if __name__ == "__main__":
    unittest.main()
