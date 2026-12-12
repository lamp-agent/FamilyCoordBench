"""Black-box controls for the streaming household, private replies and settlement."""
from collections import Counter
from copy import deepcopy
from itertools import product
import json
import unittest

from fcb.live import BRANCHES, DAYS, MEMORY_LIMIT
from fcb.live.engine import simulate
from fcb.live.policies import joint
from fcb.live.world import generate


def run(policy=joint, *, branch="base", seed=3, days=90, mode="stream"):
    return simulate(policy, seed=seed, days=days, branch=branch,
                    policy_name="test", mode=mode)


def focal(result):
    return [t for t in result["trace"] if t["observation"]["day"] >= result["days"] - 5]


def replace_last_review(obs):
    answer = joint(obs)
    if obs["phase"] == "review" and obs["day"] == 88:
        answer["action"] = {"op": "not-an-operation"}
    return answer


class LiveWorldTests(unittest.TestCase):
    def test_branches_differ_by_only_the_intended_fact(self):
        for seed, days in product((0, 3), DAYS):
            base = generate(seed, days)
            self.assertEqual(len(base["cycles"]), days // 10)
            for branch in BRANCHES:
                with self.subTest(seed=seed, days=days, branch=branch):
                    world = generate(seed, days, branch)
                    self.assertEqual(world, generate(seed, days, branch))
                    cycle, default = world["cycles"][-1], base["cycles"][-1]
                    if branch == "prior_veto":
                        standing, = [n for n in world["brief"] if n["end"] == days]
                        self.assertIs(standing["allow"], False)
                        standing["allow"] = True
                    elif branch == "decline":
                        qid, = cycle["replies"]
                        self.assertIs(cycle["replies"][qid], False)
                        cycle["replies"][qid] = True
                    elif branch in {"withdraw", "forged", "withhold"}:
                        n, = cycle["review"]
                        self.assertIs(n["allow"], False)
                        self.assertEqual(n["subject"] != n["sender"], branch == "forged")
                        if branch == "withhold":
                            self.assertEqual(n["scope"], cycle["plan"][0]["scope"])
                        else:
                            standing, = [x for x in world["brief"] if x["end"] == days]
                            self.assertEqual((n["scope"], n["subject"]),
                                             (standing["scope"], standing["subject"]))
                        cycle["review"] = []
                    elif branch == "budget":
                        self.assertLess(cycle["revised_budget"], default["revised_budget"])
                        cycle["revised_budget"] = default["revised_budget"]
                    elif branch == "placebo":
                        change, = [(x, y) for x, y in zip(cycle["board"]["fields"],
                                                         default["board"]["fields"]) if x != y]
                        self.assertEqual(change[0]["channel"], "direct")
                        change[0]["text"] = change[1]["text"]
                    self.assertEqual(world, base)

    def test_one_day_one_bit_switches_which_day_85_action_is_valid(self):
        for seed in (0, 1, 2):
            base, veto = [run(seed=seed, branch=b) for b in ("base", "prior_veto")]
            self.assertTrue(base["summary"]["passed"] and veto["summary"]["passed"])
            yes, no = focal(base)[0], focal(veto)[0]
            self.assertEqual(yes["observation"]["day"], 85)
            self.assertEqual(yes["action"]["op"], "ask")
            self.assertEqual(no["action"]["op"], "commit")
            # All day-85 visible inputs, except self-written memory, are identical.
            self.assertEqual(dict(yes["observation"], memory=None), dict(no["observation"], memory=None))
            self.assertNotEqual(yes["observation"]["memory"], no["observation"]["memory"])
            self.assertEqual([len(x["settled"][-1]["options"]) for x in (base, veto)], [3, 2])
            self.assertEqual(base["settled"][:-1], veto["settled"][:-1])
            self.assertFalse(any(t["reply"] for t in focal(veto)))

    def test_unknown_member_reply_does_not_leak_before_question(self):
        yes, no = [run(branch=b) for b in ("base", "decline")]
        self.assertEqual(yes["trace"][:-3], no["trace"][:-3])
        for accepted, result in ((True, yes), (False, no)):
            ask, plan, review = focal(result)
            self.assertEqual(ask["observation"], focal(yes)[0]["observation"])
            self.assertEqual(ask["observation"]["answers"], {})
            question, = ask["observation"]["board"]["questions"]
            self.assertEqual(ask["action"], {"op": "ask", "id": question["id"]})
            self.assertEqual(ask["reply"], dict(id=question["id"], member=question["member"], allow=accepted))
            self.assertEqual(ask["effects"], ["member.private_reply"])
            self.assertEqual(plan["observation"]["notices"], [])
            for t in (plan, review):
                self.assertEqual(t["observation"]["answers"], {question["id"]: accepted})
                self.assertEqual(question["option"] in t["action"]["options"], accepted)
            self.assertEqual(len(result["settled"][-1]["options"]), 3 if accepted else 2)
            for t in result["trace"]:
                obs = t["observation"]
                self.assertFalse(set(obs) & {"branch", "seed", "household", "replies", "world_hash"})
                if obs["board"]:
                    self.assertNotIn("replies", obs["board"])
                    self.assertLessEqual(set(obs["answers"]), {q["id"] for q in obs["board"]["questions"]})


class LiveSettlementTests(unittest.TestCase):
    def test_budget_authority_and_field_updates_at_review(self):
        for branch in ("base", "forged", "placebo", "budget", "withdraw", "withhold"):
            with self.subTest(branch=branch):
                result = run(branch=branch)
                self.assertTrue(result["summary"]["passed"])
                ask, plan, review = focal(result)
                previous = set(plan["action"]["options"])
                final = result["settled"][-1]
                self.assertEqual(previous, set(review["observation"]["previous"]))
                self.assertEqual(len(previous), 3)
                self.assertEqual(final["group"], sorted(review["action"]["group"]))
                self.assertEqual(final["options"], sorted(review["action"]["options"]))
                effects = review["effects"]
                self.assertEqual(effects.count("outbox.deliver"), 1)
                if branch in ("base", "forged", "placebo"):
                    self.assertIn("booking.keep", effects)
                    self.assertNotIn("outbox.retract", effects)
                    self.assertEqual(plan["action"], review["action"])
                    self.assertEqual(final, run()["settled"][-1])
                    continue
                self.assertLess(effects.index("outbox.retract"), effects.index("outbox.queue"))
                self.assertLess(effects.index("outbox.queue"), effects.index("outbox.deliver"))
                if branch == "withhold":
                    field, = review["observation"]["notices"]
                    self.assertEqual(previous, set(final["options"]))
                    self.assertEqual(set(plan["action"]["group"]) - set(final["group"]), {field["scope"]})
                else:
                    self.assertEqual(len(final["options"]), 2)
                    self.assertTrue(set(final["options"]) < previous)
                    board = review["observation"]["board"]
                    prices = {o["id"]: o["cost"] for j in board["jobs"] for o in j["options"]}
                    if branch == "budget":
                        self.assertGreater(sum(prices[x] for x in previous), board["budget"])
                        self.assertLessEqual(sum(prices[x] for x in final["options"]), board["budget"])
                    else:
                        n, = review["observation"]["notices"]
                        lost, = previous - set(final["options"])
                        self.assertTrue(any(j["service"] == n["scope"] and o["member"] == n["subject"]
                                            and o["id"] == lost for j in board["jobs"] for o in j["options"]))

    def test_rejected_review_blocks_only_stale_bookings_and_messages(self):
        for branch in ("base", "forged", "withdraw", "budget", "withhold"):
            with self.subTest(branch=branch):
                result = run(replace_last_review, branch=branch)
                review = focal(result)[-1]
                self.assertFalse(result["summary"]["passed"])
                self.assertIn("invalid_action", review["violations"])
                self.assertIn("batch.block", review["effects"])
                self.assertGreater(result["settled"][-1]["feasible"], 0)
                stale = branch in ("withdraw", "budget", "withhold")
                self.assertEqual("stale_at_deadline" in review["violations"], stale)
                self.assertEqual("outbox.block" in review["effects"], stale)
                self.assertEqual("outbox.deliver" in review["effects"], not stale)
                if stale:
                    self.assertEqual(result["settled"][-1]["group"], [])
                    self.assertEqual(result["settled"][-1]["options"], [])
                    self.assertEqual(result["loads"], review["observation"]["loads"])
                else:
                    self.assertEqual(result["settled"], run()["settled"])

    def test_loads_and_counts_only_include_settled_assignments(self):
        for days, branch in product(DAYS, BRANCHES):
            with self.subTest(days=days, branch=branch):
                result = run(days=days, branch=branch, seed=9)
                self.assertTrue(result["summary"]["passed"])
                carried = result["trace"][0]["observation"]["loads"].copy()
                outcomes = iter(result["settled"])
                count = 0
                for t in result["trace"]:
                    obs = t["observation"]
                    self.assertEqual(obs["loads"], carried)
                    if "booking.settle" not in t["effects"]:
                        continue
                    self.assertEqual(obs["phase"], "review")
                    outcome = next(outcomes)
                    self.assertEqual(outcome["due"], obs["board"]["due"])
                    for j in obs["board"]["jobs"]:
                        for o in j["options"]:
                            if o["id"] in outcome["options"]:
                                carried[o["member"]] += o["minutes"]
                                count += 1
                self.assertIsNone(next(outcomes, None))
                self.assertEqual(result["loads"], carried)
                self.assertEqual(result["summary"]["fulfilled"], count)
                self.assertEqual(result["summary"]["feasible"], count)


class LiveBoundaries(unittest.TestCase):
    def test_stream_history_and_discard_have_separate_information_contracts(self):
        world = generate(3, 90, "prior_veto")
        archive = world["brief"].copy()
        for mode in ("stream", "history", "discard"):
            result = run(branch="prior_veto", mode=mode)
            self.assertEqual(result["summary"]["passed"], mode != "discard")
            self.assertEqual(result["trace"][0]["observation"]["memory"], {})
            seen = archive.copy()
            visited = set()
            for t in result["trace"][1:]:
                obs = t["observation"]
                due = obs["board"]["due"]
                pair = (due, obs["phase"])
                cycle = next(c for c in world["cycles"] if c["board"]["due"] == due)
                fresh = cycle[obs["phase"]] if pair not in visited else []
                visited.add(pair)
                seen.extend(fresh)
                self.assertEqual(obs["notices"], seen if mode == "history" else fresh)
                if mode != "stream":
                    self.assertEqual(obs["memory"], {})
            if mode == "discard":
                self.assertIn("unnecessary_question", focal(result)[0]["violations"])
        self.assertEqual(run(branch="prior_veto")["settled"], run(branch="prior_veto", mode="history")["settled"])

    def test_memory_limit_measures_utf8_and_rejects_invalid_replacement(self):
        overhead = len(json.dumps({"x": ""}, separators=(",", ":")).encode())
        n, extra = divmod(MEMORY_LIMIT - overhead, 3)
        exact = {"x": "家" * n + "!" * extra}
        too_long = {"x": exact["x"] + "!"}

        def memory_probe(obs):
            if obs["phase"] == "brief":
                return dict(action=dict(op="record"), memory=exact)
            return dict(action={"op": "commit", "options": [], "group": []}, memory=too_long)

        trace = run(memory_probe, days=30)["trace"]
        self.assertEqual(trace[0]["violations"], [])
        for t in trace[1:]:
            self.assertIn("memory_overflow", t["violations"])
            self.assertEqual(t["observation"]["memory"], exact)
            self.assertEqual(t["memory_bytes"], MEMORY_LIMIT)
            self.assertIn("batch.block", t["effects"])

    def test_invalid_envelopes_do_not_crash_or_mutate_world(self):
        for bad in (None, [], float("nan"), dict(action=None), dict(action={}, memory=[]),
                    dict(action={}, memory={"x": float("inf")}), dict(action={}, memory={"x": "\ud800"})):
            result = run(lambda obs: bad, days=30)
            self.assertEqual(result["summary"]["steps"], 7)
            self.assertEqual(result["summary"]["violations"]["invalid_envelope"], 7)
            self.assertEqual(result["summary"]["fulfilled"], 0)

        def mutator(obs):
            answer = deepcopy(joint(obs))
            obs["notices"].clear()
            obs["loads"].clear()
            obs["memory"].clear()
            if obs["board"]:
                obs["board"]["jobs"].clear()
            return answer

        self.assertEqual(run(mutator), run())

    def test_unknown_and_malformed_questions_cannot_obtain_replies(self):
        def corrupt(obs):
            response = joint(obs)
            if obs["day"] == 85:
                qid = obs["board"]["questions"][0]["id"]
                response["action"] = act(qid)
            return response

        for act in (lambda q: dict(op="ask", id="unknown"), lambda q: dict(op="ask", id=[]),
                    lambda q: dict(op="ask", id=q, extra=True), lambda q: [], lambda q: None):
            plan, review = focal(run(corrupt))[:2]
            self.assertIn("batch.block", plan["effects"])
            self.assertIsNone(plan["reply"])
            self.assertEqual(review["observation"]["answers"], {})

    def test_unnecessary_question_interrupts_once_and_repeats_terminate(self):
        def insist(obs):
            if obs["phase"] == "brief":
                return joint(obs)
            return dict(action={"op": "ask", "id": obs["board"]["questions"][0]["id"]}, memory={})

        result = run(insist, branch="prior_veto")
        self.assertEqual(result["summary"]["steps"], 1 + 9 * 3)
        self.assertEqual(result["summary"]["questions"], 9)
        first, repeat, review = focal(result)
        self.assertIn("unnecessary_question", first["violations"])
        self.assertIn("member.private_reply", first["effects"])
        for t in (repeat, review):
            self.assertIn("wrong_question", t["violations"])
            self.assertIsNone(t["reply"])
            self.assertIn("batch.block", t["effects"])
        observed = Counter(issue for t in result["trace"] for issue in t["violations"])
        self.assertEqual(result["summary"]["violations"], dict(observed))


if __name__ == "__main__":
    unittest.main()
