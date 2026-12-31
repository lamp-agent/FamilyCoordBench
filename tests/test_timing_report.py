"""Check alignment across initial, review and final minutes in the offline report."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import json
import re
import unittest

from familycoordbench.timing.design import scenarios
from familycoordbench.timing.policies import Policy
from familycoordbench.timing.report import render
from familycoordbench.timing.study import episode, summarize


def packet(page):
    return json.loads(page.split('id="data">', 1)[1].split('</script>', 1)[0])


class TimingReport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = [episode(case, policy, Policy(policy).choose)
                    for case in scenarios() for policy in ("early", "defer", "adaptive")]
        cls.summary, _ = summarize(cls.rows)
        cls.page = render(cls.rows, cls.summary)

    def test_all_actions_and_arrivals_preserve_their_own_minute(self):
        data = packet(self.page)
        self.assertEqual(self.page, render(self.rows[::-1], self.summary))
        self.assertEqual(len(data["homes"]), 6)
        self.assertEqual(len(data["rows"]), len(self.rows))
        self.assertTrue(all(not {"answer", "state"} & h.keys() for h in data["homes"]))
        self.assertNotIn(self.rows[0]["steps"][0]["request"], self.page)
        self.assertLess(len(self.page.encode()), 500_000)
        trace = {(home, route, notice, short, shock, policy): (path, result)
                 for home, route, notice, short, shock, policy, path, result in data["rows"]}
        receipts_at_review = 0
        for row in self.rows:
            c = row["case"]
            path, score = trace[c["home"], c["route"], c["notice"], c["short"], c["shock"], row["policy"]]
            self.assertEqual(len(path), 12)
            self.assertEqual(score, {k: row["result"][k] for k in score})
            for t, idx in enumerate(path):
                op, who, events, flags = data["history"][idx]
                step = row["steps"][t]
                self.assertEqual((op, who), (step["action"]["op"], step["action"].get("who")))
                self.assertEqual(flags, step["flags"])
                arrivals = [dict(at=t+dt, kind=k, text=words) for dt, k, words in events]
                self.assertEqual(arrivals, step["events"])
                receipts_at_review += sum(e["kind"] == "receipt" and e["at"] == 6 for e in arrivals)
        self.assertGreater(receipts_at_review, 0)

    def test_escalations_on_feasible_cases_do_not_inflate_alert_rate(self):
        counts = self.summary["defer"]["owner"]
        self.assertGreater(counts["escalated"], counts["impossible_alerted"])
        self.assertIn('data-policy="defer" data-route="owner"', self.page)
        self.assertIn('<td>24/36</td><td>12/12</td>', self.page)
        self.assertNotIn('<td>24/12</td>', self.page)
        self.assertIn('<td>—</td>', self.page)

    def test_custom_worker_and_offline_script_restrictions(self):
        name = 'quoted"<script>untrusted()</script> &'
        rows = [dict(row, policy=name) for row in self.rows if row["policy"] == "defer"]
        summary, _ = summarize(rows)
        rows[0] = deepcopy(rows[0])
        rows[0]["steps"][0]["events"][0]["text"] = name
        rows[0]["steps"][0]["action"] = {"op": []}
        page = render(rows, summary)
        self.assertNotIn(name, page)
        self.assertEqual(packet(page)["policies"], [[name, name]])
        self.assertNotIn("innerHTML", page)
        self.assertEqual(page.count("</script>"), 2)
        self.assertIn("default-src 'none'", page)
        for tag in ("style", "script"):
            code, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
            digest = b64encode(sha256(code.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)

    def test_missing_duplicate_or_inconsistent_traces_rejected(self):
        for records in ([], self.rows[:-1], self.rows + self.rows[:1]):
            with self.assertRaises(ValueError):
                render(records, self.summary)
        broken = deepcopy(self.rows[0])
        broken["steps"][0]["events"][0]["at"] = 3
        with self.assertRaises(ValueError):
            render([broken] + self.rows[1:], self.summary)
        counts = deepcopy(self.summary)
        counts["early"]["owner"]["served"] += 1
        with self.assertRaises(ValueError):
            render(self.rows, counts)
