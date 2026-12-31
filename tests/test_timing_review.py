"""Synthetic form round-trips only. No participant files are read."""
from datetime import date, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from study import timing_review as r


class TimingReview(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "demo"
        self.out = self.root / "summary"
        r.main(["prepare", str(self.root)])
        self.key = r._load(self.root / "admin.json")
        self.a, self.b = [self.root / f"{role}-return.json" for role in "AB"]

    @staticmethod
    def write(path, data):
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def filled(self, role, choices=None):
        form = r.packet(self.key, role)
        votes = [(choices or {}).get(case, []) for case in r._order(self.key, role)]
        return dict(form=form, consent=True, votes=votes)

    def test_counterbalance_and_blinding(self):
        for role in "AB":
            form = r.packet(self.key, role)
            page = (self.root / f"{role}.html").read_text(encoding="utf-8")
            self.assertIn(r.compact(form), page)
            self.assertEqual(len(form["cards"]), 10)
            self.assertEqual(len({card["text"] for card in form["cards"]}), 10)
            for card in form["cards"]:
                self.assertEqual(set(card), {"text", "choices"})
                self.assertEqual(len(set(card["choices"])), 4)
            for marker in ("https:", "http:", "innerHTML", self.key["nonce"], '"home"',
                           '"shock"', '"route"', '"answer"', "ground_truth", "maybe_yes"):
                self.assertNotIn(marker, page)
        a, b = [list(r._order(self.key, role)) for role in "AB"]
        self.assertCountEqual(a, b)
        self.assertTrue(set(a[:5]).isdisjoint(b[:5]))
        for case in a:
            topic, side = case
            self.assertEqual(abs(a.index(case) - a.index((topic, 1-side))), 5)
            first = r.packet(self.key, "A")["cards"][a.index(case)]
            second = r.packet(self.key, "B")["cards"][b.index(case)]
            self.assertEqual(first["text"], second["text"])
            self.assertEqual(first["choices"], second["choices"][::-1])
        with self.assertRaises(FileExistsError):
            r.prepare(self.root)

    def test_matches_by_visible_fact_not_display_position(self):
        x, y = r.PAIRS["window"][2][:2]
        choices = {("window", 0): [x, y], ("window", 1): [x], ("receipt", 0): None,
                   ("receipt", 1): "unknown", ("wait", 0): None}
        self.write(self.a, self.filled("A", choices))
        choices.update({("window", 0): [y, x], ("window", 1): [x, y], ("wait", 0): "unknown"})
        self.write(self.b, self.filled("B", choices))
        report = r.score(self.root, self.a, self.b, self.out)
        self.assertEqual(r._load(self.out / "summary.json"), report)
        self.assertEqual(report["status"], "demonstration_only")
        self.assertEqual((report["total"], report["compared"], report["review_needed"]), (10, 7, 4))
        self.assertEqual((report["unknown"], report["skipped_or_absent"], report["both_unknown"]), (2, 2, 1))
        self.assertEqual(report["disagreements"], 1)
        self.assertAlmostEqual(report["agreement"], 6/7)
        self.assertAlmostEqual(report["mean_jaccard"], 6.5/7)
        audit = r._load(self.out / "changes.json")
        self.assertEqual(audit["window"]["A"], {"added": [], "removed": [y]})
        self.assertEqual(audit["window"]["B"], {"added": [], "removed": []})
        self.assertIsNone(audit["receipt"]["A"])
        rows = list(map(json.loads, (self.out / "items.jsonl").read_bytes().splitlines()))
        self.assertEqual(len(rows), 10)
        self.assertEqual(sum(bool(row["review"]) for row in rows), 4)
        self.assertIn(["skipped", "unknown"], [row["review"] for row in rows])
        with self.assertRaises(FileExistsError):
            r.score(self.root, self.a, self.b, self.out)

    def test_explicit_skip_all_is_not_agreement(self):
        for role, file in zip("AB", (self.a, self.b)):
            self.write(file, dict(self.filled(role), votes=[None]*10))
        result = r.score(self.root, self.a, self.b, self.out)
        self.assertEqual(result["status"], "empty")
        self.assertIsNone(result["agreement"])
        self.assertIsNone(result["mean_jaccard"])
        self.assertEqual(result["review_needed"], 10)

    def test_consistency_checks(self):
        self.write(self.b, self.filled("B"))
        for edit in (
            lambda x: x.update(consent=1),
            lambda x: x.update(consent=False),
            lambda x: x.update(email="extra"),
            lambda x: x["form"].update(version="old"),
            lambda x: x["form"].update(code="wrong"),
            lambda x: x["form"]["cards"].reverse(),
            lambda x: x["form"]["cards"][0]["choices"].reverse(),
            lambda x: x["form"]["cards"][0].update(text="edited"),
            lambda x: x["votes"].pop(),
            lambda x: x["votes"].__setitem__(0, False),
            lambda x: x["votes"].__setitem__(0, [x["form"]["cards"][0]["choices"][0]] * 2),
            lambda x: x["votes"].__setitem__(0, ["unknown"]),
            lambda x: x["votes"].__setitem__(0, [{}]),
        ):
            data = self.filled("A")
            edit(data)
            self.write(self.a, data)
            with self.assertRaises(ValueError):
                r.score(self.root, self.a, self.b, self.out)
        with self.assertRaises(ValueError):
            r.score(self.root, self.b, self.b, self.out)
        self.a.write_text('{"form":{}, "form":{}}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            r.score(self.root, self.a, self.b, self.out)
        self.write(self.a, self.filled("A"))
        other = self.root / "other"
        r.prepare(other)
        with self.assertRaises(ValueError):
            r.score(other, self.a, self.b, self.out)
        self.write(self.root / "admin.json", dict(self.key, material="changed"))
        with self.assertRaises(ValueError):
            r.score(self.root, self.a, self.b, self.out)
        self.assertFalse(self.out.exists())

    def test_human_declaration_never_certifies_participants(self):
        root = self.root / "new"
        for day in (None, "2024-02-31", "1999-01-01"):
            with self.assertRaises(ValueError):
                r.prepare(root, "human", day)
        cutoff = (date.today() + timedelta(days=5)).isoformat()
        r.prepare(root, "human", cutoff)
        self.key = r._load(root / "admin.json")
        self.assertIn(cutoff, (root / "A.html").read_text(encoding="utf-8"))
        self.write(self.a, self.filled("A"))
        self.write(self.b, self.filled("B"))
        with self.assertRaises(ValueError):
            r.score(root, self.a, self.b, self.out)
        report = r.score(root, self.a, self.b, self.out, mode="human")
        self.assertFalse(report["verified_human_participation"])
        self.assertIn("unverified", report["status"])
