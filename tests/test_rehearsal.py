"""Practice from a source checkout. Never read a supplied private round."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from study import rehearsal
from tests.test_holdout_world import _Silent


class PracticeTest(unittest.TestCase):
    def test_same_score_and_action_count_do_not_identify_the_end_policy(self):
        class WaitUntilClose(_Silent):
            def act(self, observation):
                return {"op": "wait", "minutes": 29}

        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "practice"
            with patch.object(rehearsal.world, "Worker", WaitUntilClose):
                with self.assertRaisesRegex(ValueError, "immediate end"):
                    rehearsal.rehearse(root, contrasts=True)
            self.assertFalse((root / "practice.json").exists())
            self.assertFalse((root / "contrasts.json").exists())
            # Even a matching report digest and the expected aggregate scores
            # are insufficient evidence for the published rehearsal policy.
            report = rehearsal.holdout._read(root / "days" / "report.json")
            self.assertEqual(report["overall"]["actions"], 54)
            choices = rehearsal.holdout.score(root / "round", root / "returned", report["commitment"])
            rehearsal.store(root / "practice.json", rehearsal._summary(choices, report))
            with patch.object(rehearsal.world, "Worker", side_effect=AssertionError):
                with self.assertRaisesRegex(ValueError, "immediate end"):
                    rehearsal.rehearse(root, verify=True)

    def test_optional_contrasts_are_checked_even_without_the_flag_on_replay(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "practice"
            with patch.object(rehearsal.world, "Worker", _Silent):
                summary = rehearsal.rehearse(root, contrasts=True)
            self.assertIn("contrasts_sha256", summary)
            with patch.object(rehearsal.world, "Worker", side_effect=AssertionError):
                self.assertEqual(summary, rehearsal.rehearse(root, verify=True, contrasts=True))
                path = root / "contrasts.json"
                path.write_bytes(b"{}")
                with self.assertRaises(ValueError):
                    rehearsal.rehearse(root, verify=True)
                path.unlink()
                with self.assertRaises(OSError):
                    rehearsal.rehearse(root, verify=True)
                with self.assertRaises(OSError):
                    rehearsal.rehearse(root, verify=True, contrasts=True)

    def test_public_practice_and_no_worker_on_replay(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "public practice"
            with patch.object(rehearsal.world, "Worker", _Silent):
                summary = rehearsal.rehearse(root)
            self.assertEqual(summary["counts"]["episodes"], 54)
            self.assertEqual(summary["counts"]["correct"], 2)
            self.assertEqual(summary["mode"], "rehearsal")
            with self.assertRaises(FileExistsError):
                rehearsal.rehearse(root)
            with patch.object(rehearsal.world, "Worker", side_effect=AssertionError):
                self.assertEqual(summary, rehearsal.rehearse(root, verify=True))
                path = root / "returned" / "A.json"
                path.write_bytes(path.read_bytes().replace(b'"selection": 0', b'"selection": 1'))
                with self.assertRaises(ValueError):
                    rehearsal.rehearse(root, verify=True)
            (root / "round" / "admin" / "vault.json").write_bytes(b'{"source":{}}')
            with self.assertRaisesRegex(ValueError, "two public"):
                rehearsal.rehearse(root, verify=True)
