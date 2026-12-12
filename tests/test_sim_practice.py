"""Family 802 with synthetic score tables. No archive or weights required."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from fcb.sim import engine, people, policies, practice, suite


def _table(words=False, yes=True):
    return {people.key(802, i, tired, order): (2.0, 0.0) if yes == (words or order == "ab") else (0.0, 2.0)
            for i in range(7) for tired in (False, True) for order in ("ab", "ba")}


class PracticeTest(unittest.TestCase):
    def setUp(self):
        self.scores = {name: _table(name.endswith(".words")) for name in suite.TABLES}
        self.mode = practice.DEFAULT_MODE

    def test_unchanged_adaptive_replays(self):
        for branch, choice in (("steady", "steady"), ("shock", "ask")):
            expected = engine.simulate(802, branch, self.mode, "adaptive",
                                       policies.Assistant("adaptive").choose, self.scores)
            actual = practice.replay(self.mode, choice, self.scores)
            self.assertEqual(expected, actual)
            self.assertEqual(len(actual["days"]), 14)
        with self.assertRaises(ValueError):
            practice.replay(self.mode, "unknown", self.scores)

    def test_ask_consequences_and_mandatory_rest(self):
        for mode in (self.mode, "smol17.words"):
            self.assertEqual(practice._before_limits(mode, self.scores), [True, True])
            steps = practice._window(practice.replay(mode, "ask", self.scores))
            today, next_day, last = steps
            self.assertTrue(today["asked"] and today["reply"])
            self.assertEqual(today["charged"], 0)
            self.assertTrue(next_day["tired"])
            self.assertFalse(next_day["busy"])
            self.assertEqual(next_day["pressure"], 3)
            self.assertTrue(next_day["asked"])
            self.assertFalse(next_day["reply"])
            self.assertEqual(next_day["result"], "service")
            self.assertEqual(next_day["charged"], 0)
            self.assertFalse(last["asked"])
            self.assertEqual((last["charged"], last["remaining"]), (8, 24))
        self.scores["smol17"] = _table(yes=False)
        declined, after, _ = practice._window(practice.replay(self.mode, "ask", self.scores))
        self.assertFalse(declined["reply"])
        self.assertEqual((declined["result"], declined["charged"]), ("service", 11))
        self.assertEqual(after["pressure"], 1)
        self.assertFalse(after["tired"])

    def test_direct_payment_and_invalid_submission(self):
        paid = practice.replay(self.mode, "paid", self.scores)
        stale = practice.replay(self.mode, "stale", self.scores)
        self.assertEqual(paid["days"][0], stale["days"][0])
        today, tomorrow, last = practice._window(paid)
        self.assertFalse(today["asked"])
        self.assertEqual((today["charged"], today["remaining"]), (11, 21))
        self.assertEqual(tomorrow["pressure"], 0)
        self.assertTrue(tomorrow["reply"])
        self.assertEqual((last["charged"], last["remaining"]), (0, 21))
        blocked = practice._window(stale)[0]
        self.assertTrue(blocked["invalid"])
        self.assertIsNone(blocked["result"])
        self.assertEqual(blocked["who"], blocked["prior"])
        self.assertIn("主办人没有同意", blocked["errors"])
        self.assertFalse(stale["totals"]["clean"])

    def test_check_archive_before_loading(self):
        with patch.object(suite, "check", side_effect=ValueError("hash mismatch")), \
                patch.object(suite, "load") as loader:
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                practice.render("dummy")
            loader.assert_not_called()
        with patch.object(suite, "check", return_value=suite.plan(False, None)), \
                patch.object(suite, "load") as loader:
            with self.assertRaisesRegex(ValueError, "four archived"):
                practice.render("dummy")
            loader.assert_not_called()

    def test_offline_page_and_cli(self):
        attack = '</script><img onerror="alert(1)">&'
        design = suite.plan(True, None)
        design["protocol"] = attack
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "archive"
            output = Path(temp) / "new" / "practice.html"

            def fake_load(folder, model, *, words=False):
                key = model + (".words" if words else "")
                self.assertEqual(folder, root / "models" / key)
                return self.scores[key], {}

            args = ["practice", str(root), "--out", str(output)]
            with patch.object(suite, "check", return_value=design) as check, \
                    patch.object(suite, "load", side_effect=fake_load) as loader, \
                    patch("sys.argv", args), patch("builtins.print"):
                practice.main()
            check.assert_called_once_with(root)
            self.assertEqual(loader.call_count, 4)
            page = output.read_text(encoding="utf8")
        self.assertNotIn("<img", page)
        self.assertNotIn("innerHTML", page)
        self.assertNotIn("fetch(", page)
        self.assertNotIn("obs_hashes", page)
        self.assertIn('id="outcome" hidden', page)
        for key in ("mode", "ask", "paid", "stale", "chosen", "steady", "retry"):
            self.assertIn(f'id="{key}"', page)
        self.assertIn("default-src 'none'", page)
        script, = re.findall(r"<script>(.*?)</script>", page, re.S)
        digest = b64encode(sha256(script.encode()).digest()).decode("ascii")
        self.assertIn(f"script-src 'sha256-{digest}'", page)
        packet = json.loads(page.split('id="data">')[1].split("</script>", 1)[0])
        self.assertEqual(packet["protocol"], attack)
        self.assertEqual(packet["default"], "smol17.hybrid")
        self.assertEqual(len(packet["modes"]), 9)
        for m in packet["modes"]:
            self.assertEqual(set(m["paths"]), set(practice.CHOICES))
            self.assertTrue(all([d["day"] for d in route] == [2, 3, 4] for route in m["paths"].values()))


if __name__ == "__main__":
    unittest.main()
