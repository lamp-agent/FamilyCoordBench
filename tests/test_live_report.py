"""Regression tests for the streaming offline report."""
import base64
import hashlib
import json
import re
import unittest
from copy import deepcopy
from html import escape

from fcb.live.report import render


def fixture():
    job = dict(id="J", service="shopping", options=[
        dict(id="O", member="Lin", slot=9, asset="car", cost=4, minutes=30, guest=None)])
    board = dict(jobs=[job], due=9, budget=10, questions=[dict(id="Q", member="Lin", option="O")],
                 fields=[dict(id="F", job="J", channel="group", sender="Lin", text="买菜")])
    trace = [
        dict(observation=dict(phase="brief", day=1, board=None, notices=[
            dict(sender="Lin", subject="Lin", scope="shopping", allow=True, start=1, end=10)]),
             action=dict(op="record"), effects=["inbox.read"]),
        dict(observation=dict(phase="plan", day=5, board=board), action=dict(op="ask", id="Q"),
             reply=dict(id="Q", member="Lin", allow=False), effects=["member.private_reply"]),
        dict(observation=dict(phase="review", day=8, board=board, answers={"Q": False}),
             action=dict(op="commit", options=["O"], group=["F"]),
             violations=["unconfirmed"], effects=["batch.block"]),
    ]
    examples = [dict(policy="example", seed=1, branch="base", trace=trace)]
    results = dict(protocol="test", households=1, days=30, branches=["base"], policies=[
        dict(policy="example", passed=0, episodes=1, pass_rate=0, fulfilled=0, feasible=0,
             questions=1, unnecessary_questions=0, private_disclosures=0, conflicts=0,
             violations={"unconfirmed": 1}, avg_memory_bytes=21.23,
             by_branch={"base": {"passed": 0, "episodes": 1}})])
    return results, examples


class LiveReportTests(unittest.TestCase):
    def extract(self, page):
        data = re.search(r'<script type="application/json" id="records">(.*?)</script>', page, re.S)
        return json.loads(data.group(1))["cases"]

    def test_offline_and_deterministic(self):
        results, examples = fixture()
        before = deepcopy((results, examples))
        page = render(results, examples)
        self.assertEqual(page, render(*before))
        self.assertEqual((results, examples), before)
        self.assertEqual(self.extract(page), examples)
        self.assertIn("0.0%", page)
        self.assertIn("21.2 B", page)
        self.assertIn("选项尚未获得本人同意", page)
        self.assertNotIn("https://", page)
        self.assertNotIn("innerHTML", page)
        script = re.search(r"<script>(.*?)</script>", page, re.S).group(1)
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", page)

    def test_all_untrusted_data_escaped(self):
        results, examples = fixture()
        value = '</script><img src=x onerror="boom()">&用户名\u2028'
        results["protocol"] = results["policies"][0]["policy"] = value
        results["policies"][0]["violations"] = {value: 1}
        results["policies"][0]["by_branch"] = {value: dict(passed=0, episodes=1)}
        examples[0]["trace"][1]["reply"]["member"] = value
        examples[0]["branch"] = value
        page = render(results, examples)
        self.assertNotIn("<img", page)
        self.assertEqual(page.count("</script>"), 2)
        self.assertIn(escape(value), page)
        self.assertEqual(self.extract(page), examples)

    def test_unrecognized_actions_are_kept(self):
        results, examples = fixture()
        examples[0]["trace"].extend([
            {}, {"action": None}, {"action": "unexpected"},
            {"action": {"op": {"toString": False}, "id": [42]}},
            {"action": {"op": "commit", "options": [], "group": None}},
        ])
        self.assertEqual(self.extract(render(results, examples)), examples)

    def test_without_examples(self):
        page = render(fixture()[0], [])
        self.assertIn("此报告未附单户轨迹", page)
        self.assertNotIn('id="case"', page)
        self.assertEqual(self.extract(page), [])
