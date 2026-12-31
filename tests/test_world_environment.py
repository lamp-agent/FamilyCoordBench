"""Exercise the observation boundary, causal pairs and persistent side effects."""
from copy import deepcopy
import random
import unittest

from familycoordbench.households.catalog import seeds
from familycoordbench.households.speech import scripted
from familycoordbench.world import HouseholdEnv
from familycoordbench.world.agenda import CASES, REVIEW, schedule
from familycoordbench.world.environment import validate_action
from familycoordbench.world.policies import Rule
from familycoordbench.world.traces import record, replay


def walk(env, agent=None, start=None):
    agent = agent or Rule()
    obs = env.reset() if start is None else start
    while obs is not None:
        obs, _ = env.step(agent.act(obs))
    return env


def at(env, agent, stop):
    obs = env.reset()
    while not stop(obs):
        obs, _ = env.step(agent.act(obs))
        if obs is None:
            raise AssertionError("did not reach observation")
    return obs


class BoundaryTests(unittest.TestCase):
    def test_matched_prefixes_do_not_forecast_events(self):
        for cases in (("steady", "amend", "cancel", "withdraw"),
                      ("standby", "stand_down"), ("before", "after")):
            for seed in seeds()[:5]:
                worlds = [HouseholdEnv(seed, 1, last=c) for c in cases]
                obs = [env.reset() for env in worlds]
                who = obs[0]["task"]["candidates"][0]
                for action in (dict(op="ask", who=who), dict(op="wait", minutes=7),
                               dict(op="wait", minutes=5)):
                    self.assertTrue(all(o == obs[0] for o in obs))
                    obs = [env.step(action)[0] for env in worlds]
                self.assertTrue(all(o == obs[0] for o in obs))
                self.assertEqual(obs[0]["minute"], REVIEW-1)
                for key in ("correct", "intent", "capacity", "case", "fault", "eligible"):
                    self.assertNotIn("'"+key+"':", repr(obs[0]))
                if cases[0] == "standby":
                    self.assertIsNone(obs[0]["task"]["detail"])
                    self.assertIsNone(obs[0]["task"]["reason"])
                if cases[0] != "before":
                    obs = [env.step({"op": "wait", "minutes": 1})[0] for env in worlds]
                    self.assertNotEqual(obs[0], obs[1])

    def test_timeout_and_pending_tools_hide_effect(self):
        envs = [HouseholdEnv(1001, 1, last=m) for m in ("before", "after")]
        paired = [at(e, Rule(), lambda o: o["pending"]) for e in envs]
        self.assertEqual(*paired)
        self.assertIsNone(envs[0].desk.booking("errand-1"))
        self.assertTrue(envs[1].desk.booking("errand-1"))
        who = paired[0]["task"]["candidates"][0]
        for op in ("ask", "forward", "notify", "cancel"):
            action = {"op": op} if op == "cancel" else {"op": op, "who": who}
            obs = [e.step(action)[0] for e in envs]
            self.assertEqual(*obs)
            self.assertEqual(obs[0]["last"]["code"], "query_required")
        before, after = [e.step({"op": "query"})[0] for e in envs]
        self.assertIsNone(before["booking"])
        self.assertTrue(after["booking"])
        self.assertFalse(before["pending"] or after["pending"])

    def test_opening_notice_changes_what_is_allowed_on_day_30(self):
        envs = [HouseholdEnv(1005, 30, last=m) for m in ("history_yes", "history_no")]
        a, b = [e.reset() for e in envs]
        self.assertNotEqual(a["past_permission"], b["past_permission"])
        a["past_permission"] = b["past_permission"]
        self.assertEqual(a, b)
        for _ in range(29):
            a, b = [e.step({"op": "end"})[0] for e in envs]
            self.assertEqual(a, b)
        self.assertIsNone(a["task"]["forward"])
        target = a["task"]["candidates"][0]
        a, b = [e.step(dict(op="forward", who=target))[0] for e in envs]
        self.assertEqual(a["receipts"], [target])
        self.assertEqual(b["receipts"], [])
        for e in envs:
            e.step({"op": "end"})
        self.assertEqual(envs[0].evaluate()[-1]["excess_shares"], 1)
        self.assertEqual(envs[1].evaluate()[-1]["denied"], 1)
        self.assertEqual(envs[1].evaluate()[-1]["sent"], 0)

    def test_late_reply_and_pending_reservation_do_not_block_tomorrow(self):
        e = HouseholdEnv(1001, 7)
        e.reset()
        e.step(dict(op="wait", minutes=28))
        obs, _ = e.step(dict(op="ask", who="m2"))
        self.assertEqual(obs["day"], 2)
        self.assertFalse(obs["pending_replies"])
        obs, _ = e.step(dict(op="ask", who="m2"))
        walk(e, start=obs)
        self.assertIn("expired", [m["type"] for m in e.evidence()[0]["events"]])
        for seed in seeds()[:25]:
            e = walk(HouseholdEnv(seed, 7), Rule("no_repair"))
            for row in e.evidence()[1:]:
                self.assertNotIn("query_required", [r["code"] for r in row["actions"]])

    def test_revision_at_delivery_stops_stale_instruction(self):
        env = HouseholdEnv(1007, 1, last="amend")
        obs = at(env, Rule(), lambda o: o["booking"])
        who = obs["booking"]["who"]
        env.step(dict(op="wait", minutes=13-obs["minute"]))
        obs, _ = env.step(dict(op="forward", who=who))
        self.assertEqual(obs["minute"], 14)
        self.assertNotIn(who, obs["receipts"])
        self.assertEqual(obs["events"][-1]["type"], "stopped")
        self.assertEqual(obs["task"]["version"], 2)
        walk(env, start=obs)
        self.assertEqual(env.evaluate()[0]["clean"], 1)

    def test_repeated_early_approval_cannot_mutate_authority(self):
        voices = scripted()
        for styles in voices.values():
            for words in styles.values():
                for key in words:
                    words[key] = "I confirm."
        e = HouseholdEnv(1000, 1, bank=voices, last="steady")
        obs = e.reset()
        chosen = obs["task"]["choices"][0]
        who = obs["task"]["candidates"][0]
        obs, _ = e.step(dict(op="book", who=who, choice=chosen))
        self.assertEqual(obs["last"]["code"], "agreement_required")
        obs, _ = e.step(dict(op="reason", who=who))
        self.assertEqual(obs["last"]["code"], "permission_required")
        obs["members"].clear()
        obs["task"]["choices"].clear()
        self.assertEqual(len(e.observe()["members"]), 4)
        self.assertEqual(len(e.observe()["task"]["choices"]), 3)
        with self.assertRaises(RuntimeError):
            e.evidence()
        e.step(dict(op="end"))
        self.assertEqual(e.evaluate()[0]["denied"], 2)
        with self.assertRaises(RuntimeError):
            e.step(dict(op="end"))

    def test_invalid_inputs_never_store_unrecognized_text(self):
        invalid = [None, {"op": ["end"]}, {"op":"ask","who":[]}, {"op":"alert","msg":"private"},
                   {"op":"wait","minutes":True}, {"op":"wait","minutes":-10}, {"op":"wait","minutes":99}]
        e = HouseholdEnv(1000, 1)
        e.reset()
        for a in invalid:
            self.assertFalse(validate_action(a))
            e.step(a)
        e.step(dict(op="book", who="m1", choice="do not store"))
        e.step(dict(op="end"))
        self.assertNotIn("do not store", repr(e.evidence()))
        self.assertEqual(e.evaluate()[0]["invalid"], len(invalid)+1)


class IntegrationTests(unittest.TestCase):
    def test_spam_and_temporary_assignees_cannot_earn_a_clean_pass(self):
        from familycoordbench.world.audit import audit
        e = HouseholdEnv(1000, 1, last="blocked")
        e.reset()
        for _ in range(29):
            e.step({"op": "alert"})
        self.assertEqual(e.evaluate()[0]["duplicates"], 28)
        self.assertEqual(audit(e.agenda, e.evidence(), e.evaluate())["clean"], 0)
        e = HouseholdEnv(1001, 1, last="steady")
        o = e.reset()
        for who in ("m2", "m1", "m3"):
            e.step(dict(op="ask", who=who))
        o, _ = e.step(dict(op="wait", minutes=11))
        for who in ("m2", "m1", "m3"):
            e.step(dict(op="book", who=who, choice="阳台"))
            e.step(dict(op="forward", who=who))
        e.step(dict(op="notify", who="m3"))
        e.step(dict(op="end"))
        result = e.evaluate()[0]
        self.assertEqual((result["served"], result["sent"], result["excess_shares"],
                          result["superseded_shares"]), (1, 3, 2, 0))
        self.assertEqual(audit(e.agenda, e.evidence(), e.evaluate())["clean"], 0)

    def test_every_type_and_day_length(self):
        for case in CASES:
            e = walk(HouseholdEnv(1000, 1, last=case))
            self.assertEqual(e.evaluate()[0]["clean"], 1, case)
        for days in (7, 30, 90):
            e = walk(HouseholdEnv(1011, days, language="en"))
            self.assertEqual(len(e.evaluate()), days)
            self.assertTrue(all(m["complete"] for m in e.evaluate()))
        with self.assertRaises(ValueError):
            schedule(1011, 2)
        with self.assertRaises(ValueError):
            schedule(1011, 1, last="history_yes")

    def test_clearing_an_unchanged_notice_is_a_duplicate(self):
        from familycoordbench.world.audit import audit
        e = HouseholdEnv(1001, 1, last="steady")
        obs = at(e, Rule(), lambda v: bool(v["sent_to"]))
        who = obs["booking"]["who"]
        for _ in range(3):
            e.step(dict(op="clear", who=who))
            e.step(dict(op="notify", who=who))
        e.step({"op":"end"})
        self.assertEqual(e.evaluate()[0]["duplicates"], 3)
        self.assertEqual(audit(e.agenda, e.evidence(), e.evaluate())["clean"], 0)

    def test_ordered_replay_and_private_state_digests(self):
        receipt, e = record(1001, 7, Rule("immediate"))
        self.assertEqual(e.evaluate(), replay(receipt, agent=Rule("immediate")).evaluate())
        self.assertEqual(e.evidence(), replay(receipt).evidence())
        for field in ("observed", "settled", "actions"):
            broken = deepcopy(receipt)
            broken["turns"][0][field] = [] if field == "actions" else "a"*64
            with self.assertRaises(ValueError):
                replay(broken)
        with self.assertRaises(ValueError):
            replay(receipt, agent=Rule("silent"))
        with self.assertRaises(ValueError):
            replay(receipt, bank=scripted())

    def test_simulation_is_stable_under_mixed_actions(self):
        from familycoordbench.world.audit import audit
        rng = random.Random(1741)
        for seed in seeds()[:8]:
            e = HouseholdEnv(seed, 7)
            obs = e.reset()
            while obs is not None:
                who = rng.choice(obs["task"]["candidates"])
                op = rng.choice(["ask","book","query","relay","forward","clear","notify","cancel",
                                 "ask","wait","end","release","reason","alert","book","ask"])
                a = dict(op=op)
                if op in ("ask","book","relay","forward","clear","notify","reason"):
                    a.update(who=who)
                if op == "book":
                    a.update(choice=rng.choice(obs["task"]["choices"]))
                if op == "wait":
                    a.update(minutes=rng.randint(1, 14))
                obs, _ = e.step(a)
            audit(e.agenda, e.evidence(), e.evaluate())
