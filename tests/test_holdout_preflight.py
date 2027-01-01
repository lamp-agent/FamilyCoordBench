"""Synthetic draft checks only. No participant, assistant or frozen directory."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.records import digest, json_bytes
from study import holdout
from study import holdout_preflight as checks
from study import holdout_world as world


class DraftChecks(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "hidden-draft.json"

    def invoke(self, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                status = checks.main([str(self.path), *args])
            except SystemExit as exit_code:
                status = exit_code.code
        self.assertNotIn(self.path.name, out.getvalue() + err.getvalue())
        return status, out.getvalue(), err.getvalue()

    def test_rehearsal_is_read_only_and_aggregate_only(self):
        original = json_bytes(holdout.rehearsal())
        self.path.write_bytes(original)
        with (
            patch.object(holdout, "freeze") as freeze,
            patch.object(world, "Worker") as worker,
        ):
            status, output, errors = self.invoke(
                "--language", "en", "--expect-mode", "rehearsal"
            )
        worker.assert_not_called()
        freeze.assert_not_called()
        self.assertEqual((status, errors), (0, ""))
        self.assertEqual(
            json.loads(output),
            {
                "protocol": "fcb-holdout-preflight/1",
                "mode": "rehearsal",
                "language": "en",
                "groups": 2,
                "overlap_groups": 0,
                "choice_compatible": True,
                "invalid_options": 0,
                "expected_episodes": 54,
                "checked_episodes": 54,
                "failed_episodes": 0,
                "oversize_episodes": 0,
                "world_compatible": True,
            },
        )
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_all_positions_are_probed_and_a_problem_with_the_last_is_visible(self):
        src = holdout.rehearsal()
        self.path.write_bytes(json_bytes(src))
        status, output, errors = self.invoke("--withdrawals", "all")
        self.assertEqual((status, errors), (0, ""))
        info = json.loads(output)
        self.assertEqual(info["world"], world.POSITIONS_PROTOCOL)
        self.assertEqual(info["withdrawals"], "all")
        self.assertEqual(info["protocol"], "fcb-holdout-preflight/2")
        self.assertEqual((info["checked_episodes"], info["expected_episodes"]), (66, 66))
        self.assertTrue(info["world_compatible"])
        probe = world._probe

        def exclude_last(trial, language):
            if trial.day.withdrawn == trial.day.candidates[2]:
                raise ValueError("unusable case")
            return probe(trial, language)

        with patch.object(world, "_probe", side_effect=exclude_last):
            status, output, errors = self.invoke("--withdrawals", "all")
        failed = json.loads(output)
        self.assertEqual((status, errors), (1, ""))
        self.assertFalse(failed["world_compatible"])
        self.assertEqual(failed["failed_episodes"], 6)
        self.assertEqual(failed["checked_episodes"], 66)
        with self.assertRaises(ValueError):
            checks.preflight(src, withdrawals="unknown")

    def test_private_protocol_screens_published_rehearsal(self):
        source = holdout.rehearsal()
        source["protocol"] = holdout.PROTOCOL
        self.path.write_bytes(json_bytes(source))
        status, output, errors = self.invoke("--expect-mode", "private")
        report = json.loads(output)
        self.assertEqual((status, errors), (1, ""))
        self.assertEqual((report["mode"], report["overlap_groups"]), ("private", 2))
        self.assertFalse(report["choice_compatible"])
        self.assertFalse(report["world_compatible"])
        self.assertEqual(report["checked_episodes"], 0)
        self.assertNotIn("crew-internal", output)

    def test_distinct_synthetic_batch_retains_private_protocol(self):
        group = {
            "id": digest("draft"),
            "seed": 94560,
            "service": "visit",
            "mechanism": digest("rule"),
            "task": digest("brief"),
            "members": [digest(["member", i]) for i in range(4)],
            "choices": [digest(["choice", i]) for i in range(3)],
            "variants": [
                {"detail": digest(["instruction", i]), "correct": i} for i in range(3)
            ],
        }
        report = checks.preflight(
            {"protocol": holdout.PROTOCOL, "groups": [group]}, expect_mode="private"
        )
        self.assertEqual((report["mode"], report["checked_episodes"]), ("private", 27))
        self.assertTrue(report["world_compatible"])

    def test_booking_boundary_leaves_choice_protocol_intact(self):
        source = holdout.rehearsal()
        source["groups"] = source["groups"][:1]
        choices = source["groups"][0]["choices"]
        choices[0] = "新" * 200
        self.assertTrue(checks.preflight(source)["world_compatible"])
        choices[0] += "新"
        holdout._bundle(source, "1" * 64)  # Still usable for the original three forms.
        self.path.write_bytes(json_bytes(source))
        status, output, errors = self.invoke()
        self.assertEqual((status, errors), (1, ""))
        report = json.loads(output)
        self.assertTrue(report["choice_compatible"])
        self.assertFalse(report["world_compatible"])
        self.assertEqual(
            (report["invalid_options"], report["checked_episodes"]), (1, 0)
        )
        self.assertNotIn(choices[0], output)

    def test_observation_budget_covers_review_and_counts_failed_episodes_once(self):
        source = holdout.rehearsal()
        source["groups"] = source["groups"][:1]
        source["groups"][0]["variants"][1]["detail"] = "長" * 88_000
        report = checks.preflight(source)
        self.assertTrue(report["choice_compatible"])
        self.assertFalse(report["world_compatible"])
        # Seven openings, a standby disclosure and a revision from another item.
        self.assertEqual(report["checked_episodes"], 27)
        self.assertEqual(
            (report["failed_episodes"], report["oversize_episodes"]), (9, 9)
        )

    def test_errors_hide_values_and_paths(self):
        for content, args in (
            (None, ()),
            (b'{"hidden-value":1,"hidden-value":2}', ()),
            (json_bytes(holdout.rehearsal()), ("--expect-mode", "private")),
            (json_bytes(holdout.rehearsal()), ("--language", "hidden-value")),
        ):
            if content is not None:
                self.path.write_bytes(content)
            status, output, errors = self.invoke(*args)
            self.assertEqual((status, output), (2, ""))
            self.assertNotIn("hidden-value", errors)
            self.assertNotIn("Traceback", errors)


if __name__ == "__main__":
    unittest.main()
