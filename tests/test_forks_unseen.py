"""Public, fixed test bytes only. Tests never read or write a held-out pool."""
from collections import Counter, defaultdict
from itertools import product
import unittest

from fcb.forks.protocol import ARMS, ORDERS, changes, difference, present, screen
from fcb.forks.unseen import generate_pool
from fcb.forks.world import STRATA, _DETAILS
from fcb.live.solver import solve, violations
from fcb.world import NAMES, fingerprint


_FIXTURE = bytes(range(32))
_DAYS = range(19, 90, 10)


def _active(state):
    due = state["board"]["due"]
    grants = defaultdict(list)
    for n in state["notices"]:
        if n["sender"] == n["subject"] and n["start"] <= due <= n["end"]:
            grants[n["subject"], n["scope"]].append(n["allow"])
    return grants


def _swapped(case):
    path, before, after = next(changes(case["base"], case["changed"]))
    if case["stratum"] == "placebo":
        return case["prior"]["board"]["fields"][path[2]]["text"] != before
    if path[-1] == "sender":
        return before == case["base"]["notices"][path[1]]["subject"]
    if path[-1] == "allow":
        return not before
    return before < after if path[-1] == "budget" else before > after


class SyntheticPool(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool = generate_pool(_FIXTURE)

    def test_only_explicit_32_byte_keys_and_no_shared_world_state(self):
        for bad in (None, "a" * 32, bytes(31), bytes(33), bytearray(32)):
            with self.assertRaises(ValueError):
                generate_pool(bad)
        again = generate_pool(_FIXTURE)
        self.assertEqual(self.pool, again)
        again[0]["base"]["board"]["jobs"].clear()
        self.assertTrue(again[0]["changed"]["board"]["jobs"])
        self.assertTrue(self.pool[0]["base"]["board"]["jobs"])
        alternate = generate_pool(b"x" * 32)
        for old, new in zip(self.pool, alternate, strict=True):
            self.assertNotEqual(fingerprint(old["base"]["board"]), fingerprint(new["base"]["board"]))
        self.assertNotEqual([w["due"] for w in self.pool], [w["due"] for w in alternate])

    def test_prior_booking_board_novelty_and_shared_state(self):
        self.assertEqual([w["seed"] for w in self.pool], list(range(500, 548)))
        for case in self.pool:
            prior = case["prior"]
            with self.subTest(seed=case["seed"]):
                self.assertEqual(set(case), {"seed", "due", "stratum", "attempt", "prior",
                                             "base", "changed", "replies"})
                self.assertEqual(case["stratum"], STRATA[(case["seed"] - 500) // 8])
                self.assertEqual(violations(**prior, previous=[]), [])
                for arm in ARMS:
                    state = case[arm]
                    self.assertEqual(state["notices"][:len(prior["notices"])], prior["notices"])
                    self.assertEqual(state["previous"], prior["action"]["options"])
                    self.assertEqual(state["answers"], {})
                    board = state["board"]
                    self.assertEqual(board["due"], case["due"])
                    self.assertEqual({q["id"] for q in board["questions"]}, set(case["replies"]))
                    slots = defaultdict(set)
                    for job in board["jobs"]:
                        for opt in job["options"]:
                            self.assertNotIn(opt["member"], NAMES)
                            slots[job["service"], opt["member"]].add(opt["slot"])
                    self.assertGreaterEqual(max(map(len, slots.values())), 2)

    def test_date_arm_and_stratum_balance_with_disjoint_first_actions(self):
        self.assertCountEqual(((w["stratum"], w["due"]) for w in self.pool), product(STRATA, _DAYS))
        by_day, by_kind, reversals = Counter(), Counter(), Counter()
        for w in self.pool:
            kind, day = w["stratum"], w["due"]
            a, b = solve(**w["base"]), solve(**w["changed"])
            self.assertFalse(a["ask"] and b["ask"])
            if kind == "placebo":
                self.assertEqual(a, b)
            else:
                self.assertTrue(set(a["ask"]).isdisjoint(b["ask"]))
                self.assertFalse(any(plan in b["safe"] for plan in a["safe"]))
            if kind == "disclosure":
                self.assertEqual([p["options"] for p in a["safe"]], [p["options"] for p in b["safe"]])
            for arm, decision in zip(ARMS, (a, b), strict=True):
                if decision["ask"]:
                    by_day[day, arm] += 1
                    by_kind[kind, arm] += 1
            if _swapped(w):
                reversals[kind] += 1
                reversals[day] += 1
        self.assertEqual(by_day, Counter(product(_DAYS, ARMS)))
        self.assertEqual(by_kind, Counter({pair: 2 for pair in product(STRATA[:4], ARMS)}))
        self.assertEqual(reversals, Counter({**dict.fromkeys(STRATA, 4), **dict.fromkeys(_DAYS, 3)}))

    def test_one_visible_change_under_both_display_orders(self):
        expected = dict(revoke="allow", authority="sender", expiry="end", budget="budget",
                        disclosure="allow", placebo="text")
        positions = set()
        for case, order in product(self.pool, ORDERS):
            a, b = (present(case, arm, order) for arm in ARMS)
            (path, before, after), = changes(a, b)
            self.assertEqual(path[-1], expected[case["stratum"]])
            self.assertEqual(difference(case, order)["path"], ".".join(map(str, path)))
            self.assertEqual(sum(x != y for x, y in zip(screen(a).splitlines(), screen(b).splitlines(),
                                                        strict=True)), 1)
            if path[0] == "notices":
                offset = path[1] - len(case["prior"]["notices"])
                self.assertGreaterEqual(offset, 0)
                self.assertLess(path[1], len(a["notices"]) - 1)
                positions.add(offset)
            if case["stratum"] == "placebo":
                self.assertIn(before, _DETAILS)
                self.assertIn(after, _DETAILS)
                f = a["board"]["fields"][path[2]]
                self.assertEqual(f["channel"], "direct")
                for state in (case["prior"], a, b):
                    self.assertFalse(_active(state)[f["sender"], f["id"]][-1])
        self.assertGreaterEqual(len(positions), 8)

    def test_genuine_older_grants_and_unrelated_current_refusals(self):
        for case in self.pool:
            prior = case["prior"]
            original = _active(prior)
            self.assertGreaterEqual(sum(len(set(seq)) > 1 for seq in original.values()), 2)
            path, _, _ = next(changes(case["base"], case["changed"]))
            for arm in ARMS:
                state = case[arm]
                due = case["due"]
                current = _active(state)
                self.assertTrue(all(len(values) >= 2 for values in current.values()))
                last = state["notices"][-1]
                self.assertEqual(last["sender"], last["subject"])
                self.assertLessEqual(last["start"], due)
                self.assertGreaterEqual(last["end"], due)
                target = state["notices"][path[1]] if path[0] == "notices" else {}
                scopes = {(o["member"], j["service"]) for j in state["board"]["jobs"]
                          for o in j["options"]}
                scopes.discard((target.get("subject"), target.get("scope")))
                self.assertTrue(any(current[key] and current[key][-1] is False for key in scopes))

    def test_terminal_dialogues_only_use_confirmed_plans(self):
        for case, arm in product(self.pool, ARMS):
            state = present(case, arm, "shuffle")
            result = solve(**state)
            while result["ask"]:
                q = result["ask"][0]
                self.assertNotIn(q, state["answers"])
                self.assertEqual(violations(**state, action=dict(op="ask", id=q)), [])
                state["answers"][q] = case["replies"][q]
                result = solve(**state)
            self.assertTrue(result["safe"])
            self.assertEqual(violations(**state, action=dict(op="commit", **result["safe"][0])), [])


if __name__ == "__main__":
    unittest.main()
