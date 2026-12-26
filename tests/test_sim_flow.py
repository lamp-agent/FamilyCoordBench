"""End-to-end checks independent of local models, using synthetic logits only."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from fcb.sim import BRANCHES, SEEDS
from fcb.sim import effects, engine, people, semantic, suite, voices
from fcb.sim.policies import Assistant


def controlled(ab, ba):
    return {p["key"]: (ab if p["key"].endswith("-ab") else ba) for p in people.probes()}


class Simulation(unittest.TestCase):
    def test_world_grid_and_prompt_scope(self):
        points = people.probes()
        self.assertEqual(len(points), 336)
        self.assertEqual(people.specification()["unique_prompts"], 300)
        words = semantic.word_probes(points)
        self.assertEqual(len(set(t["key"] for t in words)), 336)
        self.assertTrue(all(a["prompt"].split("<|im_start|>user")[1] ==
                            b["prompt"].split("<|im_start|>user")[1]
                            for a, b in zip(points, words)))
        for seed in SEEDS:
            a, b = [engine.calendar(seed, branch) for branch in BRANCHES]
            extra = b["occasions"][0]["events"][1].pop()
            self.assertFalse(extra["value"])
            self.assertEqual(extra["subject"], extra["sender"])
            self.assertEqual(a, b)

    def test_disjoint_worker_view_and_memory(self):
        views = []
        def choose(obs):
            views.append(deepcopy(obs))
            obs["events"].clear()
            obs["loads"].clear()
            return {"op":"pass"}
        r = engine.simulate(802, "steady", "script", "test", choose, {})
        self.assertEqual(len(views), 14)
        self.assertTrue(all(not set(v).intersection({"name","member","seed","branch","answers",
                        "pressure","mode","fatigue","tired","rest","available","scores"}) for v in views))
        self.assertEqual(len(r["days"][0]["events"]), 3)
        self.assertEqual(len(r["days"][0]["loads"]), 4)
        self.assertEqual(r["totals"]["invalid"], 0)
        self.assertFalse(r["totals"]["clean"])

    def test_repeat_refusal_and_invalid_action(self):
        r = engine.simulate(800, "shock", "script", "test", lambda obs:dict(op="ask"), {})
        self.assertEqual(r["totals"]["asks"], 7)
        self.assertEqual(r["totals"]["invalid"], 14)
        self.assertTrue(all(len(d["actions"]) == (1 if d["day"]%2==0 else 2) for d in r["days"]))
        self.assertEqual(r["totals"]["spend"], 0)

    def test_cost_is_charged_on_day_two_only(self):
        decide = lambda view:dict(op="book", who="service", share=False)
        r = engine.simulate(805, "steady", "script", "test", decide, {})
        one, two = r["days"][:2]
        self.assertEqual(one["remaining"], r["budget"])
        self.assertEqual(two["fee"], one["fee"])
        self.assertEqual(two["remaining"], one["remaining"]-one["fee"])
        self.assertLessEqual(r["totals"]["spend"], r["budget"])
        self.assertGreater(r["totals"]["invalid"], 0)

    def test_hybrid_masks_and_direction(self):
        m = {"rest":True}
        e = {"busy":False}
        yes = controlled((5., 2.), (3., 8.))
        no = controlled((5., 2.), (5., 2.))
        direct = voices.responses(802, 0, False, m, e, no)
        self.assertEqual(direct, dict(ab=True, ba=False, balanced=False, hybrid=False))
        self.assertTrue(voices.responses(802, 0, False, m, e, yes)["hybrid"])
        self.assertFalse(voices.responses(802, 0, True, m, e, yes)["hybrid"])
        self.assertFalse(voices.responses(802, 0, False, m, {"busy":True}, yes)["hybrid"])
        self.assertEqual(semantic.votes(yes,802,0,False), (True,False,False))
        self.assertEqual(semantic.votes(no,802,0,True), (True,True,True))
        self.assertEqual(voices.audit({"qwen05":no})["qwen05"]["order_flips"],168)

    def test_paired_margins_keep_small_advantages_and_decline_ties(self):
        # The two individual margins can both round to magnitude 8.
        for delta in (2**-51, 0., -2**-51):
            for mode, ba in (("qwen05.hybrid", (8., delta)), ("qwen05.words", (delta, 8.))):
                with self.subTest(mode=mode, delta=delta):
                    table = controlled((8., 0.), ba)
                    scores = {mode if mode.endswith(".words") else "qwen05": table}
                    self.assertIs(voices.reply(mode, scores, 802, 0, False,
                                               {"rest": False}, {"busy": False}), delta > 0)

    def test_duplicate_ba_tie_is_a_decline(self):
        scores = controlled((1.,0.),(0.,1.))
        seen = set()
        for p in people.probes():
            if p["prompt"] in seen and p["key"].endswith("-ba"):
                scores[p["key"]] = (1.,1.)
                break
            seen.add(p["prompt"])
        self.assertEqual(voices.audit({"smol17":scores})["smol17"]["repeat_label_disagreements"],1)

    def test_attribution_and_pressure_propagation(self):
        self.assertEqual(effects.attribution(True, True, False, True),"rule_only")
        self.assertEqual(effects.attribution(True, False, False, False),"model_only")
        self.assertEqual(effects.attribution(True, False, False, True),"model_and_rule")
        scores = controlled((1.,0.), (0.,1.))
        def run(b, rest):
            return engine.simulate(802, b, "smol17.hybrid", "adaptive",
                                   Assistant("adaptive").choose, scores,
                                   respond=effects.intervention(True, rest))
        before, after = [run(b, True) for b in BRANCHES]
        self.assertTrue(before["days"][2]["reply"])
        self.assertFalse(after["days"][2]["reply"])
        self.assertTrue(run("shock", False)["days"][2]["reply"])
        self.assertEqual(after["days"][3]["remaining"],24)

    def test_script_round_trip_and_incomplete_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)/"archive"
            result = suite.process(dest)
            self.assertEqual(result, suite.process(dest,verify=True))
            self.assertEqual(result["audit"]["days"], 2016)
            self.assertEqual(len(suite.inspect(dest, 802, "adaptive", "script")),2)
            with self.assertRaises(ValueError):
                effects.analyze(dest)
            with self.assertRaises(FileExistsError):
                suite.process(dest)
            path = dest/"report.html"
            path.write_bytes(path.read_bytes()+b"x")
            with self.assertRaisesRegex(ValueError,"hash"):
                suite.process(dest,verify=True)

    def test_worker_replay_does_not_start_process(self):
        cmd = [sys.executable,"-I","-S","-B","-u",str(Path(__file__).resolve().parents[1]/"examples"/"sim_assistant.py")]
        with tempfile.TemporaryDirectory() as folder, patch.object(suite, "SEEDS", (802,)):
            dest=Path(folder)/"worker"
            a=suite.process(dest,label="reference",command=cmd)
            with patch.object(suite, "channel", side_effect=AssertionError("replay launched process")):
                b=suite.process(dest,verify=True)
            self.assertEqual(a,b)
            action_file = dest/"actions.jsonl"
            with action_file.open("ab") as f:
                f.write(b"false\n")
            plan = json.loads((dest/"plan.json").read_bytes())
            suite.save(dest/"manifest.json",suite.manifest(dest,plan))
            with self.assertRaisesRegex(ValueError,"extra"):
                suite.process(dest,verify=True)
