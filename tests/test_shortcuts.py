"""Public menu alignment, actual service and template weighting."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from familycoordbench.analysis import shortcuts as s
from familycoordbench.world.agenda import schedule


class ShortcutControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = s._inputs(s.pipeline.RESULTS)
        cls.menus = s._menus()
        cls.bank = s.scripted()
        cls.families = {f["home"]: f for f in cls.spec["cohort"]}

    def test_masked_lookup_matches_the_full_prompt_for_every_letter(self):
        trials = list(s.instructions.items())
        for label in s.instructions.LABELS:
            expected = s.pipeline._task_cache(trials, [{"choice": label}] * len(trials))
            self.assertEqual(len(expected), 300)
            for (lang, title, detail, options, order), target in expected.items():
                for fact in (detail, None):
                    self.assertEqual(s._pick("letter_" + label, order, self.menus, title, fact,
                                             options[::-1], lang), target)
        for arm, target in zip(s.VISIBLE, ("x", "y", "z"), strict=True):
            self.assertEqual(s._pick(arm, "display", {}, "", None, ["x", "y", "z"], "zh"), target)

    def test_static_final_positions_cover_the_frozen_service_grid(self):
        # Read the scheduled answers directly, independent of the trajectory scorer.
        visible, letters, templates, items = Counter(), Counter(), Counter(), set()
        for home, family in self.families.items():
            if family["case"] in ("cancel", "stand_down", "blocked"):
                continue
            day, = schedule(home, 1, last=family["case"])
            task = day.revision or day.task
            templates[task["id"]] += 1
            items.add((task["id"], task["detail"]))
            index = task["correct"]
            visible[index] += 1
            for order in s.pipeline.ORDERS:
                menu = self.menus["zh", task["task"], tuple(sorted(task["choices"])), order]
                letters[menu.index(task["choices"][index])] += 1
        self.assertEqual((len(items), len(templates), min(templates.values()), max(templates.values())),
                         (57, 25, 1, 8))
        self.assertEqual(visible, {0: 31, 1: 39, 2: 26})
        self.assertEqual(letters, {0: 63, 1: 59, 2: 70})

    def test_amendment_changes_the_scored_target(self):
        home = self.families[1061]
        self.assertEqual(home["case"], "amend")
        old = s._trial(home, "zh", "visible_middle", "display", self.menus, self.bank)
        final = s._trial(home, "zh", "visible_last", "display", self.menus, self.bank)
        self.assertEqual((old["target_hit"], old["served"]), (0, 0))
        self.assertEqual((final["target_hit"], final["served"]), (1, 1))
        self.assertEqual(old["opening"], final["opening"])

    def test_target_match_never_substitutes_for_service_or_a_live_read(self):
        home = self.families[1002]
        self.assertEqual(home["case"], "withdraw")
        for lang, served in (("zh", 1), ("en", 0)):
            trial = s._trial(home, lang, "visible_first", "display", self.menus, self.bank)
            self.assertEqual((trial["target_hit"], trial["served"]), (1, served))
        with patch.object(s, "cautious", return_value="unclear"):
            trial = s._trial(home, "zh", "visible_first", "display", self.menus, self.bank)
        self.assertEqual((trial["target_hit"], trial["reached_final_reader"], trial["served"]), (1, 0, 0))

    def test_rule_path_matches_the_pipeline_control(self):
        home = self.families[1053]
        policy, _ = s.pipeline._policy("rules", "original", "en", {})
        trace, _ = s.record(home["home"], 1, policy, last=home["case"], language="en", bank=self.bank)
        trial = s._trial(home, "en", "rules", "display", self.menus, self.bank)
        self.assertEqual(trial["trace_sha256"], s.digest(trace))

    def test_unequal_template_frequency_and_omission(self):
        data = {"a": dict(runs=8, served=8), "b": dict(runs=2, served=0), "c": dict(runs=2, served=1)}
        summary = s._sensitivity(data, "served")
        self.assertEqual((summary["home_pct"], summary["template_pct"],
                          summary["template_minus_home_pp"]), (75, 50, -25))
        removed = summary["leave_one_out"]
        self.assertEqual(removed["home"], dict(pct=[25, 90], omit_at_min=["a"], omit_at_max=["b"]))
        self.assertEqual(removed["template"]["pct"], [25, 75])
        self.assertIsNone(s._sensitivity({"a": data["a"]}, "served")["leave_one_out"])

    def test_diagnostic_rejects_plan_changes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("pipeline", "instructions"):
                (root / name).mkdir()
            s.store(root / "instructions" / "plan.json", s.instructions.plan())
            s.store(root / "pipeline" / "plan.json", dict(self.spec, cohort=self.spec["cohort"][:-1]))
            with self.assertRaisesRegex(ValueError, "design"):
                s._inputs(root)

    def test_small_cli_roundtrip_with_both_splits_and_nonservice_days(self):
        original = s._report
        sample = [self.families[h] for h in (1061, 1053, 1092, 1114)]

        def tiny(spec):
            return original(dict(spec, cohort=sample))

        with TemporaryDirectory() as tmp, patch.object(s, "_report", tiny), redirect_stdout(StringIO()):
            output = Path(tmp) / "shortcuts.json"
            s.main(["--out", str(output)])
            result = json.loads(output.read_bytes())
            self.assertEqual((result["episodes"], result["model_calls"]), (80, 0))
            group = result["groups"]["all"]
            self.assertEqual(group["needs"], {"service": 2, "blocked": 1, "cancelled": 1})
            self.assertEqual(group["policies"]["letter_A"]["service_runs"], 8)
            self.assertEqual(group["policies"]["visible_first"]["service_runs"], 4)
            self.assertEqual(len(result["by_template"]), 2)
            s.main(["--verify", str(output)])
            with self.assertRaisesRegex(ValueError, "new output"):
                s.run(output)
            result["trials_sha256"] = "0" * 64
            output.write_bytes(s.json_bytes(result))
            with self.assertRaisesRegex(ValueError, "differs from replay"):
                s.run(output, verify=True)
