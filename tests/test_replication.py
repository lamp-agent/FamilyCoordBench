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
            names = [c.name for c in verify_local.scopes()[scope]]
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

    def test_check_reference_before_launch_and_again_for_each_receipt(self):
        correct = self.package["commit"], sha256(self.manifest.read_bytes()).hexdigest()
        wrong = ("b" * 40, correct[1])
        for bad in (wrong, (correct[0], "0" * 64), [correct[0]], ("A", 23)):
            with self.subTest(bad=bad), self.assertRaises(rep.WrongRelease):
                rep.run(self.out, expect=bad)
        with redirect_stderr(StringIO()) as err, self.assertRaises(SystemExit) as exc:
            rep.main(["run", "--expect", *wrong, "--out", str(self.out)])
        self.assertIn("REPRODUCTION.json", err.getvalue())
        self.assertEqual(exc.exception.code, 2)
        self.launches.assert_not_called()
        self.assertFalse(self.out.exists())
        with redirect_stdout(StringIO()):
            self.assertEqual(rep.main(["run", "--expect", *correct, "--out", str(self.out)]), 0)
        first = self.out
        second = self.out.with_name("other.json")
        self.assertEqual(rep.run(second, expect=[s.upper() for s in correct]), json.loads(first.read_bytes()))
        self.launches.reset_mock()
        self.assertFalse(rep.compare(first, second, expect=correct)["differences"])
        # Two matching receipts can both be for the wrong release.
        with self.assertRaises(rep.WrongRelease):
            rep.compare(first, second, expect=wrong)
        write(second, dict(json.loads(first.read_bytes()), package_sha256="0" * 64))
        for paths in ((first, second), (second, first)):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
                rep.main(["compare", *map(str, paths), "--expect", *correct])
            self.assertEqual(exc.exception.code, 2)
        self.launches.assert_not_called()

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

    def test_focused_scopes_replay_only_the_selected_checks_and_rebuild_both_matches(self):
        paths = {}
        for scope, checks in (("design", verify_local.DESIGN), ("transfer", verify_local.TRANSFER),
                              ("models", verify_local.MODELS),
                              ("month", verify_local.MONTH), ("portability", verify_local.PORTABILITY),
                              ("window", verify_local.WINDOW),
                              ("sensitivity", verify_local.SENSITIVITY)):
            path = self.out.with_name(scope + ".json")
            paths[scope] = str(path)
            self.launches.reset_mock()
            with self.subTest(scope=scope), redirect_stdout(StringIO()):
                self.assertEqual(rep.main(["run", "--scope", scope, "--out", str(path)]), 0)
                row = rep._receipt(path)
                self.assertEqual(row["protocol"], "fcb-local-replication/1")
                self.assertEqual(row["scope"], scope)
                self.assertEqual(row["checks"], {c.name: "passed" for c in checks})
                self.assertEqual(set(row["matches"]), {"zh", "en"})
                self.assertFalse(rep.compare(path, path)["differences"])
                verifier, zh, en = [call.args[0] for call in self.launches.call_args_list]
                self.assertEqual(verifier[2:-1], ["verify_local.py", "--scope", scope, "--json"])
                self.assertEqual([cmd[cmd.index("--language") + 1] for cmd in (zh, en)], ["zh", "en"])

        self.launches.reset_mock()
        with redirect_stdout(StringIO()) as printed:
            self.assertEqual(rep.main(["compare", paths["models"], paths["month"]]), 1)
        differences = json.loads(printed.getvalue())["differences"]
        self.assertEqual(set(differences), {"between"})
        self.assertEqual(differences["between"]["scope"], ["models", "month"])
        self.assertEqual(differences["between"]["checks.model-report"], ["passed", None])
        self.assertEqual(differences["between"]["checks.carryover-recount"], [None, "passed"])
        self.launches.assert_not_called()

    def test_receipts_cannot_replace_the_local_check_list_or_select_another_command(self):
        bad = self.out.with_name("invalid.json")
        for scope, other in (("month", "models"), ("models", "month")):
            path = self.out.with_name(scope + ".json")
            row = rep.run(path, scope=scope)
            self.launches.reset_mock()
            short = row["checks"].copy()
            short.popitem()
            for edited in (
                dict(row, scope=other), dict(row, scope="all"), dict(row, scope="design"),
                dict(row, checks=short), dict(row, checks=dict.fromkeys(rep._checks(other), "passed")),
                dict(row, checks=dict(row["checks"], command="passed")),
                dict(row, command=["verify_local.py", "--scope", "all"]),
            ):
                write(bad, edited)
                with self.subTest(scope=scope), self.assertRaises(ValueError):
                    rep.compare(path, bad)
            self.launches.assert_not_called()
        for invalid in ("timing", "models --scope all", "tools/recount_carryover.py"):
            with self.assertRaises(ValueError):
                rep.run(self.out, scope=invalid)
            with self.assertRaises(ValueError):
                rep._verify(invalid, self.root)
        self.launches.assert_not_called()

    def test_a_verifier_report_for_another_scope_cannot_pass(self):
        names = rep._checks("month")
        for scope, checks in (("models", names), ("month", rep._checks("models"))):
            rows = [{"name": name, "status": "passed", "exit_code": 0} for name in checks]
            write(self.root / "status.json", {"scope": scope, "checks": rows, "ok": True})
            with patch.object(rep, "_launch", return_value=0):
                self.assertEqual(rep._verify("month", self.root), dict.fromkeys(names, "unavailable"))

    def test_failed_recount_remains_visible_even_if_two_receipts_match(self):
        self.fail.add("carryover-recount")
        row = rep.run(self.out, scope="month")
        diff = rep.compare(self.out, self.out)["differences"]
        self.assertEqual(set(diff), {"first", "second"})
        self.assertEqual(diff["first"]["differences"], {"archive.carryover-recount": "failed"})
        row["checks"]["carryover-recount"] = "passed"
        write(self.out, row)
        with self.assertRaises(ValueError):
            rep.compare(self.out, self.out)

    def test_unlisted_month_recount_cannot_run(self):
        tool = self.root / "tools" / "recount_carryover.py"
        tool.parent.mkdir(exist_ok=True)
        tool.write_bytes(b"unlisted")
        with self.assertRaises(ValueError):
            rep.run(self.out, scope="month")
        self.launches.assert_not_called()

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
