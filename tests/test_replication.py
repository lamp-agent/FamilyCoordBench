"""Exercise the offline receipt with a temporary source tree and fixed verifier doubles."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import gzip
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import verify_local
from study import replication as rep


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve() / "source with spaces"
        self.out = self.root / "runs" / "receipt.json"
        self.manifest = self.root / "REPRODUCTION.json"
        for name in rep.REQUIRED | {".gitattributes", ".github/workflows/test.yml"}:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
        self.scores = {rule: dict(dict.fromkeys(rep.METRICS, 1), days=30) for rule in rep.RULES}
        for lang, folder in rep.LANGUAGES.items():
            self.demo(self.root / "results" / folder, lang)
        files = {p.relative_to(self.root).as_posix(): sha256(p.read_bytes()).hexdigest()
                 for p in self.root.rglob("*") if p.is_file()}
        self.package = dict(protocol="fcb-reproduction/1", commit="a"*40, sha256=files)
        write(self.manifest, self.package)
        self.fail = set()
        self.bad_launch = set()
        local = patch.object(rep, "ROOT", self.root)
        local.start()
        self.addCleanup(local.stop)
        process = patch.object(rep.subprocess, "run", side_effect=self.launch)
        self.launches = process.start()
        self.addCleanup(process.stop)

    def demo(self, folder, language):
        folder.mkdir(exist_ok=True)
        write(folder / "match.json", {"language": language})
        write(folder / "results.json", self.scores)
        (folder / "episodes.jsonl.gz").write_bytes(gzip.compress(language.encode(), mtime=0))
        (folder / "report.html").write_bytes(language.encode())
        (folder / "manifest.json").write_bytes(b"fixture")

    def launch(self, args, **kwargs):
        self.assertEqual(args[:2], [sys.executable, "-B"])
        self.assertEqual(kwargs["cwd"], self.root)
        self.assertFalse(kwargs["shell"])
        for key in ("stdin", "stdout", "stderr"):
            self.assertEqual(kwargs[key], subprocess.DEVNULL)
        if args[2] == "verify_local.py":
            scope = args[4]
            self.assertEqual(args[2:-1], ["verify_local.py", "--scope", scope, "--json"])
            names = rep._checks(scope)
            checks = [dict(name=n, status="failed" if n in self.fail else "passed",
                           exit_code=int(n in self.fail), elapsed_seconds=3.5) for n in names]
            code = int(any(n in self.fail for n in names))
            write(Path(args[-1]), dict(scope=scope, ok=not code, checks=checks))
        else:
            language = args[args.index("--language") + 1]
            self.assertEqual(args[2:-1], ["-m", "familycoordbench.world", "run", "--home", "1000",
                                         "--days", "30", "--language", language, "--policies",
                                         *rep.RULES, "--out"])
            if language in self.bad_launch:
                raise OSError("private launch details")
            self.demo(Path(args[-1]), language)
            code = 0
        return subprocess.CompletedProcess(args, code, stdout=b"private", stderr=b"private")

    def test_clean_source_without_git_is_repeatable_and_comparison_is_local_data_only(self):
        self.assertFalse((self.root / ".git").exists())
        second = self.out.with_name("second.json")
        receipt = rep.run(self.out)
        self.assertEqual(receipt, rep.run(second))
        self.assertEqual(self.out.read_bytes(), second.read_bytes())
        self.assertEqual(self.launches.call_count, 6)
        self.assertEqual(set(receipt["checks"]), set(rep.WORLD))
        for match in receipt["matches"].values():
            self.assertEqual(match["published"], match["rebuilt"])
            self.assertEqual(match["rebuilt"]["agreement.days"], 30)
        with redirect_stdout(StringIO()) as printed:
            self.assertEqual(rep.main(["compare", str(self.out), str(second)]), 0)
        comparison = json.loads(printed.getvalue())
        self.assertEqual(set(comparison), {"versions", "scopes", "differences", "manual_review"})
        self.assertFalse(comparison["differences"])
        self.assertIn("independently", str(comparison["manual_review"]))
        with self.assertRaises(ValueError):
            rep.run(self.out)
        self.assertEqual(self.launches.call_count, 6)
        for marker in ("elapsed", "private", str(self.root), "source with spaces", "results/",
                       "commands", "hostname", "email", "identity", "external_verified"):
            self.assertNotIn(marker, self.out.read_text() + printed.getvalue())

    def test_scope_and_commit_differences_use_the_approved_local_scope(self):
        rep.run(self.out, scope="members")
        self.package["commit"] = "b"*40
        write(self.manifest, self.package)
        second = self.out.with_name("all.json")
        result = rep.run(second, scope="all")
        self.assertEqual(set(result["checks"]), {c.name for c in verify_local.scopes()["all"]})
        comparison = rep.compare(self.out, second)
        self.assertEqual(comparison["scopes"], ["members", "all"])
        different = comparison["differences"]["between"]
        self.assertEqual(different["commit"], ["a"*40, "b"*40])
        self.assertEqual(different["checks.world"], [None, "passed"])
        self.assertEqual(self.launches.call_count, 6)

    def test_different_metric_missing_report_and_recompressed_trace_remain_separate(self):
        changed = deepcopy(self.scores)
        changed["agreement"]["served"] += 1
        write(self.root / "results/world/results.json", changed)
        en = self.root / "results/world-en"
        (en / "report.html").unlink()
        (en / "episodes.jsonl.gz").write_bytes(gzip.compress(b"en", mtime=1))
        self.fail.add("world")
        with redirect_stdout(StringIO()):
            self.assertEqual(rep.main(["run", "--out", str(self.out)]), 1)
        diagnosis = rep.compare(self.out, self.out)["differences"]["first"]
        differences = diagnosis["differences"]
        self.assertEqual(len(differences["package"]), 3)
        self.assertEqual(differences["archive.world"], "failed")
        self.assertEqual(differences["zh.agreement.served"], [2, 1])
        self.assertIn("zh.scores", differences)
        self.assertIn("en.trace", differences)
        self.assertNotIn("en.decoded_trace", differences)
        self.assertIsNone(differences["en.report"][0])
        self.assertIn("gzip", str(diagnosis["hints"]))
        self.assertEqual(self.launches.call_count, 3)

    def test_source_difference_prevents_execution_and_remains_a_failed_comparison(self):
        (self.root / "verify_local.py").write_bytes(b"never run this revision")
        receipt = rep.run(self.out, scope="all")
        self.assertEqual(receipt["checks"], {})
        self.assertEqual(receipt["matches"]["en"]["status"], "skipped")
        self.assertTrue(rep.compare(self.out, self.out)["differences"])
        self.launches.assert_not_called()

    def test_failed_launch_does_not_suppress_another_language_or_capture_output(self):
        self.bad_launch.add("zh")
        row = rep.run(self.out)
        self.assertEqual(row["diagnosis"]["differences"], {"zh": "failed"})
        self.assertEqual(row["matches"]["en"]["status"], "generated")
        self.assertNotIn("private", self.out.read_text())

    def test_bad_release_paths_and_unlisted_source_fail_before_launch(self):
        for name in ("../note", "results/../note", "results//unused", "x:/private",
                     "study\\note", "runs/replay", ".git/config", ".env", "study/.env", "docs/CON"):
            package = deepcopy(self.package)
            package["sha256"][name] = "b"*64
            write(self.manifest, package)
            with self.subTest(name=name), self.assertRaises(ValueError):
                rep.run(self.out)
        write(self.manifest, dict(self.package, command="untrusted"))
        with self.assertRaises(ValueError):
            rep.run(self.out)
        write(self.manifest, self.package)
        (self.root / "study/unlisted.py").touch()
        with self.assertRaises(ValueError):
            rep.run(self.out)
        self.launches.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_blank_forged_or_inconsistent_receipts_cannot_pass_or_launch_commands(self):
        row = rep.run(self.out)
        bad = self.out.with_name("bad.json")
        self.launches.reset_mock()
        altered = deepcopy(row)
        altered["matches"]["zh"]["rebuilt"]["agreement.complete"] = 0
        for data in ({}, {"ok": True}, dict(row, checks={}), dict(row, matches={}), altered,
                     dict(row, command="untrusted"), dict(row, checks={"world": "passed"})):
            write(bad, data)
            with self.assertRaises(ValueError):
                rep.compare(self.out, bad)
        bad.write_text('{"protocol":"x","protocol":"y"}', encoding="utf-8")
        with self.assertRaises(SystemExit) as error, redirect_stderr(StringIO()):
            rep.main(["compare", str(bad), str(self.out)])
        self.assertEqual(error.exception.code, 2)
        self.launches.assert_not_called()
