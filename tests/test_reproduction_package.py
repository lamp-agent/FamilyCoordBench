"""Release the contents of temporary local Git commits, including Git export attributes."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from study import replication
from tools import reproduction as package


def git(root, *args, data=b""):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ALLOW_PROTOCOL="")
    return subprocess.check_output(
        ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
         "-c", "core.autocrlf=false", *args], cwd=root, env=env, input=data).decode().strip()


def put(repo, name, content):
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.encode())


@unittest.skipUnless(shutil.which("git"), "export tests require Git on the build machine")
class ReproductionPackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.original = root = Path(tmp.name).resolve() / "fixture with spaces"
        root.mkdir()
        git(root, "init", "--quiet", "--template=")
        for name in replication.REQUIRED:
            put(root, name, "fixture\n")
        put(root, "familycoordbench/__init__.py",
            '__version__ = "0.18.0.dev1"\nraise AssertionError("do not import a release")\n')
        put(root, ".gitattributes", "README.md export-subst\ndocs/omit.md export-ignore\n")
        put(root, ".github/workflows/test.yml", "name: fixture\n")
        put(root, "docs/omit.md", "commit-only material\n")
        put(root, "README.md", "$Format:%H$\n")
        put(root, "tools/reproduction.py", Path(package.__file__).read_text(encoding="utf-8"))
        ratings = dict.fromkeys(("acceptable_options", "action_ok", "burden", "realism", "withhold_from_group"))
        blank = dict(mode="demo", role="A", review_id="a"*24, ratings=ratings)
        put(root, "results/review-demo/blank-A.jsonl", json.dumps(blank) + "\n")
        git(root, "add", ".")
        git(root, "commit", "--quiet", "-m", "Synthetic release")
        cls.revision = git(root, "rev-parse", "HEAD")

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.repo = self.home / "source tree"
        shutil.copytree(self.original, self.repo)
        self.out = self.home / "release with spaces" / "source.zip"

    def commit(self):
        git(self.repo, "add", "-f", ".")
        git(self.repo, "commit", "--quiet", "-m", "Another synthetic revision")
        return git(self.repo, "rev-parse", "HEAD")

    def test_exported_bytes_form_a_runnable_manifest_and_ignore_local_overrides(self):
        self.assertEqual(replication.REQUIRED, package.REQUIRED)
        first = package.build(self.out, repo=self.repo)
        put(self.repo, "study-private/ratings.jsonl", "local feedback")
        put(self.repo, "runs/output.json", "local output")
        put(self.repo, "familycoordbench/__init__.py", "__version__ = '9.0.0'\n")
        git(self.repo, "add", "familycoordbench/__init__.py")
        put(self.repo, "README.md", "uncommitted\n")
        put(self.repo, ".gitattributes", "README.md export-ignore\n")
        put(self.repo, ".git/info/attributes", "verify_local.py export-ignore\nREADME.md -export-subst\n")
        again = self.out.with_name("second.zip")
        self.assertEqual(first, package.build(again, repo=self.repo, commit=self.revision.upper()))
        self.assertEqual(self.out.read_bytes(), again.read_bytes())
        self.assertEqual(first["commit"], self.revision)
        self.assertEqual(first["version"], "0.18.0.dev1")
        self.assertEqual(first["sha256"], sha256(self.out.read_bytes()).hexdigest())
        with ZipFile(self.out) as archive:
            self.assertIsNone(archive.testzip())
            names = archive.namelist()
            self.assertTrue(all(n.startswith("FamilyCoordBench/") for n in names))
            self.assertEqual(len(names), len(set(names)))
            archive.extractall(self.home)
        extracted = self.home / "FamilyCoordBench"
        self.assertEqual((extracted / "README.md").read_bytes(), (self.revision + "\n").encode())
        for path in ("docs/omit.md", ".git", "study-private", "runs"):
            self.assertFalse((extracted / path).exists())
        manifest = json.loads((extracted / "REPRODUCTION.json").read_bytes())
        self.assertEqual(set(manifest), {"protocol", "commit", "sha256"})
        self.assertEqual(manifest["commit"], self.revision)
        self.assertEqual(set(names), {package.PREFIX + n for n in (*manifest["sha256"], "REPRODUCTION.json")})
        for name, expected in manifest["sha256"].items():
            self.assertEqual(sha256((extracted / name).read_bytes()).hexdigest(), expected)
        with patch.object(replication, "ROOT", extracted):
            observed, runnable = replication._package()
        self.assertTrue(runnable)
        self.assertEqual(observed["changes"], {})
        self.assertEqual(observed["files_checked"], first["files"])
        manifest_sha = sha256((extracted / "REPRODUCTION.json").read_bytes()).hexdigest()
        self.assertEqual(first["package_sha256"], manifest_sha)
        self.assertEqual(observed["package_sha256"], manifest_sha)
        self.assertNotEqual(first["sha256"], manifest_sha)

    def test_cli_can_pin_an_older_commit_from_another_working_directory(self):
        put(self.repo, "familycoordbench/__init__.py", "__version__ = '0.19.0'\n")
        latest = self.commit()
        report = json.loads(subprocess.check_output(
            [sys.executable, "-B", self.repo / "tools/reproduction.py", "--commit", self.revision,
             "--out", self.out], cwd=self.home))
        self.assertEqual(report["version"], "0.18.0.dev1")
        self.assertEqual(report["commit"], self.revision)
        newer = package.build(self.out.with_name("another.zip"), repo=self.repo)
        self.assertEqual(newer["commit"], latest)
        self.assertEqual(newer["version"], "0.19.0")
        with self.assertRaises(FileExistsError):
            package.build(self.out, repo=self.repo)
        self.assertEqual(sha256(self.out.read_bytes()).hexdigest(), report["sha256"])

    def test_only_complete_local_commit_ids_are_accepted(self):
        tree = git(self.repo, "rev-parse", "HEAD^{tree}")
        for revision in ("HEAD", self.revision[:12], "0"*40, "--remote", tree):
            with self.subTest(revision=revision), self.assertRaises(ValueError):
                package.build(self.out, repo=self.repo, commit=revision)
        self.assertFalse(self.out.exists())

    def test_measured_logs_require_known_studies_and_exact_aliases(self):
        for prefix in ("results/", "results/linux-cpu/"):
            for name in ("instructions/qwen3_4/responses.jsonl", "intentions/smol17/metadata.json",
                         "recovery/qwen05/decisions.jsonl", "contacts/smol360/metadata.json",
                         "pipeline/households.jsonl.gz", "forecast/menus.jsonl"):
                self.assertTrue(package._public(prefix + name), name)
            for name in ("instructions/alex/responses.jsonl", "contacts/qwen3_4/metadata.json",
                         "recovery/other.json", "pipeline/qwen05/metadata.json", "pipeline/alex.jsonl.gz",
                         "forecast/private/decisions.jsonl", "intentions/smol17/unknown.json"):
                self.assertFalse(package._public(prefix + name), name)
        for name in ("linux-cpu/foo/results.json", "linux-cpu/instruction-pilot/manifest.json",
                     "cpu-comparison/home.json", "instruction-pilot/qwen3b/metadata.json"):
            self.assertFalse(package._public("results/" + name), name)

    def test_only_the_blank_briefing_editor_is_part_of_the_source(self):
        self.assertTrue(package._public("study/briefing-editor.zh-CN.html"))
        for name in ("briefing-draft.json", "briefing-settings.json", "briefing.html",
                     "briefing-editor-local.html", "briefing-editor.zh-CN.json"):
            self.assertFalse(package._public("study/" + name))

    def test_design_files_exclude_local_comparisons_and_submission_data(self):
        for path in ("confirmation-plan.json", "second-contact.html", "second-contact/menus.jsonl.gz",
                     "second-contact/controls.json", "second-contact/paths.jsonl.gz",
                     "second-contact/plan.json", "contact-patterns.json", "contact-boundary.html",
                     "contact-boundary/plan.json", "contact-boundary/menus.jsonl.gz",
                     "contact-boundary/controls.json", "contact-boundary/paths.jsonl.gz",
                     "history-forecasts.json", "review-window/plan.json",
                     "amendments/cycle.json", "amendments/plan.json",
                     "review-window/results.json", "review-window/manifest.json",
                     "review-window/episodes.jsonl.gz", "review-window.html",
                     "cpu-replies/plan.json", "cpu-replies/manifest.json", "cpu-replies/results.json",
                     "cpu-replies/episodes.jsonl.gz", "cpu-replies.html",
                     "contact-heuristics.json", "contact-fees.html", "contact-fees/plan.json", "contact-fees/menus.jsonl.gz",
                     "contact-fees/controls.json", "contact-fees/paths.jsonl.gz"):
            self.assertTrue(package._public("results/" + path))
        for path in ("confirmation/report.json", "confirmation-current.json", "confirmations.json",
                     "second-contact/local.json", "second-contact/answers.jsonl", "second-contact-local.html",
                     "linux-cpu/second-contact/plan.json", "contact-boundary/local.json",
                     "contact-boundary/answers.jsonl", "contact-boundary/responses.jsonl.gz",
                     "contact-boundary-local.html", "contact-patterns-copy.json",
                     "linux-cpu/contact-boundary/plan.json", "contact-heuristics-local.json",
                     "review-window/local.json", "review-window/scores.json", "history-forecasts-local.json",
                     "amendments/check.json", "amendments/cycle-local.json", "amendments/choices.jsonl",
                     "review-window/notes.jsonl.gz", "review-window-local.json",
                     "cpu-replies/notes.jsonl.gz", "cpu-replies/extra.json", "cpu-replies-local.html",
                     "contact-fees/local.json", "contact-fees/answers.jsonl", "contact-fees/report.json",
                     "linux-cpu/contact-fees/plan.json", "contact-fees/local/plan.json"):
            self.assertFalse(package._public("results/" + path), path)

    def test_private_data_weights_and_unsafe_names_are_excluded_even_when_tracked(self):
        for name in (".env", ".git/config", "runs/a.json", "study-private/blank-A.jsonl",
                     "results/participants/A.json", "results/human-scores.json", "study/responses.csv",
                     "results/submissions.jsonl.gz", "study/participant-A.html", "results/net.gguf",
                     "familycoordbench/model.safetensors", "docs/../secret.md", "docs/CON.md",
                     "docs/a\\b.md", "docs/a:info.md", "REPRODUCTION.json"):
            with self.subTest(name=name):
                self.assertFalse(package._public(name))
        put(self.repo, "study-private/ratings.jsonl", "local feedback")
        self.commit()
        with self.assertRaisesRegex(ValueError, "private"):
            package.build(self.out, repo=self.repo)
        self.assertFalse(self.out.exists())

    def test_nonempty_public_demo_sheet_cannot_accidentally_ship(self):
        name = "results/review-demo/blank-A.jsonl"
        row = json.loads((self.repo / name).read_bytes())
        row["ratings"]["realism"] = 4
        put(self.repo, name, json.dumps(row))
        self.commit()
        with self.assertRaisesRegex(ValueError, "blank"):
            package.build(self.out, repo=self.repo)
        self.assertFalse(self.out.exists())

    def test_missing_required_file_after_export_is_a_failure(self):
        put(self.repo, ".gitattributes", "study/replication.py export-ignore\n")
        self.commit()
        with self.assertRaisesRegex(ValueError, "required"):
            package.build(self.out, repo=self.repo)
        self.assertFalse(self.out.exists())

    def test_symlinks_are_never_followed_or_exported(self):
        blob = git(self.repo, "hash-object", "-w", "--stdin", data=b"../../outside")
        git(self.repo, "update-index", "--add", "--cacheinfo", f"120000,{blob},study/link.py")
        git(self.repo, "commit", "--quiet", "-m", "Synthetic symlink")
        with self.assertRaisesRegex(ValueError, "nonregular"):
            package.build(self.out, repo=self.repo)
        self.assertFalse(self.out.exists())
