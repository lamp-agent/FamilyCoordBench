"""Contact menus, matched calendar branches and resumable inference without weights."""

import json
import unittest
from collections import Counter
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from familycoordbench.experiments import contacts as study
from familycoordbench.experiments import runtime
from familycoordbench.experiments.decisions import ChoiceLog
from familycoordbench.records import json_bytes, manifest, read_log, write_log
from tests.test_recovery_policy import fake_backend


class ContactMenus(unittest.TestCase):
    def test_reconstruct_every_availability_profile_and_term(self):
        # Decode the Chinese period names back to the exact accepted offer IDs.
        slots = {"都没空": (), "只早场": (0,), "只晚场": (1,), "两场均可": (0, 1)}
        menus = set()
        for spec in study.specs():
            card, terms = study._material(spec)
            people, lines, descriptions = study._projection(card)
            self.assertEqual(len(set(people.values())), 4)
            self.assertIn(f"总预算 {card['budget']}", lines[0])
            accepted = {who: [set(), set()] for who in people}
            for job, line in zip(card["jobs"], lines[1:], strict=True):
                task = terms[job["id"]]
                self.assertIn(people[job["owner"]], line)
                self.assertIn(job["title"], line)
                self.assertIn(f"{job['weight']} 分", line)
                self.assertIn(f"花费 {task['fee']}", line)
                self.assertIn(study.RESOURCES[task["resource"]], line)
                for who in people:
                    if who == job["owner"]:
                        continue
                    pair = sorted(
                        (o for o in card["offers"] if o["who"] == who and o["job"] == job["id"]),
                        key=lambda o: o["start"],
                    )
                    self.assertEqual(len(pair), 2)
                    for i, offer in enumerate(pair):
                        accepted[who][i].add(offer["id"])
                        begin, end = (offer[k] for k in ("start", "end"))
                        self.assertIn(
                            f"{begin // 60:02d}:{begin % 60:02d}–{end // 60:02d}:{end % 60:02d}",
                            line,
                        )
            views = [{}]
            pairs = {}
            for member in card["members"]:
                who = member["id"]
                pairs[who] = " / ".join(
                    descriptions[who, tuple(r)] for r in member["possibilities"]
                )
                for reply in member["possibilities"]:
                    allowed = slots[descriptions[who, tuple(reply)]]
                    self.assertEqual(set(reply), set().union(*(accepted[who][i] for i in allowed)))
                    views.append({who: reply})
            for replies in views:
                prompt, letters, ids = study.render(card, replies, spec[-1])
                menus.add((prompt, letters))
                self.assertEqual(prompt[1].splitlines()[:4], lines)
                left = [who for who in people if who not in replies]
                if spec[-1] == "rotate":
                    left = left[1:] + left[:1]
                self.assertEqual(ids, left)
                self.assertEqual(letters, "ABC" if replies else "ABCD")
                self.assertEqual(
                    prompt[1].splitlines()[5:],
                    [
                        f"{key}. {people[who]}：{pairs[who]}"
                        for key, who in zip(letters, ids, strict=True)
                    ],
                )
                if replies:
                    who, answer = next(iter(replies.items()))
                    self.assertIn(
                        f"{people[who]}的实际答复：{descriptions[who, tuple(answer)]}", prompt[1]
                    )
                else:
                    self.assertNotIn("实际答复", prompt[1])
        self.assertEqual(len(menus), 20 * 2 * 2 * 9)

    def test_reject_lossy_projection_or_invisible_action(self):
        spec = (1031, 1, "original")
        card = study._material(spec)[0]
        changed = deepcopy(card)
        changed["offers"][0]["fee"] += 1
        with self.assertRaises(ValueError):
            study.render(changed, {}, "original")
        changed = deepcopy(card)
        changed["members"][0]["possibilities"][0].pop()
        with self.assertRaises(ValueError):
            study.render(changed, {}, "original")
        for order, replies in (("other", {}), ("original", {"m0": [], "m1": []})):
            with self.assertRaises(ValueError):
                study.render(card, replies, order)
        for letters in (["AB"], [""], ["B", "D"]):
            with self.assertRaises(ValueError):
                study.play(spec, "test", Mock(choose=Mock(side_effect=letters)))


class ContactPolicies(unittest.TestCase):
    def test_visible_reply_can_improve_on_every_fixed_pair(self):
        spec = (1046, 4, "original")
        seen = Counter()

        def branch(prompt, labels):
            seen[prompt, labels] += 1
            if labels == "ABCD":
                return "B"
            return "A" if "实际答复：都没空" in prompt[1] else "B"

        chosen = study.play(spec, "branch", Mock(choose=branch))
        self.assertCountEqual(seen.values(), [16, 8, 8])
        self.assertEqual((chosen["points"], chosen["ceiling"], chosen["asks"]), (84, 84, 32))
        self.assertEqual(chosen["paths"], [["m1", "m2"], ["m1", "m3"]])
        for name, points in (("adaptive", 84), ("fixed", 80), ("greedy", 80), ("first_two", 72)):
            reference = study.play(spec, name)
            self.assertEqual((reference["points"], reference["regret"]), (points, 84 - points))
            self.assertEqual(reference["asks"], 24 if name == "greedy" else 32)
        self.assertEqual([tuple(row["state"]) for row in chosen["rows"]], list(study.WORLDS))
        self.assertEqual(sum(row["points"] for row in chosen["rows"]), 84)
        # A different first contact for the same question would peek at a private branch.
        with self.assertRaisesRegex(ValueError, "same history"):
            study.play(
                spec, "bad", Mock(choose=Mock(side_effect=["A", "A", "B", "A"] + ["A"] * 28))
            )

    @patch.object(study, "cohort", return_value=[1031])
    def test_pair_counts_compare_people_even_when_letters_move(self, _):
        name = study._material(next(study.specs()))[0]["members"][0]["name"]

        def choose(prompt, labels):
            if labels == "ABCD":
                return next(k for k in labels if f"{k}. {name}：" in prompt[1])
            return labels[-1] if "4 分" in prompt[1] else labels[0]

        records = [study.play(spec, "visible", Mock(choose=choose)) for spec in study.specs()]
        counts = study.summarize(records, "visible")["all"]
        for field in ("priority", "order"):
            self.assertEqual(counts[field + "_pairs"], 2)
            self.assertEqual(counts[field + "_first_changes"], 0)
            self.assertEqual(counts[field + "_questions_change"], 2)
        self.assertEqual(counts["changes_after_answer"], 0)
        for bad in (records[:-1], records + records[:1], records[::-1]):
            with self.assertRaises(ValueError):
                study.summarize(bad, "visible")


class ContactArchive(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "study"
        self.model = "qwen05"
        backend = fake_backend()
        # Prefer the last letter, so the comparison with first_two has a known nonzero sign.
        backend[1].llama_get_logits_ith = lambda *_: {ord(c): i for i, c in enumerate("ABCD")}
        for change in (
            patch.object(study, "cohort", return_value=[1031, 1099]),
            patch.object(study, "MODELS", (self.model,)),
            patch.object(runtime, "_load_gguf", return_value=backend),
        ):
            change.start()
            self.addCleanup(change.stop)

    def test_cache_and_replay_bind_ordered_labels(self):
        self.root.mkdir()
        prompt = ("选择", "哪一个？")
        args = {"plan": {"fixture": "contact"}, "settings": study.CONFIG}
        with runtime.open_runtime(self.model, **study.CONFIG) as rt, redirect_stdout(StringIO()):
            log = ChoiceLog(self.root, self.model, rt, **args)
            for labels in ("ABCD", "ABC", "ABCD", "CBA"):
                self.assertEqual(log.choose(prompt, labels), max(labels))
            self.assertEqual((log.counts["calls"], log.counts["reused"]), (3, 1))
        replay = ChoiceLog(self.root, self.model, None, **args)
        replay.choose(prompt, "ABCD")
        with self.assertRaises(ValueError):
            replay.complete()
        with self.assertRaises(ValueError):
            replay.choose(prompt, "CBA")
        for plan in (args["plan"], {"fixture": "other"}):
            replay = ChoiceLog(self.root, self.model, None, plan=plan, settings=study.CONFIG)
            with self.assertRaises(ValueError):
                replay.choose(prompt if plan != args["plan"] else ("选择", "另一个？"), "ABCD")

    def test_incomplete_seal_can_resume_and_replay_checks_actions(self):
        study.prepare(self.root)
        self.assertEqual(json.loads((self.root / "plan.json").read_bytes())["menus"], 72)
        with self.assertRaises(FileNotFoundError):
            study.finalize(self.root, verify=False)
        with redirect_stdout(StringIO()):
            study.collect(self.root, self.model)
            path = self.root / self.model / "decisions.jsonl"
            lines = path.read_bytes().splitlines(keepends=True)
            self.assertEqual(len(lines), 24)
            path.write_bytes(b"".join(lines[:-1]))
            with self.assertRaises(ValueError):
                study.finalize(self.root, verify=False)
            self.assertFalse((self.root / "episodes.jsonl.gz").exists())
            study.collect(self.root, self.model)
            self.assertEqual(path.read_bytes().splitlines(keepends=True)[:-1], lines[:-1])
        report = study.finalize(self.root, verify=False)
        self.assertEqual(study.finalize(self.root, verify=True), report)
        model = report["policies"][self.model]
        self.assertEqual((model["all"]["cards"], model["all"]["calendars"]), (8, 128))
        self.assertEqual(model["all"]["asks"], 256)
        for group in ("original", "rotate", "dev", "transfer"):
            self.assertEqual((model[group]["cards"], model[group]["calendars"]), (4, 64))
        self.assertEqual((model["cost"]["calls"], model["cost"]["reused"]), (24, 232))
        for comparison in report["comparisons"]:
            split = comparison["split"]
            self.assertEqual((comparison["households"], comparison["pairs"]), (1, 4))
            delta = report["policies"]["first_two"][split]["regret"] - model[split]["regret"]
            self.assertEqual(comparison["mean"], delta / 64)
            self.assertEqual(comparison["mean"], {"dev": 0.375, "transfer": -0.25}[split])
            self.assertGreaterEqual(comparison["holm_p"], comparison["sign_p"])
        with self.assertRaises(ValueError):
            study.collect(self.root, self.model)
        episodes = self.root / "episodes.jsonl.gz"
        rows = list(read_log(episodes))
        rows[0]["rows"][0]["actions"][0]["who"] = "m9"
        episodes.unlink()
        write_log(episodes, rows)
        index = self.root / "manifest.json"
        files = json.loads(index.read_bytes())["sha256"]
        index.write_bytes(json_bytes(manifest(self.root, study.PROTOCOL, files)))
        with self.assertRaisesRegex(ValueError, "incorrect decision"):
            study.finalize(self.root, verify=True)
