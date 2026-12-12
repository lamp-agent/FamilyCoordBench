"""Offline paired report tests use freshly simulated rule controls only."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from html import escape
import json
import re
import unittest

from fcb.arena.metrics import summarize
from fcb.arena.protocol import view
from fcb.arena.report import render
from fcb.arena.stability import analyze
from fcb.live.engine import simulate
from fcb.live.policies import ask_first, lookahead
from fcb.live.solver import solve


def fixture():
    records = {}
    for policy in (lookahead, ask_first):
        name = policy.__name__
        records[name] = [simulate(policy, seed=seed, days=90, branch=branch, policy_name=name, mode="history")
                         for seed, change in ((300, "withhold"), (301, "decline"))
                         for branch in ("base", change)]
    return dict(protocol="test", policies=[summarize(r) for r in records.values()]), records


def prefix_fixture():
    def alternate(obs):
        answer = lookahead(obs)
        if answer["action"]["op"] == "commit":
            plans = solve(obs["board"], obs["notices"], obs["answers"], obs["previous"])["safe"]
            answer["action"] = dict(op="commit", **plans[-1])
        return answer

    results, records = fixture()
    runs = records["lookahead"]
    for i, different in ((1, alternate), (3, ask_first)):
        runs[i] = simulate(different, seed=runs[i]["seed"], branch=runs[i]["branch"],
                           days=90, policy_name="lookahead", mode="history")
    results["policies"][0] = summarize(runs)
    results["prefix"] = {"lookahead": analyze(runs)}
    return results, records


class ArenaReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results, cls.records = fixture()
        cls.page = render(cls.results, cls.records)
        cls.data = cls.extract(cls.page)

    @staticmethod
    def extract(page):
        return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)[1])

    def test_projection_preserves_all_turns_and_public_text(self):
        pool = self.data["pool"]
        for model in self.data["models"]:
            runs = self.records[model["name"]]
            for pair in model["pairs"]:
                for arm, branch in (("base", "base"), ("treated", pair["branch"])):
                    record = next(r for r in runs if r["branch"] == branch and r["seed"] == pair["seed"])
                    self.assertEqual(pair[arm]["passed"], record["summary"]["passed"])
                    self.assertEqual(len(pair[arm]["rounds"]), 9)
                    turns = iter(record["trace"][1:])
                    for due in range(9, 90, 10):
                        cycle = pool[pair[arm]["rounds"][str(due)]]
                        for phase in ("plan", "review"):
                            piece = cycle[phase]
                            context = pool[piece["context"]]
                            self.assertEqual(context["due"], due)
                            for step_id in piece["turns"]:
                                step, turn = pool[step_id], next(turns)
                                self.assertEqual(step["action"], turn["action"])
                                self.assertEqual(step["errors"], turn["violations"])
                                self.assertEqual(turn["observation"]["phase"], phase)
                                obs = view(turn["observation"], pair["seed"])
                                self.assertEqual(pool[context["notices"]], obs["notices"])
                                self.assertEqual("answer" in step, turn["reply"] is not None)
                    self.assertIsNone(next(turns, None))

    def test_does_not_duplicate_full_observations(self):
        self.assertNotIn('"allow":', self.page)
        self.assertNotIn('"memory":', self.page)
        self.assertNotIn('"instruction":', self.page)
        self.assertNotIn('"targets":', self.page)
        self.assertLess(len(self.page), len(json.dumps(self.records)) // 4)
        self.assertEqual(render(self.results, self.records), self.page)

    def test_message_rights_at_review(self):
        pool = self.data["pool"]
        pair = self.data["models"][0]["pairs"][0]
        for arm, expected in (("base", "grant"), ("treated", "deny")):
            cycle = pool[pair[arm]["rounds"]["89"]]
            reason = pool[cycle["review"]["context"]]["review"].values()
            self.assertIn(expected, reason)
            self.assertIn("proxy", reason)

    def test_escape_and_offline_script_hash(self):
        marker = '</script><img src=x onerror="alert(1)">&\u2028'
        results, records = deepcopy((self.results, self.records))
        results["protocol"] = marker
        results["policies"][0]["violations"] = {marker: 1}
        records["lookahead"][0]["trace"][1]["observation"]["board"]["fields"][0]["text"] = marker
        page = render(results, records)
        self.assertIn(escape(marker), page)
        self.assertIn(marker, json.dumps(self.extract(page), ensure_ascii=False).replace('\\"', '"'))
        self.assertNotIn("<img", page)
        self.assertNotIn("innerHTML", page)
        self.assertNotIn("https://", page)
        self.assertEqual(page.count("</script>"), 2)
        script = re.search(r"<script>(.*?)</script>", page, re.S)[1]
        digest = b64encode(sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", page)

    def test_no_records(self):
        page = render(self.results, {})
        self.assertIn("双侧全程通过", page)
        self.assertTrue(all(not model["pairs"] for model in self.extract(page)["models"]))

    def test_optional_prefix_and_cross_links(self):
        self.assertNotIn('<section class="prefix paper">', self.page)
        results, records = prefix_fixture()
        page = render(results, records)
        prefix = results["prefix"]["lookahead"]
        diff = prefix["different_sequences"]
        self.assertIn(f"{prefix['sequence']['different']} / {prefix['boards']} 对", page)
        self.assertIn(f"差异中双方都合规<b>{diff['both_passed']} 对", page)
        self.assertIn(f"双方合规且最终安排不同<b>{diff['different_valid_final_plans']} 对", page)
        primary = results["policies"][0]
        self.assertIn(f"末轮双方都通过<b>{primary['final_pair_passed']} / {primary['pairs']} 户", page)
        links = re.findall(r'data-branch="(.*?)" data-seed="(\d+)" data-due="(\d+)">([^·]+)', page)
        self.assertEqual(len(links), 2)
        for branch, seed, due, label in links:
            rows = [r for r in records["lookahead"] if r["seed"] == int(seed)]
            self.assertEqual({r["branch"] for r in rows}, {"base", branch})
            self.assertLess(int(due), 89)
            failed = any(t["violations"] for r in rows for t in r["trace"][1:]
                         if t["observation"]["board"]["due"] == int(due))
            if "双方合规" in label:
                self.assertFalse(failed)
                settled = [set(s["options"]) for r in rows for s in r["settled"] if s["due"] == int(due)]
                self.assertNotEqual(*settled)
            else:
                self.assertTrue(failed)

    def test_no_prefix_links_for_identical_choices(self):
        results = dict(self.results, prefix={"lookahead": analyze(self.records["lookahead"])})
        page = render(results, self.records)
        self.assertIn("0 / 16 对", page)
        self.assertNotIn("data-due=", page)

    def test_readers_and_session_are_distinguished(self):
        labels = ("session", "qwen05.balanced", "smol17.balanced", "qwen3b.balanced")
        rows = [dict(self.results["policies"][0], policy=name) for name in labels]
        page = render(dict(protocol="test", policies=rows), {})
        for source in ("Qwen 0.5B", "SmolLM2 1.7B", "Qwen 3B"):
            self.assertIn(source + " 许可读取 + 规则", page)
        self.assertIn("复用此前英文许可实验的模型预测", page)
        self.assertIn("原安排（old）", page)
