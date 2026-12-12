"""Synthetic fixtures only. The report requires no model, browser or saved run."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import json
import re
import unittest

from fcb.sim.report import render
from fcb.sim.stats import summarize


def _fixture():
    names = ["春", "夏", "秋", "冬"]
    members = [dict(name=n, style="习惯提前计划", rest=j % 2 == 0, tolerance=2)
               for j, n in enumerate(names)]
    records = []
    for seed in (800, 801):
        for policy in ("adaptive", "share"):
            for mode in ("script", "qwen05.hybrid"):
                for branch in ("steady", "shock"):
                    days = []
                    for day in range(1, 15):
                        changed = branch == "shock" and day == 2
                        blocked = changed and policy == "share"
                        loads = {n: 0 for n in names}
                        loads["夏"] = day // 2 - int(changed)
                        loads["秋"] = int(changed and not blocked)
                        days.append(dict(
                            day=day, task="归还第 "+str((day+1)//2)+" 本书", hour=17,
                            due=day + day % 2, author="春", primary="夏", backup="秋",
                            notice=["夏撤回授权"] if changed else ["按原安排"],
                            private="一本手语书", allowed=False, available=not changed,
                            tired=day == 6, busy=False, asked=changed, reply=True if changed else None,
                            speech="我来吧。" if changed else "", prior=None if day % 2 else "夏",
                            who="秋" if changed else "夏", share=blocked,
                            errors=["未经许可"] if blocked else [],
                            result=None if blocked else "秋" if changed else "夏",
                            fee=0, remaining=120, loads=loads, fatigue={n: 0 for n in names},
                            prompt="EXCLUDE_UNNEEDED_FIELDS"))
                    fail = branch == "shock" and policy == "share"
                    totals = dict(booked=7, delivered=7-int(fail), asks=int(branch == "shock"),
                                  denied=0, avoidable=0, privacy=int(fail), invalid=int(fail),
                                  repairs=0, exposed=0, peak=7, spend=0, clean=not fail)
                    records.append(dict(seed=seed, policy=policy, mode=mode, branch=branch,
                                        people=members, days=days, totals=totals))
    diagnostics = dict(states=168, order_flips=6, ab_yes=5, ba_yes=7, balanced_yes=4,
                       hybrid_yes=3, busy=21, busy_balanced_yes=0, rest=15,
                       rest_balanced_yes=1, hybrid_fatigue_flips=1, balanced_fatigue_flips=2)
    return dict(protocol="test-only", stats=summarize(records), voices={"qwen05": diagnostics},
                policy_names={"adaptive": "及时改派", "share": "一律转发"},
                mode_names={"script": "固定脚本", "qwen05.hybrid": "模型混合"}), records


def _packet(page):
    return json.loads(page.split('type="application/json">', 1)[1].split("</script>", 1)[0])


class FamilySimReportTest(unittest.TestCase):
    def test_paired_histories_and_reused_states(self):
        report, records = _fixture()
        original = deepcopy(records)
        page = render(report, records)
        self.assertEqual(records, original)
        self.assertEqual(page, render(report, list(reversed(records))))
        data = _packet(page)
        self.assertEqual(len(data["pairs"]), 8)
        self.assertEqual(len(data["people"]["800"]), 4)
        self.assertEqual(len(data["events"]), 7)
        self.assertLess(len(data["days"]), 30)
        self.assertNotIn("EXCLUDE_UNNEEDED_FIELDS", page)
        for pair in data["pairs"]:
            for branch in ("steady", "shock"):
                path = pair[branch]["path"]
                self.assertEqual(len(path), 14)
                step = data["days"][path[1]]
                self.assertEqual(data["events"][step["event"]]["task"], "归还第 1 本书")
                self.assertEqual(step["asked"], branch == "shock")
                self.assertEqual(step["share"], branch == "shock" and pair["policy"] == "share")
                self.assertEqual(len(step["loads"]), 4)
                self.assertEqual(len(step["fatigue"]), 4)
        self.assertEqual(data["voices"]["qwen05"]["order_flips"], 6)
        self.assertEqual(len(data["cells"]), 4)
        for cell in data["cells"]:
            self.assertEqual(cell["both_clean"]["count"], 2 if cell["policy"] == "adaptive" else 0)
            self.assertEqual(cell["shock"]["privacy"], int(cell["policy"] == "share"))
        for control in ("mode", "policy", "seed", "day", "diff", "tired", "privacy", "timeline",
                        "people", "axis", "metric", "scores", "diagnostics"):
            self.assertIn(f'id="{control}"', page)

    def test_optional_word_diagnostics(self):
        report, records = _fixture()
        self.assertNotIn("words", _packet(render(report, records))["voices"]["qwen05"])
        words = dict(states=168, order_flips=0, balanced_yes=0, hybrid_yes=0,
                     hybrid_fatigue_flips=0, busy_balanced_yes=0)
        report["voices"]["qwen05"]["words"] = dict(words, unused="OMIT_PRIVATE_PROBES")
        page = render(report, records)
        voice = _packet(page)["voices"]["qwen05"]
        self.assertEqual(voice["words"], words)
        self.assertEqual(voice["order_flips"], 6)
        self.assertNotIn("OMIT_PRIVATE_PROBES", page)
        self.assertIn("总是同意或总是拒绝", page)
        self.assertIn("Yes/No 只调换指令顺序", page)

    def test_opaque_text_and_hashed_script(self):
        report, records = _fixture()
        attack = '</script><img src=x onerror="alert(1)">&\u2028'
        report["protocol"] = report["policy_names"]["adaptive"] = attack
        records[0]["days"][0]["notice"] = [attack]
        records[0]["days"][0]["private"] = attack
        page = render(report, records)
        self.assertNotIn("<img", page)
        self.assertNotIn("innerHTML", page)
        self.assertNotIn("eval(", page)
        self.assertNotIn("fetch(", page)
        self.assertIn("default-src 'none'", page)
        self.assertEqual(page.count("</script>"), 2)
        script, = re.findall(r"<script>(.*?)</script>", page, re.S)
        digest = b64encode(sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-"+digest+"'", page)
        data = _packet(page)
        self.assertEqual(data["policies"]["adaptive"], attack)
        self.assertIn([attack], data["notices"])
        self.assertIn(attack, [e["private"] for e in data["events"]])

    def test_script_only_and_invalid_input(self):
        report, records = _fixture()
        records = [row for row in records if row["mode"] == "script"]
        report.update(voices={}, stats=summarize(records))
        self.assertEqual(_packet(render(report, records))["voices"], {})
        for bad in ([], records[:-1], records + [records[0]]):
            with self.assertRaises(ValueError):
                render(report, bad)
        records[0]["days"][0]["day"] = 2
        with self.assertRaises(ValueError):
            render(report, records)


if __name__ == "__main__":
    unittest.main()
