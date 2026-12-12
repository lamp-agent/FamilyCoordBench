"""Synthetic checks only. No ratings from actual participants."""
from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

from study.language import KINDS, LABELS, prepare, score
from study.review import load_rows, write_jsonl


class LanguageReviewTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def forms(self, limit=6, mode="demo"):
        target = self.root / "forms"
        prepare(target, limit, mode)
        self.admin = target / "admin"
        self.key = self.admin / "key.jsonl"
        self.rows = list(load_rows(self.key))
        self.a, self.b = [self.admin / f"blank-{r}.jsonl" for r in "AB"]
        self.report = self.root / "report"

    def ballot(self, role, ratings):
        source = self.a if role == "A" else self.b
        by_code = {r["code"]: r for r in load_rows(source)}
        rows = [by_code[item["codes"][role]] for item in self.rows]
        self.assertEqual(len(rows), len(ratings))
        result = self.root / f"{role}.jsonl"
        write_jsonl(result, [dict(r, rating=v) for r, v in zip(rows, ratings)])
        return result

    def test_blind_balanced_and_unlinked(self):
        for count in (24, 144):
            target = self.root / str(count)
            if count == 144:
                prepare(target)
            else:
                prepare(target, count)
            keys = list(load_rows(target / "admin" / "key.jsonl"))
            self.assertEqual(Counter((k["kind"], k["label"]) for k in keys),
                             {(kind, label): count // 6 for kind in KINDS for label in LABELS})
            all_codes, orders = set(), []
            for role in "AB":
                page = (target / f"{role}.html").read_text(encoding="utf-8")
                packet = json.loads(page.split('id="packet">')[1].split("</script>")[0])
                self.assertEqual(set(packet), {"questions", "role", "mode", "batch"})
                self.assertEqual(packet["role"], role)
                self.assertNotIn(keys[0]["nonce"], page)
                self.assertNotIn('"label"', page)
                by_code = {k["codes"][role]: k for k in keys}
                order = []
                for item in packet["questions"]:
                    self.assertEqual(set(item), {"question", "reply", "code"})
                    key = by_code.pop(item["code"])
                    self.assertEqual((item["question"], item["reply"]), (key["question"], key["text"]))
                    self.assertNotIn(item["code"], all_codes)
                    all_codes.add(item["code"])
                    order.append((key["kind"], key["voice"]))
                self.assertFalse(by_code)
                self.assertTrue(all(x != y for x, y in zip(order, order[1:])))
                orders.append([q["reply"] for q in packet["questions"]])
            self.assertNotEqual(*orders)
            with self.assertRaises(FileExistsError):
                prepare(target)

    def test_null_templates_never_count_as_human(self):
        self.forms(mode="human")
        with self.assertRaises(ValueError):
            score(self.key, self.a, self.b, self.report)
        metrics = score(self.key, self.a, self.b, self.report, mode="human")
        self.assertEqual(metrics["status"], "empty")
        self.assertFalse(metrics["verified_human_participation"])
        self.assertEqual(metrics["both_definite"], 0)
        self.assertIsNone(metrics["raw_agreement"])
        self.assertIsNone(metrics["cohen_kappa"])
        self.assertIsNone(metrics["A"]["label_agreement"])
        self.assertEqual(metrics["review_needed"], 6)

    def test_metrics_and_flags(self):
        self.forms()
        a = self.ballot("A", ["agree", "refuse", "agree", "refuse", "ambiguous", None])
        b = self.ballot("B", ["agree", "refuse", "refuse", "agree", "agree", "refuse"])
        result = score(self.key, a, b, self.report)
        self.assertEqual(result["status"], "demonstration_only")
        self.assertEqual(result["both_definite"], 4)
        self.assertEqual(result["raw_agreement"], .5)
        self.assertEqual(result["cohen_kappa"], 0)
        self.assertEqual(result["reason_counts"]["reviewer_disagreement"], 2)
        self.assertEqual(result["any_skipped"], 1)
        self.assertEqual(result["A"]["ambiguous"], 1)
        self.assertEqual(result["B"]["definite"], 6)
        self.assertEqual(sum(v["items"] for v in result["by_intent"].values()), 6)
        self.assertEqual(result, json.loads((self.report / "summary.json").read_text()))
        self.assertEqual(result["review_needed"], len(list(load_rows(self.report / "review-needed.jsonl"))))

    def test_agreement_is_distinct_from_agreement_with_labels(self):
        self.forms()
        wrong = ["agree" if k["label"] == "refuse" else "refuse" for k in self.rows]
        result = score(self.key, self.ballot("A", wrong), self.ballot("B", wrong), self.report)
        self.assertEqual(result["raw_agreement"], 1)
        self.assertEqual(result["cohen_kappa"], 1)
        self.assertEqual(result["A"]["label_agreement"], 0)
        self.assertEqual(result["reason_counts"], {"label_disagreement": 6})

    def test_reject_invalid_and_mismatched_returns(self):
        self.forms()
        for limit in (0, 145):
            with self.assertRaises(ValueError):
                prepare(self.root / "bad", limit)
        with self.assertRaises(ValueError):
            score(self.key, self.b, self.a, self.report)
        rows = list(load_rows(self.a))
        variants = [rows[:-1], rows + rows[:1]]
        for patch in (dict(batch="other"), dict(mode="human"), dict(code="other"), dict(rating=1),
                      dict(rating="yes"), dict(comment="extra")):
            variants.append([dict(rows[0], **patch)] + rows[1:])
        for n, variant in enumerate(variants):
            path = self.root / f"bad-{n}.jsonl"
            write_jsonl(path, variant)
            with self.assertRaises(ValueError):
                score(self.key, path, self.b, self.report)
        tampered = self.root / "tampered.jsonl"
        write_jsonl(tampered, self.rows[:-1])
        with self.assertRaises(ValueError):
            score(tampered, self.a, self.b, self.report)
        self.assertFalse(self.report.exists())


if __name__ == "__main__":
    unittest.main()
