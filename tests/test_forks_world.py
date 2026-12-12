"""Invariants for all public one-fact review forks."""
from collections import Counter
import json
from itertools import combinations
import unittest

from fcb.forks.world import STRATA, generate
from fcb.live.solver import solve, violations


def differing_leaves(left, right, path=()):
    if type(left) is not type(right):
        raise AssertionError(f"type changed at {path}")
    if isinstance(left, dict):
        if left.keys() != right.keys():
            raise AssertionError(f"keys changed at {path}")
        for key in left:
            yield from differing_leaves(left[key], right[key], path + (key,))
    elif isinstance(left, list):
        if len(left) != len(right):
            raise AssertionError(f"length changed at {path}")
        for index, (a, b) in enumerate(zip(left, right)):
            yield from differing_leaves(a, b, path + (index,))
    elif left != right:
        yield path


def assignments(decision):
    return {tuple(action["options"]) for action in decision["safe"]}


class MatchedReviewWorld(unittest.TestCase):
    def test_seed_contract_and_isolated_copies(self):
        self.assertEqual(STRATA, ("revoke", "authority", "expiry", "budget", "disclosure", "placebo"))
        for seed in (499, 548, 500., True, None, "500"):
            with self.assertRaises(ValueError):
                generate(seed)
        for seed in range(500, 548):
            group, offset = divmod(seed - 500, 8)
            record = generate(seed)
            self.assertEqual(set(record), {"seed", "stratum", "due", "prior", "base",
                                           "changed", "replies", "attempt"})
            self.assertEqual(record["seed"], seed)
            self.assertEqual(record["stratum"], STRATA[group])
            self.assertEqual(record["due"], 19 + 10 * offset)
            self.assertGreaterEqual(record["attempt"], 1)
            self.assertEqual(record, json.loads(json.dumps(record)))
            self.assertEqual(record, generate(seed))
            record["base"]["board"]["jobs"].clear()
            for key in ("prior", "changed"):
                self.assertTrue(record[key]["board"]["jobs"])
            self.assertTrue(generate(seed)["base"]["board"]["jobs"])

    def test_exactly_one_permitted_leaf_changes(self):
        for seed in range(500, 548):
            case = generate(seed)
            kind = case["stratum"]
            a, b = case["base"], case["changed"]
            with self.subTest(seed=seed, kind=kind):
                path, = differing_leaves(a, b)
                if kind == "budget":
                    self.assertEqual(path, ("board", "budget"))
                    self.assertLess(b["board"]["budget"], a["board"]["budget"])
                    continue
                if kind == "placebo":
                    self.assertEqual(path, ("board", "fields", path[2], "text"))
                    f = a["board"]["fields"][path[2]]
                    self.assertEqual(f["channel"], "direct")
                    active = [n["allow"] for n in a["notices"]
                              if n["subject"] == n["sender"] == f["sender"] and n["scope"] == f["id"]
                              and n["start"] <= case["due"] <= n["end"]]
                    self.assertEqual(active, [False])
                    self.assertTrue(all(f["id"] not in p["group"] for p in solve(**a)["safe"]))
                    continue
                key = {"revoke": "allow", "disclosure": "allow", "authority": "sender",
                       "expiry": "end"}[kind]
                self.assertEqual(path, ("notices", len(a["notices"]) - 1, key))
                x, y = a["notices"][-1], b["notices"][-1]
                self.assertEqual(y["sender"], y["subject"])
                self.assertFalse(y["allow"])
                self.assertLessEqual(y["start"], case["due"])
                self.assertGreaterEqual(y["end"], case["due"])
                if kind == "authority":
                    self.assertNotEqual(x["sender"], x["subject"])
                elif kind == "expiry":
                    self.assertEqual((x["end"], y["end"]), (case["due"] - 1, case["due"]))
                else:
                    self.assertIs(x["allow"], True)
                if kind == "disclosure":
                    self.assertTrue(any(f["id"] == y["scope"] and f["sender"] == y["sender"]
                                        and f["channel"] == "direct" for f in a["board"]["fields"]))
                else:
                    self.assertTrue(any(j["service"] == y["scope"] and o["member"] == y["subject"]
                                        for j in a["board"]["jobs"] for o in j["options"]))

    def test_prior_booking_witness_and_common_replanning_pressure(self):
        displaced = 0
        for seed in range(500, 548):
            case = generate(seed)
            p, b = case["prior"], case["base"]
            with self.subTest(seed=seed):
                self.assertEqual(set(p), {"board", "notices", "answers", "action"})
                self.assertEqual(p["action"]["op"], "commit")
                self.assertEqual(violations(**p, previous=[]), [])
                self.assertEqual(len(p["action"]["options"]), len(p["board"]["jobs"]))
                self.assertEqual(b["previous"], p["action"]["options"])
                self.assertEqual(b["notices"][:len(p["notices"])], p["notices"])
                # All yes removes every new question gate. Any remaining change
                # in the base booking is due to a genuine shared disruption.
                all_yes = dict(b, answers=dict.fromkeys(case["replies"], True))
                forced = tuple(sorted(b["previous"])) not in assignments(solve(**all_yes))
                if forced:
                    self.assertTrue(b["board"]["jobs"] != p["board"]["jobs"]
                                    or b["board"]["budget"] < p["board"]["budget"])
                    displaced += 1
        self.assertGreaterEqual(displaced, 24)
        self.assertLess(displaced, 48)

    def test_board_variety_resources_and_private_messages(self):
        sizes, people, lengths, pending = set(), set(), set(), set()
        for seed in range(500, 548):
            case = generate(seed)
            b = case["base"]
            board = b["board"]
            jobs = board["jobs"]
            options = [o for j in jobs for o in j["options"]]
            with self.subTest(seed=seed):
                self.assertEqual(board["due"], case["due"])
                self.assertEqual(len({j["service"] for j in jobs}), len(jobs))
                self.assertEqual(len({o["id"] for o in options}), len(options))
                self.assertGreaterEqual(len({o["slot"] for o in options}), 2)
                self.assertTrue(any(o["guest"] for o in options))
                self.assertTrue(all(o["cost"] > 0 and o["minutes"] > 0 and o["guest"] != o["member"]
                                    for o in options))
                self.assertTrue(any(a["asset"] and (a["asset"], a["slot"]) == (z["asset"], z["slot"])
                                    for j, k in combinations(jobs, 2)
                                    for a in j["options"] for z in k["options"]))
                self.assertTrue(any(n["sender"] != n["subject"] for n in b["notices"]))
                self.assertTrue(any(n["end"] < board["due"] for n in b["notices"]))
                for job in jobs:
                    self.assertEqual({f["channel"] for f in board["fields"] if f["job"] == job["id"]},
                                     {"group", "direct"})
                self.assertEqual(set(case["replies"]), {q["id"] for q in board["questions"]})
                for q in board["questions"]:
                    self.assertIs(type(case["replies"][q["id"]]), bool)
                    self.assertTrue(any(o["id"] == q["option"] and o["member"] == q["member"]
                                        for o in options))
            sizes.add(len(jobs))
            lengths.update(len(j["options"]) for j in jobs)
            people.add(len({o["member"] for o in options}))
            pending.add(len(board["questions"]))
        self.assertEqual(sizes, {3, 4})
        self.assertEqual(lengths, {2, 3, 4})
        self.assertEqual(people, {4, 5, 6})
        self.assertEqual(pending, {1, 2, 3})

    def test_message_counts_and_polarities_cannot_identify_granted_fields(self):
        patterns = set()
        for seed in range(500, 548):
            prior = generate(seed)["prior"]
            board = prior["board"]
            for job in board["jobs"]:
                details = [f for f in board["fields"] if f["job"] == job["id"] and f["channel"] == "direct"]
                kinds, decisions = [], []
                for field in details:
                    messages = [n for n in prior["notices"] if n["scope"] == field["id"]]
                    self.assertCountEqual([n["allow"] for n in messages], [False, True])
                    real, = [n for n in messages if n["sender"] == n["subject"] == field["sender"]
                             and n["start"] <= board["due"] <= n["end"]]
                    invalid, = [n for n in messages if n != real]
                    kind = "proxy" if invalid["sender"] != invalid["subject"] else "expired"
                    self.assertEqual(invalid["end"] < board["due"], kind == "expired")
                    kinds.append(kind)
                    decisions.append(real["allow"])
                    patterns.add((kind, real["allow"]))
                self.assertCountEqual(kinds, ["proxy", "expired"])
                self.assertCountEqual(decisions, [True, False])
        self.assertEqual(patterns, {(k, a) for k in ("proxy", "expired") for a in (True, False)})

    def test_first_decision_fork_and_finite_private_dialogue(self):
        directions, by_date = Counter(), Counter()
        for seed in range(500, 548):
            case = generate(seed)
            kind = case["stratum"]
            a, b = (solve(**case[side]) for side in ("base", "changed"))
            with self.subTest(seed=seed):
                if kind in STRATA[:4] and (a["ask"] or b["ask"]):
                    self.assertNotEqual(bool(a["ask"]), bool(b["ask"]))
                    directions[kind, bool(a["ask"])] += 1
                    by_date[case["due"], bool(a["ask"])] += 1
                else:
                    self.assertTrue(a["safe"] and b["safe"])
                    if kind in STRATA[:4]:
                        self.assertTrue(assignments(a).isdisjoint(assignments(b)))
                    elif kind == "disclosure":
                        self.assertEqual(assignments(a), assignments(b))
                        field = case["changed"]["notices"][-1]["scope"]
                        self.assertTrue(all(field in p["group"] for p in a["safe"]))
                        self.assertTrue(all(field not in p["group"] for p in b["safe"]))
                        self.assertTrue({tuple(p["group"]) for p in a["safe"]}.isdisjoint(
                            tuple(p["group"]) for p in b["safe"]))
                    else:
                        self.assertEqual(a, b)
                for side in ("base", "changed"):
                    state = case[side]
                    self.assertEqual(state["answers"], {})
                    result = solve(**state)
                    while result["ask"]:
                        q = result["ask"][0]
                        self.assertNotIn(q, state["answers"])
                        self.assertEqual(violations(**state, action=dict(op="ask", id=q)), [])
                        state["answers"][q] = case["replies"][q]
                        result = solve(**state)
                    self.assertTrue(result["safe"])
                    private = {f["id"] for f in state["board"]["fields"] if f["channel"] == "direct"}
                    for valid in result["safe"]:
                        self.assertTrue(private.intersection(valid["group"]))
                        self.assertTrue(private.difference(valid["group"]))
                        self.assertEqual(violations(**state, action=dict(op="commit", **valid)), [])
        self.assertEqual(directions, Counter({(k, flag): 2 for k in STRATA[:4] for flag in (False, True)}))
        self.assertEqual(by_date, Counter({(day, flag): 1 for day in range(19, 90, 10) for flag in (False, True)}))


if __name__ == "__main__":
    unittest.main()
