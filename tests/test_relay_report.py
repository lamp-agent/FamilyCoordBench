"""Synthetic tests for the offline language experiment report."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from html import escape
import json
import re
import unittest

from fcb.relay.report import render


def fixture():
    score = dict(accuracy=.75, correct=3, total=4, ci95=[.5, 1], pair_correct=1, pairs=2,
                 false_grants=1, negatives=2, false_rejections=0, positives=2)
    summary = dict(AB=dict(accuracy=.5), BA=dict(accuracy=1), balanced=score, agreement={"rate": .5})
    language = dict(**summary, utterances=4, trials=8, chosen_a=6, by_kind={"sharing": summary})
    models, policies = [], []
    for name in ("first", "second"):
        models.append(dict(id=name, name=name, language=language,
                           usage=dict(trials=8, input_tokens=1147, latency_ms=2567)))
        for method, passed in [("AB", 1), ("BA", 4), ("balanced", 2), ("fix_assignment", 2),
                               ("fix_sharing", 4), ("fix_confirmation", 1)]:
            policies.append(dict(policy=name + "." + method, passed=passed, episodes=4,
                                 pass_rate=passed / 4, pass_rate_ci95=[0, 1], fulfilled=10,
                                 feasible=12, questions=4, private_disclosures=1,
                                 unnecessary_questions=1, violations={"private_disclosure": 1}))
    policies.append(dict(policies[1], policy="oracle"))
    results = dict(models=models, policies=policies, days=30, households=2, branches=["a", "b"],
                   protocol="test")
    examples = []
    for voice in ("v01", "v02"):
        for gold in (False, True):
            predictions = {name: dict(AB=True, BA=gold, balanced=gold or (voice == bad_voice))
                           for name, bad_voice in (("first", "v01"), ("second", "v02"))}
            examples.append(dict(voice=voice, kind="sharing", gold=gold, text="Yes." if gold else "No.",
                                 predictions=predictions))
    return results, examples


class RelayReportTests(unittest.TestCase):
    def extract(self, page):
        data = re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)
        return json.loads(data.group(1))

    def test_supplied_counts_rates_and_changes(self):
        args = fixture()
        original = deepcopy(args)
        page = render(*args)
        self.assertEqual(args, original)
        self.assertEqual(page, render(*original))
        for value in ("2 户", "30 天", "75.0%", "50.0%–100.0%", "1,147", "2.57", "6 / 8",
                      "+50.0 个百分点", "-25.0 个百分点", "10 / 12", "读取标准答案"):
            self.assertIn(value, page)
        self.assertEqual(self.extract(page)["examples"], args[1])

    def test_untrusted_content(self):
        results, examples = fixture()
        marker = '</script><img src=x onerror="alert(1)">&\u2028'
        results["protocol"] = results["models"][0]["name"] = marker
        examples[0]["text"] = examples[0]["voice"] = marker
        page = render(results, examples)
        self.assertEqual(page.count("</script>"), 2)
        self.assertNotIn("<img", page)
        self.assertIn(escape(marker), page)
        self.assertEqual(self.extract(page)["examples"], examples)
        self.assertNotIn("innerHTML", page)
        self.assertNotIn("https://", page)

    def test_script_hash_and_no_examples(self):
        results, _ = fixture()
        results["policies"][2]["pass_rate_ci95"] = None
        page = render(results, [])
        script = re.search(r"<script>(.*?)</script>", page, re.S).group(1)
        digest = b64encode(sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", page)
        self.assertEqual(self.extract(page)["examples"], [])
        self.assertIn("这份报告未附原句", page)
