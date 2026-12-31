"""Balance, visibility, trajectory sharing and paired arithmetic for the public crossing."""
from collections import Counter
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from familycoordbench.analysis.reader_effects import _Resampling
from familycoordbench.experiments import crossed as c
from familycoordbench.records import digest, json_bytes, manifest, read_log, write_log
from familycoordbench.world import traces


class DesignTests(unittest.TestCase):
    def test_complete_balanced_public_roster(self):
        with patch.object(c.pipeline, "_sources", side_effect=AssertionError):
            spec = c.plan()
        self.assertEqual(spec["cohort_sha256"],
                         "75391c67eb2a5af1cf5ac2be44901145a6537bdda9db76efb02625eacce7c9e8")
        self.assertEqual(spec["tasks_sha256"],
                         "da9a61fcb5997ab268940598bdbbe8ff6c90ae67674a23769f63eec0997cd262")
        self.assertEqual(spec["episodes"], 79200)
        self.assertEqual(spec["per_home"], {"dev": 36, "transfer": 24})
        self.assertEqual(len(spec["run_order"]), 22)
        self.assertEqual(spec["arms"], ["rules"] + [m + "/both" for m in c.GGUF])
        families = spec["cohort"]
        self.assertEqual(len(families), 120)
        self.assertEqual({f["home"] for f in families}, set(c.seeds()))
        for family in families:
            self.assertEqual(sorted([family["owner"], *family["candidates"]]), ["m0", "m1", "m2", "m3"])
            self.assertEqual(c.household(family["home"])["split"], family["roster"])
        structures = {f["structure"] for f in families}
        self.assertEqual(len(structures), 10)
        for split, n in (("dev", 16), ("transfer", 8), ("all", 24)):
            homes = [f for f in families if split == "all" or f["roster"] == split]
            self.assertEqual(Counter(f["service"] for f in homes), dict.fromkeys(c.SERVICES, n))
            for structure in structures:
                counts = Counter(f["service"] for f in homes if f["structure"] == structure)
                loads = [counts[s] for s in c.SERVICES]
                self.assertLessEqual(max(loads)-min(loads), 1)

    def test_same_terms_people_and_starting_state(self):
        cards = c._tasks()
        self.assertEqual(len(cards), 25)
        for (service, mechanism), variants in cards.items():
            self.assertEqual(len(variants), 3)
            self.assertEqual({t["correct"] for t in variants}, {0, 1, 2})
            for task in variants:
                self.assertEqual(task["service"], service)
                self.assertIn(mechanism, c.MECHANISMS[task["split"]])
                self.assertEqual(tuple(task[k] for k in ("travel", "duration", "fee", "resource")),
                                 c.TERMS[service])
        family = next(f for f in c.cohort() if f["service"] == "home")
        home = c._roster(family["home"])
        self.assertTrue(all(person["busy"] == [0, 0] for person in home["members"]))
        self.assertTrue(all(person["busy"] != [0, 0] for person in c.household(family["home"])["members"]))
        for lang in c.LANGS:
            openings, tasks = set(), set()
            for (service, mechanism), variants in cards.items():
                if service != family["service"]:
                    continue
                for task in variants:
                    day = c._day(family, task)
                    self.assertEqual((day.number, day.case, day.opens), (1, "steady", c.OPEN))
                    self.assertEqual(day.interval, (c.EVENING, c.EVENING+30))
                    observation = c.HouseholdEnv.from_agenda(home, (day,), language=lang).reset()
                    brief = observation["task"]
                    self.assertNotIn("correct", brief)
                    self.assertNotIn("mechanism", brief)
                    tasks.add(digest([brief.pop(k) for k in ("task", "choices", "detail")]))
                    openings.add(digest(observation))
            self.assertEqual(len(tasks), 15)
            self.assertEqual(len(openings), 1)
        with self.assertRaisesRegex(ValueError, "service changed"):
            c._day(family, cards["pickup", "mark"][0])

    def test_within_home_rate_difference_uses_unequal_denominators(self):
        groups = {10: "dev", 11: "dev", 20: "transfer", 21: "transfer"}
        served = {10: (18, 12), 11: (0, 24), 20: (27, 6), 21: (36, 12)}
        homes = {h: dict(arms={"rules": {"dev": dict(days=36, served=a),
                                         "transfer": dict(days=24, served=b)}})
                 for h, (a, b) in served.items()}
        resampling = _Resampling(groups, 2000, 73)
        report = c._report("rules", homes, resampling, dict(dev=36, transfer=24))
        self.assertEqual(report["dev"]["effect_pp"], 50)
        self.assertEqual(report["transfer"]["effect_pp"], -50)
        self.assertEqual(report["all"]["effect_pp"], 0)
        self.assertEqual(report["all"]["ci95_pp"], [-25, 25])
        self.assertEqual([report["all"][k] for k in ("higher", "same", "lower")], [1, 1, 2])
        self.assertEqual(report["all"]["cells"]["dev"]["served_pct"], 56.25)
        self.assertEqual(report["all"]["cells"]["transfer"]["served_pct"], 56.25)
        homes[10]["arms"]["rules"]["dev"]["days"] -= 1
        with self.assertRaisesRegex(ValueError, "denominator"):
            c._report("rules", homes, resampling, dict(dev=36, transfer=24))


class MockReplay(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.parent = Path(stack.enter_context(TemporaryDirectory()))
        self.root = self.parent / "crossed"
        families = [next(f for f in c.cohort() if f["roster"] == split) for split in c.SPLITS]
        stack.enter_context(patch.object(c, "cohort", return_value=families))
        stack.enter_context(patch.object(c, "GGUF", ("qwen05",)))
        self.bank = c.scripted()
        replies = {(lang, text, order): "yes" if order == "original" else "unclear"
                   for lang, styles in self.bank.items() for messages in styles.values()
                   for text in messages.values() for order in c.ORDERS}
        inputs = list(c.pipeline.instructions.items())
        tasks = c.pipeline._task_cache(inputs, [{"choice": "C"}] * len(inputs))
        self.cache = {"qwen05": (tasks, replies)}
        self.binding = {"source": "synthetic"}
        self.sources = stack.enter_context(patch.object(c.pipeline, "_sources",
            return_value=(self.binding, {"script": self.bank}, self.cache)))
        self.spec = c.plan()

    def test_grouped_actions_reproduce_every_independent_trace_and_audit(self):
        family = self.spec["cohort"][0]
        home = c._roster(family["home"])
        task = c._tasks()[family["service"], "position"][2]
        with patch.object(traces, "audit", wraps=traces.audit) as audit:
            row = c.episode(home, family, task, 2, "zh", self.cache)
            self.assertEqual(audit.call_count, len(row["paths"]))
        self.assertGreater(len(row["paths"]), 1)
        self.assertLess(len(row["paths"]), len(row["runs"]))
        for (arm, order), (index, replies, choices) in zip(product(c.arms(), c.ORDERS), row["runs"], strict=True):
            agent, log = c.pipeline._policy(arm, order, "zh", self.cache)
            env = c.HouseholdEnv.from_agenda(home, (c._day(family, task),), language="zh")
            turns, scores = traces._run(env, agent)
            path = row["paths"][index]
            self.assertEqual(path["actions"], turns[0]["actions"])
            self.assertEqual(path["scores"], [scores[0][k] for k in c.METRICS])
            self.assertEqual(path["trace_sha256"], digest([turns[0], scores[0]]))
            self.assertEqual(log, {"replies": replies, "choices": choices})
        summary = c._Summary(self.spec)
        summary.add(row)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            summary.add(row)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            summary.results()

    def test_sibling_sources_replay_costs_and_tamper_detection(self):
        with redirect_stdout(StringIO()):
            c.main(["prepare", str(self.root)])
            self.sources.assert_not_called()
            c.main(["seal", str(self.root)])
            self.sources.assert_called_once_with(self.parent)
        data = c.finalize(self.root, verify=True, sources=self.parent)
        self.assertEqual(data["episodes"], 240)
        self.assertEqual(data["model_calls"], 0)
        self.assertEqual(len(list(read_log(self.root / "households.jsonl.gz"))), 2)
        for arm in c.arms():
            report = data["arms"][arm]
            for roster in c.SPLITS:
                for split, n in (("dev", 36), ("transfer", 24)):
                    totals = report[roster]["cells"][split]
                    self.assertEqual(totals["days"], n)
                    expected = 0 if arm == "rules" else totals["reply_reads"]+totals["task_reads"]
                    self.assertEqual(totals["cache_lookups"], expected)
                    self.assertGreater(totals["actions"], 0)
        with self.assertRaisesRegex(ValueError, "sealed"):
            c.finalize(self.root, verify=False)
        self.binding["source"] = "wrong"
        with self.assertRaisesRegex(ValueError, "sources"):
            c.finalize(self.root, verify=True)
        self.binding["source"] = "synthetic"
        records = list(read_log(self.root / "episodes.jsonl.gz"))
        self.assertEqual(len(records), 60)
        records[0]["paths"][0]["trace_sha256"] = "f"*64
        changed = self.parent / "edited.gz"
        write_log(changed, records)
        changed.replace(self.root / "episodes.jsonl.gz")
        with self.assertRaisesRegex(ValueError, "manifest"):
            c.finalize(self.root, verify=True)
        (self.root / "manifest.json").write_bytes(json_bytes(manifest(self.root, c.PROTOCOL, c.FILES)))
        with self.assertRaisesRegex(ValueError, "episodes"):
            c.finalize(self.root, verify=True)

    def test_wrong_script_stops_before_replay(self):
        c.prepare(self.root)
        self.bank["en"]["brief"]["yes"] = "Changed"
        with self.assertRaisesRegex(ValueError, "script bank"):
            c.finalize(self.root, verify=False)
        self.assertFalse((self.root / "episodes.jsonl.gz").exists())


if __name__ == "__main__":
    unittest.main()
