"""Retry the public reproduction fixture offline. No real verifier is launched."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from unittest.mock import patch

from study import attempts, replication, replication_diff
from tests import test_replication


class AttemptRetryTests(unittest.TestCase):
    def setUp(self):
        # Reuse only the temporary source and process doubles, without inheriting
        # the receipt test methods or registering another copy of that test case.
        source = self.source = test_replication.ReceiptTests()
        self.addCleanup(source.doCleanups)
        source.setUp()
        self.folder = source.root.parent / "local attempts"
        self.share = source.root.parent / "shared.json"
        self.commit = source.package["commit"]
        self.manifest = sha256(source.manifest.read_bytes()).hexdigest()
        self.target = ("--scope", "world", "--expect", self.commit, self.manifest)

    def cli(self, expected, *args):
        stream = StringIO()
        with redirect_stdout(stream), redirect_stderr(stream):
            try:
                code = attempts.main(list(map(str, args)))
            except SystemExit as stop:
                code = stop.code
        self.assertEqual(code, expected, stream.getvalue())
        self.check_output(stream.getvalue())

    def check_output(self, text):
        for marker in (
            "local attempts",
            "source with spaces",
            "private launch details",
            "unreadable fixture",
            "local disk unavailable",
            "Traceback",
            "elapsed_seconds",
        ):
            self.assertNotIn(marker, text)

    def attempt(self, expected):
        self.cli(expected, "run", self.folder, *self.target)

    def check_history(self, *statuses):
        self.source.launches.reset_mock()
        self.cli(0, "export", self.folder, "--out", self.share)
        raw = self.share.read_bytes()
        self.check_output(raw.decode("utf-8"))
        data = json.loads(raw)
        self.assertEqual(
            data["target"],
            {"scope": "world", "commit": self.commit, "package_sha256": self.manifest},
        )
        self.assertEqual(
            [(row["number"], row["status"]) for row in data["attempts"]],
            list(enumerate(statuses, 1)),
        )
        pin = sha256(raw).hexdigest()
        expected = int(any(status != "matched" for status in statuses))
        self.cli(expected, "check", self.share, *self.target, "--sha256", pin)
        self.source.launches.assert_not_called()
        return pin

    def test_retry_keeps_setup_errors_and_completed_differences(self):
        source = self.source
        original = source.manifest.read_bytes()
        test_replication.write(source.manifest, dict(source.package, commit="b" * 40))
        self.attempt(2)
        source.manifest.write_bytes(b"unreadable fixture")
        self.attempt(2)
        source.launches.assert_not_called()

        source.manifest.write_bytes(original)
        source.fail.add("world")
        self.attempt(1)
        source.fail.clear()
        self.attempt(0)
        self.check_history("wrong_release", "error", "differences", "matched")

    def test_partial_write_keeps_the_attempt_without_sharing_a_success_receipt(self):
        with patch.object(
            replication_diff, "write", side_effect=OSError("local disk unavailable")
        ):
            self.attempt(2)
        first = self.folder / "0001"
        receipt = json.loads((first / "receipt.json").read_bytes())
        self.assertEqual(receipt["diagnosis"]["differences"], {})
        self.assertTrue((first / "codes.json").is_file())
        self.assertFalse((first / "traces.json").exists())

        self.attempt(0)
        self.check_history("error", "matched")
        failed = json.loads(self.share.read_bytes())["attempts"][0]
        self.assertIsNone(failed["records"])
        self.assertIsNone(failed["sha256"])

    def test_identical_receipts_do_not_make_exit_codes_interchangeable(self):
        exits = iter((7, 17))

        def fail_after_output(args, **kwargs):
            result = self.source.launch(args, **kwargs)
            if "--language" in args and args[args.index("--language") + 1] == "zh":
                result.returncode = next(exits)
            return result

        self.source.launches.side_effect = fail_after_output
        self.attempt(1)
        self.attempt(1)
        first, second = self.folder / "0001", self.folder / "0002"
        receipt = first / "receipt.json"
        self.assertEqual(receipt.read_bytes(), (second / "receipt.json").read_bytes())
        codes = [first / "codes.json", second / "codes.json"]
        # Both codes fit the same failed status and the exact same receipt bytes.
        self.assertEqual(
            [
                replication.details(receipt, path)["exit_codes"]["matches"]["zh"]
                for path in codes
            ],
            [7, 17],
        )
        self.check_history("differences", "differences")
        left, right = (path.read_bytes() for path in codes)
        codes[0].write_bytes(right)
        codes[1].write_bytes(left)
        rejected = self.share.with_name("swapped.json")
        self.cli(2, "export", self.folder, "--out", rejected)
        self.assertFalse(rejected.exists())
        self.source.launches.assert_not_called()

    def test_interrupt_and_missing_finish_survive_a_successful_retry(self):
        def interrupt(args, **kwargs):
            self.assertTrue((self.folder / "0001" / "start.json").is_file())
            if "--language" in args:
                raise KeyboardInterrupt
            return self.source.launch(args, **kwargs)

        self.source.launches.side_effect = interrupt
        self.attempt(130)
        self.source.launches.side_effect = self.source.launch
        self.attempt(0)
        # Simulate losing power after the three outputs but before the final record.
        second = self.folder / "0002"
        for name in ("receipt.json", "codes.json", "traces.json"):
            self.assertTrue((second / name).is_file())
        (second / "finish.json").unlink()
        self.attempt(0)
        self.check_history("interrupted", "unfinished", "matched")

    def test_matching_retries_still_require_the_selected_scope_and_digests(self):
        self.attempt(0)
        self.source.launches.reset_mock()
        self.cli(
            2,
            "run",
            self.folder,
            "--scope",
            "members",
            "--expect",
            self.commit,
            self.manifest,
        )
        self.source.launches.assert_not_called()
        self.attempt(0)
        pin = self.check_history("matched", "matched")
        for scope, commit, manifest, digest in (
            ("members", self.commit, self.manifest, pin),
            ("world", "b" * 40, self.manifest, pin),
            ("world", self.commit, "c" * 64, pin),
            ("world", self.commit, self.manifest, "d" * 64),
        ):
            with self.subTest(
                scope=scope, commit=commit, manifest=manifest, digest=digest
            ):
                self.cli(
                    2,
                    "check",
                    self.share,
                    "--scope",
                    scope,
                    "--expect",
                    commit,
                    manifest,
                    "--sha256",
                    digest,
                )
        self.source.launches.assert_not_called()


if __name__ == "__main__":
    unittest.main()
