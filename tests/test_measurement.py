"""Exercise the new-run path using small stand-ins and the archived designs."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from familycoordbench.experiments import measurement as batch
from familycoordbench.records import store


class MeasurementTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "comparison with spaces"
        self.models = ("qwen05", "smol17")

    def test_new_design_rebuilds_without_reading_logs_or_loading_weights(self):
        with patch.object(batch.instructions, "open_runtime", side_effect=AssertionError), \
                patch.object(batch.repeat, "verify_pilot", side_effect=AssertionError):
            frozen = batch.prepare(self.root)
            reference = Path(__file__).resolve().parents[1] / "results"
            for study in batch.STUDIES:
                self.assertEqual((self.root / study / "plan.json").read_bytes(),
                                 (reference / study / "plan.json").read_bytes())
            self.assertEqual(len(frozen), 6)
            with self.assertRaises(FileExistsError):
                batch.prepare(self.root)
            (self.root / "instructions/plan.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "plan"):
                batch.design(self.root)

    def test_transfer_explicit_and_checks_every_displayed_menu(self):
        frozen = batch.prepare(self.root, transfer=True)
        self.assertEqual(set(frozen) - set(batch.design(self.root)), {"forecast", "crossed"})
        reference = Path(__file__).resolve().parents[1] / "results"
        for relative in ("forecast/menus.jsonl", "forecast/plan.json", "crossed/plan.json"):
            self.assertEqual((self.root / relative).read_bytes(), (reference / relative).read_bytes())
        menu = self.root / "forecast/menus.jsonl"
        menu.write_bytes(menu.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, "menus"):
            batch.design(self.root, transfer=True)

    def test_optional_month_is_a_replay_of_existing_replies(self):
        extended = batch.prepare(self.root, follow_up=True)
        self.assertEqual(set(extended) - set(batch.design(self.root)), {"carryover"})
        path = self.root / "carryover/plan.json"
        original = Path(__file__).resolve().parents[1] / "results/carryover/plan.json"
        self.assertEqual(path.read_bytes(), original.read_bytes())
        self.assertEqual(batch._options(self.root, "carryover"), {"sources": self.root})
        self.assertNotIn("carryover", batch.LIVE)
        self.assertEqual(list(batch._studies(True, True))[-3:], ["forecast", "crossed", "carryover"])
        self.assertNotIn("carryover", batch.STUDIES)
        path.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "plan"):
            batch.design(self.root, follow_up=True)

    def test_checkpoint_specific_schedule_and_no_implicit_run(self):
        choices = {name: Mock() for name in batch.STUDIES}
        for name, study in choices.items():
            study.plan.return_value = {"models": self.models if name in batch.LIVE[:2] else self.models[:1]}
        with patch.dict(batch.STUDIES, choices, clear=True), patch.object(batch, "design"):
            with self.assertRaises(ValueError):
                batch.collect(self.root, "unlisted")
            batch.collect(self.root, "smol17")
            for name, study in choices.items():
                self.assertEqual(study.collect.call_count, int(name in batch.LIVE[:2]))
            (self.root / "instructions").mkdir(parents=True)
            store(self.root / "instructions/manifest.json", {})
            batch.collect(self.root, "qwen05")
            choices["instructions"].finalize.assert_called_once_with(self.root / "instructions", verify=True)
            choices["instructions"].collect.assert_called_once_with(self.root / "instructions", "smol17")
            choices["pipeline"].collect.assert_not_called()
            for name in batch.LIVE[1:]:
                choices[name].collect.assert_called_with(self.root / name, "qwen05")

    def test_cli_reports_existing_skipped_plans_without_changing_scope(self):
        def invoke(command, *options):
            out, err = StringIO(), StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                batch.main([command, str(self.root), *options])
            return out.getvalue(), err.getvalue()

        with (patch.object(batch, "design", return_value={"core": 1}) as design,
              patch.object(batch, "finish") as finish, patch.object(batch, "collect") as collect):
            self.assertEqual(invoke("verify"), ("{'core': 1}\n", ""))
            for name in ("forecast", "crossed", "carryover"):
                (self.root / name).mkdir(parents=True)
                store(self.root / name / "plan.json", {})
            out, notice = invoke("verify")
            self.assertEqual(out, "{'core': 1}\n")
            self.assertIn("forecast, crossed (--transfer)", notice)
            self.assertIn("carryover (--follow-up)", notice)
            design.assert_called_with(self.root, pilot=False, transfer=False, follow_up=False)
            self.assertEqual(invoke("seal", "--transfer")[1].strip(),
                             "Skipping existing plans carryover (--follow-up)")
            finish.assert_called_with(self.root, verify=False, transfer=True, follow_up=False)
            self.assertEqual(invoke("replay", "--follow-up")[1].strip(),
                             "Skipping existing plans forecast, crossed (--transfer)")
            finish.assert_called_with(self.root, verify=True, transfer=False, follow_up=True)
            self.assertEqual(invoke("replay", "--transfer", "--follow-up")[1], "")
            self.assertEqual(invoke("run", "qwen05")[1].strip(),
                             "Skipping existing plans forecast (--transfer)")
            collect.assert_called_with(self.root, "qwen05", transfer=False, follow_up=False)
            self.assertEqual(invoke("run", "qwen05", "--transfer")[1], "")
            self.assertEqual(invoke("run", "smol17")[1], "")

    def test_derived_outputs_stay_separate_and_incomplete_seal_can_resume(self):
        directory = self.root / "pipeline"
        directory.mkdir(parents=True)
        store(directory / "plan.json", {})
        module = Mock()

        def build(work, *, verify, sources):
            self.assertEqual(sources, self.root)
            if not verify:
                self.assertNotEqual(work, directory)
                store(work / "results.json", {"completed": 1})
                store(work / "manifest.json", {})
            else:
                self.assertEqual(work, directory)
                self.assertTrue((work / "manifest.json").is_file())

        module.finalize.side_effect = build
        with patch.dict(batch.STUDIES, pipeline=module):
            store(directory / "results.json", {"completed": 1})
            batch._seal_one(self.root, "pipeline")
            batch._seal_one(self.root, "pipeline")
            self.assertEqual(module.finalize.call_count, 3)

    def test_conflicting_partials_are_preserved_and_never_sealed(self):
        directory = self.root / "instructions"
        model = directory / self.models[0]
        model.mkdir(parents=True)
        store(directory / "plan.json", {})
        store(directory / "results.json", {"keep": 1})
        (model / "responses.jsonl").write_bytes(b"frozen record")
        store(model / "metadata.json", {})
        module = Mock()
        module.plan.return_value = {"models": self.models[:1]}

        def build(work, *, verify):
            self.assertFalse(verify)
            self.assertEqual((work / self.models[0] / "responses.jsonl").read_bytes(), b"frozen record")
            store(work / "results.json", {"keep": 0})
            store(work / "manifest.json", {})

        module.finalize.side_effect = build
        with patch.dict(batch.STUDIES, instructions=module), self.assertRaisesRegex(ValueError, "results"):
            batch._seal_one(self.root, "instructions")
        self.assertFalse((directory / "manifest.json").exists())
        self.assertIn(b'"keep": 1', (directory / "results.json").read_bytes())
