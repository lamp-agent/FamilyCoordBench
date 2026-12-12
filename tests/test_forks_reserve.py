"""The public test suite only uses fixed demonstration bytes in temporary folders."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fcb.forks.reserve import curate, receipt, _menus
from fcb.forks.unseen import generate_pool


class TestCurator(unittest.TestCase):
    def test_physical_menu_ignores_local_ids_and_order(self):
        case = generate_pool(b"A"*32)[0]
        old = _menus([case])
        for a in ("base", "changed"):
            menu = case[a]["board"]["jobs"][0]["options"]
            menu[0]["id"] = "local"
            menu.reverse()
        self.assertEqual(old, _menus([case]))
        with self.assertRaises(ValueError):
            receipt([case]*48)

    def test_controls_and_storage(self):
        with TemporaryDirectory() as root:
            dest = Path(root)/"study-private"/"sample"
            out = Path(root)/"summary.json"
            with self.assertRaises(ValueError):
                curate(Path(root)/"results", out, create=True)
            with self.assertRaises(ValueError):
                curate(dest, dest/"leak", create=True)
            with patch("fcb.forks.reserve.secrets.token_bytes", return_value=b"X"*32):
                summary = curate(dest, out, create=True)
            self.assertEqual(summary["audit"]["disjoint_first_actions"], 40)
            self.assertEqual(summary["audit"]["identical_all_answer_states"], 8)
            self.assertEqual(summary["audit"]["last_line_changes"], 0)
            self.assertNotIn("58"*32, out.read_text())
            for field in ("sampling_entropy", "notices", "replies", "seed", "members", "subject"):
                self.assertNotIn(field, out.read_text())
            with self.assertRaises(FileExistsError):
                curate(dest, out, create=True)
            with self.assertRaises(FileExistsError):
                curate(dest, out.with_name("next.json"), create=True)
            with patch("fcb.forks.reserve.receipt", return_value=summary):
                self.assertEqual(curate(dest, out), summary)
                out.write_bytes(b"{}")
                with self.assertRaisesRegex(ValueError, "public receipt"):
                    curate(dest, out)
            (dest/"worlds.json").write_bytes(b"[]")
            with self.assertRaisesRegex(ValueError, "private pool"):
                curate(dest, out)
