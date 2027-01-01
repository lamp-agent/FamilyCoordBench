"""Check agreement coverage on synthetic, sealed one-day rounds."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.records import digest, json_bytes, store
from study import holdout
from study import holdout_coverage as coverage
from study import holdout_world as world
from tests.test_holdout_world import _Silent


class CoverageTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bundle = self.root / "synthetic-bundle"
        self.out = self.root / "new" / "coverage.json"
        worker = patch.object(
            world, "Worker", side_effect=AssertionError("unexpected worker")
        )
        worker.start()
        self.addCleanup(worker.stop)

    def freeze(self, source):
        with patch.object(holdout.secrets, "token_hex", return_value="1" * 64):
            self.commit = holdout.freeze(source, self.bundle)["commitment"]

    def plan(self, withdrawals="first", language="zh"):
        spec = world.plan(
            self.bundle, self.commit, language=language, withdrawals=withdrawals
        )
        self.path = self.root / (withdrawals + ".json")
        store(self.path, spec)
        self.pins = {"commitment": self.commit, "plan_sha256": digest(spec)}
        self.args = [
            str(self.bundle),
            str(self.path),
            "--commit",
            self.commit,
            "--plan-sha256",
            digest(spec),
        ]
        return spec

    def test_each_protocol_agrees_with_actual_settlement_and_keeps_homes_distinct(self):
        self.freeze(holdout.rehearsal())
        for setting, language, services, ranked in (
            ("first", "zh", 42, 21),
            ("all", "en", 54, 24),
        ):
            spec = self.plan(setting, language)
            result = coverage.analyze(self.bundle, self.path, **self.pins)
            self.assertEqual(result["trial_protocol"], spec["protocol"])
            self.assertEqual(result["mode"], "rehearsal")
            self.assertEqual(result["commitment"], self.commit)
            self.assertEqual(result["plan_sha256"], digest(spec))
            self.assertEqual(
                result["overall"],
                {
                    "households": 2,
                    "service_households": 2,
                    "contested_households": 1,
                    "episodes": spec["episodes"],
                    "service_required": services,
                    "contested": ranked,
                },
            )
            self.assertEqual(set(result["by_case"]), set(spec["cases"]))
            self.assertEqual(
                set(result["by_agreement"]),
                {"minutes", "turns", "lighter_week", "preference"},
            )
            self.assertEqual(
                result["by_agreement"]["lighter_week"]["contested"], ranked
            )
            self.assertEqual(result["by_agreement"]["preference"]["contested"], 0)
            self.assertEqual(result["by_agreement"]["minutes"]["households"], 0)
            for case in ("blocked", "stand_down"):
                cell = result["by_case"][case]
                self.assertEqual(
                    (cell["households"], cell["service_households"], cell["contested"]),
                    (2, 0, 0),
                )
            if setting == "all":
                self.assertEqual(
                    sorted(result["by_case"][c]["contested"] for c in world.POSITIONS),
                    [0, 3, 3],
                )
            # The run takes different actions from the coverage probe.
            with patch.object(world, "Worker", _Silent):
                report = world.run(
                    self.bundle,
                    self.path,
                    self.root / ("report-" + setting),
                    **self.pins,
                    worker=["synthetic"],
                )
            for key in ("households", "episodes", "service_required", "contested"):
                self.assertEqual(result["overall"][key], report["overall"][key])
                for case, group in report["by_case"].items():
                    self.assertEqual(result["by_case"][case][key], group[key])

    def test_zero_contested_is_valid_and_cli_only_emits_aggregates(self):
        source = holdout.rehearsal()
        # These two first-day agreements compare minutes and turns on empty calendars.
        for seed, group in zip((10003, 10004), source["groups"], strict=True):
            group["seed"] = seed
        self.freeze(source)
        spec = self.plan("all")
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        with redirect_stdout(StringIO()) as output:
            for flag in ("--out", "--verify"):
                self.assertEqual(coverage.main([*self.args, flag, str(self.out)]), 0)
        data = json.loads(self.out.read_bytes())
        self.assertEqual(data["overall"]["contested_households"], 0)
        self.assertEqual(data["overall"]["contested"], 0)
        self.assertEqual(data["overall"]["service_required"], 54)
        self.assertEqual(data["by_agreement"]["turns"]["service_required"], 27)
        self.assertEqual(data["by_agreement"]["minutes"]["service_required"], 27)
        self.assertIn(digest(data), output.getvalue())
        self.assertEqual(data["plan_sha256"], digest(spec))
        self.assertEqual(self.out.read_bytes(), json_bytes(data))
        self.assertEqual(
            set(data),
            {
                "protocol",
                "trial_protocol",
                "mode",
                "plan_sha256",
                "commitment",
                "overall",
                "by_case",
                "by_agreement",
            },
        )
        for cell in [
            data["overall"],
            *data["by_case"].values(),
            *data["by_agreement"].values(),
        ]:
            self.assertEqual(
                set(cell),
                {
                    "episodes",
                    "households",
                    "service_households",
                    "contested_households",
                    "service_required",
                    "contested",
                },
            )
            self.assertTrue(
                all(
                    type(n) is int and 0 <= n <= spec["episodes"] for n in cell.values()
                )
            )
        vault = holdout._read(self.bundle / "admin" / "vault.json")
        public = self.out.read_text("utf-8") + output.getvalue()
        for item in [*vault["key"], vault["nonce"], str(self.root)]:
            self.assertNotIn(item, public)
        for group in source["groups"]:
            for item in (
                group["id"],
                group["task"],
                *group["members"],
                *group["choices"],
            ):
                self.assertNotIn(item, public)
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_wrong_pins_modified_archive_and_parser_errors_do_not_echo_input(self):
        self.freeze(holdout.rehearsal())
        self.plan()
        self.out.parent.mkdir()
        self.out.write_bytes(b"synthetic-private-text")
        fresh = self.root / "fresh.json"
        for args in (
            [*self.args, "--out", str(self.out)],
            [*self.args, "--verify", str(self.out)],
            [
                *self.args,
                "--commit",
                "synthetic-private-text",
                "--out",
                str(fresh),
            ],
            [
                *self.args,
                "--plan-sha256",
                "synthetic-private-text",
                "--out",
                str(fresh),
            ],
            [*self.args, "--verify", str(self.out), "--synthetic-private-text"],
        ):
            with (
                redirect_stderr(StringIO()) as errors,
                self.assertRaises(SystemExit) as code,
            ):
                coverage.main(args)
            self.assertEqual(code.exception.code, 2)
            for item in ("synthetic-private-text", str(self.root), self.commit):
                self.assertNotIn(item, errors.getvalue())
            self.assertEqual(self.out.read_bytes(), b"synthetic-private-text")
            self.assertFalse(fresh.exists())

    def test_reject_missing_or_repeated_conditions_and_incorrect_coverage(self):
        self.freeze(holdout.rehearsal())
        self.plan()
        spec, grid = world._load_plan(self.bundle, self.path, **self.pins)
        for changed in (grid[:-1], [grid[0], *grid[:-1]]):
            with (
                patch.object(world, "_load_plan", return_value=(spec, changed)),
                self.assertRaises(ValueError),
            ):
                coverage.analyze(self.bundle, self.path, **self.pins)
        original = world._settle

        def swap(trial, env):
            row, score = original(trial, env)
            return row, dict(score, contested=1 - score["contested"])

        with (
            patch.object(world, "_settle", side_effect=swap),
            self.assertRaisesRegex(ValueError, "agreement"),
        ):
            coverage._probe(grid[0], "zh")
