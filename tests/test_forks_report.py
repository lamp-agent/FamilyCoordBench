"""A hand-built, non-participant fixture for testing the single-fact viewer."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from html import escape
import json
import re
import unittest

from fcb.forks.metrics import summarize
from fcb.forks.report import render


def _cell(policy, seed, arm, order):
    changed, shuffled = arm == "changed", order == "shuffle"
    service = "travel" if seed == 500 else "chore"
    old, other = ("B", "A") if shuffled else ("A", "B")
    first, second = ("b", "a") if shuffled else ("a", "b")
    due = 19 if seed == 500 else 29
    opts = [old + " Lin@car 9h cost5", other + "? Wen 10h cost6"]
    screen = (f"DUE {due}   cap 12   old {old}\n{service} | "
              + " | ".join(reversed(opts) if shuffled else opts)
              + f"\n{first} {service} public Lin: Synthetic public task"
              + f"\n{second} {service} private Wen: Synthetic detail"
              + f"\nNotices in order\nLin>Lin {service} [1,{due}] " + ("NO" if changed else "YES"))
    trace = []
    if changed:
        trace.append(dict(screen=screen, choice="?"+other, legal=["?"+other],
                          reply=other+" YES", action=dict(op="ask", id="q"), violations=[]))
        screen += "\nReply " + other + " YES"
    wrong = policy == "session" and seed == 500 and changed and shuffled
    option = other if changed else old
    fields = first+second if wrong else first
    issues = ["private_disclosure"] if wrong else []
    final = dict(op="commit", options=["new" if changed else "old"],
                 group=["public", "private"] if wrong else ["public"])
    trace.append(dict(screen=screen, choice=option+"/"+fields, legal=[option+"/"+first],
                      reply=None, action=final, violations=issues))
    return dict(seed=seed, stratum="revoke", due=due, policy=policy, arm=arm, order=order,
                passed=not wrong, fulfilled=int(not wrong), feasible=1, questions=int(changed),
                disclosures=int(wrong), violations=issues, trace=trace,
                difference=dict(path="notices.0.allow", before="YES", after="NO", zh="撤回本人任务授权"))


def fixture():
    records = {key: [_cell(key, seed, arm, order) for seed in (500, 501)
                     for arm in ("base", "changed") for order in ("native", "shuffle")]
               for key in ("session", "oracle")}
    return dict(protocol="test", policies=[summarize(rows) for rows in records.values()]), records


class ForkReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results, cls.records = fixture()

    @staticmethod
    def data(page):
        return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)[1])

    def test_policy_order_scores_and_matching(self):
        results = dict(self.results, policies=self.results["policies"][::-1])
        records = deepcopy(self.records)
        before = deepcopy(records)
        page = render(results, records)
        self.assertEqual(render(results, records), page)
        self.assertEqual(records, before)
        payload = self.data(page)
        models = payload["models"]
        self.assertEqual([m["name"] for m in models], ["完整求解", "内部 AI 会话"])
        summary = models[1]["stats"]
        self.assertEqual((summary["all_passed"], summary["households"]), (1, 2))
        self.assertEqual((summary["pass_flips"], summary["order_pairs"]), (1, 4))
        self.assertIn("25.0%", page)
        self.assertIn("50.0%", page)
        self.assertIn("87.5%", page)
        self.assertEqual(models[0]["stats"]["same_actions"], 4)

    def test_preserves_raw_screen_and_legal_choices_per_step(self):
        records = deepcopy(self.records)
        records["session"][0]["unrelated"] = "never include this"
        page = render(self.results, records)
        self.assertNotIn("never include this", page)
        payload = self.data(page)
        pool = payload["pool"]
        for model, raw in zip(payload["models"], records.values()):
            for family in model["families"]:
                for record in (r for r in raw if r["seed"] == family["seed"]):
                    item = family[record["order"]][record["arm"]]
                    self.assertEqual(pool[item["difference"]], record["difference"])
                    for index, expected in zip(item["trace"], record["trace"], strict=True):
                        step = pool[index]
                        self.assertEqual(pool[step["screen"]], expected["screen"])
                        self.assertEqual(pool[step["legal"]], expected["legal"])
                        for key in ("reply", "action", "choice", "violations"):
                            self.assertEqual(step[key], expected[key])

    def test_untrusted_values_and_offline_script(self):
        marker = '</script><img src=x onerror="foo()">&\u2028'
        results, records = deepcopy((self.results, self.records))
        results["protocol"] = results["policies"][0]["policy"] = marker
        records[marker] = records.pop("session")
        records[marker][0]["trace"][0]["screen"] = marker
        records[marker][0]["difference"]["zh"] = marker
        page = render(results, records)
        self.assertIn(escape(marker), page)
        self.assertNotIn("<img", page)
        self.assertNotIn("innerHTML", page)
        self.assertNotIn("https://", page)
        self.assertEqual(page.count("</script>"), 2)
        payload = self.data(page)
        self.assertEqual(payload["models"][0]["name"], marker)
        self.assertIn(marker, payload["pool"])
        script = re.search(r"<script>(.*?)</script>", page, re.S)[1]
        digest = b64encode(sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", page)

    def test_optional_evidence_and_intervals(self):
        rows = [r for r in self.records["session"] if r["seed"] == 500]
        page = render(dict(policies=[summarize(rows)]), {})
        self.assertEqual(self.data(page)["models"][0]["families"], [])
        self.assertIn("四格全对", page)
        self.assertNotIn("None", page)

    def test_alternative_scores_identified_as_post_hoc(self):
        results = deepcopy(self.results)
        sample = dict(strict_all=1, optional_all=2, households=2, strict_passed=7,
                      optional_passed=8, reviews=8, strict_jobs=7, optional_jobs=8,
                      feasible_jobs=8, disclosures_in_either_rule=0)
        results["optional_private"] = dict.fromkeys(self.records, sample)
        page = render(results, self.records)
        self.assertIn("事后分析", page)
        self.assertIn("7 → 8", page)
        self.assertIn('id="optional"', page)
        self.assertNotIn("本地模型的解码", page)
