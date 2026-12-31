"""Synthetic returns exercise the review workflow without involving participants."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from familycoordbench.records import digest, store
from study import holdout, holdout_review as review


def read_page(path):
    page = path.read_text(encoding="utf-8")
    return json.JSONDecoder().raw_decode(page.split("const form=", 1)[1])[0]


class HoldoutReviewTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name) / "review"
        self.source = holdout.rehearsal()
        self.groups = {g["task"]: g for g in self.source["groups"]}
        self.record = review.start(self.source, self.root)

    def submit(self, stage, reader, override=None):
        path, = (self.root / "send" / stage).glob(reader + "-*.html")
        form = read_page(path)
        answers = []
        for card in form["cards"]:
            group = self.groups[card["task"]]
            if "detail" not in card:
                valid = [0, 1, 2]
            else:
                key = next(v["correct"] for v in group["variants"] if v["detail"] == card["detail"])
                valid = [key]
            if override is not None:
                valid = override(valid)
            answers.append(sorted(card["choices"].index(group["choices"][i]) for i in valid))
        target = self.root / "inbox" / (form["code"] + ".json")
        store(target, dict(form=form, answers=answers))
        return target

    def step(self, **kwargs):
        return review.advance(self.source, self.root, self.record, **kwargs)

    def test_blinded_packets_and_replay(self):
        seen, codes = {"A": set(), "B": set()}, set()
        for number, stage in enumerate(review.WAVES):
            self.assertEqual({p.name for p in (self.root / "send").iterdir()}, set(review.WAVES[:number + 1]))
            for reader in review.READERS:
                form = holdout._read(self.submit(stage, reader))["form"]
                self.assertEqual(set(form), {"mode", "protocol", "code", "cards"})
                self.assertEqual(form["mode"], "rehearsal")
                self.assertNotIn(form["code"], codes)
                codes.add(form["code"])
                self.assertEqual(sorted(c["task"] for c in form["cards"]), sorted(self.groups))
                for card in form["cards"]:
                    fields = {"task", "service", "choices", "item"}
                    self.assertEqual(set(card), fields | ({"detail"} if number else set()))
                    self.assertNotIn(card["item"], codes)
                    codes.add(card["item"])
                    if number:
                        seen[reader].add(card["detail"])
            result = self.step()
        for reader in review.READERS:
            self.assertEqual(len(seen[reader]), 6)
        self.assertEqual(result["source_sha256"], holdout.audit(self.source)["private_sha256"])
        self.assertEqual((result["flagged_cases"], result["disagreements"], len(result["cases"])), (0, 0, 8))
        self.assertFalse(result["verified_independence"] or result["verified_human_participation"])
        self.assertEqual(result, self.step(verify=True))
        with self.assertRaises(FileExistsError):
            self.step()
        (self.root / "admin" / "report.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "report changed"):
            self.step(verify=True)

    def test_key_invariance_and_safe_text(self):
        self.source["groups"][0]["task"] = "</script><div>fiction</div>"
        other = deepcopy(self.source)
        for group in other["groups"]:
            for variant in group["variants"]:
                variant["correct"] = (variant["correct"] + 1) % 3
        for reader in review.READERS:
            for wave in range(4):
                form, _ = review._form(self.source, "f" * 64, reader, wave, [])
                changed, _ = review._form(other, "f" * 64, reader, wave, [])
                self.assertEqual(review._page(form), review._page(changed))
                self.assertNotIn(b"</script><div>", review._page(form))
                self.assertNotIn(digest(self.source).encode(), review._page(form))

    def test_disagreement_multiple_none_and_shared_wrong_choice(self):
        def first_reader(valid):
            if len(valid) == 3:
                return [0, 1]
            return {0: [], 1: [0, 1], 2: [0]}[valid[0]]

        for stage in review.WAVES:
            self.submit(stage, "A", first_reader)
            self.submit(stage, "B", lambda valid: [0] if valid == [2] else valid)
            result = self.step()
        self.assertEqual((result["flagged_groups"], result["flagged_cases"], result["disagreements"]), (2, 8, 6))
        self.assertEqual([row["flags"] for row in result["cases"][:4]], [
            ["disagreement", "A_brief_restricted"], ["disagreement", "A_none"],
            ["disagreement", "A_multiple"], ["A_key_excluded", "B_key_excluded"]])
        src = self.root.parent / "source.json"
        store(src, self.source)
        with redirect_stdout(StringIO()):
            self.assertEqual(review.main(["verify", str(src), str(self.root), "--review", self.record]), 1)

    def test_gates_and_changed_submissions(self):
        a = self.submit("brief", "A")
        with self.assertRaisesRegex(ValueError, "missing inbox"):
            self.step()
        b = self.submit("brief", "B")
        original = holdout._read(b)
        b.write_bytes(a.read_bytes())
        with self.assertRaisesRegex(ValueError, "changed return"):
            self.step()
        for bad in (None, [True], [1, 1], [3], ["0"], -1):
            data = deepcopy(original)
            data["answers"][0] = bad
            b.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid choice"):
                self.step()
        self.assertFalse((self.root / "send" / "detail-1").exists())
        b.write_text(json.dumps(original), encoding="utf-8")
        self.assertEqual(self.step(), "detail-1")
        original["answers"][0] = []
        b.write_text(json.dumps(original), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "earlier return"):
            self.step()

    def test_source_change_and_wrong_round(self):
        with self.assertRaisesRegex(ValueError, "review digest"):
            review.advance(self.source, self.root, "a" * 64)
        self.source["groups"][0]["seed"] += 1
        with self.assertRaisesRegex(ValueError, "fresh review"):
            self.step()
        with self.assertRaises(FileExistsError):
            review.start(self.source, self.root)
        self.source["protocol"] = holdout.PROTOCOL
        with self.assertRaisesRegex(ValueError, "overlap"):
            review.start(self.source, self.root.parent / "unexpected")
