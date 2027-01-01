"""Check the optional offline exit-code attachment without invoking a verifier."""
import json
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from study import replication as rep
from tests.test_replication_integrity import receipt


class ExitCodeTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "receipt.json"
        self.codes = self.root / "extra" / "codes.json"
        clean = receipt()
        self.package = {k: clean[k] for k in ("commit", "package_sha256", "files_checked", "changes")}
        self.runnable = True
        self.verifier = 0
        self.checks = {}
        self.matches = dict.fromkeys(rep.LANGUAGES, 0)
        for mock in (
            patch.object(rep, "_package", side_effect=lambda: (self.package, self.runnable)),
            patch.object(rep, "_snapshot", return_value=clean["matches"]["zh"]["published"]),
        ):
            mock.start()
            self.addCleanup(mock.stop)
        process = patch.object(rep.subprocess, "run", side_effect=self.launch)
        self.process = process.start()
        self.addCleanup(process.stop)

    def launch(self, args, **kwargs):
        if args[2] == "verify_local.py":
            scope = args[4]
            rows = []
            for name in rep._checks(scope):
                status, code = self.checks.get(name, ("passed", 0))
                rows.append({"name": name, "status": status, "exit_code": code, "elapsed_seconds": 123.45})
            report = {"scope": scope, "ok": not self.verifier, "checks": rows, "detail": "private"}
            Path(args[-1]).write_text(json.dumps(report), encoding="utf-8")
            code = self.verifier
        else:
            code = self.matches[args[args.index("--language") + 1]]
        if code is None:
            raise OSError("private launch details")
        return subprocess.CompletedProcess(args, code, stdout=b"private", stderr=b"private")

    def cli(self, expected, *args):
        with redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()) as errors:
            if expected == 2:
                with self.assertRaises(SystemExit) as caught:
                    rep.main(list(map(str, args)))
                self.assertEqual(caught.exception.code, 2)
                self.assertFalse(output.getvalue())
                self.assertNotIn("private", errors.getvalue())
                return
            self.assertEqual(rep.main(list(map(str, args))), expected)
        self.assertNotIn("private", output.getvalue())
        return json.loads(output.getvalue())

    def collect(self, expected=0, scope="world"):
        plain = self.root / (scope + "-plain.json")
        args = ("run", "--scope", scope, "--out")
        summary = self.cli(expected, *args, plain)
        self.assertEqual(summary, self.cli(expected, *args, self.out, "--exit-codes", self.codes))
        raw = self.out.read_bytes()
        self.assertEqual(raw, plain.read_bytes())
        row = json.loads(raw)
        self.assertEqual(raw, (json.dumps(row, indent=2, sort_keys=True) + "\n").encode())
        codes = json.loads(self.codes.read_bytes())
        self.assertEqual(codes["receipt_sha256"], sha256(raw).hexdigest())
        self.process.reset_mock()
        self.assertEqual(self.cli(expected, "details", self.out, self.codes),
                         {"exit_codes": codes, "differences": row["diagnosis"]["differences"]})
        self.assertNotIn("between", rep.compare(plain, self.out)["differences"])
        self.process.assert_not_called()
        return codes

    def test_every_scope_has_only_the_expected_fields_and_checks(self):
        for scope in rep.SCOPES:
            with self.subTest(scope=scope):
                self.out = self.root / (scope + ".json")
                self.codes = self.root / "extra" / (scope + "-codes.json")
                codes = self.collect(scope=scope)
                self.assertEqual(codes, {
                    "protocol": "fcb-replication-exit-codes/1",
                    "receipt_sha256": sha256(self.out.read_bytes()).hexdigest(),
                    "verifier": 0, "checks": dict.fromkeys(rep._checks(scope), 0),
                    "matches": {"zh": 0, "en": 0},
                })

    def test_failures_keep_real_codes_and_distinguish_missing_from_failed_in_receipt(self):
        self.verifier = 1
        self.checks = {"world": ("failed", -9), "world-en": ("missing", None),
                       "interpretation": ("failed", None)}
        self.matches = {"zh": 123, "en": None}
        codes = self.collect(1)
        self.assertEqual(codes["verifier"], 1)
        self.assertEqual(codes["matches"], self.matches)
        self.assertEqual(codes["checks"], {"world": -9, "world-en": None, "interpretation": None})
        self.reject(codes, [{"verifier": v} for v in (0, None, True, 2)])
        self.reject(codes, [{"checks": dict(codes["checks"], world=v)} for v in (0, True, 1.0)])
        self.reject(codes, [{"checks": {**codes["checks"], "world-en": 3}},
                            {"matches": {"zh": 0, "en": None}}, {"matches": {"zh": 123, "en": False}}])

    def test_report_rejected_as_a_whole_preserves_only_known_process_exit_codes(self):
        self.checks["world"] = ("passed", False)
        for code in (None, 0, 17):
            with self.subTest(code=code):
                self.verifier = code
                self.out = self.root / f"receipt-{code}.json"
                self.codes = self.root / f"codes-{code}.json"
                row = rep.run(self.out, exit_codes=self.codes)
                self.assertEqual(row["checks"], dict.fromkeys(rep.WORLD, "unavailable"))
                self.process.reset_mock()
                codes = self.cli(1, "details", self.out, self.codes)["exit_codes"]
                self.assertEqual(codes["verifier"], code)
                self.assertEqual(codes["checks"], dict.fromkeys(rep.WORLD))
                self.reject(codes, [{"checks": dict(codes["checks"], world=0)}])

    def test_package_difference_remains_visible_with_zero_codes_or_skipped_processes(self):
        self.package["changes"] = {"1": ["c" * 64, None]}
        self.assertEqual(self.collect(1)["verifier"], 0)
        self.runnable = False
        self.out = self.root / "skipped.json"
        self.codes = self.root / "skipped-codes.json"
        rep.run(self.out, exit_codes=self.codes)
        codes = self.cli(1, "details", self.out, self.codes)["exit_codes"]
        self.assertEqual(codes["checks"], {})
        self.assertIsNone(codes["verifier"])
        self.assertEqual(codes["matches"], {"en": None, "zh": None})
        self.reject(codes, [{"verifier": 0}, {"matches": {"en": 1, "zh": None}}])

    def reject(self, codes, changes):
        for change in changes:
            with self.subTest(change=change):
                self.codes.write_text(json.dumps({**codes, **change}), encoding="utf-8")
                self.cli(2, "details", self.out, self.codes)
        self.process.assert_not_called()

    def test_rejects_extra_fields_incomplete_sets_duplicate_keys_and_wrong_types(self):
        codes = self.collect()
        self.reject(codes, [
            {"protocol": "private"}, {"command": "private"}, {"receipt_sha256": None},
            {"checks": {}}, {"checks": dict(codes["checks"], private=0)},
            {"matches": {"en": 0}}, {"matches": dict(codes["matches"], private=0)},
            {"matches": []}, {"checks": None},
        ])
        for v in (False, 0.0, "0", None, 1):
            self.reject(codes, [
                {"verifier": v}, {"checks": dict(codes["checks"], world=v)}, {"matches": {"zh": v, "en": 0}}
            ])
        self.codes.write_text('{"verifier":0,' + json.dumps(codes)[1:], encoding="utf-8")
        self.cli(2, "details", self.out, self.codes)
        self.process.assert_not_called()

    def test_exact_bytes_must_match_and_a_matching_digest_cannot_authorize_bad_receipts(self):
        codes = self.collect()
        self.out.write_bytes(self.out.read_bytes() + b"\n")
        self.cli(2, "details", self.out, self.codes)
        row = json.loads(self.out.read_bytes())
        row["command"] = "private"
        self.out.write_text(json.dumps(row), encoding="utf-8")
        self.reject(codes, [{"receipt_sha256": sha256(self.out.read_bytes()).hexdigest()}])
        with self.assertRaises(ValueError):
            rep.compare(self.out, self.out)

    def test_partial_unavailable_or_skipped_states_cannot_come_from_the_runner(self):
        codes = self.collect()
        for state in ("unavailable", "skipped"):
            row = receipt()
            if state == "unavailable":
                row["checks"]["world"] = state
                change = {"checks": dict(codes["checks"], world=None)}
            else:
                row["matches"]["zh"]["status"] = state
                change = {"matches": dict(codes["matches"], zh=None)}
            row["diagnosis"] = rep._issues(row)
            self.out.write_text(json.dumps(row), encoding="utf-8")
            change["receipt_sha256"] = sha256(self.out.read_bytes()).hexdigest()
            self.reject(codes, [change])

    def test_details_rejects_boolean_substitution_in_a_numeric_difference(self):
        codes = self.collect()
        row = receipt()
        row["matches"]["zh"]["rebuilt"]["agreement.served"] = 1
        row["diagnosis"] = rep._issues(row)
        row["diagnosis"]["differences"]["zh.agreement.served"][1] = True
        self.out.write_text(json.dumps(row), encoding="utf-8")
        self.reject(codes, [{"receipt_sha256": sha256(self.out.read_bytes()).hexdigest()}])
        with self.assertRaises(ValueError):
            rep.compare(self.out, self.out)

    def test_existing_and_overlapping_outputs_are_rejected_before_launch(self):
        existing = self.root / "private"
        existing.write_bytes(b"keep")
        for out, codes in ((existing, self.codes), (self.out, existing), (self.out, self.out),
                           (self.out, self.root / "other" / ".." / self.out.name),
                           (self.out, self.out / "codes"), (self.codes / "output", self.codes)):
            self.cli(2, "run", "--out", out, "--exit-codes", codes)
        self.assertEqual(existing.read_bytes(), b"keep")
        self.assertFalse(self.out.exists() or self.codes.exists())
        self.process.assert_not_called()

    def test_argument_errors_and_missing_files_do_not_echo_input(self):
        for args in (("private",), ("run", "--scope", "private", "--out", self.out),
                     ("compare", self.out, self.codes, "--private"), ("details", self.out, "--private"),
                     ("details", self.root / "private", self.codes)):
            self.cli(2, *args)
        self.process.assert_not_called()
