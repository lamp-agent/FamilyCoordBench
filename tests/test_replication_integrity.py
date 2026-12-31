"""Small offline fixtures for verifier statuses and paired receipt totals."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from study import replication as rep


def receipt():
    values = dict.fromkeys(rep.FILES, "c" * 64)
    values["decoded_trace"] = "d" * 64
    # Counts of contacts, cumulative minutes and fees may exceed the day count.
    totals = dict.fromkeys(rep.METRICS, 0)
    totals.update(
        days=30,
        complete=27,
        clean=26,
        agreed_clean=25,
        served=24,
        asks=43,
        priority_gap=122,
        charged=480,
        refunded=65,
    )
    for rule in rep.RULES:
        values.update({f"{rule}.{key}": count for key, count in totals.items()})
    return {
        "protocol": rep.PROTOCOL,
        "scope": "world",
        "commit": "a" * 40,
        "package_sha256": "b" * 64,
        "files_checked": len(rep.REQUIRED),
        "changes": {},
        "checks": dict.fromkeys(rep.WORLD, "passed"),
        "matches": {
            lang: {"status": "generated", "published": values.copy(), "rebuilt": values.copy()}
            for lang in rep.LANGUAGES
        },
        "diagnosis": {"differences": {}, "hints": []},
    }


class ReplicationIntegrityTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "receipt.json"

    def status(self, status, code):
        checks = [{"name": name, "status": "passed", "exit_code": 0} for name in rep.WORLD]
        checks[0].update(status=status, exit_code=code)
        passed = status == "passed"
        data = {"scope": "world", "ok": passed, "checks": checks}
        (self.root / "status.json").write_text(json.dumps(data), encoding="utf-8")
        with patch.object(rep, "_launch", return_value=0 if passed else 1):
            return rep._verify("world", self.root)

    def test_verifier_accepts_only_status_and_code_pairs_the_runner_can_emit(self):
        for state, code in (
            ("passed", 0),
            ("missing", None),
            ("failed", None),
            ("failed", 1),
            ("failed", -9),
        ):
            with self.subTest(state=state, code=code):
                expected = dict.fromkeys(rep.WORLD, "passed")
                expected[rep.WORLD[0]] = state
                self.assertEqual(self.status(state, code), expected)

    def test_progress_is_optional_and_limited_to_the_fixed_archive_summary(self):
        with patch.object(rep.subprocess, "run") as launch:
            for args, progress, expected in [
                (("verify_local.py", "--scope", "all"), False, rep.subprocess.DEVNULL),
                (("verify_local.py", "--scope", "all"), True, rep.sys.stderr),
                (("-m", "familycoordbench.world"), True, rep.subprocess.DEVNULL),
            ]:
                rep._launch(*args, progress=progress)
                self.assertEqual(launch.call_args.kwargs["stdout"], expected)
                self.assertEqual(launch.call_args.kwargs["stderr"], rep.subprocess.DEVNULL)

    def test_boolean_or_float_exit_codes_cannot_claim_a_successful_replay(self):
        for state, code in (
            ("passed", False),
            ("passed", 0.0),
            ("passed", None),
            ("missing", 1),
            ("failed", True),
            ("failed", 1.0),
            ("failed", "1"),
            ("failed", 0),
        ):
            with self.subTest(state=state, code=code):
                self.assertEqual(self.status(state, code), dict.fromkeys(rep.WORLD, "unavailable"))

    def test_missing_or_duplicate_replays_cannot_count_as_complete(self):
        checks = [{"name": name, "status": "passed", "exit_code": 0} for name in rep.WORLD]
        for rows in (checks[:-1], [*checks[:-1], checks[0]]):
            data = {"scope": "world", "ok": True, "checks": rows}
            (self.root / "status.json").write_text(json.dumps(data), encoding="utf-8")
            with patch.object(rep, "_launch", return_value=0):
                self.assertEqual(
                    rep._verify("world", self.root), dict.fromkeys(rep.WORLD, "unavailable")
                )

    def test_costs_over_thirty_are_valid_for_thirty_days(self):
        self.path.write_text(json.dumps(receipt()), encoding="utf-8")
        with patch.object(rep, "_launch", side_effect=AssertionError("comparison ran a match")):
            self.assertFalse(rep.compare(self.path, self.path)["differences"])

    def test_impossible_equal_counts_cannot_pass_by_matching_each_other(self):
        for field, value in (
            ("days", 29),
            ("complete", None),
            ("served", -1),
            ("served", 28),
            ("complete", 31),
            ("clean", 28),
            ("agreed_clean", 27),
            ("asks", -1),
            ("charged", -1),
        ):
            with self.subTest(field=field, value=value):
                row = receipt()
                for side in ("published", "rebuilt"):
                    row["matches"]["en"][side]["reactive." + field] = value
                # A stale all-clear diagnosis must fail validation.
                self.path.write_text(json.dumps(row), encoding="utf-8")
                with self.assertRaises(ValueError):
                    rep.compare(self.path, self.path)
                # Recomputing the diagnosis must keep the issue visible on both sides.
                row["diagnosis"] = rep._issues(row)
                self.path.write_text(json.dumps(row), encoding="utf-8")
                diff = rep.compare(self.path, self.path)["differences"]
                self.assertTrue(diff["first"]["differences"])
                self.assertTrue(diff["second"]["differences"])
                self.assertNotIn("between", diff)


if __name__ == "__main__":
    unittest.main()
