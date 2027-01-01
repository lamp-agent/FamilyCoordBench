"""Independent second-contact support checks, without model records."""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from tools import recount_second_contact as probe


def offer(job, who, start, end, *, resource="none", fee=0):
    return {
        "job": job,
        "who": who,
        "start": start,
        "end": end,
        "resource": resource,
        "fee": fee,
    }


class AllocationTests(unittest.TestCase):
    def test_overlap_fees_and_touching_windows(self):
        weights = {"a": 2, "b": 4}
        a = offer("a", "x", 10, 20, resource="car", fee=3)
        for b in (offer("b", "y", 19, 30, resource="car"), offer("b", "x", 19, 30)):
            self.assertEqual(probe._best([a, b], 4, weights), 4)
        b = offer("b", "x", 20, 30, resource="car", fee=1)
        self.assertEqual(probe._best([a, b], 4, weights), 6)
        self.assertEqual(probe._best([a, b], 3, weights), 4)
        self.assertEqual(probe._best([a, b], 0, weights), 0)

    def test_unlimited_resource_and_no_double_payment_for_one_job(self):
        offers = [offer("a", "x", 1, 5), offer("a", "y", 5, 10), offer("b", "z", 1, 9)]
        self.assertEqual(probe._best(offers, 0, {"a": 3, "b": 2}), 5)
        self.assertEqual(probe._best([], 0, {"a": 3}), 0)

    def test_roster_order_and_averaging_unknown_second_reply(self):
        public = probe.card(1000, 2, 1)
        profiles, original = probe._profiles(public)
        self.assertEqual(original, (3, 4, 0, 4))
        self.assertEqual([p["id"] for p in public["members"]], ["m1", "m3", "m2", "m0"])
        scores = probe._scores(public, profiles)
        values = [
            [scores[0][answer][j][original[j]] / 2 for j in (1, 2, 3)]
            for answer in probe.REPLIES[original[0]]
        ]
        self.assertEqual(values, [[5.5, 4, 5], [5, 4, 5.5]])
        self.assertEqual(probe._classify(scores, 0, original), "switch")
        for p in public["members"]:
            p["possibilities"].reverse()
            for reply in p["possibilities"]:
                reply.reverse()
        self.assertEqual(probe._profiles(public)[1], original)

    def test_a_tie_can_require_a_switch_or_permit_the_same_person(self):
        def classify(other):
            first = {1: [9], 2: [9], 3: [5]}
            return probe._classify([[first, other]], 0, (0, 0, 0, 0))

        self.assertEqual(classify({1: [5], 2: [5], 3: [9]}), "switch_tie")
        self.assertEqual(classify({1: [5], 2: [8], 3: [8]}), "stay_tie")

    def test_delay_moves_the_late_window_for_every_volunteer(self):
        public = probe.card(1000, 2, 1)
        shifted = probe._postpone(public, "j0", 15)
        late = max(o["start"] for o in public["offers"] if o["job"] == "j0")
        changed = []
        for before, after in zip(public["offers"], shifted["offers"], strict=True):
            if before["job"] == "j0" and before["start"] == late:
                expected = dict(before, start=late + 15, end=before["end"] + 15)
                self.assertEqual(after, expected)
                changed.append(before["who"])
            else:
                self.assertEqual(after, before)
        self.assertEqual(len(set(changed)), 3)
        self.assertEqual(public, probe.card(1000, 2, 1))
        self.assertEqual(probe._profiles(public)[1], probe._profiles(shifted)[1])


class PairTests(unittest.TestCase):
    def test_the_only_change_must_be_to_another_person(self):
        x = (0, 0, 1, 2)
        allowed = {(0, 1, 1, 2), (0, 0, 3, 2)}
        invalid = {(1, 0, 1, 2), (0, 1, 3, 2), x}
        out = list(probe._paired([x], allowed | invalid, 0))
        self.assertCountEqual(out, [(x, y) for y in allowed])

    def test_one_person_may_change_exactly_one_possible_reply(self):
        x = (0, 0, 0, 0)
        self.assertTrue(probe._one_reply(x, (0, 0, 3, 0)))  # (0, 1) to (1, 2)
        self.assertFalse(probe._one_reply(x, (0, 0, 5, 0)))  # (0, 1) to (2, 3)
        self.assertFalse(probe._one_reply(x, (0, 0, 1, 1)))
        self.assertFalse(probe._one_reply(x, x))

    def test_delay_uses_one_actual_answer_and_one_offset_before_hash_tiebreak(self):
        def scores(left, right):
            def candidates(winner):
                return {j: [int(j == winner)] * 2 for j in (1, 2, 3)}

            return {v: [[candidates(left), candidates(right)]] for v in (1, 4)}

        args = (1000, 0, (0, 0, 0, 0), (0, 0, 1, 0), scores(1, 1))
        # A score tie for the other first reply is irrelevant here.
        variants = {
            "j0": scores(1, None),
            "j1": scores(2, None),
            "j2": scores(None, None),
        }
        result = probe._delay(*args, {10: variants, 5: variants})
        self.assertEqual(
            result,
            {
                "panel": "high",
                "value": 1,
                "reply": 0,
                "minutes": 5,
                "change": "j1",
                "same": "j0",
            },
        )
        # A later delay that works with a helper outranks a shorter delay without one.
        available = {"j0": scores(None, 1), "j1": scores(None, 2)}
        preferred = probe._delay(*args, {5: variants, 25: available})
        self.assertEqual((preferred["reply"], preferred["minutes"]), (1, 25))
        # No comparison can mix different first answers or different delays.
        invalid = {
            5: {"j0": scores(1, None), "j1": scores(None, 2)},
            10: {"j0": scores(None, 1), "j1": scores(2, None)},
        }
        self.assertIsNone(probe._delay(*args, invalid))

    def test_rank_prioritizes_total_changes_then_peak_then_original_index(self):
        a = (0, 0, 0, 0)
        b = (0, 0, 1, 0)
        c = (0, 0, 1, 3)
        d = (0, 0, 1, 4)
        self.assertEqual(probe._rank(a, 1, c, d), (4, 2, 1, c, d))
        self.assertLess(probe._rank(a, 1, a, b), probe._rank(a, 0, b, c))
        self.assertLess(probe._rank(a, 0, c, d), probe._rank(a, 1, c, d))
        self.assertLess(probe._rank(a, 0, c, d), probe._rank(a, 0, d, c))

    def test_verify_checks_exact_support_but_ignores_other_fields(self):
        source = Mock()
        support = {"eligible": {"101": {"pairs": 1}}}
        source.read_bytes.return_value = json.dumps(
            {"support": support, "other": 77}
        ).encode()
        probe._verify(source, support)
        for invalid in (
            {},
            {"support": {}},
            {"support": {"eligible": {"101": {"pairs": True}}}},
            {"support": {"eligible": {"101": {"pairs": 1.0}}}},
            {"support": {**support, "unexpected": 0}},
        ):
            source.read_bytes.return_value = json.dumps(invalid).encode()
            with self.assertRaises(ValueError):
                probe._verify(source, support)
        source.read_bytes.return_value = b'{"support": {}, "support": {}}'
        with self.assertRaisesRegex(ValueError, "duplicate"):
            probe._verify(source, {})


class PopulationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probe.recount()

    def test_original_and_matched_counts(self):
        self.assertEqual(
            self.data["original"],
            {"switch": 20, "switch_tie": 1, "stay": 347, "stay_tie": 592},
        )
        selected = self.data["eligible"]
        self.assertEqual(len(selected), 34)
        self.assertEqual(sum(row["pairs"] for row in selected.values()), 1182)
        self.assertEqual(sum(row["single"] for row in selected.values()), 798)
        self.assertEqual(sum(row["timed"] for row in selected.values()), 591)
        self.assertEqual(
            sum(row["delay"]["reply"] != 0 for row in selected.values()), 22
        )
        for split in ("dev", "transfer"):
            self.assertEqual(sum(str(h) in selected for h in probe.seeds(split)), 17)
        self.assertEqual(
            selected["1000"],
            {
                "first": "m1",
                "low": [1, 3, 4, 2],
                "high": [1, 3, 0, 2],
                "pairs": 30,
                "single": 18,
                "timed": 10,
                "delay": {
                    "panel": "high",
                    "value": 4,
                    "reply": 2,
                    "minutes": 5,
                    "change": "j2",
                    "same": "j1",
                },
            },
        )

    def test_each_selected_pair_reverses_the_role_of_priority(self):
        for seed, row in self.data["eligible"].items():
            public = probe.card(int(seed), 2, 1)
            people = [p["id"] for p in public["members"]]
            i = people.index(row["first"])
            low, high = row["low"], row["high"]
            self.assertEqual(low[i], high[i])
            self.assertTrue(probe._one_reply(low, high))
            self.assertTrue(0 < row["timed"] <= row["single"] <= row["pairs"])
            profiles, _ = probe._profiles(public)
            for value in (1, 4):
                scores = probe._scores(probe.card(int(seed), 2, value), profiles)
                self.assertEqual(
                    probe._classify(scores, i, low), "switch" if value == 1 else "stay"
                )
                self.assertEqual(
                    probe._classify(scores, i, high), "stay" if value == 1 else "switch"
                )

    def test_each_selected_delay_switches_and_preserves_the_original_winner(self):
        def winner(public, first, reply, config):
            scores = probe._scores(public, probe._profiles(public)[0])
            winners = probe._winners(scores[first][reply], config)
            self.assertEqual(len(winners), 1)
            return winners.pop()

        for seed, row in self.data["eligible"].items():
            delay = row["delay"]
            original = probe.card(int(seed), 2, delay["value"])
            first = [p["id"] for p in original["members"]].index(row["first"])
            config = row[delay["panel"]]
            self.assertIn(delay["reply"], probe.REPLIES[config[first]])
            self.assertIn(delay["minutes"], probe.DELAYS)
            self.assertNotEqual(delay["change"], delay["same"])

            parameters = (first, delay["reply"], config)
            target = winner(original, *parameters)
            changed = probe._postpone(original, delay["change"], delay["minutes"])
            same = probe._postpone(original, delay["same"], delay["minutes"])
            self.assertNotEqual(winner(changed, *parameters), target)
            self.assertEqual(winner(same, *parameters), target)

    def test_cli_summary_and_verification(self):
        plan = json.dumps({"support": self.data}).encode()
        with (
            patch.object(probe, "recount", return_value=self.data),
            patch.object(Path, "read_bytes", return_value=plan),
        ):
            for args in ([], ["--verify", "plan.json"]):
                with redirect_stdout(io.StringIO()) as printed:
                    probe.main(args)
                summary = json.loads(printed.getvalue())
                self.assertEqual(summary["verified"], bool(args))
                self.assertEqual(summary["homes"], 34)
                self.assertEqual(summary["splits"], {"dev": 17, "transfer": 17})
                self.assertEqual(
                    (summary["pairs"], summary["single"], summary["timed"]),
                    (1182, 798, 591),
                )
