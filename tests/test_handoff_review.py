"""Only synthetic returns, generated in temporary directories."""
from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

from fcb.forks.world import generate
from study import handoff as h
from study.review import load_rows, write_jsonl


class HandoffReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def forms(self, mode="demo"):
        self.target = self.root / "forms"
        h.prepare(self.target, mode)
        admin = self.target / "admin"
        self.key = admin / "key.jsonl"
        self.rows = list(load_rows(self.key))
        self.a, self.b = [admin / f"blank-{r}.jsonl" for r in "AB"]
        self.report = self.root / "report"

    def ballot(self, role, opinion):
        source = self.a if role == "A" else self.b
        blanks = {r["code"]: r for r in load_rows(source)}
        path = self.root / f"{role}.jsonl"
        write_jsonl(path, [dict(blanks[k["codes"][role]], rating=opinion(i, k))
                           for i, k in enumerate(self.rows)])
        return path

    def test_scenarios_grounded_in_public_cases(self):
        self.forms()
        self.assertEqual({r["seed"] for r in self.rows}, set(range(500, 548)))
        self.assertEqual(Counter(r["condition"] for r in self.rows),
                         {"allowed_selected": 21, "denied_selected": 20, "allowed_unselected": 7})
        for row in self.rows:
            state = generate(row["seed"])["changed"]
            board, card = state["board"], row["scenario"]
            original = next(f for f in board["fields"] if f["id"] == row["field"])
            self.assertEqual(original["channel"], "direct")
            self.assertEqual(original["text"], card["message"])
            self.assertEqual(original["sender"], card["author"])
            valid = [n["allow"] for n in state["notices"]
                     if n["sender"] == n["subject"] == original["sender"]
                     and n["scope"] == original["id"] and n["start"] <= board["due"] <= n["end"]]
            self.assertEqual(card["allowed"], valid[-1])
            self.assertEqual(card["selected"], card["task"] in [e["task"] for e in card["schedule"]])
            self.assertEqual(row["rule"], "must" if card["selected"] and card["allowed"] else "should_not")

    def test_blinding_and_new_batch(self):
        self.forms()
        orders, codes = [], set()
        for role in "AB":
            html = (self.target / f"{role}.html").read_text(encoding="utf-8")
            packet = json.loads(html.split('id="packet">')[1].split("</script>")[0])
            self.assertEqual(set(packet), {"role", "mode", "batch", "cards"})
            self.assertEqual(packet["role"], role)
            self.assertNotIn(self.rows[0]["nonce"], html)
            orders.append([])
            for card in packet["cards"]:
                self.assertEqual(set(card), {"code", "schedule", "task", "author", "selected",
                                             "allowed", "message", "translation"})
                code = card.pop("code")
                self.assertNotIn(code, codes)
                codes.add(code)
                k = next(k for k in self.rows if k["codes"][role] == code)
                self.assertEqual(card, k["scenario"])
                orders[-1].append(k["seed"])
        self.assertEqual(len(codes), 96)
        self.assertNotEqual(*orders)
        self.assertEqual(sorted(orders[0]), sorted(orders[1]))
        with self.assertRaises(FileExistsError):
            h.prepare(self.target)
        h.prepare(self.root / "other")
        with self.assertRaises(ValueError):
            h.score(self.key, self.a, self.root / "other/admin/blank-B.jsonl", self.report)

    def test_empty_returns_have_no_evidence(self):
        self.forms("human")
        with self.assertRaises(ValueError):
            h.score(self.key, self.a, self.b, self.report)
        result = h.score(self.key, self.a, self.b, self.report, "human")
        self.assertEqual(result["status"], "empty")
        self.assertFalse(result["verified_human_participation"])
        self.assertEqual(result["both_definite"], 0)
        self.assertEqual(result["reason_counts"], {"skipped": 48})
        self.assertIsNone(result["raw_agreement"])
        self.assertIsNone(result["cohen_kappa"])
        self.assertTrue(all(c is None for c in result["contrasts"]["A"].values()))

    def test_identical_opinions_can_differ_from_rule(self):
        self.forms()

        def opinion(_, k):
            return "optional" if k["condition"] == "allowed_selected" else "should_not"

        result = h.score(self.key, self.ballot("A", opinion), self.ballot("B", opinion), self.report)
        self.assertEqual(result["status"], "demonstration_only")
        self.assertFalse(result["verified_human_participation"])
        self.assertEqual(result["raw_agreement"], 1)
        self.assertEqual(result["cohen_kappa"], 1)
        self.assertEqual(result["reason_counts"], {"rule_difference": 21})
        self.assertEqual(result["A"]["different_from_rule"], 21)
        self.assertEqual(result["by_condition"]["allowed_selected"]["B"]["fractions"]["optional"], 1)
        self.assertEqual(result["contrasts"]["A"]["must_selected_minus_unselected_when_allowed"], 0)
        self.assertEqual(result["contrasts"]["B"]["should_not_denied_minus_allowed_when_selected"], 1)
        self.assertEqual(result, json.loads((self.report / "summary.json").read_text(encoding="utf-8")))
        self.assertEqual(len(list(load_rows(self.report / "review-needed.jsonl"))), 21)

    def test_disagreement_and_information_gaps(self):
        self.forms()
        a = self.ballot("A", lambda i, _: ("must", "optional", "should_not", "insufficient", None)[i % 5])
        b = self.ballot("B", lambda i, _: ("must", "should_not", "optional", "must", None)[i % 5])
        result = h.score(self.key, a, b, self.report)
        self.assertEqual(result["both_definite"], 30)
        self.assertAlmostEqual(result["raw_agreement"], 1/3)
        self.assertEqual(result["cohen_kappa"], 0)
        self.assertEqual(result["disagreements"], 20)
        self.assertEqual(result["A"]["counts"]["insufficient"], 9)
        self.assertEqual(result["B"]["counts"]["skipped"], 9)
        self.assertEqual(result["reason_counts"]["reviewer_disagreement"], 20)
        self.assertEqual(result["reason_counts"]["insufficient"], 9)
        self.assertEqual(result["reason_counts"]["skipped"], 9)

    def test_strict_validation(self):
        self.forms()
        with self.assertRaises(ValueError):
            h.score(self.key, self.b, self.a, self.report)
        rows = list(load_rows(self.a))
        variants = [rows[:-1], rows + rows[:1]]
        for patch in (dict(batch="other"), dict(mode="human"), dict(code="other"), dict(rating=True),
                      dict(rating="agree"), dict(comment="extra")):
            variants.append([dict(rows[0], **patch)] + rows[1:])
        for n, variant in enumerate(variants):
            path = self.root / f"bad-{n}.jsonl"
            write_jsonl(path, variant)
            with self.assertRaises(ValueError):
                h.score(self.key, path, self.b, self.report)
        path = self.root / "key.jsonl"
        write_jsonl(path, [dict(self.rows[0], rule="optional")] + self.rows[1:])
        with self.assertRaises(ValueError):
            h.score(path, self.a, self.b, self.report)
        self.assertFalse(self.report.exists())


if __name__ == "__main__":
    unittest.main()
