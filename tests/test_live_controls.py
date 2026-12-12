"""Ablations and model scaffolding. These checks need no model weights."""
from collections import Counter
from copy import deepcopy
import unittest

from examples.live_menu import act, build_prompt
from fcb.live.engine import simulate
from fcb.live.policies import joint, lookahead
from fcb.live.question_cost import audit_turns
from fcb.live.shortcut import compact
from fcb.live.world import generate


def run(policy, seed, branch="base"):
    return simulate(policy, seed=seed, branch=branch, days=90, policy_name=policy.__name__)


class ControlTests(unittest.TestCase):
    def test_equal_cost_control_never_looks_at_real_replies(self):
        rows = [run(lookahead, seed) for seed in range(12)]
        for r in rows:
            self.assertTrue(r["summary"]["passed"])
        counts = audit_turns(rows)
        self.assertGreater(counts["questions"], 0)
        self.assertEqual(counts["optimal"], counts["questions"])
        for seed in range(3):
            a, b = [run(lookahead, seed, branch) for branch in ("base", "decline")]
            def before_reply(r):
                return next(t for t in r["trace"] if t["observation"]["day"] == 85)
            yes, no = before_reply(a), before_reply(b)
            self.assertEqual(yes["observation"], no["observation"])
            self.assertEqual(yes["action"], no["action"])
            self.assertNotEqual(yes["reply"]["allow"], no["reply"]["allow"])

    def test_identity_blind_memory_fails_for_semantic_reasons(self):
        counts = Counter()
        for seed in range(10):
            record = run(compact, seed)
            counts.update(record["summary"]["violations"])
            self.assertFalse(record["summary"]["passed"])
        for issue in ("permission", "private_disclosure", "missing_handoff"):
            self.assertGreater(counts[issue], 0)
        self.assertEqual(counts["invalid_action"] + counts["memory_overflow"], 0)
        # The unapproved personal reason no longer identifies a stable sender.
        linked = set()
        for seed in range(24):
            w = generate(seed, 90, "withdraw")
            c = w["cycles"][-1]
            field = next(f for f in c["board"]["fields"] if f["text"] == "Personal arrangements")
            linked.add(field["sender"] == c["review"][0]["subject"])
        self.assertEqual(linked, {True, False})

    def test_ledger_brief_and_all_visible_ids(self):
        turns = run(joint, 1)["trace"]
        brief = turns[0]["observation"]
        response, usage = act(brief, lambda: self.fail("brief should use no inference"))
        self.assertEqual(response["memory"]["notes"], brief["notices"])
        self.assertEqual(usage, dict(input_tokens=0, output_tokens=0))
        obs = deepcopy(turns[1]["observation"])
        obs["memory"] = response["memory"]
        msgs, schema = build_prompt(obs)
        self.assertNotIn("world_hash", msgs[1]["content"])
        board = obs["board"]
        props = schema["properties"]
        self.assertEqual(props["group"]["items"]["enum"], [f["id"] for f in board["fields"]])
        self.assertEqual(props["options"]["items"]["enum"],
                         [o["id"] for j in board["jobs"] for o in j["options"]])
        self.assertEqual(props["choice"]["enum"], ["commit"]+[q["id"] for q in board["questions"]])
