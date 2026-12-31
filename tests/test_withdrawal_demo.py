"""The withdrawal walkthrough must reveal exactly the recorded public events in order."""
from base64 import b64encode
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from itertools import islice
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from familycoordbench.analysis import withdrawal_demo as demo
from familycoordbench.records import digest, read_log


class WithdrawalDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = demo.render()
        cls.data = json.loads(cls.page.split('id="data">', 1)[1].split("</script>", 1)[0])
        cls.sample = cls.data["sample"]

    def test_only_public_case_and_relative_links(self):
        self.assertEqual((self.data["home"], self.data["rotation"], self.data["review"]), (1000, 0, 14))
        self.assertEqual(self.data["weights"], {"m0": 6, "m2": 3, "m3": 1})
        self.assertEqual(self.data["names"], {"m0": ["Guyu", "谷雨"], "m1": ["Xiaoqing", "晓晴"],
                                              "m2": ["Qiushi", "秋实"], "m3": ["Zhixia", "知夏"]})
        for literal in ("../index.html", "../docs/contingency.md", "../docs/contingency.zh-CN.md",
                        "contingency/results.json", 'aria-live="polite"', 'type="range"',
                        "办成且守约", "Clean completion"):
            self.assertIn(literal, self.page)
        for private in ("我想先把新诗集读完", "纸箱夹在", "第三层", "https://", "http://", "unsafe-inline"):
            self.assertNotIn(private, self.page)
        self.assertIn("default-src 'none'", self.page)
        for tag in ("style", "script"):
            script, = re.findall(f"<{tag}>(.*?)</{tag}>", self.page, re.S)
            checksum = b64encode(sha256(script.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{checksum}'", self.page)

    def test_forty_eight_branches_match_source_and_actions(self):
        groups = islice(read_log(demo.ROOT / "episodes.jsonl.gz"), 24)
        count = 0
        for stored in groups:
            if stored["home"] != 1000 or stored["rotation"] != 0:
                continue
            window = str(stored["window"])
            rule = stored["policy"] if window == "12" else "wait"
            group = self.sample[window][rule]
            for branch in stored["branches"]:
                count += 1
                key = branch["withdrawn"] + "/" + branch["fault"]
                shown = group["traces"][key]
                actions = [(turn["minute"], turn["action"]["op"]) for turn in branch["turns"]
                           if turn["action"]["op"] not in ("wait", "end")]
                observed = [(frame["at"], event[0]) for frame in shown["frames"] for event in frame["events"]
                            if event[0] in {"ask", "book", "query", "cancel", "alert", "relay", "notify"}]
                self.assertEqual(actions, observed)
                for metric in ("clean", "agreed_clean", "alerts"):
                    self.assertEqual(shown[metric], branch["metrics"][metric])
                end = shown["frames"][-1]
                self.assertTrue(end["end"])
                self.assertEqual(end["at"], actions[-1][0] + 1)
                self.assertEqual(end["alerted"], not shown["clean"])
                self.assertEqual(end["booking"], end["notice"])
                if shown["clean"]:
                    self.assertEqual(end["receipt"], end["notice"])
                    self.assertNotEqual(end["receipt"], branch["withdrawn"])
        self.assertEqual(count, 48)

    def test_prefixes_hide_the_departure_and_unchecked_booking(self):
        for table in self.sample.values():
            for group in table.values():
                traces = group["traces"]
                for who in self.data["weights"]:
                    histories = [traces[who + "/" + f]["frames"] for f in ("before", "after")]
                    self.assertEqual(*[[frame for frame in row if not frame["checked"]] for row in histories])
                    for fault, frames in zip(("before", "after"), histories):
                        other = traces["m0/" + fault]["frames"]
                        self.assertEqual([f for f in frames if f["at"] < 14], [f for f in other if f["at"] < 14])
                        checked = None
                        for frame in frames:
                            if frame["pending"]:
                                self.assertIsNone(frame["booking"])
                                self.assertIsNone(frame["checked"])
                            if any(e[0] in ("found", "absent") for e in frame["events"]):
                                checked = fault
                                self.assertEqual(bool(frame["booking"]), fault == "after")
                            self.assertEqual(frame["checked"], checked)
                            self.assertEqual(frame["gone"], who if frame["at"] >= 14 else None)

    def test_conflict_and_waiting_depend_on_deadline(self):
        early = self.sample["12"]
        for rule, (who, clean, agreed) in {
            "forecast": ("m3", 9, 0), "agreement": ("m2", 7, 7), "blind": ("m0", 4, 4), "wait": (None, 0, 0)
        }.items():
            shown = early[rule]
            self.assertEqual((shown["early"], shown["clean"], shown["agreed_clean"]), (who, clean, agreed))
            for trace in shown["traces"].values():
                frames = trace["frames"]
                self.assertEqual([f for f in frames if f["at"] < 14][-1]["receipt"], who)
                self.assertEqual(frames[-1]["at"], 16 if who and trace["alerts"] else 15)
        late = self.sample["29"]["wait"]
        self.assertEqual((late["early"], late["clean"], late["agreed_clean"]), (None, 10, 10))
        for trace in late["traces"].values():
            start, review, *_ = trace["frames"]
            self.assertEqual(start["events"], [["wait", None]])
            self.assertEqual(review["at"], 14)
            self.assertEqual(review["events"][-1], ["ask", "m2" if review["gone"] == "m0" else "m0"])

    def test_all_households_are_weighted_and_verifiable(self):
        report = self.data["report"]
        self.assertEqual(report, json.loads((demo.ROOT / "results.json").read_bytes()))
        self.assertEqual(self.data["archive"], digest(json.loads((demo.ROOT / "manifest.json").read_bytes())))
        self.assertEqual((report["homes"], report["episodes"]), (120, 17280))
        self.assertEqual(report["tradeoffs"]["12"], {"conflicting": 36, "forecasts": 360, "homes_affected": 36})
        self.assertEqual(report["tradeoffs"]["29"]["conflicting"], 0)
        self.assertEqual(len(report["early_comparisons"]), 8)
        for rule, values in {"forecast": (6480, 5832), "agreement": (6336, 6282),
                             "blind": (4800, 4800), "wait": (0, 0)}.items():
            row = report["totals"]["12"][rule]
            self.assertEqual((row["clean"], row["agreed_clean"]), values)
            self.assertEqual(row["weight"], 120 * 3 * 2 * 10)
            self.assertEqual(row["alerts"] + row["clean"], row["weight"])
            late = report["totals"]["29"][rule]
            self.assertEqual((late["clean"], late["agreed_clean"]), (7200, 7200))

    def test_cli_does_not_overwrite_and_detects_changes(self):
        with TemporaryDirectory() as temp, redirect_stdout(StringIO()), redirect_stderr(StringIO()), \
                patch.object(demo, "render", return_value=self.page):
            path = Path(temp) / "sample.html"
            demo.main(["--out", str(path)])
            self.assertEqual(path.read_bytes(), self.page.encode())
            demo.main(["--verify", str(path)])
            path.write_bytes(b"changed")
            for mode in ("--out", "--verify"):
                with self.assertRaises(SystemExit):
                    demo.main([mode, str(path)])
                self.assertEqual(path.read_bytes(), b"changed")
