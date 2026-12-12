"""Offline report tests with synthetic fixtures only."""
import base64
import hashlib
import html
import re
import unittest

from fcb.report import render


def sample(policy="reference"):
    return dict(
        policy=policy, split="dev", days=30, households=2, branches=["base", "cancel"],
        repeats=[0], episodes=4, passed_episodes=3, pass_rate=0.75,
        all_branches_pass=0.5, step_accuracy=0.875, fulfillment_rate=1.0, burden_gap=0.02,
        ci95={"pass_rate": [0.5, 1.0], "burden_gap": None},
        by_branch={"base": dict(episodes=2, passed_episodes=2, pass_rate=1.0),
                   "cancel": dict(episodes=2, passed_episodes=1, pass_rate=0.5)},
        by_domain={"travel": dict(steps=8, correct_steps=7, step_accuracy=0.875)},
        violations={"example_error": 3}, violation_episodes={"example_error": 1},
        usage={"input_tokens": 1200, "output_tokens": 20, "latency_ms": 2500},
        suite_id="release-demo", protocol_version="test",
    )


def episode(title, failed=True):
    return dict(
        household="A", branch="base", policy="reference",
        trace=[dict(observation={"request": {"title": title}, "day": 7, "instruction": "omitted"},
                    action={"op": "choose"}, eligible=["o12"],
                    violations=["invalid_option"] if failed else [])],
    )


class TestReport(unittest.TestCase):
    def test_content_uses_supplied_metrics(self):
        doc = render([sample()], [])
        for item in ("3 / 4 条通过", "75.0%", "50.0% – 100.0%", "0.020", "原始情境",
                     "7 / 8", "出行", "example_error", "3 次", "1 条", "1,200", "2.50 秒",
                     "仅规则策略", "release-demo"):
            self.assertIn(item, doc)
        self.assertNotIn("<h2>决策轨迹", doc)
        self.assertNotIn("http://", doc)
        self.assertNotIn("https://", doc)

    def test_safe_markup_and_static_csp(self):
        payload = """</script><img src=x onerror="example()"><script>&'<"""
        data = sample(payload)
        data["model"] = payload
        data["suite_id"] = payload
        data["violations"] = {payload: 2}
        data["by_branch"][payload] = data["by_branch"]["base"]
        record = episode(payload)
        record["trace"][0]["action"] = {"op": payload}
        record["trace"][0]["violations"] = [payload]
        doc = render([data], [record])
        self.assertNotIn(payload, doc)
        self.assertNotIn("<img", doc)
        self.assertIn(html.escape(payload), doc)
        self.assertEqual(doc.count("<script>"), 1)
        script = re.search(r"<script>(.*?)</script>", doc, re.S)[1]
        digest = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", doc)
        self.assertNotIn("innerHTML", script)
        self.assertNotIn("omitted", doc)

    def test_selection_and_trace_records(self):
        samples = [sample(), sample("other")]
        traces = [episode("第一条"), episode("第二条", failed=False)]
        traces[1]["policy"] = "other"
        traces[0]["trace"][0]["action"] = None
        doc = render(samples, traces)
        self.assertEqual(doc.count("<select>"), 2)
        self.assertIn("第一条", doc)
        self.assertIn("第二条", doc)
        self.assertIn("无有效动作", doc)
        self.assertIn("仅看违规步骤", doc)
        self.assertIn("invalid_option", doc)
        self.assertIn("自定义策略", doc)
        self.assertIn("o12", doc)
        self.assertEqual(doc, render(samples, traces))

    def test_nulls_and_distinct_suites(self):
        other = sample("custom")
        other.update(usage={}, suite_id="second", fulfillment_rate=None, burden_gap=None)
        doc = render([sample(), other], [])
        self.assertIn("评测计划不同", doc)
        self.assertIn("未提供完整", doc)
        self.assertIn("<b>—</b>", doc)
        with self.assertRaises(ValueError):
            render([], [])

    def test_nested_engine_record_and_deadline_diagnostic(self):
        record = episode("Scheduled pickup")
        trace = record.pop("trace")
        trace[0].update(violations=["stale_at_deadline"], effects=["outbox.block"])
        doc = render([sample()], [{"trace": trace, "summary": record}])
        self.assertIn("到期时计划失效", doc)
        self.assertIn("stale_at_deadline", doc)
        self.assertIn("outbox.block", doc)


if __name__ == "__main__":
    unittest.main()
