"""Administrative CLI errors can be copied into operator logs without pasted data."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from study import (
    handoff,
    holdout,
    holdout_review,
    holdout_world,
    language,
    rehearsal,
    review,
)


class StudyMessages(unittest.TestCase):
    def assert_hidden(self, module, arguments):
        log = StringIO()
        with (
            self.subTest(module=module.__name__),
            redirect_stdout(log),
            redirect_stderr(log),
        ):
            with self.assertRaises(SystemExit) as caught:
                module.main(list(map(str, arguments)))
            self.assertEqual(caught.exception.code, 2)
            self.assertTrue(log.getvalue().strip())
            self.assertNotIn("recipient-hidden", log.getvalue())
            self.assertNotIn("Traceback", log.getvalue())

    def test_parse_errors_omit_unknown_inputs(self):
        for module in (
            holdout,
            holdout_review,
            holdout_world,
            rehearsal,
            review,
            language,
            handoff,
        ):
            self.assert_hidden(module, ["recipient-hidden"])
        self.assert_hidden(
            holdout_world,
            [
                "plan",
                "x",
                "--out",
                "y",
                "--commit",
                "z",
                "--timeout",
                "recipient-hidden",
            ],
        )
        self.assert_hidden(language, ["prepare", "out", "--limit", "recipient-hidden"])

    def test_missing_inputs_and_malformed_private_files(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "recipient-hidden"
            target = Path(tmp) / "output"
            for content in (
                None,
                b'{"recipient-hidden":0,"recipient-hidden":0}',
                b"\xff",
            ):
                if content is not None:
                    source.write_bytes(content)
                for module, args in (
                    (holdout, ["audit", source, "--out", target]),
                    (holdout_review, ["start", source, target]),
                    (holdout_world, ["plan", source, "--commit", "x", "--out", target]),
                    (rehearsal, ["verify", source]),
                    (review, ["prepare", source, target]),
                    (language, ["score", source, source, source, target]),
                    (handoff, ["score", source, source, source, target]),
                ):
                    self.assert_hidden(module, args)
                self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
