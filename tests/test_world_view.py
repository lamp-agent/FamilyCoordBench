"""Settlement, consent and visibility checks for the single-household HTML."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import json
import re
import unittest

from familycoordbench.households.catalog import household
from familycoordbench.world import HouseholdEnv
from familycoordbench.world.policies import Rule
from familycoordbench.world.view import render


def run(policy="cautious", days=7, language="zh", last=None):
    env = HouseholdEnv(1000, days, language=language, last=last)
    obs = env.reset()
    agent = Rule(policy)
    while obs:
        obs, _ = env.step(agent.act(obs))
    return {"evidence": env.evidence(), "metrics": env.evaluate()}


def packet(page):
    return json.loads(page.split('id="data">', 1)[1].split('</script>', 1)[0])


class ViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = household(1000)
        cls.records = {p: run(p, days=30) for p in ("insistent", "cautious", "immediate")}
        cls.page = render(cls.home, cls.records)

    def test_aligned_days_and_per_person_burden(self):
        self.assertEqual(self.page, render(self.home, dict(reversed(self.records.items()))))
        self.assertLess(len(self.page.encode()), 600_000)
        shown = packet(self.page)
        self.assertEqual(len(shown["people"]), 4)
        self.assertEqual(len(shown["policies"]), 3)
        for policy in shown["policies"]:
            metrics = self.records[policy["name"]]["metrics"]
            self.assertEqual([sum(col) for col in zip(*policy["loads"])],
                             [sum(m[field] for m in metrics) for field in ("duty_minutes", "asks", "pings")])
            self.assertEqual(policy["totals"], [sum(m[field] for m in metrics)
                                                for field in ("complete", "clean", "owner_calls", "unresolved")])
            for d, m in zip(policy["days"], metrics, strict=True):
                self.assertEqual(d["number"], m["day"])
                self.assertEqual(d["clean"], bool(m["clean"]))
                self.assertEqual(d["balance"][1:3], [m["charged"], m["refunded"]])
                self.assertEqual(sum(line[2] for line in d["ledger"]),
                                 d["balance"][-1] - d["balance"][0])
                self.assertEqual("timeout" in d["flags"], bool(m["unknown"]))
                self.assertEqual("refund" in d["flags"], bool(m["refunded"]))
                self.assertTrue(d["clean"] or d["issues"])
                self.assertEqual(len(d["handoffs"]), m["sent"])
                self.assertEqual([t for t, _ in d["timeline"]], sorted({t for t, _ in d["timeline"]}))

    def test_timeout_effect_only_shown_in_settlement(self):
        for fault, expected in (("before", "实际未写入"), ("after", "实际已写入")):
            record = run(days=1, last=fault)
            day = packet(render(self.home, {"test": record}))["policies"][0]["days"][0]
            self.assertIn("请求超时", str(day["timeline"]))
            self.assertIn("已核对", str(day["timeline"]))
            self.assertNotIn(expected, str(day["timeline"]))
            self.assertIn(expected, str(day["ledger"]))

    def test_early_exit_distinguishes_later_events(self):
        env = HouseholdEnv(1000, 1, language="en", last="cancel")
        obs = env.reset()
        env.step({"op": "ask", "who": obs["task"]["candidates"][0]})
        env.step({"op": "end"})
        record = {"evidence": env.evidence(), "metrics": env.evaluate()}
        page = render(self.home, {"one": record}, language="en")
        self.assertIn('lang="en"', page)
        self.assertIn("No later assistant turn", page)
        shown = packet(page)["policies"][0]["days"][0]
        self.assertIn("Cancelled", shown["result"])
        self.assertNotIn("Simulated intentions", str(shown["timeline"]))
        self.assertGreater(len(shown["reasons"]), 0)
        self.assertNotIn(record["evidence"][0]["public_task"]["reason"], page)
        self.assertNotIn("capacity", str(packet(page)["people"]))

    def test_escaped_labels_offline_and_hashes(self):
        value = '</script><script>bad()</script>&"'
        record = run(days=1)
        reply = next(r for r in record["evidence"][0]["events"] if r["type"] == "reply")
        reply["text"] = value
        page = render(self.home, {value: record})
        self.assertNotIn(value, page)
        self.assertEqual(packet(page)["policies"][0]["name"], value)
        self.assertIn(value, str(packet(page)["policies"][0]["days"][0]["timeline"]))
        self.assertEqual(page.count("</script>"), 2)
        self.assertIn("default-src 'none'", page)
        self.assertNotIn("innerHTML", page)
        for tag in ("style", "script"):
            code, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
            digest = b64encode(sha256(code.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)

    def test_mismatch_and_bad_totals(self):
        for source in ({"other": run(days=1)}, {"incomplete": run(days=7)}):
            with self.assertRaises(ValueError):
                render(self.home, {**source, **self.records})
        bad = deepcopy(self.records)
        bad["cautious"]["evidence"][0]["balance"] += 1
        with self.assertRaises(ValueError):
            render(self.home, bad)
        with self.assertRaises(ValueError):
            render(household(1001), self.records)
        with self.assertRaises(ValueError):
            render(self.home, self.records, language="unknown")
        with self.assertRaises(ValueError):
            render(self.home, {})
