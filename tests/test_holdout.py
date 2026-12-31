"""Invented fixtures for the administrator workflow, never evaluation evidence."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from familycoordbench.households import catalog
from familycoordbench.records import store
from study import holdout


def synthetic():
    return holdout.rehearsal()


class HoldoutTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.bundle = self.root / "locked"
        self.back = self.root / "submission"
        self.back.mkdir()

    def prepare(self):
        receipt = holdout.freeze(synthetic(), self.bundle)
        self.commit = receipt["commitment"]
        self.key = holdout._read(self.bundle / "admin" / "vault.json")["key"]
        for packet in (self.bundle / "forms").glob("*.json"):
            data = holdout._read(packet)
            for row in data["items"]:
                row["selection"] = self.key[row["item"]]["correct"]
            store(self.back / packet.name, data)

    def test_all_public_material_and_within_batch_overlap(self):
        clean = holdout.audit(synthetic())
        self.assertTrue(clean["clear"])
        self.assertEqual((clean["public_homes"], clean["public_templates"], clean["public_variants"]),
                         (120, 25, 75))
        for split in catalog.SPLITS:
            private = synthetic()
            group = private["groups"][0]
            roster = catalog.household(catalog.seeds(split)[0])
            names = [m["name_en" if i % 2 else "name"] for i, m in enumerate(roster["members"])]
            group.update(seed=roster["seed"], members=names[::-1])
            mask = catalog.templates(split)[0]
            group.update(id=mask["id"], mechanism=mask["mechanism"].upper() + "-v2",
                         choices=mask["choices"][::-1], task=mask["task_en"].swapcase() + "！")
            group["variants"][0]["detail"] = catalog.variants(mask["id"])[2]["detail"]
            problems = holdout.audit(private)["overlaps"]
            self.assertTrue({"seed", "roster", "id", "mechanism", "choices", "task", "detail/1"}
                            <= {r["field"] for r in problems})
            with self.assertRaisesRegex(ValueError, "overlap"):
                holdout.freeze(private, self.bundle)
            self.assertFalse(self.bundle.exists())
        private = synthetic()
        first, second = private["groups"]
        second.update(members=first["members"][::-1], mechanism=first["mechanism"],
                      task=first["task"].replace("走访", "拜访"))
        overlap = holdout.audit(private)["overlaps"]
        self.assertEqual({r["field"] for r in overlap}, {"task", "roster", "mechanism"})

    def test_normalized_reuse_and_invalid_inputs(self):
        task = catalog.variants("books")[0]
        source = synthetic()
        group = source["groups"][0]
        group["choices"] = ["２０ 册", "30册", "４０册"]
        group["mechanism"] = "数 量"
        group["task"] = " ".join(task["task"])
        fields = {r["field"] for r in holdout.audit(source)["overlaps"]}
        self.assertTrue({"choices", "mechanism", "task"} <= fields)
        for bad in (holdout.template(), dict(protocol=holdout.PROTOCOL, groups=[])):
            with self.assertRaises(ValueError):
                holdout.audit(bad)
        for update in ({"correct": True}, {"correct": 1}, {"detail": " "}, {"extra": 1}):
            altered = synthetic()
            altered["groups"][0]["variants"][0].update(update)
            with self.assertRaises(ValueError):
                holdout.audit(altered)

    def test_blind_questions_keep_each_triple_apart_and_reindex_correctly(self):
        self.prepare()
        original = {g["id"]: g for g in synthetic()["groups"]}
        seen, targets = set(), {}
        for path in (self.bundle / "forms").glob("*.json"):
            data = holdout._read(path)
            self.assertEqual(data["commitment"], self.commit)
            self.assertEqual(len(data["items"]), 2)
            paired = set()
            for row in data["items"]:
                self.assertEqual(set(row), {"item", "service", "task", "choices", "detail", "selection"})
                self.assertIsNone(row["selection"])
                self.assertNotIn(row["item"], seen)
                seen.add(row["item"])
                key = self.key[row["item"]]
                paired.add(key["group"])
                g = original[key["group"]]
                answer = next(v for v in g["variants"] if v["detail"] == row["detail"])
                self.assertEqual(row["choices"][key["correct"]], g["choices"][answer["correct"]])
                self.assertEqual(targets.setdefault(g["id"], row["choices"]), row["choices"])
            self.assertEqual(paired, set(original))
        self.assertEqual(len(seen), 6)
        score = holdout.score(self.bundle, self.back, self.commit)
        self.assertEqual((score["correct"], score["all_three"]), (6, 2))
        for path in self.back.glob("*.json"):
            data = holdout._read(path)
            for r in data["items"]:
                r["selection"] = 0
            path.write_text(json.dumps(data), encoding="utf-8")
        score = holdout.score(self.bundle, self.back, self.commit)
        self.assertEqual((score["correct"], score["all_three"]), (2, 0))

    def test_commitment_and_strict_submissions(self):
        self.prepare()
        with self.assertRaises(ValueError):
            holdout.score(self.bundle, self.back, "0" * 64)
        with self.assertRaises(FileExistsError):
            holdout.freeze(synthetic(), self.bundle)
        path = self.back / "A.json"
        good = holdout._read(path)
        for change in (lambda d: d["items"].pop(), lambda d: d["items"].reverse(),
                       lambda d: d.update(commitment="other"),
                       lambda d: d["items"][0].update(selection=True),
                       lambda d: d["items"][0].update(selection=3),
                       lambda d: d["items"][0].update(detail="different"),
                       lambda d: d["items"][0].update(extra="private"),
                       lambda d: d["items"][0].update(d["items"][1])):
            bad = deepcopy(good)
            change(bad)
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                holdout.score(self.bundle, self.back, self.commit)
        path.write_text('{"items":[],"items":[]}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            holdout.score(self.bundle, self.back, self.commit)
        path.write_text(json.dumps(good), encoding="utf-8")
        keypath = self.bundle / "admin" / "vault.json"
        changed = holdout._read(keypath)
        changed["key"][next(iter(self.key))]["correct"] = -1
        keypath.write_text(json.dumps(changed), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "commitment"):
            holdout.score(self.bundle, self.back, self.commit)

    def test_cli_requires_private_review_and_new_paths(self):
        seedfile = self.root / "source.json"
        review = self.root / "overlap.json"
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            holdout.main(["template", "--out", str(seedfile)])
            self.assertEqual(holdout._read(seedfile), holdout.template())
            with self.assertRaises(SystemExit):
                holdout.main(["template", "--out", str(seedfile)])
            source = synthetic()
            source["groups"][0]["seed"] = catalog.seeds()[0]
            seedfile.write_text(json.dumps(source), encoding="utf-8")
            with self.assertRaises(SystemExit) as exit_code:
                holdout.main(["audit", str(seedfile), "--out", str(review)])
            self.assertEqual(exit_code.exception.code, 1)
            self.assertFalse(holdout._read(review)["clear"])

    def test_offline_cli_freeze_and_score_round_trip(self):
        def cli(*args):
            return subprocess.run([sys.executable, "-B", "-m", "study.holdout", *args],
                                  cwd=Path(__file__).resolve().parents[1], check=True,
                                  capture_output=True, text=True).stdout

        material = self.root / "private.json"
        output = self.root / "summary.json"
        cli("rehearsal", "--out", material)
        self.assertEqual(holdout._read(material), synthetic())
        message = cli("freeze", material, "--out", self.bundle)
        witness = holdout._read(self.bundle / "commitment.json")
        self.assertIn(witness["commitment"], message)
        for form in (self.bundle / "forms").glob("*.json"):
            blank = holdout._read(form)
            for item in blank["items"]:
                item["selection"] = 1
            store(self.back / form.name, blank)
        cli("score", self.bundle, self.back, "--commit", witness["commitment"], "--out", output)
        result = holdout._read(output)
        self.assertEqual(result["mode"], "rehearsal")
        self.assertEqual((result["correct"], result["all_three"]), (2, 0))
        self.assertEqual(set(result), set(witness) | {"submission_sha256", "questions", "correct", "all_three"})
