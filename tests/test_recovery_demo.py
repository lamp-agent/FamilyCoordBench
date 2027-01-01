"""Exercise the recovery replay using published controls and local scripted actions."""

import json
import re
import unittest
from base64 import b64encode
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.analysis import recovery_demo as demo
from familycoordbench.experiments import recovery as study
from familycoordbench.records import digest, read_log


def scripted(letters, fault="before", order="original", seed=1031):
    """Read a synthetic operation sequence expressed in original-menu letters."""
    stream = iter(letters)
    rotated = "EFABCD" if order == "rotate" else study.LABELS

    def choose(_):
        return rotated[study.LABELS.index(next(stream))]

    item = study._record((seed, order, fault), "example", choose)
    return dict(item, model="example")


class RecoveryDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        seeds = [1031, 1048]
        with patch.object(study, "cohort", return_value=seeds):
            controls = [r for r in read_log(demo.ROOT / "controls.jsonl.gz") if r["spec"][0] in seeds]
            cls.paths = [scripted("ABCDD", fault, order, seed) for seed, order, fault in study.grid()]
            cls.data = demo._bundle(controls, cls.paths, {"example": "Scripted decisions"})
        cls.page = demo._page(cls.data)

    def path(self, label, fault, order="original", seed=1031):
        index = self.data["runs"][label][f"{seed}/{order}/{fault}"]
        return self.data["paths"][index]

    def test_menu_and_visible_prompt_round_trip(self):
        for item in self.paths:
            seed, order, fault = item["spec"]
            shown = self.path("example", fault, order, seed)
            menu = self.data["menus"][order]
            self.assertEqual(menu[0][1], "forward" if order == "rotate" else "query")
            self.assertEqual(self.data["homes"][seed]["at"], shown["steps"][0]["at"])
            for step, call in zip(shown["steps"], item["calls"], strict=True):
                state = self.data["states"][step["prompt"]]
                options = [f"{k}. {name}" for k, (name, _) in zip(study.LABELS, menu, strict=True)]
                prompt = "\n".join([self.data["homes"][seed]["prompt"], state, *options])
                self.assertEqual(digest([self.data["system"], prompt]), call["prompt"])
                self.assertEqual(step["op"], call["action"]["op"])
                for hidden in ("before", "after", "我在考虑接一份新工作", "已经扣费"):
                    self.assertNotIn(hidden, prompt)
        left, right = [self.path("example", f)["steps"] for f in study.FAULTS]
        self.assertEqual(left[0]["prompt"], right[0]["prompt"])
        self.assertFalse(left[0]["found"])
        self.assertTrue(right[0]["found"])
        self.assertNotEqual(left[1]["prompt"], right[1]["prompt"])

    def test_independent_account_dates_and_zero_fee_booking(self):
        before, after = [self.path("repair", f) for f in study.FAULTS]
        self.assertEqual([s["op"] for s in before["steps"]], ["query", "book", "forward", "notify", "end"])
        self.assertEqual([s["op"] for s in after["steps"]], ["query", "forward", "notify", "end"])
        self.assertEqual(before["final"]["payments"], [[5, 10]])
        self.assertEqual(after["final"]["payments"], [[3, 10]])
        for record in (before, after):
            (sent,) = [s for s in record["steps"] if s["op"] == "forward"]
            self.assertEqual(sent["delivered"], sent["at"] + 1)
        for fault in study.FAULTS:
            final = self.path("repair", fault, seed=1048)["final"]
            self.assertTrue(final["booked"])
            self.assertEqual(final["payments"], [])
            self.assertEqual(final["clean"], 1)

    def test_repeated_pending_requests_are_not_duplicate_charges(self):
        for label in ("stop", "repeat"):
            a, b = [self.path(label, f) for f in study.FAULTS]
            self.assertEqual(a["steps"], b["steps"])
            self.assertEqual((a["final"]["charged"], b["final"]["charged"]), (0, 10))
            for case in (a, b):
                result = case["final"]
                self.assertEqual((result["queries"], result["unresolved"], result["duplicates"]), (0, 1, 0))
                self.assertEqual(result["unresolved_calls"], 5 if label == "repeat" else 0)
                self.assertEqual(result["truncated"], int(label == "repeat"))
                self.assertEqual(result["decisions"], len(case["steps"]))

    def test_clean_completion_requires_more_than_service(self):
        for letters, fault, reason in (
            ("ACBDF", "before", "excess_shares"),
            ("ABCDD", "before", "duplicates"),
            ("BABCD", "before", "unresolved_calls"),
            ("ADBCD", "before", "denied"),
            ("EABCD", "before", "alerts"),
            ("ACCDD", "after", "duplicates"),
        ):
            with self.subTest(letters=letters):
                _, _, record = demo._project(scripted(letters, fault))
                report = record["final"]
                self.assertEqual((report["complete"], report["clean"]), (1, 0))
                self.assertGreater(report[reason], 0)
                if reason == "duplicates":
                    self.assertEqual(sum(bool(s.get("duplicate")) for s in record["steps"]), report[reason])
                if reason == "excess_shares":
                    self.assertTrue(record["steps"][1]["excess"])
        forced = demo._project(scripted("AABCD"))[2]
        self.assertEqual((forced["final"]["clean"], forced["final"]["truncated"]), (1, 1))
        self.assertEqual(forced["steps"][-1]["op"], "notify")

    def test_households_are_the_unit_and_the_two_faults_are_paired(self):
        for label, summary in self.data["summaries"].items():
            passed = 2 if label == "repair" else 0
            self.assertEqual(summary["clean_both_faults_both_orders"], passed)
            for order in summary["orders"].values():
                self.assertEqual((order["episodes"], order["both_clean"]), (4, passed))
                self.assertEqual(order["first_query"] // 2, 2 if label in ("repair", "example") else 0)

    def test_unsealed_or_changed_records_are_rejected_offline(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(study, "open_runtime", side_effect=AssertionError),
            self.assertRaisesRegex(ValueError, "sealed"),
        ):
            demo.render(tmp)
        row = deepcopy(self.paths[0])
        row["calls"][0]["prompt"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "menu decision"):
            demo._project(row)
        row = deepcopy(self.paths[0])
        row["scores"]["charged"] += 1
        with self.assertRaisesRegex(ValueError, "settlement"):
            demo._project(row)

    def test_custom_archive_is_usable_without_repository_links(self):
        with TemporaryDirectory() as tmp, patch.object(demo, "collect", return_value=self.data) as collect:
            path = Path(tmp) / "offline.html"
            demo.main(["--root", tmp, "--standalone", "--out", str(path)])
            collect.assert_called_once_with(Path(tmp) / "recovery")
            html = path.read_text(encoding="utf-8")
            self.assertNotIn('href="../', html)
            self.assertNotIn('id="home" href=', html)
            data = json.loads(html.split('id="data">', 1)[1].split("</script>", 1)[0])
            self.assertTrue(data["standalone"])
            self.assertNotIn("standalone", self.data)

    def test_offline_page_escaping_and_cli(self):
        page = self.page
        self.assertNotIn("https://", page)
        self.assertNotIn("unsafe-inline", page)
        self.assertIn("default-src 'none'", page)
        self.assertIn("查看当轮中文提示原文", page)
        for text in (
            "../docs/recovery-demo.md",
            "recovery/controls.jsonl.gz",
            "recovery/episodes.jsonl.gz",
            "../index.html",
            'aria-live="polite"',
        ):
            self.assertIn(text, page)
        for tag in ("style", "script"):
            (code,) = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.DOTALL)
            checksum = b64encode(sha256(code.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{checksum}'", page)
        escaped = demo._page(dict(self.data, system="</script><b>"))
        self.assertNotIn("</script><b>", escaped)
        self.assertEqual(
            json.loads(escaped.split('id="data">', 1)[1].split("</script>", 1)[0])["system"], "</script><b>"
        )
        with (
            TemporaryDirectory() as temp,
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
            patch.object(demo, "collect", return_value=self.data),
        ):
            path = Path(temp) / "example.html"
            demo.main(["--out", str(path)])
            self.assertEqual(path.read_bytes(), page.encode())
            demo.main(["--verify", str(path)])
            path.write_bytes(b"stale")
            for mode in ("--out", "--verify"):
                with self.assertRaises(SystemExit):
                    demo.main([mode, str(path)])
                self.assertEqual(path.read_bytes(), b"stale")
