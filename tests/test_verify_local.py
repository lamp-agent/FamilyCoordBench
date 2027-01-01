"""Use temporary placeholders and fake verifier processes. No archive is opened."""
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import verify_local as local


class VerifyLocalTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "project with spaces"
        self.root.mkdir()
        self.output = self.root.parent / "status.json"
        for check in local.scopes()["all"]:
            for name in check.required:
                path = self.root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
        for obj, attr, value in ((local, "ROOT", self.root), (sys, "stdout", StringIO()),
                                 (sys, "stderr", StringIO())):
            editor = patch.object(obj, attr, value)
            editor.start()
            self.addCleanup(editor.stop)
        launch = patch.object(local.subprocess, "run", return_value=subprocess.CompletedProcess(
            [], 0, stdout=b"private fake answer", stderr=b"private fake error"))
        self.launch = launch.start()
        self.addCleanup(launch.stop)

    def test_default_uses_the_four_read_only_commands_from_script_root(self):
        self.assertEqual(local.main([]), 0)
        expected = [
            ["-m", "fcb.forks.audit", "--verify", "results/forks-design-audit.json"],
            ["-m", "fcb.forks", "verify", "results/forks"],
            ["-m", "fcb.forks", "verify", "results/forks-screen"],
            ["-m", "fcb.forks.handoff", "results/forks", "--verify", "results/forks-handoff.json"],
        ]
        self.assertEqual([c.args[0] for c in self.launch.call_args_list],
                         [[sys.executable, "-B", *args] for args in expected])
        for call in self.launch.call_args_list:
            self.assertEqual(call.kwargs["cwd"], self.root)
            self.assertFalse(call.kwargs["shell"])
            for key in ("stdin", "stdout", "stderr"):
                self.assertEqual(call.kwargs[key], subprocess.DEVNULL)
        self.assertFalse(self.output.exists())

    def test_handoff_only(self):
        self.assertEqual(local.main(["--scope", "handoff"]), 0)
        self.assertEqual(self.launch.call_args_list[0].args[0][2:],
                         ["-m", "fcb.sim.handoff", "verify", "results/handoff"])

    def test_studies_require_the_named_design(self):
        self.assertEqual(local.main(["--scope", "studies"]), 0)
        for study, call in zip(("matched", "history", "language", "horizon"),
                               self.launch.call_args_list[:4], strict=True):
            self.assertEqual(call.args[0][2:], ["-m", "familycoordbench.world", "verify",
                                                 "results/world-" + study, "--study", study])
        self.assertEqual(len(self.launch.call_args_list), 6)

    def test_talk_only(self):
        self.assertEqual(local.main(["--scope", "talk"]), 0)
        self.assertEqual(self.launch.call_args_list[0].args[0][2:], ["-m", "fcb.talk", "verify", "results/talk"])
        self.assertEqual(self.launch.call_args_list[1].args[0][2:],
                         ["-m", "fcb.talk.diagnose", "results/talk", "--verify", "results/talk-diagnostics.json"])

    def test_model_replay_includes_dynamic_branches_and_separate_pilot(self):
        self.assertEqual(local.main(["--scope", "models"]), 0)
        calls = [c.args[0][2:] for c in self.launch.call_args_list]
        self.assertEqual(len(calls), 13)
        self.assertIn(["-m", "familycoordbench.analysis.conflict", "verify", "results"], calls)
        self.assertIn(["-m", "familycoordbench.experiments.repeat", "verify",
                       "results/instruction-pilot", "results/instructions"], calls)
        for name in ("instructions", "intentions", "contacts", "forecast", "recovery", "crossed", "pipeline"):
            self.assertIn(["-m", "familycoordbench.experiments." + name, "verify", "results/" + name], calls)
        self.assertEqual(calls[-3], ["-m", "familycoordbench.analysis.tables", "--verify", "docs"])
        self.assertEqual(calls[-2], ["-m", "familycoordbench.analysis.models", "verify", "results"])
        self.assertEqual(calls[-1], ["-m", "familycoordbench.analysis.recovery_demo",
                                     "--handoff", "results/recovery-handoff.json",
                                     "--verify", "results/recovery.html"])
        self.assertTrue(all("run" not in cmd and "seal" not in cmd for cmd in calls))

    def test_portability_compares_two_full_runs_and_their_published_tables(self):
        self.assertEqual(local.main(["--scope", "portability"]), 0)
        self.assertEqual([c.args[0][2:] for c in self.launch.call_args_list], [
            ["-m", "familycoordbench.analysis.portability", "results", "results/linux-cpu",
             "--evidence", "results/cpu-comparison",
             "--verify", "results/cpu-comparison/comparison.json", "--tables", "docs"],
            ["-I", "-S", "tools/recount_cpu_calls.py", "results", "results/linux-cpu",
             "results/cpu-comparison/comparison.json"],
        ])

    def test_month_checks_ledger_independent_counts_and_view(self):
        self.assertEqual(local.main(["--scope", "month"]), 0)
        self.assertEqual([c.args[0][2:] for c in self.launch.call_args_list], [
            ["-m", "familycoordbench.experiments.carryover", "verify", "results/carryover"],
            ["tools/recount_carryover.py", "results/carryover"],
            ["-m", "familycoordbench.analysis.month_page", "--verify", "results/month.html"],
        ])

    def test_sim_only(self):
        self.assertEqual(local.main(["--scope", "sim"]), 0)
        self.assertEqual(self.launch.call_args_list[0].args[0][2:], ["-m", "fcb.sim", "verify", "results/sim14"])
        self.assertEqual(self.launch.call_args_list[1].args[0][2:],
                         ["-m", "fcb.sim.effects", "results/sim14", "--verify", "results/sim-effects.json"])

    def test_window_replays_and_recounts_the_same_episodes(self):
        self.assertEqual(local.main(["--scope", "window"]), 0)
        self.assertEqual([c.args[0][2:] for c in self.launch.call_args_list], [
            ["-m", "familycoordbench.experiments.review_window", "verify", "results/review-window"],
            ["-I", "-S", "tools/recount_review_window.py", "results/review-window"],
            ["-m", "familycoordbench.analysis.review_page", "--verify", "results/review-window.html"],
        ])

    def test_sensitivity_uses_the_scripted_cpu_pair(self):
        self.assertEqual(local.main(["--scope", "sensitivity"]), 0)
        self.assertEqual([c.args[0][2:] for c in self.launch.call_args_list], [
            ["-m", "familycoordbench.experiments.cpu_replies", "verify", "results/cpu-replies"],
            ["-I", "-S", "tools/recount_cpu_replies.py", "results/cpu-replies"],
            ["-m", "familycoordbench.analysis.reply_page", "--verify", "results/cpu-replies.html"],
        ])

    def test_all_includes_only_offline_verifiers(self):
        self.assertEqual(local.main(["--scope", "all", "--json", str(self.output)]), 0)
        status = json.loads(self.output.read_bytes())
        self.assertTrue(status["ok"])
        names = [row["name"] for row in status["checks"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(set(names), {
            "forks-design-audit", "forks", "forks-screen", "forks-handoff", "arena90",
            "arena-alternatives", "relay90", "relay-cold", "relay-cross", "stream90",
            "stream-qwen30", "stream-smol30", "dev90", "transfer90", "stress90", "model30",
            "menu30", "sim14", "sim-effects", "talk", "talk-diagnostics", "handoff", "timing",
            "cooperation", "member-voices", "recall",
            "world", "world-en", "interpretation",
            "world-matched", "world-history", "world-language", "world-horizon",
            "wording-sensitivity", "households-report",
            "joint", "joint-practice", "cohort-comparison", "model-inputs",
            "confirmation-plan", "second-contact-plan", "second-contact-recount", "second-contact-text",
            "second-contact-page", "contact-patterns", "contact-boundary-plan", "contact-boundary-text",
            "contact-boundary-page", "contact-heuristics", "contact-fees-plan", "contact-fees-text",
            "contact-fees-page",
            "visibility", "history-forecasts", "amendment-design", "review-design", "contingency", "withdrawal-demo", "shortcuts",
            "instructions", "instruction-repeat", "intentions", "recovery", "contacts", "forecast",
            "pipeline", "crossed", "reader-effects", "calendar-conflict",
            "study-tables", "model-report", "recovery-demo",
            "carryover", "carryover-recount", "carryover-calendar", "cpu-portability", "cpu-recount",
            "review-window", "review-recount", "review-page",
            "cpu-replies", "reply-recount", "reply-page",
        })
        for name, call in zip(names, self.launch.call_args_list, strict=True):
            args = call.args[0][2:]
            if name == "reply-recount":
                self.assertEqual(args, ["-I", "-S", "tools/recount_cpu_replies.py", "results/cpu-replies"])
            elif name == "review-recount":
                self.assertEqual(args, ["-I", "-S", "tools/recount_review_window.py", "results/review-window"])
            elif name == "carryover-recount":
                self.assertEqual(args, ["tools/recount_carryover.py", "results/carryover"])
            elif name == "cpu-recount":
                self.assertEqual(args, ["-I", "-S", "tools/recount_cpu_calls.py", "results",
                                        "results/linux-cpu", "results/cpu-comparison/comparison.json"])
            elif name == "second-contact-recount":
                self.assertEqual(args, ["tools/recount_second_contact.py", "--verify",
                                        "results/second-contact/plan.json"])
            elif name == "second-contact-text":
                self.assertEqual(args, ["-I", "-S", "tools/read_contact_menus.py",
                                        "results/second-contact/menus.jsonl.gz"])
            elif name == "contact-fees-text":
                self.assertEqual(args, ["-I", "-S", "tools/check_contact_fees.py",
                                        "results/second-contact/menus.jsonl.gz", "results/contact-fees"])
            elif name == "contact-boundary-text":
                self.assertEqual(args, ["-I", "-S", "tools/check_contact_boundary.py",
                                        "results/second-contact/menus.jsonl.gz", "results/contact-boundary"])
            elif name == "relay-cold":
                self.assertEqual(args, ["-c", "from fcb.relay.coldcheck import verify\n"
                                       "verify('results/relay-cold.json', 'results/relay90/evidence')"])
            else:
                self.assertEqual(args[0], "-m")
                self.assertTrue({"verify", "--verify", "verify-plan"}.intersection(args))
                self.assertNotIn("--out", args)

    def test_missing_input_is_a_failure_and_later_checks_still_run(self):
        (self.root / "results/forks-screen/manifest.json").unlink()
        self.assertEqual(local.main(["--json", str(self.output)]), 1)
        status = json.loads(self.output.read_bytes())
        self.assertFalse(status["ok"])
        self.assertEqual([r["status"] for r in status["checks"]],
                         ["passed", "passed", "missing", "passed"])
        self.assertEqual(self.launch.call_count, 3)
        self.assertIn("MISSING", sys.stdout.getvalue())

    def test_failures_are_retained_without_commands_paths_or_child_text(self):
        success = self.launch.return_value
        self.launch.side_effect = [success, subprocess.CompletedProcess(
            [], 7, stdout=b"private text", stderr=b"private error"),
            OSError("private launch error"), success]
        self.assertEqual(local.main(["--scope", "forks", "--json", str(self.output)]), 1)
        text = self.output.read_text(encoding="utf-8")
        payload = json.loads(text)
        self.assertFalse(payload["ok"])
        self.assertEqual([r["exit_code"] for r in payload["checks"]], [0, 7, None, 0])
        self.assertEqual([r["status"] for r in payload["checks"]],
                         ["passed", "failed", "failed", "passed"])
        for row in payload["checks"]:
            self.assertEqual(set(row), {"name", "status", "exit_code", "elapsed_seconds"})
            self.assertGreaterEqual(row["elapsed_seconds"], 0)
        for marker in ("private", self.root.name, "results/", "fcb.forks", "python.exe"):
            self.assertNotIn(marker, text)
        self.assertIn("FAILED", sys.stdout.getvalue())

    def test_json_refuses_overwrite_before_launch(self):
        self.output.write_text("existing", encoding="utf-8")
        with self.assertRaises(SystemExit) as error:
            local.main(["--json", str(self.output)])
        self.assertEqual(error.exception.code, 2)
        self.assertEqual(self.output.read_text(encoding="utf-8"), "existing")
        self.launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
