"""Small decision trees with known answers and a separate minute-by-minute scheduler."""
from copy import deepcopy
from fractions import Fraction
from itertools import combinations, product
import unittest

from familycoordbench.joint.cards import card
from familycoordbench.joint.planner import Planner, POLICIES


def offer(key, job, who, start, end, fee=3, resource="car"):
    return dict(id=key, job=job, who=who, start=start, end=end, fee=fee, resource=resource)


def example(limit=2):
    # Each backup can drive only early. Alex can drive late, for one of the two jobs.
    return dict(limit=limit, budget=9, jobs=[
        dict(id="j0", owner="m2", weight=4),
        dict(id="j1", owner="m1", weight=4),
        dict(id="j2", owner="m0", weight=1),
    ], offers=[
        offer("a0", "j0", "m0", 25, 45), offer("a1", "j1", "m0", 25, 45),
        offer("b0", "j0", "m1", 0, 20), offer("bx", "j0", "m1", 1, 21),
        offer("c1", "j1", "m2", 0, 20), offer("cx", "j1", "m2", 1, 21),
        offer("d2", "j2", "m3", 0, 20, resource="none"),
    ], members=[
        dict(id="m1", possibilities=[["b0"], ["bx"]]),
        dict(id="m2", possibilities=[["c1"], ["cx"]]),
        dict(id="m0", possibilities=[["a0"], ["a1"]]),
        dict(id="m3", possibilities=[["d2"], []]),
    ])


def schedule(public, replies):
    """Try all confirmed subsets of size at most three and occupy individual minutes."""
    accepted = [o for o in public["offers"] if o["id"] in replies.get(o["who"], [])]
    jobs = {job["id"]: job for job in public["jobs"]}
    winner = None
    for n in range(4):
        for chosen in combinations(accepted, n):
            fee = sum(o["fee"] for o in chosen)
            if fee > public["budget"] or len({o["job"] for o in chosen}) != n:
                continue
            if any(jobs[o["job"]]["owner"] == o["who"] for o in chosen):
                continue
            slots = [(key, t) for o in chosen for t in range(o["start"], o["end"])
                     for key in (("who", o["who"]), ("resource", o["resource"]))
                     if key != ("resource", "none")]
            if len(slots) != len(set(slots)):
                continue
            score = sum(jobs[o["job"]]["weight"] for o in chosen)
            rank = -score, fee, [public["offers"].index(o) for o in chosen]
            if winner is None or rank < winner:
                winner = rank
    score, _, indices = winner
    return -score, [public["offers"][i]["id"] for i in indices]


class JointPlannerTests(unittest.TestCase):
    def test_adaptation_beats_every_fixed_pair(self):
        p = Planner(example())
        self.assertEqual(p.act({}), dict(op="ask", who="m0"))
        self.assertEqual(p.act({"m0": ["a0"]}), dict(op="ask", who="m2"))
        self.assertEqual(p.act({"m0": ["a1"]}), dict(op="ask", who="m1"))
        self.assertEqual(p.act({"m0": ["a0"], "m2": ["cx"]}),
                         dict(op="finish", offers=["a0", "cx"]))
        self.assertEqual([p.expected(mode) for mode in POLICIES], [8, 6, 6, 4, 4])
        self.assertEqual(p.act({}, "fixed"), dict(op="ask", who="m1"))
        for answer in (["b0"], ["bx"]):
            self.assertEqual(p.act({"m1": answer}, "fixed"), dict(op="ask", who="m0"))
        p = Planner(example(3))
        self.assertEqual(p.expected(), Fraction(17, 2))
        self.assertEqual(p.expected("fixed"), Fraction(8))
        self.assertEqual(p.best(dict(m0=["a1"], m1=["b0"], m2=["c1"], m3=["d2"])),
                         (9, ["a1", "b0", "d2"]))

    def test_one_step_gain_can_miss_two_compatible_replacements(self):
        public = example(3)
        for job, weight, owner in zip(public["jobs"], (5, 3, 3), ("m3", "m0", "m1")):
            job.update(weight=weight, owner=owner)
        public["offers"] = [offer("x", "j0", "m0", 0, 20),
                            offer("y", "j1", "m1", 0, 10),
                            offer("z", "j2", "m2", 10, 20)]
        public["members"] = [dict(id=f"m{i}", possibilities=[a, a])
                             for i, a in enumerate((["x"], ["y"], ["z"], []))]
        p = Planner(public)
        self.assertEqual(p.expected("greedy"), 5)
        self.assertEqual(p.act({"m0": ["x"]}, "greedy"), dict(op="finish", offers=["x"]))
        self.assertEqual(p.expected(), 6)
        self.assertEqual(p.act({}), dict(op="ask", who="m1"))
        self.assertEqual(p.act({"m1": ["y"], "m2": ["z"]}),
                         dict(op="finish", offers=["y", "z"]))
        self.assertEqual(p.expected("roster"), 6)

    def test_empty_replies_count_and_do_not_grant_permission(self):
        p = Planner(example())
        self.assertEqual(p.best({}), (0, []))
        self.assertEqual(p.act({"m3": [], "m1": ["b0"]}), dict(op="finish", offers=["b0"]))
        for bad in ({"m0": []}, {"m0": ["a0", "a1"]}, {"m0": ["a0", "a0"]},
                    {"m0": ["b0"]}, {"other": []}, {"m3": "d2"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                p.best(bad)
        with self.assertRaises(ValueError):
            p.act({"m3": [], "m1": ["b0"], "m2": ["c1"]})
        with self.assertRaises(ValueError):
            p.expected("clairvoyant")
        with self.assertRaises(ValueError):
            p.act({}, "clairvoyant")
        public = example()
        public["budget"] = 0
        for mode in POLICIES:
            self.assertEqual(Planner(public).act({}, mode), dict(op="finish", offers=[]))

    def test_cost_then_card_order_and_personal_overlap(self):
        public = example()
        public["budget"] = 4
        public["offers"] = [
            offer("z", "j0", "m0", 0, 10, 3, "none"),
            offer("a", "j0", "m0", 0, 10, 2, "none"),
            offer("b", "j0", "m0", 0, 10, 2, "none"),
            offer("c", "j1", "m0", 9, 12, 1, "none"),
            offer("d", "j1", "m0", 10, 12, 2, "none"),
            offer("e", "j2", "m0", 15, 16, 0, "none"),  # owner
            offer("f", "j2", "m1", 0, 10, 2, "none"),
        ]
        for member, ans in zip(public["members"], (["f"], [], list("zabcde"), [])):
            member["possibilities"] = [ans, []]
        p = Planner(public)
        self.assertEqual(p.best({"m0": list("edcbaz")}), (8, ["a", "d"]))
        self.assertEqual(p.best({"m0": list("zabcde"), "m1": ["f"]}), (8, ["a", "d"]))
        public["budget"] = 6
        self.assertEqual(Planner(public).best({"m0": list("zabcde"), "m1": ["f"]}),
                         (9, ["a", "d", "f"]))
        self.assertEqual(p.best({"m0": list("zabcde"), "m1": ["f"]})[0], 8)

    def test_replay_all_branches_with_an_independent_schedule(self):
        for public in (example(), example(3), card(1008, 2, 4), card(1009, 3, 4)):
            original = deepcopy(public)
            p = Planner(public)
            names = [m["id"] for m in public["members"]]
            worlds = list(product(*(m["possibilities"] for m in public["members"])))
            seen = {}
            totals = dict.fromkeys(POLICIES, 0)
            for branch in worlds:
                truth = dict(zip(names, branch))
                self.assertEqual(p.best(truth), schedule(public, truth))
                for mode in POLICIES:
                    replies = {}
                    while True:
                        key = mode, tuple(sorted((k, tuple(v)) for k, v in replies.items()))
                        action = p.act(replies, mode)
                        self.assertEqual(seen.setdefault(key, action), action)
                        if action["op"] == "finish":
                            break
                        self.assertLess(len(replies), public["limit"])
                        self.assertNotIn(action["who"], replies)
                        replies[action["who"]] = truth[action["who"]]
                    score, ids = schedule(public, replies)
                    self.assertEqual(action, dict(op="finish", offers=ids))
                    totals[mode] += score
            for mode, total in totals.items():
                self.assertIsInstance(p.expected(mode), Fraction)
                self.assertEqual(p.expected(mode), Fraction(total, 16))
                self.assertLessEqual(p.expected(mode), p.expected())
            self.assertEqual(public, original)

    def test_availability_is_probability_of_nonempty_reply(self):
        public = example()
        public["members"][0]["possibilities"] = [["b0", "bx"], []]
        p = Planner(public)
        self.assertEqual(p.act({}, "roster")["who"], "m1")
        self.assertEqual(p.act({}, "available")["who"], "m2")

    def test_contact_ties_use_expected_fees_and_fixed_contacts_are_binding(self):
        public = example()
        public["jobs"][0]["owner"] = "m0"
        public["offers"] = [offer("dear", "j0", "m1", 0, 10, fee=4),
                            offer("cheap", "j0", "m2", 0, 10, fee=1)]
        for member, answer in zip(public["members"], (["dear"], ["cheap"], [], [])):
            member["possibilities"] = [answer, []]
        p = Planner(public)
        # Either order serves three quarters of the worlds. Starting with m2
        # has lower expected cost when we stop at the first confirmation.
        self.assertEqual(p.expected(), 3)
        self.assertEqual(p.expected("fixed"), 3)
        self.assertEqual(p.act({})["who"], "m2")
        self.assertEqual(p.act({"m2": ["cheap"]}), dict(op="finish", offers=["cheap"]))
        self.assertEqual(p.act({}, "fixed")["who"], "m1")
        self.assertEqual(p.act({"m1": ["dear"]}, "fixed"), dict(op="ask", who="m2"))
        self.assertEqual(p.act({"m1": ["dear"]}, "roster")["op"], "finish")

    def test_malformed_cards(self):
        for invalid in (dict(limit=True), dict(budget=-1), dict(limit=4), dict(jobs=[])):
            with self.assertRaises(ValueError):
                Planner(dict(example(), **invalid))
        for invalid in (dict(fee=True), dict(end=25), dict(job="missing"), dict(id="bx")):
            public = example()
            public["offers"][0].update(invalid)
            with self.assertRaises(ValueError):
                Planner(public)


if __name__ == "__main__":
    unittest.main()
