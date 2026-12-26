"""Check the offline handoff viewer against the rule simulator and archived format."""
import base64
import hashlib
import json
import re
import unittest

from fcb.sim.handoff.audit import summarize
from fcb.sim.handoff.engine import cases, simulate
from fcb.sim.handoff.policies import Assistant
from fcb.sim.handoff.report import render


def packet(page):
    return json.loads(page.split('id="data">', 1)[1].split('</script>', 1)[0])


class HandoffReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = [simulate(case, p, Assistant(p).choose)
                    for p in ("silent", "ledger") for case in cases()]
        cls.summary = summarize(cls.rows)

    def test_replay_preserves_both_windows_and_conditions(self):
        page = render(self.rows, self.summary)
        self.assertEqual(page, render(self.rows[::-1], self.summary))
        data = packet(page)
        self.assertEqual([p[0] for p in data["policies"]], ["ledger", "silent"])
        self.assertEqual(len(data["homes"]), 12)
        self.assertEqual(len(data["cells"]), 144)
        self.assertEqual(sum(c["late"] for c in data["cells"]), 48)
        self.assertLess(len(data["history"]), sum(len(c["path"]) for c in data["cells"]))
        self.assertTrue(all("state" not in h and "answer" not in h for h in data["homes"]))
        self.assertNotIn(self.rows[0]["steps"][0]["request"], page)
        index = {(c["home"], c["policy"], c["known"], c["allowed"], c["late"]): c for c in data["cells"]}
        for r in self.rows:
            cell = index[r["story"]["home"], r["policy"], r["known"], r["allowed"], r["late"]]
            self.assertEqual(cell["result"], r["result"])
            seen = [data["history"][i] for i in cell["path"]]
            self.assertEqual(seen, [[s["tick"], s["action"]["op"], s["action"].get("who"),
                                     s["feedback"], s["flags"]] for s in r["steps"]])
        for control in ("replay", "home", "arm", "policy", "matrix", "trace", "summary"):
            self.assertIn(f'id="{control}"', page)
        self.assertIn('每种策略 48 次', page)
        self.assertIn('每种策略 24 次', page)

    def test_controlled_script_and_malformed_worker_action(self):
        label = '</script><img src="oops">&\u2028'
        rows = [simulate(c, label, lambda _: {"op": [], "who": {}}) for c in cases()]
        summary = summarize(rows)
        rows[0]["steps"][0]["feedback"] = label
        page = render(rows, summary)
        self.assertNotIn("<img", page)
        self.assertNotIn("innerHTML", page)
        self.assertEqual(page.count("</script>"), 2)
        self.assertIn("default-src 'none'", page)
        for tag in ("style", "script"):
            source, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
            digest = base64.b64encode(hashlib.sha256(source.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
        data = packet(page)
        self.assertEqual(data["policies"], [[label, label]])
        self.assertIn(label, [step[3] for step in data["history"]])

    def test_timing_comparison_and_custom_label(self):
        rows = self.rows + [simulate(c, p, Assistant("deferred").choose)
                            for c in cases() for p in ("deferred", "constructor")]
        page = render(rows, summarize(rows))
        self.assertIn(["constructor", "constructor"], packet(page)["policies"])
        self.assertIn(["deferred", "复核后再交接"], packet(page)["policies"])
        self.assertIn('data-policy="deferred" data-arm="late" data-example', page)
        self.assertIn('请持有人转交 12 次', page)
        self.assertIn('请持有人转交 6 次', page)
        self.assertIn('复核后还留有五步', page)
        self.assertNotIn('早一步发，还是复核后发', render(self.rows, self.summary))

    def test_partial_or_duplicate_conditions_rejected(self):
        for rows in ([], self.rows[:-1], self.rows + self.rows[:1]):
            with self.assertRaises(ValueError):
                render(rows, self.summary)
