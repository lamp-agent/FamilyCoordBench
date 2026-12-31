"""Answer balancing and controlled prompt changes in the optional CPU study."""
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from familycoordbench.experiments import instructions as study
from familycoordbench.experiments.runtime import prompt_sha256
from familycoordbench.households.catalog import templates


class InstructionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trials = list(study.items())

    def test_confirmed_grid_and_restricted_prompts(self):
        plan = study.plan()
        self.assertEqual(plan["trials"], 600)
        self.assertEqual(plan["inputs_sha256"], "f263200289297d76c3f0b36ca5a04642c9aa03607d43b873f7144ebbbebd53b1")
        self.assertEqual(len(set(plan["models"])), 10)
        self.assertEqual(len({prompt_sha256(*t["prompt"]) for t in self.trials}), 600)
        cells = defaultdict(list)
        for item in self.trials:
            lang, name, arm, _ = item["key"]
            cells[lang, name, arm].append(item)
        for card in templates():
            for lang in ("zh","en"):
                for arm in study.ARMS:
                    group = cells[lang, card["id"], arm]
                    masked = group[0]["prompt"][1].splitlines()
                    self.assertEqual(len(masked),4)
                    self.assertEqual(group[0]["key"][-1], -1)
                    labels = []
                    for record in group[1:]:
                        _, text = record["prompt"]
                        lines = text.splitlines()
                        self.assertEqual(lines[:1]+lines[2:], masked)
                        self.assertNotIn(card["reason"], text)
                        self.assertNotIn(card["reason_en"], text)
                        labels.append(record["order"].index(record["key"][-1]))
                    self.assertEqual(sorted(labels), [0,1,2])
                a = cells[lang, card["id"], "original"]
                b = cells[lang, card["id"], "rotate"]
                c = cells[lang, card["id"], "rewrite"]
                for x, y, z in zip(a,b,c,strict=True):
                    self.assertEqual(x["prompt"][1], z["prompt"][1])
                    self.assertNotEqual(x["prompt"][0], z["prompt"][0])
                    self.assertEqual(x["prompt"][0],y["prompt"][0])
                    self.assertNotEqual(x["prompt"][1], y["prompt"][1])

    def test_position_only_and_semantic_positive_controls(self):
        for mode in ("first","correct","none"):
            replies = []
            for trial in self.trials:
                index = max(0, trial["key"][-1])
                choice = "A" if mode=="first" else None if mode=="none" else "ABC"[trial["order"].index(index)]
                replies.append(dict(choice=choice, input_tokens=18, output_tokens=0, latency_ms=0.125))
            result = study.score(self.trials, replies)
            self.assertEqual(result["cost"], dict(calls=600, input_tokens=10800, output_tokens=0,
                             latency_us=75000, invalid=600 if mode=="none" else 0))
            for summary in result["groups"].values():
                n = summary["templates"]
                self.assertEqual(summary["questions"], 3*n)
                self.assertEqual(summary["correct_original"], {"first":n, "correct":3*n, "none":0}[mode])
                self.assertEqual(summary["masked_original"], 0 if mode=="none" else n)
                for key in ("all_nine", "both_orders_all_three"):
                    self.assertEqual(summary[key], n if mode=="correct" else 0)
                self.assertEqual(summary["unchanged_rotate"], 3*n if mode=="correct" else 0)

    def test_preparation_never_launches_inference(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)/"new"
            study.prepare(root)
            with self.assertRaises(FileExistsError):
                study.prepare(root)
            with self.assertRaises(ValueError):
                study.collect(root, "unregistered")
            with self.assertRaises(FileNotFoundError):
                study.finalize(root,verify=False)
            (root/"plan.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                study.collect(root, study.GGUF[0])
