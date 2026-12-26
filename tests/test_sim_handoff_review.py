"""All answers in these tests are temporary synthetic fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from fcb.sim.handoff import review


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "packets"
        review.main(["prepare", "--out", str(self.root)])
        self.a, self.b = (self.root / f"{panel}.json" for panel in "AB")

    def test_blinding_and_conditions(self):
        for panel in "AB":
            pristine = review.packet(panel)
            html = (self.root / f"{panel}.html").read_text(encoding="utf8")
            self.assertEqual(pristine, json.loads((self.root / f"{panel}.json").read_bytes()))
            self.assertEqual(html.count("<fieldset>"), 20)
            self.assertNotIn("http", html)
            for s in review.stories():
                self.assertIn(s["opening"], html)
                for hidden in ("maybe_yes", "maybe_no", s["answer"], s["withdraw"], '"home"'):
                    self.assertNotIn(hidden, html)
            for allowed in ("已允许", "不允许"):
                for known in ("已确认收到", "还没有这条"):
                    texts = [q["text"] for q in pristine["sections"][1]["items"]]
                    self.assertEqual(sum(allowed in t and known in t for t in texts), 2)
        for i in range(2):
            left, right = ([row["text"] for row in review.packet(p)["sections"][i]["items"]]
                           for p in "AB")
            self.assertCountEqual(left, right)
            self.assertNotEqual(left, right)
        with self.assertRaises(FileExistsError):
            review.prepare(self.root)

    def _filled(self, panel):
        form = review.packet(panel)
        for section, vote in zip(form["sections"], (["ask"], ["share", "via_owner"])):
            for item in section["items"]:
                item["vote"] = vote if panel == "A" else vote[::-1]
        return form

    def test_compare_aligns_shuffled_material_not_indices(self):
        a, b = self._filled("A"), self._filled("B")
        for packet in (a, b):
            first = min(packet["sections"][0]["items"], key=lambda r: r["text"])
            first["vote"] = ["unclear"]
        other = next(row for row in a["sections"][0]["items"] if row["vote"] != ["unclear"])
        other["vote"] = ["candidate"]
        self.a.write_text(json.dumps(a), encoding="utf8")
        self.b.write_text(json.dumps(b), encoding="utf8")
        out = self.root / "results.json"
        review.main(["compare", str(self.b), str(self.a), "--out", str(out)])
        report = json.loads(out.read_bytes())
        self.assertEqual(report, review.compare(self.a, self.b))
        opening = report["opening"]
        self.assertEqual((opening["total"], opening["disagree"], opening["both_unclear"],
                          opening["clear_agreement"]), (12, 1, 1, 10))
        self.assertEqual(len(opening["needs_review"]), 2)
        self.assertEqual(report["transfer"]["clear_agreement"], 8)
        pairs = report["transfer"]["agreed_choices"]
        self.assertEqual(len(pairs), 8)
        for pair in pairs:
            self.assertEqual(pair["vote"], ["share", "via_owner"])
            self.assertEqual(a["sections"][1]["items"][pair["A"]-1]["text"],
                             b["sections"][1]["items"][pair["B"]-1]["text"])
        with self.assertRaises(ValueError):
            review.compare(self.a, self.a)

    def test_invalid_reviews(self):
        with self.assertRaisesRegex(ValueError, "vote"):
            review.compare(self.a, self.b)
        self.b.write_text(json.dumps(self._filled("B")), encoding="utf8")
        for edit in (
            lambda x: x.update(version="old"),
            lambda x: x.update(name="extra"),
            lambda x: x["sections"][0]["items"].pop(),
            lambda x: x["sections"][1]["items"].reverse(),
            lambda x: x["sections"][1]["items"][0].update(text="changed"),
            lambda x: x["sections"][0]["items"][0].update(vote=["ask", "reserve"]),
            lambda x: x["sections"][1]["items"][0].update(vote=["share", "share"]),
            lambda x: x["sections"][1]["items"][0].update(vote=["share", "unclear"]),
            lambda x: x["sections"][1]["items"][0].update(vote=["candidate"]),
            lambda x: x["sections"][1]["items"][0].update(vote=[{}]),
        ):
            form = self._filled("A")
            edit(form)
            self.a.write_text(json.dumps(form), encoding="utf8")
            with self.assertRaises(ValueError):
                review.compare(self.a, self.b)
        self.a.write_text('{"panel":"A","panel":"B"}', encoding="utf8")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            review.compare(self.a, self.b)
