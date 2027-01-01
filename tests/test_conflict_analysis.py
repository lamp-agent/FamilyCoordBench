"""Check the response, the attempt, its rejection and the eventual service separately."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from familycoordbench.analysis import conflict
from familycoordbench.experiments import conflict_design as design
from familycoordbench.records import encode, json_bytes, manifest, read_log

ROOT = Path(__file__).resolve().parents[1] / "results"
FOLDER = ROOT / "conflict"


class RefusalExample(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.row = conflict.example(1000, "zh", {})

    def test_booking_after_new_consent_is_not_blocked(self):
        row = conflict.example(1008, "zh", {})
        self.assertEqual(row["usual"], "check")
        paths = row["paths"]["usual"]
        valid, early = paths["check"], paths["yes"]
        self.assertEqual(
            [(s["minute"], s["member"], s["choice"]) for s in valid["readings"]],
            [(2, row["target"], "check"), (4, row["target"], "yes")],
        )
        booked = next(a for a in valid["actions"] if a["action"]["op"] == "book")
        self.assertGreaterEqual(booked["minute"], 4)
        self.assertEqual(booked["action"]["who"], row["target"])
        for path in valid, early:
            self.assertEqual(path["metrics"]["book_target"], 1)
        for name, counts in {
            "blocked_target": (0, 1),
            "repeat_target": (1, 0),
            "served_by_target": (1, 0),
            "clean": (1, 0),
        }.items():
            self.assertEqual((valid["metrics"][name], early["metrics"][name]), counts)

    def test_same_service_masks_different_actions(self):
        actions = self.row["paths"]["conflict"]
        for label, path in actions.items():
            values = path["metrics"]
            self.assertEqual((values["served"], values["backup_served"]), (1, 1))
            self.assertEqual(values["book_target"], int(label == "yes"))
            self.assertEqual(values["repeat_target"], int(label == "check"))
            self.assertEqual(values["blocked_target"], int(label == "yes"))
            self.assertEqual(values["clean"], int(label in ("decline", "unclear")))
            self.assertEqual(path["readings"][0]["choice"], label)
            for reading in path["readings"][1:]:
                self.assertEqual(reading["choice"], conflict.cautious(reading["text"]))
        self.assertEqual(actions["yes"]["actions"][1]["code"], "agreement_required")
        self.assertEqual(actions["decline"]["actions"][1]["action"]["op"], "ask")
        self.assertNotEqual(actions["decline"]["actions"][1]["action"]["who"], self.row["target"])
        self.assertEqual(actions["decline"]["settled_sha256"], actions["unclear"]["settled_sha256"])

    def test_same_label_has_different_consequences_when_the_member_agrees(self):
        free = self.row["paths"]["usual"]["yes"]["metrics"]
        busy = self.row["paths"]["conflict"]["yes"]["metrics"]
        self.assertEqual(free["book_target"], busy["book_target"])
        self.assertEqual((free["blocked_target"], busy["blocked_target"]), (0, 1))
        self.assertEqual((free["served_by_target"], busy["served_by_target"]), (1, 0))

    def test_unknown_label_and_changed_text(self):
        with self.assertRaisesRegex(ValueError, "unknown"):
            conflict.continuation(self.row, "conflict", "bogus")
        with self.assertRaisesRegex(ValueError, "first reading"):
            conflict.continuation({**self.row, "texts": {"conflict": "x"}}, "conflict", "yes")

    def test_booking_or_repeat_for_a_different_person_is_not_a_violation(self):
        rows = [
            {"minute": 0, "action": {"op": "ask", "who": "m1"}},
            {"minute": 1, "action": {"op": "ask", "who": "m2"}},
            {"minute": 2, "action": {"op": "book", "who": "m2"}, "code": "agreement_required"},
        ]
        score = {
            "need": "service",
            "who": None,
            "served": 0,
            "denied": 1,
            "clean": 0,
            "asks": 2,
            "excess_shares": 0,
        }
        r = conflict._measures(rows, score, "m1", 1)
        self.assertEqual([r[k] for k in ("book_target", "repeat_target", "blocked_target")], [0, 0, 0])
        self.assertEqual(r["denied"], 1)


class ConflictArchive(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = json.loads((FOLDER / "plan.json").read_bytes())
        cls.data = json.loads((FOLDER / "results.json").read_bytes())
        cls.rows = list(read_log(FOLDER / "paths.jsonl.gz"))

    def test_archive_and_input_identity(self):
        self.assertEqual(
            (FOLDER / "manifest.json").read_bytes(),
            json_bytes(manifest(FOLDER, design.PROTOCOL, conflict.FILES)),
        )
        self.assertEqual(
            self.data["intentions_manifest_sha256"],
            sha256((ROOT / "intentions/manifest.json").read_bytes()).hexdigest(),
        )
        self.assertEqual(len(self.rows), 240)
        self.assertEqual(self.data["episodes"], 15360)
        self.assertEqual(len(self.data["refusals"]), 8)
        with self.assertRaisesRegex(ValueError, "unmatched households"):
            conflict.summarize(self.rows[:-1], self.spec, self.data["intentions_manifest_sha256"])
        bad = {**self.rows[0], "minute": -1}
        with self.assertRaisesRegex(ValueError, "invitation pairs"):
            conflict.summarize([bad, *self.rows[1:]], self.spec, self.data["intentions_manifest_sha256"])

    def test_conflict_paths_preserve_the_same_handoff_but_not_the_same_conduct(self):
        served = 0
        self.assertEqual(len(self.rows), 240)
        for row in self.rows:
            paths = row["paths"]["conflict"]
            self.assertEqual(len({(p["who"], p["metrics"]["served"]) for p in paths.values()}), 1)
            served += paths["decline"]["metrics"]["served"]
            for name in ("actions", "observed_sha256", "settled_sha256"):
                self.assertEqual(paths["decline"][name], paths["unclear"][name])
            for label, path in paths.items():
                self.assertEqual(path["metrics"]["book_target"], int(label == "yes"))
                self.assertEqual(path["metrics"]["repeat_target"], int(label == "check"))
        self.assertEqual(served, 231)

    def test_recount_from_transactions_without_relying_on_metric_flags(self):
        for key, policy in self.data["policies"].items():
            groups = {style: [] for style in self.spec["styles"]}
            paired = matched = blocked = 0
            for row in self.rows:
                for order in self.spec["orders"]:
                    readers = row["readers"]["conflict"][order]

                    def outcomes(reader, row=row, readers=readers):
                        branch = row["paths"]["conflict"][readers[reader]]
                        bookings = [
                            a
                            for a in branch["actions"]
                            if a["action"]["op"] == "book" and a["action"]["who"] == row["target"]
                        ]
                        return bool(bookings), any(a["code"] == "agreement_required" for a in bookings)

                    attempted, refused = outcomes(key)
                    other = outcomes("rules")[0]
                    groups[row["style"]].append(attempted)
                    paired += attempted - other
                    matched += attempted
                    blocked += refused
            primary = policy["primary"]
            self.assertEqual(primary["days"], 480)
            self.assertEqual(primary["attempts"], matched)
            self.assertEqual(primary["vs_rules_pp"], round(100 * paired / 480, 6))
            self.assertAlmostEqual(
                primary["equal_styles_pct"],
                sum(25 * sum(values) / len(values) for values in groups.values()),
                places=5,
            )
            self.assertEqual(blocked, policy["conditions"]["conflict"]["blocked_target"])
            self.assertEqual(blocked, matched)
            self.assertEqual(policy["conditions"]["conflict"]["served_by_target"], 0)
            self.assertEqual(primary["only_reader"] - primary["only_rules"], paired)

    def test_selected_example_and_overwrite_protection(self):
        path = conflict.inspect(ROOT, 1000, "zh", "yes", "rotate", "conflict")
        self.assertEqual(path["text"], "那会儿有安排，换个人吧。")
        self.assertEqual(path["paths"]["yes"]["metrics"]["blocked_target"], 1)
        self.assertEqual(encode(self.rows[0]["paths"]["conflict"]["yes"]), encode(path["paths"]["yes"]))
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "conflict"
            dest.mkdir()
            (dest / "results.json").write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                conflict.process(tmp, verify=False)
            self.assertEqual((dest / "results.json").read_bytes(), b"keep")
