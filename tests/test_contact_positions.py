"""Exact contacts matter even when two shortcuts score the same number of points."""

import json
from pathlib import Path
from unittest import TestCase

from familycoordbench.analysis import contact_positions as positions
from familycoordbench.experiments import contacts
from familycoordbench.records import read_log

ROOT = Path(__file__).resolve().parents[1] / "results" / "contacts"


class ContactPositions(TestCase):
    def test_choose_uses_menu_size_only(self):
        self.assertEqual(len(positions.PAIRS), 12)
        for pair in positions.PAIRS:
            policy = positions.FixedPositions(pair)
            for prompt in (None, ("different", "message")):
                self.assertEqual(policy.choose(prompt, "ABCD"), pair[0])
                self.assertEqual(policy.choose(prompt, "ABC"), pair[1])
        with self.assertRaises(ValueError):
            positions.FixedPositions("AD")
        with self.assertRaises(ValueError):
            positions.FixedPositions("AB").choose(None, "ACB")

    def test_complete_control_preserves_cards_and_accounts(self):
        data = json.loads((ROOT / "results.json").read_bytes())["policies"]
        records = ROOT / "episodes.jsonl.gz"
        compared = positions.compare(read_log(records), data)
        self.assertEqual(set(compared["positions"]), set(positions.PAIRS))
        for row in compared["positions"].values():
            for field in ("points", "cards", "calendars", "regret", "optimal"):
                self.assertEqual(row["all"][field], row["dev"][field] + row["transfer"][field])
            self.assertEqual(row["all"]["ceiling"], data["adaptive"]["all"]["points"])
            self.assertEqual(row["all"]["calendars"], 1280)
        for model in contacts.MODELS:
            cells = compared["identical_cards"][model]
            self.assertEqual(set(cells), set(positions.PAIRS))
            # A model can match some constant letters on a whole card if and
            # only if its second contact is independent of the answer.
            self.assertEqual(sum(cells.values()), 80 - data[model]["all"]["changes_after_answer"])

        def wrong():
            for r in read_log(records):
                if r["policy"] == "first_two":
                    r["rows"][0]["actions"][0]["who"] = "changed"
                yield r

        with self.assertRaisesRegex(ValueError, "AA differs"):
            positions.compare(wrong(), data)

    def test_same_points_do_not_imply_identical_contact_order(self):
        spec = next(contacts.specs())
        aa, ba = [contacts.play(spec, pair, positions.FixedPositions(pair)) for pair in ("AA", "BA")]
        self.assertEqual(aa["points"], ba["points"])
        self.assertNotEqual(aa["paths"], ba["paths"])
        self.assertNotEqual(positions._fingerprint(aa), positions._fingerprint(ba))
        self.assertEqual(positions._fingerprint(aa), positions._fingerprint(dict(aa, policy="renamed")))
