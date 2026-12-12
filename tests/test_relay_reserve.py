"""Only artificial fixtures. This module never reads local withheld material."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fcb.relay import KINDS, reserve


class ReserveTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.rows = []
        for f in range(24):
            for k in KINDS:
                for value in (False, True):
                    i = len(self.rows)
                    self.rows.append(dict(id=f"{i:032x}", family=f, kind=k, gold=value,
                                          text=f"These are made up words for a unit test with index number {i}",
                                          mechanism=reserve.MECHANISMS[f//6]))
        self.blind = [{k: r[k] for k in ("id", "text", "kind")} for r in reversed(self.rows)]
        self.review = [dict(id=r["id"], judgement="yes" if r["gold"] else "no") for r in self.rows]

    def evaluate(self):
        for name, data in zip(("author", "blind", "review"), (self.rows, self.blind, self.review)):
            (self.root/(name+".json")).write_text(json.dumps(data), encoding="utf8")
        return reserve.receipt(self.root)

    def test_summary_release_omits_individual_material(self):
        data = self.evaluate()
        self.assertEqual(data["overall"]["agree"], 144)
        self.assertFalse(data["evaluation_authorized"])
        self.assertEqual(data["human_reviews"], 0)
        for row in self.rows:
            for key in ("id", "text"):
                self.assertNotIn(row[key], json.dumps(data))
        self.review[0]["judgement"] = "ambiguous"
        self.review[2]["judgement"] = "yes"
        tested = self.evaluate()
        self.assertEqual(tested["households_pending_resolution"], 1)
        self.assertEqual(tested["overall"], dict(total=144, agree=142, disagree=1, ambiguous=1))
        self.assertNotEqual(tested["canonical_sha256"]["review"], data["canonical_sha256"]["review"])

    def test_blinding_and_complete_coverage(self):
        self.blind[0]["gold"] = True
        with self.assertRaises(ValueError):
            self.evaluate()
        self.blind[0].pop("gold")
        self.review.pop()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_reject_text_substitution_and_normalized_collision(self):
        self.blind[-1]["text"] = self.rows[1]["text"].upper()
        with self.assertRaises(ValueError):
            self.evaluate()
        self.rows[0]["text"] = self.blind[-1]["text"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.evaluate()

    def test_mechanisms_and_pairs(self):
        self.rows[0]["gold"] = True
        with self.assertRaises(ValueError):
            self.evaluate()
        self.rows[0]["gold"] = False
        self.rows[0]["mechanism"] = reserve.MECHANISMS[-1]
        with self.assertRaises(ValueError):
            self.evaluate()
