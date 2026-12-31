"""Small synthetic trajectory fixtures for paired analysis, with no model or simulator."""
from contextlib import ExitStack, redirect_stdout
from copy import deepcopy
from io import StringIO
from itertools import product
import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from familycoordbench.analysis import reader_effects as e
from familycoordbench.experiments import pipeline as p
from familycoordbench.records import digest, json_bytes, manifest, read_log, store, write_log


def synthetic(spec):
    """Six homes. One service home has offsetting language changes."""
    for family, lang, source in product(spec["cohort"], spec["languages"], spec["sources"]):
        home = family["home"]
        need = {30: "blocked", 31: "cancelled"}.get(home, "service")
        paths, runs, index = [], [], {}
        for arm, order in spec["run_order"]:
            if arm == "qwen05/both":
                served = int(source != "qwen05" and (
                    home == 10 or (home == 20 and lang == "zh")
                    or (home == 21 and lang == "en" and order == "rotate")))
            elif arm == "qwen05/tasks":
                served = int(home == 11 or (home == 20 and lang == "en"))
            else:
                served = 0
            if served not in index:
                index[served] = len(paths)
                actions = ([dict(op="book", who="m1", choice="A"), dict(op="notify", who="m1")]
                           if served else [dict(op="end")])
                scores = dict.fromkeys(spec["metrics"], 0)
                scores.update(complete=served, served=served, clean=served, assigned=served,
                              right_option=served, actions=len(actions))
                paths.append(dict(trace_sha256=digest([family, lang, source, served]),
                                  actions=actions, scores=scores))
            runs.append(dict(path=index[served], replies=["yes"] if served else [],
                             choices=[0] if served else []))
        yield dict(**family, language=lang, source=source, need=need,
                   first=digest([home, lang]), paths=paths, runs=runs)


class ProtocolTests(unittest.TestCase):
    def test_primary_comparisons_frozen_before_measurement(self):
        with patch.object(p, "_sources", side_effect=AssertionError):
            plan = e.plan()
        self.assertEqual(digest(plan), "12c142185487d2eafdf27a76700560297acaa5a503a0655907a6c60145b29032")
        self.assertEqual(plan["bootstrap"]["draws"], 2000)
        self.assertEqual(plan["bootstrap"]["seed"], 73)
        self.assertEqual(plan["supplement"], 919)
        self.assertEqual(len(plan["primary"]), 20)
        for query in plan["primary"]:
            self.assertIn(query["change"], ("replies", "tasks"))
            for side in ("left", "right"):
                self.assertEqual(query[side]["source"], "script")
                self.assertEqual(query[side]["order"], "both")
            self.assertTrue(query["left"]["arm"].endswith("/both"))

    def test_draws_match_direct_stratified_resampling(self):
        ids = {21: "transfer", 10: "dev", 20: "transfer", 11: "dev", 12: "dev"}
        deltas = {10: 4, 11: -4, 12: 1, 20: -2, 21: 0}
        batch = e._Resampling(ids, 97, 73)
        rng = Random(73)
        direct = {}
        for split in ("dev", "transfer"):
            homes = sorted(i for i, s in ids.items() if s == split)
            direct[split] = [sum(deltas[i] for i in rng.choices(homes, k=len(homes))) for _ in range(97)]
        direct["all"] = [a+b for a, b in zip(direct["dev"], direct["transfer"], strict=True)]
        self.assertEqual(batch.sums(deltas), direct)
        self.assertEqual(batch.sums(deltas), direct)
        fixed = {i: 1 if group == "dev" else -1 for i, group in ids.items()}
        self.assertEqual(batch.sums(fixed)["all"], [1] * 97)
        with self.assertRaisesRegex(ValueError, "stratum"):
            e._Resampling({1: "dev"}, 20, 73)


class SyntheticAnalysis(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.parent = Path(stack.enter_context(TemporaryDirectory())) / "runs" / "measurement"
        self.archive = self.parent / "pipeline"
        self.out = self.parent / "reader-effects"
        stack.enter_context(patch.object(p, "GGUF", ("qwen05",)))
        families = [dict(home=h, split="dev" if h in (10, 11, 31) else "transfer", case=case)
                    for h, case in ((10, "steady"), (11, "amend"), (20, "withdraw"),
                                    (21, "offline"), (30, "blocked"), (31, "cancel"))]
        stack.enter_context(patch.object(p, "cohort", return_value=families))
        self.spec = p.plan()
        stack.enter_context(patch.object(p, "plan", return_value=self.spec))
        stack.enter_context(patch.object(e, "PIPELINE_SHA256", digest(self.spec)))
        self.binding = {"manifests_sha256": {"example": "a" * 64}}
        self.sources = stack.enter_context(patch.object(p, "_sources", return_value=(self.binding, {}, {})))
        stack.enter_context(patch.object(p, "finalize", side_effect=AssertionError("unneeded full replay")))
        self.rows = list(synthetic(self.spec))

    def archive_rows(self):
        self.archive.mkdir(parents=True)
        store(self.archive / "plan.json", self.spec)
        store(self.archive / "sources.json", self.binding)
        summary = p._Summary()
        write_log(self.archive / "episodes.jsonl.gz", (summary.add(r) for r in self.rows))
        store(self.archive / "results.json", summary.results(self.spec))
        write_log(self.archive / "cells.jsonl.gz", summary.cells_log())
        write_log(self.archive / "households.jsonl.gz", summary.homes.values())
        store(self.archive / "manifest.json", manifest(self.archive, p.PROTOCOL, p.FILES))

    def test_directions_discordance_and_group_denominators(self):
        homes, values, _ = e._grid(self.spec, self.rows)
        self.assertEqual(homes, {10: "dev", 11: "dev", 20: "transfer", 21: "transfer"})
        rows = list(e._effects(self.spec, homes, values, draws=200, seed=9))
        primary = [c for c in rows if c["primary"]]
        self.assertEqual(len(primary), 2)
        effect, = [c for c in primary if c["change"] == "replies"]
        self.assertEqual((effect["homes"], effect["pairs"]), (4, 16))
        self.assertEqual((effect["left_served"], effect["right_served"]), (7, 6))
        self.assertEqual(effect["effect_pp"], 6.25)
        self.assertEqual((effect["higher"], effect["same"], effect["lower"]), (2, 1, 1))
        self.assertEqual((effect["nonzero_homes"], effect["discordant_pairs"]), (3, 13))
        for group, expected in (("dev", 0), ("transfer", 12.5)):
            row, = [c for c in rows if c["split"] == group and c["left"] == effect["left"]
                    and c["right"] == effect["right"]]
            self.assertEqual(row["effect_pp"], expected)
            self.assertEqual((row["homes"], row["pairs"]), (2, 8))
        order, = [r for r in rows if r["change"] == "order" and r["split"] == "all"
                  and r["left"]["arm"] == "qwen05/both" and r["left"]["source"] == "script"]
        self.assertEqual((order["pairs"], order["effect_pp"]), (8, 12.5))
        source, = [r for r in rows if r["change"] == "source" and r["split"] == "all"
                   and r["left"]["arm"] == "qwen05/both" and r["left"]["source"] == "qwen05"]
        self.assertEqual((source["pairs"], source["effect_pp"]), (16, -43.75))
        unchanged = [r for r in rows if r["change"] == "order" and r["left"]["arm"] == "rules"]
        self.assertTrue(unchanged)
        self.assertTrue(all(r["ci95_pp"] == [0, 0] and r["nonzero_homes"] == 0 for r in unchanged))

    def test_incomplete_invalid_and_unmatched_episodes_fail(self):
        for rows in (self.rows[:-1], self.rows + self.rows[:1], self.rows[::-1]):
            with self.assertRaises(ValueError):
                e._grid(self.spec, rows)
        edits = [
            lambda r: r.update(need="blocked"),
            lambda r: r.update(first="0" * 64),
            lambda r: r["runs"].pop(),
            lambda r: r["runs"][0].update(path=-1),
            lambda r: r["runs"][0].update(path=True),
            lambda r: r["runs"][0].update(replies=["yes"]),
            lambda r: r["paths"][0]["scores"].update(served=True),
            lambda r: r["paths"][0]["scores"].update(served=1),
            lambda r: r["paths"].append(r["paths"][0]),
        ]
        for n, edit in enumerate(edits):
            damaged = deepcopy(self.rows)
            edit(damaged[1])
            with self.subTest(edit=n), self.assertRaises(ValueError):
                e._grid(self.spec, damaged)

    def test_cli_reads_sibling_sources_and_detects_changed_reports(self):
        self.archive_rows()
        with redirect_stdout(StringIO()):
            e.main(["prepare", str(self.out)])
            self.sources.assert_not_called()
            e.main(["seal", str(self.out)])
            self.sources.assert_called_once_with(self.parent)
            e.main(["verify", str(self.out), "--pipeline", str(self.archive), "--sources", str(self.parent)])
        report = json.loads((self.out / "results.json").read_bytes())
        supplement = list(read_log(self.out / "supplement.jsonl.gz"))
        self.assertEqual(report["homes"], 4)
        self.assertEqual(len(report["primary"]), 2)
        self.assertEqual(len(supplement), report["supplement"])
        self.assertTrue(all(not q["primary"] for q in supplement))
        with self.assertRaisesRegex(ValueError, "sealed"):
            e.finalize(self.out, verify=False)
        report["primary"][0]["effect_pp"] = 0
        (self.out / "results.json").write_bytes(json_bytes(report))
        with self.assertRaisesRegex(ValueError, "manifest"):
            e.finalize(self.out, verify=True)
        (self.out / "manifest.json").write_bytes(json_bytes(manifest(self.out, e.PROTOCOL, e.FILES)))
        with self.assertRaisesRegex(ValueError, "results.json"):
            e.finalize(self.out, verify=True)

    def test_source_binding_and_reconstructed_counts(self):
        self.archive_rows()
        self.sources.return_value = ({"other": "archive"}, {}, {})
        with self.assertRaisesRegex(ValueError, "sources.json"):
            e._read(self.archive, self.parent)
        self.sources.return_value = (self.binding, {}, {})
        (self.archive / "results.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "manifest"):
            e._read(self.archive, self.parent)
        (self.archive / "manifest.json").write_bytes(json_bytes(manifest(self.archive, p.PROTOCOL, p.FILES)))
        with self.assertRaisesRegex(ValueError, "results.json"):
            e._read(self.archive, self.parent)


if __name__ == "__main__":
    unittest.main()
