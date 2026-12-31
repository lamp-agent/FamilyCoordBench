"""Paired household replay with invented choices, no model or overnight source jobs."""
from collections import Counter
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from familycoordbench.experiments import pipeline as p
from familycoordbench.records import digest, json_bytes, manifest, read_log, write_log


class FrozenDesign(unittest.TestCase):
    def test_schedule_and_no_model_reads_during_preparation(self):
        with TemporaryDirectory() as tmp, patch.object(p, "_sources", side_effect=AssertionError):
            spec = p.prepare(Path(tmp) / "new")
        self.assertEqual(spec["cohort_sha256"],
                         "10b9a2f0a716ec084cccd0faf11f2a0f1ff85911d76aca576a0ee768cd610156")
        families = spec["cohort"]
        self.assertEqual({x["home"] for x in families}, set(p.seeds()))
        self.assertEqual(Counter(f["case"] for f in families), dict.fromkeys(p.CASES, 8))
        for split, n in (("dev", 80), ("transfer", 40)):
            subset = [f for f in families if f["split"] == split]
            self.assertEqual(len(subset), n)
            frequency = Counter(f["case"] for f in subset).values()
            self.assertEqual(max(frequency) - min(frequency), 1)
        self.assertEqual(len(spec["models"]), 10)
        self.assertEqual(len(spec["arms"]), 32)
        self.assertEqual(len(spec["run_order"]), 64)
        self.assertEqual(spec["episodes"], 46080)

    def test_only_visible_text_selects_a_cached_instruction(self):
        menu = ["blue", "red", "green"]
        prompts = []
        for order, items in (("original", menu), ("rotate", menu[1:] + menu[:1])):
            title = "A package"
            detail = "Use the new mark."
            lines = [title, detail] + [f"{c}. {t}" for c, t in zip("ABC", items, strict=True)]
            prompts.append(dict(key=["en", "unavailable", order, 99], prompt=("s", "\n".join(lines))))
        rows = [{"choice": "A"}] * 2
        index = p._task_cache(prompts, rows)
        for order, answer in (("original", "blue"), ("rotate", "red")):
            lookup = p._key("en", title, detail, menu[::-1], order)
            self.assertEqual(index[lookup], answer)
            self.assertNotIn(p._key("en", title, detail + " ", menu, order), index)
            self.assertNotIn(p._key("en", title, detail, ["blue", "red", "new"], order), index)
        # A second entry with different hidden fields and identical visible text is ambiguous.
        duplicate = dict(prompts[0], key=["en", "other", "original", -5])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            p._task_cache(prompts + [duplicate], rows + rows[:1])
        with self.assertRaises(ValueError):
            p._task_cache(prompts, [{"choice": ""}] * 2)


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trials = list(p.instructions.items())
        cls.rows = [dict(choice="B")] * len(cls.trials)
        cls.tasks = p._task_cache(cls.trials, cls.rows)
        cls.bank = p.scripted()
        cls.replies = {(lang, text, order): ("yes" if order == "original" else "decline")
                       for lang, styles in cls.bank.items() for messages in styles.values()
                       for text in messages.values() for order in p.ORDERS}
        cls.cache = {"qwen05": (cls.tasks, cls.replies)}
        cls.banks = {s: cls.bank for s in p.SOURCES}

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(TemporaryDirectory()))
        stack.enter_context(patch.object(p, "GGUF", ("qwen05",)))

    def test_missing_text_fails_instead_of_falling_back(self):
        self.assertEqual(len(self.tasks), 300)
        rule, _ = p._policy("qwen05/both", "original", "en", self.cache)
        with self.assertRaises(KeyError):
            rule.interpret("Not a recorded message.")
        with self.assertRaises(KeyError):
            rule.reader("Missing", "Another detail", ["one", "two", "three"], "en")
        with self.assertRaises(ValueError):
            rule.reader("Title", "Details", [], "zh")
        abstain, _ = p._policy("abstain", "original", "en", {})
        self.assertEqual(abstain.interpret("I'll do it."), "unclear")
        self.assertIsNone(abstain.reader("t", "d", ["one", "two", "three"], "en"))

    def test_each_component_is_replaced_in_isolation(self):
        menu = ["left", "center", "right"]
        tasks = {p._key("en", "title", "detail", menu, "original"): "left"}
        replies = {("en", "text", "original"): "check"}
        expected = {"rules": ("yes", "right"), "abstain": ("unclear", None),
                    "qwen05/both": ("check", "left"), "qwen05/tasks": ("yes", "left"),
                    "qwen05/replies": ("check", "right")}
        with patch.object(p, "choose", return_value="right"), patch.object(p, "cautious", return_value="yes"):
            for arm in p.arms():
                rule, _ = p._policy(arm, "original", "en", {"qwen05": (tasks, replies)})
                actual = rule.interpret("text"), rule.reader("title", "detail", menu, "en")
                self.assertEqual(actual, expected[arm])

    def test_every_shared_action_and_outcome_matches_an_independent_replay(self):
        family = p.cohort()[2]  # task amendment
        row = p.episode(family, "zh", "script", self.bank, self.cache)
        self.assertGreater(len(row["paths"]), 1)
        self.assertLess(len(row["paths"]), len(row["runs"]))
        for key, run in zip(product(p.arms(), p.ORDERS), row["runs"], strict=True):
            rule, log = p._policy(*key, "zh", self.cache)
            trace, env = p.record(family["home"], 1, rule, last=family["case"],
                                  language="zh", bank=self.bank)
            path = row["paths"][run["path"]]
            outcome, = env.evaluate()
            self.assertEqual(path["trace_sha256"], digest(trace))
            self.assertEqual(path["actions"], trace["turns"][0]["actions"])
            self.assertEqual(path["scores"], {k: outcome[k] for k in p.METRICS})
            self.assertEqual(run["replies"], log["replies"])
            self.assertEqual(run["choices"], log["choices"])
        self.assertTrue(any(len(run["choices"]) == 2 for run in row["runs"]))

    def test_no_contact_case_needs_no_cached_decisions(self):
        family = next(c for c in p.cohort() if c["case"] == "blocked")
        row = p.episode(family, "en", "script", self.bank, {"qwen05": ({}, {})})
        self.assertEqual(len(row["paths"]), 1)
        for run in row["runs"]:
            self.assertEqual(run, dict(path=0, replies=[], choices=[]))
            counts = p._measure(row, run)
            self.assertEqual(counts["served"], 0)
            self.assertEqual(counts["nonservice_complete"], 1)
        summary = p._Summary()
        summary.add(row)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            summary.add(row)

    def test_verified_sources_must_agree_on_checkpoint(self):
        for name in ("instructions", "intentions"):
            folder = self.tmp / name / "qwen05"
            folder.mkdir(parents=True)
            (folder / "metadata.json").write_bytes(b"meta")
            (folder.parent / "manifest.json").write_bytes(name.encode())
        with (patch.object(p, "RESULTS", self.tmp),
              patch.object(p.instructions, "finalize") as tasks,
              patch.object(p.intentions, "finalize") as replies,
              patch.object(p.instructions, "_prefix", return_value=({}, self.rows)),
              patch.object(p.intentions, "decisions", return_value=dict.fromkeys(range(272), "yes"))):
            sources, _, cache = p._sources()
            tasks.assert_called_once_with(self.tmp / "instructions", verify=True)
            replies.assert_called_once_with(self.tmp / "intentions", verify=True)
            self.assertEqual(set(sources["manifests_sha256"]), {"voices", "instructions", "intentions"})
            self.assertEqual(cache["qwen05"][0], self.tasks)
            with patch.object(p, "RESULTS", self.tmp / "missing"):
                other, _, _ = p._sources(self.tmp)
                self.assertEqual(other, sources)
            (self.tmp / "intentions/qwen05/metadata.json").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "metadata"):
                p._sources()

    def test_seal_paired_denominators_and_independent_recomputation(self):
        families = [p.cohort()[0], p.cohort()[11], p.cohort()[-2]]  # service, blocked, cancelled
        root = self.tmp / "pipeline"
        binding = {"test": "synthetic"}
        with (patch.object(p, "cohort", return_value=families),
              patch.object(p, "_sources", return_value=(binding, self.banks, self.cache)) as inputs,
              redirect_stdout(StringIO())):
            p.main(["prepare", str(root)])
            p.main(["seal", str(root), "--sources", str(self.tmp)])
            inputs.assert_called_once_with(self.tmp)
            report = p.finalize(root, verify=True)
            self.assertEqual(report["episodes"], 180)
            self.assertLess(report["audited_paths"], report["episodes"])
            group = report["groups"]["all"]
            self.assertEqual(group["needs"], dict(service=1, blocked=1, cancelled=1))
            for counts in group["arms"].values():
                self.assertEqual(counts["days"], 36)
                self.assertEqual(counts["service_days"], 12)
                self.assertEqual(counts["nonservice_days"], 24)
                self.assertEqual(counts["nonservice_clean"] + counts["service_clean"], counts["clean"])
                self.assertEqual(counts["nonservice_complete"] + counts["served"], counts["complete"])
            both = group["arms"]["qwen05/both"]
            self.assertGreater(both["days_with_both"], 0)
            self.assertEqual(group["arms"]["abstain"]["task_reads"], 0)
            pair = group["pairs"]["qwen05/both - qwen05/replies"]
            for key, homes in (("complete", 3), ("served", 1), ("nonservice_complete", 2)):
                self.assertEqual(pair[key]["homes"], homes)
                self.assertEqual(pair[key]["higher"] + pair[key]["same"] + pair[key]["lower"], homes)
                self.assertEqual(pair[key]["days"], homes * 12)
                self.assertEqual(pair[key]["delta"], both[key] - group["arms"]["qwen05/replies"][key])
            self.assertEqual(len(list(read_log(root / "households.jsonl.gz"))), 3)
            self.assertEqual(len(list(read_log(root / "cells.jsonl.gz"))), 24)
            with self.assertRaisesRegex(ValueError, "sealed"):
                p.finalize(root, verify=False)
            binding["test"] = "changed"
            with self.assertRaisesRegex(ValueError, "sources"):
                p.finalize(root, verify=True)
            binding["test"] = "synthetic"
            episodes = list(read_log(root / "episodes.jsonl.gz"))
            self.assertEqual(len(episodes), 18)
            episodes[0]["paths"][0]["scores"]["served"] ^= 1
            tampered = self.tmp / "changed.gz"
            write_log(tampered, episodes)
            tampered.replace(root / "episodes.jsonl.gz")
            with self.assertRaisesRegex(ValueError, "manifest"):
                p.finalize(root, verify=True)
            (root / "manifest.json").write_bytes(json_bytes(manifest(root, p.PROTOCOL, p.FILES)))
            with self.assertRaisesRegex(ValueError, "episodes"):
                p.finalize(root, verify=True)


if __name__ == "__main__":
    unittest.main()
