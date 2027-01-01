"""In-memory cases for the paired outcome count. No archived measurements required."""

import json
import unittest
from contextlib import ExitStack
from io import BytesIO
from itertools import product
from pathlib import Path
from unittest.mock import patch

from familycoordbench.analysis import paired_outcomes as p
from familycoordbench.records import digest, encode


class PairedOutcomesTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        for module in (p.instructions, p.intentions, p.pipeline):
            stack.enter_context(patch.object(module, "GGUF", ("m",)))
        for module in (p.recovery, p.contacts, p.forecast):
            stack.enter_context(patch.object(module, "MODELS", ("m",)))

    def test_same_totals_can_mask_opposite_changes(self):
        a = p._metric({"A": 1, "B": 0, "C": 1}, 2, 3)
        b = p._metric({"C": 1, "B": 1, "A": 0}, 2, 3)
        sides = [{"pipeline": {"m": {"served": metric}}} for metric in (a, b)]
        with (
            patch.object(Path, "read_bytes", return_value=b"{}"),
            patch.object(p, "PIPELINE_SHA256", digest({})),
            patch.object(p, "_side", side_effect=sides),
        ):
            report = p.compare(Path("a"), Path("b"))
        counts = report["pipeline"]["m"]["served"]
        self.assertEqual(
            counts,
            {
                "left": 2,
                "right": 2,
                "units": 3,
                "weight": 1,
                "total": 3,
                "higher": 1,
                "lower": 1,
                "same": 1,
                "higher_is_better": 1,
            },
        )
        self.assertTrue(all(type(v) is int for v in counts.values()))
        self.assertEqual(report, json.loads(json.dumps(report)))
        with self.assertRaisesRegex(ValueError, "unmatched"):
            p._pair(a, p._metric({"A": 1, "B": 0, "D": 1}, 2, 3))
        with self.assertRaisesRegex(ValueError, "unmatched"):
            p._pair(a, p._metric(b.values, 2, 3, cost=True))

    def test_mismatched_plans_and_pipeline_source_are_rejected(self):
        with (
            patch.object(Path, "read_bytes", side_effect=[b"{}", b'{"changed":1}']),
            self.assertRaises(ValueError),
        ):
            p.compare(Path("a"), Path("b"))
        plans = {
            "instructions": {},
            "intentions": {},
            "pipeline": {
                "source_plans": {"instructions": digest({}), "intentions": digest({})}
            },
        }
        binding = {
            "messages_sha256": p.intentions.MESSAGES_SHA256,
            "manifests_sha256": {"instructions": "ok", "intentions": "different"},
        }
        with (
            patch.object(p.models, "_load", return_value=({}, "ok")),
            patch.object(Path, "read_bytes", return_value=encode(binding)),
            self.assertRaisesRegex(ValueError, "reader archives"),
        ):
            p._side(Path("a"), plans)

    def test_instruction_recounts_both_orders_and_excludes_rewrite_and_mask(self):
        card = p.templates()[0]
        # Rotating the options left changes the correct letters from ABC to CAB.
        answers = {
            (lang, card["id"], order, variant): (
                "C" if variant < 0 else letters[variant]
            )
            for lang in ("en", "zh")
            for variant in (-1, 0, 1, 2)
            for order, letters in (
                ("original", "ABC"),
                ("rotate", "CAB"),
                ("rewrite", "AAA"),
            )
        }
        answers["en", card["id"], "rotate", 2] = "C"
        official = {
            "m": {"groups": {"all": {"templates": 2, "both_orders_all_three": 1}}}
        }
        with (
            patch.object(p, "templates", return_value=[card]),
            patch.object(p.rotation, "_read", return_value=answers),
        ):
            stats = p._instructions(Path("dummy"), official)["m"][
                "both_orders_all_three"
            ]
        self.assertEqual(stats.values, {("zh", card["id"]): 1, ("en", card["id"]): 0})

    def test_intentions_restore_all_script_slots_by_hash(self):
        bank = p.scripted()
        rows = []
        for lang, style, intent in p.voices.items():
            for order, meanings in p.intentions.ORDERS.items():
                wanted = p.intentions.TARGETS[intent]
                if (lang, style, intent, order) == ("en", "brief", "yes", "rotate"):
                    wanted = "check"
                rows.append(
                    encode(
                        {
                            "key": [lang, digest(bank[lang][style][intent]), order],
                            "record": {"choice": "ABCD"[meanings.index(wanted)]},
                        }
                    )
                )
        rows.append(
            encode(
                {"key": ["en", digest("Extra"), "original"], "record": {"choice": "A"}}
            )
        )
        official = {
            "m": {"by_source": {"script": {"cells": 48, "both_orders_match": 47}}}
        }
        with patch.object(
            Path, "open", return_value=BytesIO(b"\n".join(reversed(rows)))
        ):
            metric = p._intentions(Path("dummy"), official)["m"][
                "script_both_orders_match"
            ]
        self.assertEqual(len(metric.values), 48)
        self.assertEqual(
            [k for k, v in metric.values.items() if not v], [("en", "brief", "yes")]
        )

    def test_recovery_requires_both_faults_for_the_same_home_and_order(self):
        homes = (12, 24)
        rows = [
            {
                "model": "m",
                "spec": [h, order, fault],
                "scores": {
                    "clean": int(h == 12 and order == "original" or fault == "after")
                },
            }
            for h, order, fault in product(homes, p.recovery.ORDERS, p.recovery.FAULTS)
        ]
        official = {
            "m": {
                "orders": {
                    "original": {"episodes": 4, "both_clean": 1},
                    "rotate": {"episodes": 4, "both_clean": 0},
                }
            }
        }
        metrics = p._recovery(reversed(rows), official, homes)["m"]
        self.assertEqual(metrics["both_clean_original"].values, {12: 1, 24: 0})
        self.assertEqual(metrics["both_clean_rotate"].values, {12: 0, 24: 0})
        for bad in (rows[:-1], rows[:-1] + rows[:1]):
            with self.assertRaises(ValueError):
                p._recovery(bad, official, homes)

    def test_contact_regret_is_paired_after_averaging_the_four_settings(self):
        homes = (10, 20)
        rows = []
        for h, v, order in product(homes, p.contacts.VALUES, p.contacts.ORDERS):
            regret = int(h == 20 or v == 4)
            rows.append(
                {
                    "policy": "m",
                    "spec": [h, v, order],
                    "ceiling": 16,
                    "regret": regret,
                    "rows": [{"points": int(i >= regret)} for i in range(16)],
                    "points": 16 - regret,
                }
            )
        official = {
            "policies": {"m": {"all": {"regret": 6, "calendars": 128, "cards": 8}}}
        }
        old = p._contacts(rows, official, homes)["m"]["regret"]
        self.assertEqual(old.values, {10: 2, 20: 4})
        for r in rows:
            r["spec"][0] = 30 - r["spec"][0]
        new = p._contacts(reversed(rows), official, homes)["m"]["regret"]
        self.assertEqual(
            p._pair(old, new),
            {
                "left": 6,
                "right": 6,
                "total": 128,
                "units": 2,
                "weight": 64,
                "higher": 1,
                "lower": 1,
                "same": 0,
                "higher_is_better": 0,
            },
        )
        rows[0]["rows"].pop()
        with self.assertRaisesRegex(ValueError, "calendar"):
            p._contacts(rows, official, homes)

    def test_forecast_pairs_each_goal_in_tenths_even_with_one_visible_menu(self):
        case = {
            "home": 100,
            "rotation": 0,
            "maxima": {"clean": 8, "agreed_clean": 6},
            "values": {
                "x": {"clean": 8, "agreed_clean": 1},
                "y": {"clean": 6, "agreed_clean": 6},
            },
        }
        plan = {"homes": [100], "rotations": 1}

        def outcome(who):
            choices, targets = [], {}
            for target in p.forecast.TARGETS:
                credit = case["values"][who][target]
                gap = case["maxima"][target] - credit
                targets[target] = {
                    "all": {
                        "credit": credit * 4,
                        "gap": gap * 4,
                        "choices": 4,
                        "weight": 40,
                    }
                }
                for lang, order in product(p.forecast.LANGUAGES, p.forecast.ORDERS):
                    choices.append(
                        {
                            "language": lang,
                            "target": target,
                            "order": order,
                            "who": who,
                            "prompt": "p",
                            "credit": credit,
                            "gap": gap,
                            "ceiling": case["maxima"][target],
                        }
                    )
            data = {"m": {"all": {"targets": targets}}}
            return p._forecast(
                [{"model": "m", "case": case, "choices": choices}], data, plan
            )["m"]

        a, b = outcome("x"), outcome("y")
        gap = p._pair(a["clean_gap"], b["clean_gap"])
        self.assertEqual(
            gap,
            {
                "left": 0,
                "right": 8,
                "total": 40,
                "units": 4,
                "weight": 10,
                "higher": 4,
                "lower": 0,
                "same": 0,
                "higher_is_better": 0,
            },
        )
        self.assertEqual(p._pair(a["clean_credit"], b["clean_credit"])["lower"], 4)
        self.assertEqual(
            p._pair(a["agreed_clean_credit"], b["agreed_clean_credit"])["higher"], 4
        )
        self.assertEqual(
            p._pair(a["agreed_clean_gap"], b["agreed_clean_gap"])["lower"], 4
        )
        case["maxima"]["clean"] += 1
        with self.assertRaisesRegex(ValueError, "forecast credit"):
            outcome("x")

    def test_pipeline_uses_script_both_and_tracks_service_and_compliance_separately(
        self,
    ):
        plan = {
            "cohort": [
                {"home": 10, "case": "steady"},
                {"home": 20, "case": "stand_down"},
            ],
            "run_order": [
                ["m/both", "rotate"],
                ["rules", "original"],
                ["m/both", "original"],
            ],
        }
        paths = [
            {"scores": {"served": s, "clean": c}} for s, c in ((0, 0), (1, 0), (1, 1))
        ]
        rows = [
            {
                "source": "script",
                "need": "service",
                "language": lang,
                "home": 10,
                "paths": paths,
                "runs": [{"path": i} for i in runs],
            }
            for lang, runs in (("zh", [2, 0, 1]), ("en", [0, 1, 2]))
        ]
        rows.extend(
            [dict(rows[0], source="qwen05"), dict(rows[1], home=20, need="cancelled")]
        )
        official = {"m/both": {"served": 3, "service_clean": 2, "service_days": 4}}
        a = p._pipeline(rows, official, plan)["m"]
        self.assertEqual(a["served"].values[10, "zh", "original"], 1)
        self.assertEqual(a["service_clean"].values[10, "zh", "original"], 0)
        self.assertEqual(len(a["served"].values), 4)
        # A different ordering of compressed paths still describes the same episodes.
        for row in rows[:2]:
            row["paths"] = paths[::-1]
            row["runs"] = [{"path": 2 - r["path"]} for r in row["runs"]]
        self.assertEqual(a, p._pipeline(reversed(rows), official, plan)["m"])
        for field in ("served", "service_clean", "service_days"):
            bad = {"m/both": dict(official["m/both"], **{field: 1})}
            with self.assertRaisesRegex(ValueError, "official"):
                p._pipeline(rows, bad, plan)
        rows[0]["runs"][0]["path"] = -1
        with self.assertRaisesRegex(ValueError, "trajectory index"):
            p._pipeline(rows, official, plan)


if __name__ == "__main__":
    unittest.main()
