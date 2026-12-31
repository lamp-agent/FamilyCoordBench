"""Practice from a source checkout. Never read a supplied private round."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from study import rehearsal
from tests.test_holdout_world import _Silent


class PracticeTest(unittest.TestCase):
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
