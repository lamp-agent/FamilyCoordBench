"""Inspect one matched household without executing an inference backend."""

import json
from collections import Counter
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from familycoordbench.analysis import day_trace as day
from familycoordbench.experiments import pipeline
from familycoordbench.experiments.runtime import prompt_sha256
from familycoordbench.records import read_log

ROOT = Path(__file__).resolve().parents[1] / "results"
MODEL = "qwen3_4"


class InspectDay(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = pipeline._sources(ROOT)
        cls.selected = next(
            row
            for row in read_log(ROOT / "pipeline/episodes.jsonl.gz")
            if (row["home"], row["source"], row["language"]) == (1003, "script", "zh")
        )

    def setUp(self):
        source = patch.object(pipeline, "_sources", return_value=self.sources)
        self.addCleanup(source.stop)
        source.start()

    def test_every_visible_choice_has_the_correct_source(self):
        evidence = day.inspect(ROOT, home=1003, model=MODEL)
        self.assertEqual(evidence["condition"]["case"], "steady")
        self.assertEqual(len(evidence["arms"]), 4)
        kinds = Counter()
        for arm, outcome in evidence["arms"].items():
            self.assertEqual(len(outcome["steps"]), outcome["scores"]["actions"])
            for step in outcome["steps"]:
                for r in step["readings"]:
                    kind = r["kind"]
                    kinds[kind] += 1
                    model_step = arm.endswith(("/both", "/" + ("tasks" if kind == "task" else "replies")))
                    self.assertEqual(r["reader"], MODEL if model_step else "rules")
                    self.assertEqual("call" in r, model_step)
                    if kind == "reply":
                        self.assertLessEqual(r["received"], step["minute"])
                    if not model_step:
                        continue
                    call = r["call"]
                    self.assertEqual(call["prompt_sha256"], prompt_sha256(call["system"], call["user"]))
                    self.assertEqual(call["logits"][call["letter"]], max(call["logits"].values()))
                    if kind == "task":
                        self.assertIn(r["decision"], r["options"])
                        self.assertIn(call["letter"] + ". " + r["decision"], call["user"].splitlines())
                    else:
                        self.assertIn(r["text"], call["user"])
        self.assertEqual(set(kinds), {"task", "reply"})
        self.assertNotIn("private_replies", json.dumps(evidence))
        self.assertIn("rules    served=", day.describe(evidence))

    def test_second_order_and_unserved_day_keep_all_four_paths(self):
        cases = {f["case"]: f["home"] for f in pipeline.cohort()}
        for case in ("amend", "blocked", "cancel", "withdraw"):
            with self.subTest(case=case):
                data = day.inspect(
                    ROOT, home=cases[case], language="en", order="rotate", model="qwen05", source="qwen3b"
                )
                self.assertEqual(data["condition"]["case"], case)
                self.assertEqual(len(data["arms"]), 4)
                if case in ("blocked", "cancel"):
                    self.assertTrue(all(x["scores"]["served"] == 0 for x in data["arms"].values()))

    def test_changed_path_score_or_reader_is_rejected(self):
        for field, msg in (
            ("path", "recorded path"),
            ("reading", "reader history"),
            ("score", "outcome"),
            ("trace", "action trace"),
        ):
            row = deepcopy(self.selected)
            run = row["runs"][0]
            path = row["paths"][run["path"]]
            if field == "path":
                run["path"] = -1
            elif field == "reading":
                run["replies"].append("unclear")
            elif field == "score":
                path["scores"]["served"] ^= 1
            else:
                path["trace_sha256"] = "a" * 64
            with (
                self.subTest(field=field),
                patch.object(day, "read_log", return_value=[row]),
                self.assertRaisesRegex(ValueError, msg),
            ):
                day.inspect(ROOT, home=1003, model=MODEL)
        with (
            patch.object(day, "read_log", return_value=[self.selected, self.selected]),
            self.assertRaises(ValueError),
        ):
            day.inspect(ROOT, home=1003, model=MODEL)

    def test_cli_and_unknown_condition(self):
        with self.assertRaisesRegex(ValueError, "unknown household"):
            day.inspect(ROOT, home=9999, model=MODEL)
        with self.assertRaisesRegex(ValueError, "reader condition"):
            day.inspect(ROOT, home=1000, model="external")
        with redirect_stdout(StringIO()) as output:
            day.main([str(ROOT), "--home", "1000", "--model", MODEL, "--order", "rotate", "--json"])
        self.assertEqual(json.loads(output.getvalue())["condition"]["order"], "rotate")
