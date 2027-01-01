"""The unit of replication is the household even for indistinguishable totals."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.records import (
    digest,
    encode,
    read_log,
    store,
    write_log,
)
from familycoordbench.world.policies import Rule
from study import holdout
from study import holdout_contrasts as effects
from study import holdout_world as world
from tests.test_holdout_world import _Silent


class ClusterTests(unittest.TestCase):
    def test_identical_pooled_tables_can_have_different_uncertainty(self):
        def measure(text):
            return effects._contrast(
                (
                    (home, int(x), int(y))
                    for home, (a, b) in enumerate(text)
                    for x, y in zip(a, b)
                ),
                len(text),
                3,
            )

        inputs = [("100", "010"), ("110", "011")] * 2
        equal = measure(inputs)
        varied = measure([("100", "011"), ("110", "010")] * 2)
        self.assertEqual(
            equal["counts"],
            {"both": 2, "first_only": 4, "second_only": 4, "neither": 2},
        )
        self.assertEqual(equal["counts"], varied["counts"])
        self.assertEqual(equal["difference"], {"mean": 0, "ci95": [0, 0]})
        self.assertEqual(equal["tied"], 4)
        self.assertEqual((varied["higher"], varied["tied"], varied["lower"]), (2, 0, 2))
        self.assertEqual(varied["difference"]["mean"], 0)
        self.assertLess(varied["difference"]["ci95"][0], 0)
        self.assertGreater(varied["difference"]["ci95"][1], 0)
        self.assertEqual(equal["discordance"]["mean"], round(2 / 3, 8))
        self.assertIsNone(measure(inputs[:1])["difference"]["ci95"])

    def test_incomplete_pairing_or_nonbinary_values_are_rejected(self):
        for rows, homes, size in (
            ([], 0, 3),
            ([(1, 1, 0), (2, 0, 0)], 1, 2),
            ([(1, 1, 0)], 1, 2),
            ([(1, 0, -1)], 1, 1),
        ):
            with self.assertRaises(ValueError):
                effects._contrast(rows, homes, size)
        data = {(1, "x", "steady"): {"final": "q", "service": True}}
        with self.assertRaises(ValueError):
            effects._within(data, 1, "steady", "amend")
        with self.assertRaises(ValueError):
            effects._within(
                {**data, (1, "y", "steady"): {"final": "q"}},
                1,
                "steady",
                "amend",
                same_final=True,
            )
        for other in (
            {},
            {(1, "x", "steady"): {"final": "other", "service": True}},
            {(1, "x", "steady"): {"final": "q", "service": False}},
        ):
            with self.assertRaises(ValueError):
                effects._between(data, other, 1)


class FixedChoice(_Silent):
    def __enter__(self):
        self.rule = Rule("guess")
        return self

    def act(self, observation):
        return self.rule.act(observation)


class BrokenExit(_Silent):
    def __exit__(self, *args):
        raise world.WorkerError("nonzero_exit")


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cls.bundle = root / "private-bundle"
        cls.commitment = holdout.freeze(holdout.rehearsal(), cls.bundle)["commitment"]
        plan = world.plan(cls.bundle, cls.commitment)
        path = root / "plan.json"
        store(path, plan)
        cls.pins = {"commitment": cls.commitment, "plan_sha256": digest(plan)}
        cls.known = {}
        for typ in (FixedChoice, _Silent, BrokenExit):
            archive = root / typ.__name__
            with patch.object(world, "Worker", typ):
                result = world.run(
                    cls.bundle, path, archive, **cls.pins, worker=["test-only"]
                )
            cls.known[typ] = archive, digest(result)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        worker = patch.object(world, "Worker", side_effect=AssertionError)
        worker.start()
        self.addCleanup(worker.stop)

    def run_pair(self, a, b):
        folder, pin = self.known[a]
        other, second = self.known[b]
        return effects.analyze(
            self.bundle,
            folder,
            **self.pins,
            report_sha256=pin,
            other=other,
            other_report_sha256=second,
        )

    def test_margins_match_but_revision_pairing_changes_discordance(self):
        archive, pin = self.known[FixedChoice]
        result = effects.analyze(self.bundle, archive, report_sha256=pin, **self.pins)
        self.assertNotIn("between", result)
        self.assertEqual(result["mode"], "rehearsal")
        self.assertEqual(
            result["bootstrap"], {"unit": "household", "draws": 2000, "seed": 73}
        )
        self.assertEqual(len(result["runs"]), 1)
        pairs = result["runs"][0]["conditions"]
        self.assertEqual(
            [(p["first"], p["second"]) for p in pairs[:-1]], list(world.PAIRS)
        )
        self.assertEqual([p["match"] for p in pairs], ["initial"] * 6 + ["final"])
        original, final = [
            r["metrics"]["clean"] for r in pairs if r["second"] == "amend"
        ]
        self.assertEqual(original["difference"], final["difference"])
        self.assertEqual(original["discordance"]["mean"], round(2 / 3, 8))
        self.assertEqual(final["discordance"]["mean"], 0)
        self.assertEqual(
            final["counts"],
            {"both": 2, "neither": 4, "first_only": 0, "second_only": 0},
        )
        for pair in pairs:
            self.assertEqual(set(pair["metrics"]), {"clean", "agreed_clean"})
            for metric in pair["metrics"].values():
                self.assertEqual((metric["households"], metric["pairs"]), (2, 6))

    def test_between_keeps_failed_episodes_and_has_explicit_denominators(self):
        data = self.run_pair(_Silent, BrokenExit)
        self.assertEqual([r["worker_failures"] for r in data["runs"]], [0, 54])
        between = data["between"]
        self.assertEqual(set(between), {"all", "service", *world.CASES})
        self.assertEqual(between["all"]["clean"]["pairs"], 54)
        self.assertEqual(between["all"]["clean"]["counts"]["first_only"], 6)
        self.assertEqual(between["service"]["served"]["pairs"], 42)
        self.assertEqual(between["all"]["worker_failure"]["difference"]["mean"], -1)
        self.assertEqual(between["stand_down"]["agreed_clean"]["higher"], 2)
        self.assertNotIn("served", between["stand_down"])
        self.assertNotIn("served", between["blocked"])
        reverse = self.run_pair(BrokenExit, _Silent)["between"]
        self.assertEqual(reverse["all"]["worker_failure"]["difference"]["mean"], 1)
        self.assertEqual(reverse["stand_down"]["clean"]["lower"], 2)
        fixed = self.run_pair(FixedChoice, _Silent)["between"]
        self.assertEqual(fixed["service"]["served"]["counts"]["first_only"], 14)
        self.assertEqual(fixed["all"]["clean"]["difference"]["mean"], round(10 / 27, 8))

    def test_no_private_text_in_output(self):
        data = encode(self.run_pair(FixedChoice, _Silent)).decode()
        vault = holdout._read(self.bundle / "admin" / "vault.json")
        for group in vault["source"]["groups"]:
            for value in (
                group["task"],
                group["id"],
                *group["choices"],
                *group["members"],
                *(v["detail"] for v in group["variants"]),
            ):
                self.assertNotIn(value, data)
        for value in (
            vault["nonce"],
            *vault["key"],
            "test-only",
            str(self.bundle),
            '"actions"',
            '"seed":73001',
        ):
            self.assertNotIn(value, data)

    def invoke(self, archive, pin, *args):
        message = StringIO()
        cmd = [
            str(self.bundle),
            str(archive),
            "--commit",
            self.commitment,
            "--plan-sha256",
            self.pins["plan_sha256"],
            "--report-sha256",
            pin,
            *map(str, args),
        ]
        with redirect_stderr(message), redirect_stdout(message):
            try:
                status = effects.main(cmd)
            except SystemExit as error:
                status = error.code
        output = message.getvalue()
        for secret in (
            str(self.bundle),
            "hidden-pin",
            "hidden-archive",
            "private-bundle",
            "bad-value",
            "Traceback",
        ):
            self.assertNotIn(secret, output)
        return status, output

    def test_cli_rejects_one_archive_twice_before_replay(self):
        folder, pin = self.known[BrokenExit]
        out = self.tmp / "new.json"
        saved = self.tmp / "saved.json"
        saved.write_bytes(b"unchanged")
        with patch.object(
            effects, "_one", side_effect=AssertionError("unexpected replay")
        ):
            for other in (folder, folder / "admin" / ".."):
                args = ("--other", other, "--other-report-sha256", pin)
                for option, path in (("--out", out), ("--verify", saved)):
                    with self.subTest(other=other, option=option):
                        status, message = self.invoke(folder, pin, *args, option, path)
                        self.assertEqual(status, 2)
                        self.assertIn("same directory", message)
                        self.assertNotIn("Worker failures", message)
        self.assertFalse(out.exists())
        self.assertEqual(saved.read_bytes(), b"unchanged")

    def test_cli_distinguishes_missing_archives_and_access_errors(self):
        folder, pin = self.known[_Silent]
        out = self.tmp / "new.json"
        args = (
            "--other",
            self.tmp / "hidden-archive",
            "--other-report-sha256",
            pin,
            "--out",
            out,
        )
        with patch.object(
            effects, "_one", side_effect=AssertionError("unexpected replay")
        ):
            status, message = self.invoke(folder, pin, *args)
            self.assertEqual(status, 2)
            self.assertIn("missing", message)
            with patch.object(
                Path, "samefile", side_effect=PermissionError("hidden-archive")
            ):
                status, message = self.invoke(folder, pin, *args)
            self.assertEqual(status, 2)
            self.assertIn("permissions", message)
        self.assertFalse(out.exists())

    def test_cli_accepts_equal_reports_from_separate_runs(self):
        folder, pin = self.known[_Silent]
        other = self.tmp / "repeat"
        with patch.object(world, "Worker", _Silent):
            report = world.run(
                self.bundle,
                folder / "plan.json",
                other,
                **self.pins,
                worker=["test-only"],
            )
        self.assertEqual(digest(report), pin)
        args = ("--other", other, "--other-report-sha256", pin)
        out = self.tmp / "two.json"
        status, message = self.invoke(folder, pin, *args, "--out", out)
        self.assertEqual(status, 0)
        self.assertIn("Runs 2", message)
        self.assertEqual(
            self.invoke(folder, pin, *args, "--verify", out), (status, message)
        )

    def test_cli_no_overwrite_and_only_validated_output(self):
        folder, pin = self.known[_Silent]
        other, other_pin = self.known[BrokenExit]
        path = self.tmp / "check" / "summary.json"
        for value, args in (
            ("hidden-pin", ()),
            (pin, ("--bad-value",)),
            (pin, ("--other", other)),
            (pin, ("--other-report-sha256", other_pin)),
            (pin, ("--other", other, "--other-report-sha256", pin)),
        ):
            self.assertEqual(self.invoke(folder, value, *args, "--out", path)[0], 2)
            self.assertFalse(path.exists())
        args = ("--other", other, "--other-report-sha256", other_pin)
        status, output = self.invoke(folder, pin, *args, "--out", path)
        self.assertEqual(status, 1)
        self.assertIn("Worker failures 54", output)
        self.assertEqual(
            (status, output), self.invoke(folder, pin, *args, "--verify", path)
        )
        original = path.read_bytes()
        self.assertEqual(self.invoke(folder, pin, "--out", path)[0], 2)
        self.assertEqual(path.read_bytes(), original)
        path.write_bytes(original + b" ")
        self.assertEqual(self.invoke(folder, pin, *args, "--verify", path)[0], 2)
        ok = self.tmp / "one.json"
        self.assertEqual(self.invoke(folder, pin, "--out", ok)[0], 0)
        self.assertEqual(self.invoke(folder, pin, "--verify", ok)[0], 0)

    def test_no_partial_aggregate_even_if_only_the_last_step_changed(self):
        folder, pin = self.known[_Silent]
        copy = copytree(folder, self.tmp / "modified")
        log = copy / world.LOG
        rows = list(read_log(log))
        rows[-1]["score"]["clean"] = 1 - rows[-1]["score"]["clean"]
        log.unlink()
        write_log(log, rows)
        path = self.tmp / "partial.json"
        self.assertEqual(self.invoke(copy, pin, "--out", path)[0], 2)
        self.assertFalse(path.exists())
        with self.assertRaises(ValueError):
            effects.analyze(self.bundle, folder, report_sha256=None, **self.pins)
        for key in self.pins:
            with self.assertRaises(ValueError):
                effects.analyze(
                    self.bundle,
                    folder,
                    report_sha256=pin,
                    **{**self.pins, key: "0" * 64},
                )


if __name__ == "__main__":
    unittest.main()
