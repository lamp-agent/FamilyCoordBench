"""Exercise the optional Linux runner without Docker, weights, downloads or inference."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools import cpu_run as runner

IMAGE = "sha256:" + "b" * 64


class Runner(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "runs").mkdir()
        for name in runner.INPUTS:
            (self.root / name).mkdir(parents=True)
        self.folder = self.root / "runs/fresh data"
        self.image = self.root / "image.id"
        self.image.write_text(IMAGE + "\n", "ascii")
        self.args = [str(self.folder), "--image-id", str(self.image)]
        local = self.root / ".local"
        (local / "packages").mkdir(parents=True)
        for pin in runner.weights.catalog().values():
            f = local / pin["file"]
            f.parent.mkdir(exist_ok=True, parents=True)
            f.touch()
        self.enter(patch.object(runner, "ROOT", self.root))
        self.verify_weight = self.enter(patch.object(runner.weights, "ensure"))
        self.launch = self.enter(patch.object(runner.subprocess, "run"))

    def enter(self, ctx):
        obj = ctx.start()
        self.addCleanup(ctx.stop)
        return obj

    def fixture(self):
        self.folder.mkdir()
        (self.folder / "stack.json").write_text("{}", encoding="ascii")

    def commands(self):
        return [call.args[0] for call in self.launch.call_args_list]

    def test_preparation_has_no_answers_weights_or_general_project_mount(self):
        runner.main(["prepare", *self.args])
        record, measure = self.commands()
        self.assertIn("/out/stack.json", record)
        self.assertEqual(measure[-4:], ["prepare", *runner.MEASURE])
        self.assertIn("--read-only", measure)
        self.assertIn("--pull=never", measure)
        self.assertEqual(measure[measure.index("--network") + 1], "none")
        mounts = [part for part in measure if part.startswith("type=bind")]
        self.assertEqual(len(mounts), len(runner.INPUTS) + 1)
        self.assertEqual(sum("readonly" not in m for m in mounts), 1)
        self.assertEqual(
            [m.split("target=")[1].split(",")[0] for m in mounts],
            ["/bench/" + n for n in runner.INPUTS] + ["/out"],
        )
        self.verify_weight.assert_not_called()

    def test_only_requested_checkpoint_is_mounted_and_verified(self):
        self.fixture()
        runner.main(["run", *self.args, "--model", "qwen05"])
        stack, command = self.commands()
        self.assertIn("--verify", stack)
        self.assertIn("run", command)
        self.assertEqual(command[-3:], ["qwen05", "--transfer", "--follow-up"])
        files = [a for a in command if ".gguf" in a]
        self.assertEqual(len(files), 1)
        self.assertTrue(files[0].endswith("target=/bench/.local/model.gguf,readonly"))
        self.assertNotIn("packages", repr(command))
        self.verify_weight.assert_called_once_with(self.root / ".local", "qwen05")

    def test_complete_token_check_uses_read_only_inputs(self):
        self.fixture()
        runner.main(["tokens", *self.args, "--all-models"])
        checks = self.commands()[1:]
        self.assertEqual(len(checks), 10)
        self.assertEqual(set(runner.PANEL), set(runner.weights.catalog()))
        self.assertEqual(set(runner.PANEL), {c[c.index("--model") + 1] for c in checks})
        for c in checks:
            self.assertIn("--complete", c)
            self.assertTrue(
                all(v.endswith(",readonly") for v in c if v.startswith("type=bind"))
            )
        self.assertEqual(
            self.launch.call_args_list[0].kwargs.get("stdout"), subprocess.DEVNULL
        )

    def test_failure_stops_before_new_calls(self):
        self.fixture()
        self.launch.side_effect = subprocess.CalledProcessError(12, ["docker"])
        with patch("sys.stderr"), self.assertRaises(SystemExit) as stopped:
            runner.main(["run", *self.args, "--all-models"])
        self.assertEqual(stopped.exception.code, 1)
        self.launch.assert_called_once()
        self.verify_weight.assert_not_called()

    def test_wrong_image_workspace_and_reuse(self):
        self.fixture()
        with self.assertRaisesRegex(ValueError, "image ID"):
            runner._command("latest", self.folder)
        with patch("sys.stderr"):
            for command in (
                ["prepare", *self.args],
                ["prepare", str(self.root), *self.args[1:]],
                ["run", *self.args],
                ["run", *self.args, "--model", "smol360", "--all-models"],
            ):
                with self.assertRaises(SystemExit):
                    runner.main(command)
        self.launch.assert_not_called()

    def test_replay_needs_no_model(self):
        self.fixture()
        runner.main(["replay", *self.args])
        self.assertEqual(self.commands()[-1][-4:], ["replay", *runner.MEASURE])
        self.assertTrue(
            all(
                x.endswith(",readonly")
                for cmd in self.commands()
                for x in cmd
                if x.startswith("type=bind")
            )
        )
        self.verify_weight.assert_not_called()
