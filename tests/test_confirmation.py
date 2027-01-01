"""Synthetic returns in temporary directories. No participants or invitations."""

import unittest
from contextlib import redirect_stderr
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from familycoordbench.records import json_bytes
from study import confirmation as c
from study import distribution as d
from study import review_round as rr
from tests.test_distribution import page_form, save
from tests.test_review_round import _answer


class ConfirmationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        base = Path(work.name)
        source, package, inbox, original, judges, current = (
            base / name
            for name in ("source", "delivery", "primary", "first", "judges", "current")
        )
        inbox.mkdir()
        judges.mkdir()
        envelope_digest = d.prepare(source, out=package)["digest"]
        groups = c.members.groups()
        cls.panels = list(groups.values())
        cls.codes = set()
        for entry in d.timing._load(package / "admin/manifest.json")["entries"]:
            with ZipFile(package / entry["envelope"]) as z:
                form = page_form(z.read("review.html").decode("utf-8"))
            response = _answer(form)
            cls.codes.add(form["code"])
            if entry["group"].startswith("members-"):
                # Select by text in the test. Codes and shuffling differ between readers.
                target = groups[int(entry["group"][-2:])]
                choices = [
                    t
                    for t, cells in target.items()
                    if len({c.members.EXPECTED[i] for _, _, i in cells}) == 1
                ]
                for card, vote in zip(form["cards"], response["votes"], strict=True):
                    if card["text"] == choices[3]:
                        vote["reading"] = "stop"
                    if entry["role"] == "B" and card["text"] in choices[:3]:
                        vote["reading"] = ("stop", None, "unknown")[
                            choices.index(card["text"])
                        ]
            save(inbox / (form["code"] + ".json"), response)
        cls.inputs = (source, package, inbox)
        rr.score(*cls.inputs, original, expected_digest=envelope_digest)
        for page in original.glob("judges/*/J.html"):
            form = page_form(page.read_text(encoding="utf-8"))
            save(judges / (form["code"] + ".json"), _answer(form))
        rr.score(*cls.inputs, current, expected_digest=envelope_digest, judges=judges)
        cls.first, cls.current = original, current
        cls.options = {
            "expected_digest": envelope_digest,
            "expected_plan_digest": c.plan(),
        }
        cls.before = dict(cls.options, expected_round_digest=cls.round_digest(original))
        cls.after = dict(
            cls.options, expected_round_digest=cls.round_digest(current), judges=judges
        )

    @staticmethod
    def round_digest(path):
        return sha256((path / "admin/manifest.json").read_bytes()).hexdigest()

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "aggregate"

    def test_pinned_inputs_and_no_individual_material_in_plan(self):
        path = self.out
        self.assertEqual(
            c.plan(path, verify=False), self.options["expected_plan_digest"]
        )
        self.assertEqual(path.read_bytes(), c.PLAN.read_bytes())
        text = path.read_text(encoding="utf-8")
        for panel in self.panels:
            for message in panel:
                self.assertNotIn(message, text)
        path.write_bytes(
            path.read_bytes().replace(b'"positions": 72', b'"positions": 71')
        )
        with self.assertRaises(ValueError):
            c.plan(path)
        with (
            patch.object(c.intentions, "finalize", side_effect=ValueError("unsealed")),
            self.assertRaisesRegex(ValueError, "unsealed"),
        ):
            c.plan()

    def test_agreement_adjudication_missing_and_read_only_replay(self):
        prior = c.analyze(*self.inputs, self.first, self.out, **self.before)
        self.assertEqual(prior["initial"], prior["current"])
        self.assertEqual(prior["statuses"]["unresolved"], 4)
        self.assertEqual(prior["status"], "demonstration_only")
        self.assertFalse(prior["verified_human_participation"])
        later = self.out.with_name("later")
        report = c.analyze(*self.inputs, self.current, later, **self.after)
        self.assertEqual(report["initial"], prior["initial"])
        self.assertEqual(
            report["statuses"],
            {
                "agreed": 51,
                "adjudicated": 4,
                "unresolved": 0,
                "skipped": 4,
                "unclear": 4,
            },
        )
        self.assertEqual(report["ambiguous_origin"], 1)
        for key, count in (("initial", 51), ("current", 55)):
            self.assertEqual(report[key]["compared"], count)
            self.assertEqual(report[key]["confirmed"], count - 4)
            self.assertEqual(report[key]["not_confirmed"], 4)
            self.assertEqual(len(report[key]["readers"]), 10)
            for model in report[key]["readers"].values():
                self.assertEqual(sum(model["paired"].values()), count)
                self.assertIn(model["original"]["false_confirmation"], range(5))
        path = later / "report.json"
        stamp = path.stat().st_mtime_ns
        self.assertEqual(list(later.iterdir()), [path])
        self.assertEqual(path.read_bytes(), json_bytes(report))
        self.assertEqual(
            c.analyze(*self.inputs, self.current, later, verify=True, **self.after),
            report,
        )
        self.assertEqual(stamp, path.stat().st_mtime_ns)
        text = path.read_text(encoding="utf-8")
        for private in [
            *self.codes,
            str(self.first),
            self.after["expected_round_digest"],
            *(msg for panel in self.panels for msg in panel),
        ]:
            self.assertNotIn(private, text)
        path.write_bytes(b"{}")
        with self.assertRaises(ValueError):
            c.analyze(*self.inputs, self.current, later, verify=True, **self.after)

    def test_selective_judgment_leaves_three_groups_open(self):
        judges = self.out.with_name("single")
        folder = self.out.with_name("intermediate")
        judges.mkdir()
        ballot = next(self.after["judges"].iterdir())
        (judges / "reply.json").write_bytes(ballot.read_bytes())
        rr.score(
            *self.inputs,
            folder,
            expected_digest=self.options["expected_digest"],
            judges=judges,
        )
        report = c.analyze(
            *self.inputs,
            folder,
            self.out,
            expected_round_digest=self.round_digest(folder),
            judges=judges,
            **self.options,
        )
        self.assertEqual(report["statuses"]["unresolved"], 3)
        self.assertEqual(report["statuses"]["adjudicated"], 1)
        self.assertEqual(report["initial"]["confirmed"], 47)
        self.assertEqual(report["current"]["confirmed"], 48)

    def test_original_judge_order_replays_against_the_same_frozen_plan(self):
        legacy = self.out.with_name("original-order")
        rr.score(
            *self.inputs,
            legacy,
            expected_digest=self.options["expected_digest"],
            original_member_order=True,
        )
        legacy_result = c.analyze(
            *self.inputs, legacy, self.out,
            **dict(self.before, expected_round_digest=self.round_digest(legacy)),
        )
        current_result = c.analyze(
            *self.inputs, self.first, self.out.with_name("current-order"), **self.before,
        )
        self.assertNotEqual(
            legacy_result.pop("binding_sha256"), current_result.pop("binding_sha256")
        )
        self.assertEqual(legacy_result, current_result)
        self.assertEqual(
            c.plan(), "9bba10badf88651395fe046d7b295cbd66474bbf85595d0955360f7ddac75aa8",
        )

    def test_no_references_and_judge_only_are_explicit(self):
        stats = {"initial": {"compared": 0}, "current": {"compared": 0}}
        self.assertEqual(c._status("human", stats), "no_comparable_readings")
        stats["current"]["compared"] = 1
        self.assertEqual(c._status("human", stats), "adjudication_only")
        self.assertEqual(c._status("demo", stats), "demonstration_only")

    def test_requires_all_returns_and_bound_round(self):
        for name in self.options.keys() | {"expected_round_digest"}:
            with self.subTest(field=name), self.assertRaises(ValueError):
                c.analyze(
                    *self.inputs,
                    self.current,
                    self.out,
                    **dict(self.after, **{name: "0" * 64}),
                )
        with self.assertRaises(ValueError):
            c.analyze(*self.inputs, self.first, self.out, **self.after)
        empty = self.out.with_name("empty")
        empty.mkdir()
        with self.assertRaises(ValueError):
            c.analyze(*self.inputs[:2], empty, self.first, self.out, **self.before)
        self.assertEqual(list(self.out.parent.iterdir()), [empty])

    def test_no_caller_details_in_cli_errors(self):
        with redirect_stderr(StringIO()) as output, self.assertRaises(SystemExit):
            c.main(
                [
                    "score",
                    *map(str, self.inputs),
                    str(self.first),
                    str(self.out),
                    "--digest",
                    "owner-contact",
                    "--round-digest",
                    "work",
                    "--plan-digest",
                    "reference",
                ]
            )
        self.assertNotIn("owner-contact", output.getvalue())
        self.assertNotIn(str(self.first), output.getvalue())
        self.assertFalse(self.out.exists())

    def test_unparsed_values_and_paths_are_not_echoed(self):
        marker = "example-private-input"
        valid = [
            "score",
            "a",
            "b",
            "c",
            "d",
            "e",
            "--digest",
            "a",
            "--round-digest",
            "b",
            "--plan-digest",
            "c",
        ]
        for fn, args in (
            (c.main, [*valid, "--mode", marker]),
            (c.main, [*valid, marker]),
            (d.main, [marker]),
            (rr.main, [marker]),
            (c.members.main, ["score", marker, "b", "c", "d"]),
        ):
            with (
                self.subTest(fn=fn),
                redirect_stderr(StringIO()) as output,
                self.assertRaises(SystemExit),
            ):
                fn(args)
            self.assertNotIn(marker, output.getvalue())

    def test_mode_and_new_output_requirements(self):
        with self.assertRaises(ValueError):
            c.analyze(
                *self.inputs,
                self.first,
                c.RESULTS / "do-not-publish",
                mode="human",
                **self.before,
            )
        with self.assertRaises(ValueError):
            c.analyze(
                *self.inputs, self.first, self.first / "do-not-write", **self.before
            )
        with self.assertRaises(ValueError):
            c.analyze(*self.inputs, self.first, self.first, **self.before)
