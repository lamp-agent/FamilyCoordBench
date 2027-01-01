"""Public amendment design, prior observations and binding to the measured menus."""

import unittest
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.experiments import amendment_design as design
from familycoordbench.experiments import instructions
from familycoordbench.households.catalog import household, public_task
from familycoordbench.records import digest, json_bytes
from familycoordbench.world.agenda import REVIEW, schedule
from familycoordbench.world.environment import HouseholdEnv

ROOT = Path(__file__).resolve().parents[1] / "results"


class RevisionDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = design.prepare(ROOT / "amendments", verify=True)

    def test_prior_evidence_complete_and_deduplicated(self):
        import json

        pilot = json.loads((ROOT / "amendments" / "cycle.json").read_bytes())
        self.assertEqual(digest(pilot), self.plan["cycle_sha256"])
        self.assertEqual(len(pilot["rows"]), 240)
        by_key = {(r["home"], r["language"]): r for r in pilot["rows"]}
        self.assertEqual(len(by_key), 240)
        for r in self.plan["selection"]:
            for lang in self.plan["languages"]:
                row = by_key[r["home"], lang]
                self.assertEqual(row["split"], r["split"])
                self.assertEqual(row["prediction"] is None, r["home"] == 1104)
                self.assertNotEqual(row["initial"], row["revised"])

    def test_counts_and_fixed_archives(self):
        spec = self.plan
        self.assertEqual(
            Counter(r["split"] for r in spec["selection"]), {"dev": 80, "transfer": 40}
        )
        self.assertEqual(spec["world_replays"], 120 * 2 * 6 * 2 * 9)
        self.assertEqual(spec["control_outcomes"], 120 * 2 * 6 * 2 * 4)
        self.assertEqual(spec["model_outcomes"], 120 * 2 * 2 * 2 * 10 * 2 * 2)
        self.assertEqual(set(spec["controls"]), set(design.CONTROLS))
        self.assertEqual(set(spec["stages"]), set(design.STAGES))
        self.assertEqual(spec["instruction_plan_sha256"], digest(instructions.plan()))
        self.assertEqual(spec["model_displays"], {"012": "original", "120": "rotate"})
        self.assertEqual(set(spec["archives"]), {"windows", "linux"})

    def test_every_original_day_once_and_all_menus(self):
        for r in self.plan["selection"]:
            home = r["home"]
            natural, orders = design.layouts(home)
            (day,) = schedule(home, 1, last="amend")
            self.assertEqual(natural, r["natural_order"])
            self.assertEqual(orders[natural]["scheduled"], day)
            self.assertEqual(
                sum(x == day for pair in orders.values() for x in pair.values()), 1
            )
            options = {tuple(p["other"].task["choices"]) for p in orders.values()}
            self.assertEqual(options, set(permutations(day.task["choices"])))
            for pair in orders.values():
                a, b = pair["scheduled"], pair["other"]
                self.assertEqual(a, replace(b, revision=a.revision))
                self.assertEqual(public_task(a.task), public_task(b.revision))
                self.assertEqual(
                    {t["correct"] for t in (a.task, a.revision, b.revision)}, {0, 1, 2}
                )

    def test_displayed_prompts_exist_exactly_as_measured(self):
        inputs = Counter(
            tuple(t["prompt"])
            for t in instructions.items()
            if t["key"][2] in design.READERS.values() and t["key"][3] >= 0
        )
        emitted = set()
        for row in self.plan["selection"]:
            _, menus = design.layouts(row["home"])
            for label, arm in design.READERS.items():
                a, b = menus[label].values()
                for task in (a.task, a.revision, b.revision):
                    for lang in design.LANGUAGES:
                        prompt = instructions.prompt(task, lang, arm)
                        self.assertEqual(inputs[prompt], 1)
                        emitted.add(prompt)
        self.assertEqual(set(inputs), emitted)
        self.assertEqual(len(emitted), 300)

    def test_first_disclosure_at_review_in_both_languages(self):
        for home in (1000, 1104):
            _, menus = design.layouts(home)
            for lang in design.LANGUAGES:
                for pair in menus.values():
                    a, b = [
                        HouseholdEnv.from_agenda(household(home), (day,), language=lang)
                        for day in pair.values()
                    ]
                    self.assertEqual(a.reset(), b.reset())
                    self.assertEqual(
                        a.step({"op": "wait", "minutes": REVIEW - 1}),
                        b.step({"op": "wait", "minutes": REVIEW - 1}),
                    )
                    x, y = [
                        env.step({"op": "wait", "minutes": 1})[0]["task"]
                        for env in (a, b)
                    ]
                    self.assertNotEqual(x.pop("detail"), y.pop("detail"))
                    self.assertEqual(x, y)

    def test_bad_pins_changed_options_and_mislabeled_scheduled_days(self):
        with (
            patch.dict(design.INPUTS, {"linux": "0" * 64}),
            self.assertRaises(ValueError),
        ):
            design.prepare(ROOT / "amendments", verify=True)
        (day,) = schedule(1000, 1, last="amend")
        pool = deepcopy(design.variants(day.task["id"]))
        pool[0]["choices_en"][1] += " moved"
        with (
            patch.object(design, "variants", return_value=pool),
            self.assertRaises(ValueError),
        ):
            design.layouts(1000)
        edited = replace(day, revision={**day.revision, "detail_en": "Different"})
        with (
            patch.object(design, "schedule", return_value=(edited,)),
            self.assertRaises(ValueError),
        ):
            design.layouts(1000)

    def test_prepare_writes_only_a_plan_and_the_prior_pilot(self):
        with TemporaryDirectory() as d:
            path = Path(d)
            for prefix in ("", "linux-cpu"):
                folder = path / prefix / "instructions"
                folder.mkdir(parents=True)
                for name in ("manifest.json", "plan.json"):
                    (folder / name).write_bytes(
                        (ROOT / prefix / "instructions" / name).read_bytes()
                    )
            root = path / "amendments"
            design.prepare(root)
            self.assertEqual({p.name for p in root.iterdir()}, set(design.FILES))
            with self.assertRaises(FileExistsError):
                design.prepare(root)
            (root / "cycle.json").write_bytes(json_bytes({"rows": []}))
            with self.assertRaises(ValueError):
                design.prepare(root, verify=True)


if __name__ == "__main__":
    unittest.main()
