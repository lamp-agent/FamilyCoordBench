"""Check the paired month with small artificial readers and no inference."""

from __future__ import annotations

import json
import tempfile
import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from familycoordbench.experiments import carryover as study
from familycoordbench.records import digest, json_bytes, manifest, read_log, write_log
from familycoordbench.world.traces import replay

ROOT = Path(__file__).resolve().parents[1] / "results" / "carryover"
MODEL = study.GGUF[0]


def fixture():
    plan = study.plan()
    plan["cohort"] = [plan["cohort"][0], plan["cohort"][-1]]
    plan["models"] = [MODEL]
    bank = study.scripted()
    entries = {
        (lang, text, order): ("unclear" if order == "rotate" else study.cautious(text))
        for lang, styles in bank.items()
        for style in styles.values()
        for text in style.values()
        for order in study.ORDERS
    }
    return plan, ({"fixture": True}, {MODEL: (None, entries)})


class MonthDesign(unittest.TestCase):
    def test_published_plan_and_fixed_denominators(self):
        p = study.plan()
        self.assertEqual((ROOT / "plan.json").read_bytes(), json_bytes(p))
        self.assertEqual(digest(p), "6d36adc4a86b98e6292dc3fc0d194daabf845a6f6a59adf2af83c859fa5433d7")
        self.assertEqual(Counter(h["split"] for h in p["cohort"]), {"dev": 80, "transfer": 40})
        self.assertEqual(len({h["home"] for h in p["cohort"]}), 120)
        self.assertEqual(p["episodes"], 120 * 2 * (2 + 10 * 2))
        self.assertEqual(p["household_days"], 158400)
        self.assertEqual(p["primary"]["denominator_days"], 23)
        self.assertEqual(p["windows"]["later"], [15, 30])
        self.assertEqual(len(p["arms"]), len(set(p["arms"])))

    def test_prepare_is_blind_and_no_overwrite(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(study, "_sources", side_effect=AssertionError),
        ):
            dest = Path(tmp) / "study"
            p = study.prepare(dest)
            self.assertEqual(json.loads((dest / "plan.json").read_bytes()), p)
            with self.assertRaises(FileExistsError):
                study.prepare(dest)
            (dest / "plan.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "plan.json"):
                study.finalize(dest, verify=False)

    def test_reader_cannot_cross_cut_or_skip_day_eight(self):
        r = study._Reader("rules", "zh", {})
        with self.assertRaisesRegex(ValueError, "switch absent"):
            r.finish()
        with self.assertRaisesRegex(ValueError, "day-eight"):
            r.act({"day": 9, "minute": 0})
        with self.assertRaisesRegex(ValueError, "day-eight"):
            r.act({"day": 8, "minute": 1})

    def test_service_pairs_do_not_condition_on_future_eligibility(self):
        a = {
            "day": 9,
            "case": "withdraw",
            "counts": {"served": 1},
            "who": "m1",
            "burden": {"m1": 10},
            "eligible": ["m1", "m2"],
            "need": "service",
        }
        b = {**a, "who": "m2"}
        c = {**a, "counts": {"served": 0}, "who": None, "eligible": [], "need": "capacity"}
        t = {"actions": []}
        categories = ("same_person", "different_person", "reader_only", "rules_only", "neither")
        for left, right, category in ((a, a, 0), (a, b, 1), (a, c, 2), (c, a, 3), (c, c, 4)):
            pairs = study._paired_day(left, right, t, t)
            self.assertEqual(sum(pairs[k] for k in categories), 1)
            self.assertEqual(pairs[categories[category]], 1)
            self.assertEqual(pairs["different_need"], int(category in (2, 3)))
        with self.assertRaisesRegex(ValueError, "resident"):
            study._paired_day({**a, "who": None}, b, t, t)
        with self.assertRaisesRegex(ValueError, "event"):
            study._paired_day(a, {**a, "day": 10}, t, t)

    def test_bootstrap_keeps_repeated_cells_and_split_sizes(self):
        def home(split, length):
            cells = [
                {
                    "language": lang,
                    "order": order,
                    "windows": {"follow": {"pair": {"different_person": length}}},
                }
                for lang in study.LANGS
                for order in study.ORDERS
            ]
            return {"split": split, "cells": {MODEL: cells}}

        homes = [home("dev", 0), home("dev", 0), home("transfer", 23)]
        result = study._primary(homes, MODEL, study._draws(homes))
        self.assertEqual(result["days"], 23 * 4 * 3)
        self.assertEqual(result["any_difference"], 1)
        self.assertEqual(result["interval"], [33.333333, 33.333333])
        homes[0]["cells"][MODEL].pop()
        with self.assertRaisesRegex(ValueError, "cell"):
            study._primary(homes, MODEL, study._draws(homes))
        with self.assertRaisesRegex(ValueError, "stratum"):
            study._draws([home("other", 0)])


class PairedMonth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, cls.source = fixture()
        cls.out = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.out.cleanup)
        cls.folder = Path(cls.out.name) / "sealed"
        with (
            patch.object(study, "plan", return_value=cls.plan),
            patch.object(study, "_sources", return_value=cls.source),
        ):
            study.prepare(cls.folder)
            cls.report = study.finalize(cls.folder, verify=False)
            cls.repeat = study.finalize(cls.folder, verify=True)
        cls.rows = list(read_log(cls.folder / "paths.jsonl.gz", limit=4 * 1024 * 1024))
        cls.homes = list(read_log(cls.folder / "homes.jsonl.gz", limit=4 * 1024 * 1024))

    def test_archived_actions_and_shared_path_are_replayable(self):
        self.assertEqual(self.report, self.repeat)
        self.assertEqual(len(self.rows), 4)
        self.assertEqual(self.report["episodes"], 16)
        self.assertLess(self.report["audited_paths"], 16)
        for row in self.rows:
            self.assertEqual(row["runs"][MODEL + "/original"]["path"], row["runs"]["rules"]["path"])
            run = row["runs"][MODEL + "/rotate"]
            self.assertTrue(run["readings"]["replies"])
            self.assertEqual(set(run["readings"]["replies"]), {"unclear"})
            path = row["paths"][run["path"]]
            env = replay(path["trace"], bank=study.scripted())
            self.assertEqual(study._project(env), path["days"])
            self.assertTrue(any(d["counts"]["served"] for d in path["days"][7:]))

    def test_fixed_windows_reconcile_against_member_totals(self):
        for h in self.homes:
            self.assertEqual(len(h["cells"]["first"]), 2)
            for cell in h["cells"][MODEL]:
                ws = cell["windows"]
                for side in ("rules", "reader", "pair"):
                    for key, value in ws["follow"][side].items():
                        self.assertEqual(value, ws["next"][side][key] + ws["later"][side][key])
                for w in ws.values():
                    for i, side in enumerate(("reader", "rules")):
                        totals = w[side]
                        self.assertEqual(
                            totals["days"], sum(n for k, n in totals.items() if k.startswith("need_"))
                        )
                        for field, key in (("contacts", "asks"), ("accepted_minutes", "accepted_minutes")):
                            self.assertEqual(totals[key], sum(v[field][i] for v in w["members"].values()))
        result = self.report["totals"][MODEL]["follow"]
        self.assertEqual(result["reader"]["days"], 184)
        self.assertGreater(result["pair"]["different_burden"], 0)
        self.assertEqual(
            result["pair"]["different_person"], self.report["primary"][MODEL]["different_person"]
        )

    def test_control_must_match_after_switch_including_observed_history(self):
        row = deepcopy(self.rows[0])
        i = row["runs"]["first"]["path"]
        self.assertNotEqual(i, row["runs"]["rules"]["path"])
        row["paths"][i]["trace"]["turns"][7]["observed"] = "changed"
        with self.assertRaisesRegex(ValueError, "option-only"):
            list(study._cells([row], "first"))

    def test_control_cannot_change_readers_or_be_inert(self):
        row = deepcopy(self.rows[0])
        first = row["runs"]["first"]
        first["readings"]["replies"].append("unclear")
        with self.assertRaisesRegex(ValueError, "isolate"):
            list(study._cells([row], "first"))
        first["readings"]["replies"].pop()
        row["paths"][first["path"]]["days"][0]["accepted_minutes"] += 1
        with self.assertRaisesRegex(ValueError, "staffing"):
            list(study._cells([row], "first"))
        homes = deepcopy(self.homes)
        for h in homes:
            for cell in h["cells"]["first"]:
                cell["windows"]["week"] = deepcopy(h["cells"][MODEL][0]["windows"]["week"])
        with self.assertRaisesRegex(ValueError, "never affected"):
            study._summary(homes, [MODEL], 1)

    def test_incomplete_or_duplicated_records_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            for label, records in (
                ("short", self.homes[:1]),
                ("extra", self.homes + self.homes[:1]),
                ("reordered", list(reversed(self.homes))),
            ):
                path = Path(tmp) / (label + ".jsonl.gz")
                write_log(path, records)
                with self.assertRaises(ValueError, msg=label):
                    study._table(path, self.homes, True)

    def test_rechecks_binding_even_after_a_new_checksum(self):
        import shutil

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(study, "plan", return_value=self.plan),
            patch.object(study, "_sources", return_value=self.source),
        ):
            folder = Path(tmp) / "copy"
            shutil.copytree(self.folder, folder)
            with self.assertRaisesRegex(ValueError, "sealed experiment"):
                study.finalize(folder, verify=False)
            (folder / "sources.json").write_bytes(json_bytes({}))
            with self.assertRaisesRegex(ValueError, "manifest.json"):
                study.finalize(folder, verify=True)
            (folder / "manifest.json").write_bytes(json_bytes(manifest(folder, study.PROTOCOL, study.FILES)))
            with self.assertRaisesRegex(ValueError, "sources.json"):
                study.finalize(folder, verify=True)
