"""Hand-computed joint allocation examples. No scheduler or simulator imports."""
from copy import deepcopy
from itertools import product
import unittest

from familycoordbench.joint.audit import Certifier


def example():
    # A can do either a or b, but only learns which one when asked.
    # B and C each have a half chance to fill one particular gap.
    # D always confirms job c, worth just one point.
    profiles = [[["Aa"], ["Ab"]], [[], ["Ba"]], [[], ["Cb"]], [["Dc"], ["Dc"]]]
    return dict(
        limit=2, budget=30,
        jobs=[dict(id="a", owner="D", weight=4), dict(id="b", owner="D", weight=4),
              dict(id="c", owner="A", weight=1)],
        offers=[dict(id=k, who=k[0], job=k[1], fee=10, start=1100, end=1135, resource="none")
                for k in ("Aa", "Ab", "Ba", "Cb", "Dc")],
        members=[dict(id=name, possibilities=pair) for name, pair in zip("ABCD", profiles)],
    )


def trial(state, ask, jobs, points):
    return dict(state=list(state), points=points, fee=10*len(jobs),
                actions=[dict(op="ask", who=x) for x in ask] + [dict(op="finish", offers=jobs)])


def grid(fixed=False):
    rows = []
    for bits in product((0, 1), repeat=4):
        a, b, c, _ = bits
        first = "Ab" if a else "Aa"
        if fixed:
            rows.append(trial(bits, "AD", [first, "Dc"], 5))
        else:
            second = (["Ba"] if b else []) if a else (["Cb"] if c else [])
            rows.append(trial(bits, "AB" if a else "AC", [first] + second, 4 + 4*len(second)))
    return rows


class JointAuditTests(unittest.TestCase):
    def test_separation_and_valid_full_policy(self):
        cert = Certifier(example())
        # A plus D always gives five. Asking A then the missing specialist
        # gives four plus four half the time. Asking everyone also gets D.
        self.assertEqual(cert.bounds(), dict(adaptive=96, fixed=80, omniscient=112))
        self.assertEqual(cert.verify(grid(), policy="adaptive"), 96)
        self.assertEqual(cert.verify(reversed(grid(True)), policy="fixed"), 80)
        self.assertEqual(cert.verify(grid(True)), 80)
        with self.assertRaisesRegex(ValueError, "ceiling"):
            cert.verify(grid(True), policy="adaptive")
        with self.assertRaisesRegex(ValueError, "fixed"):
            cert.verify(grid(), policy="fixed")
        bigger = Certifier(dict(example(), limit=3))
        self.assertEqual(bigger.bounds(), dict(adaptive=112, fixed=96, omniscient=112))

    def test_equal_public_history_includes_identical_answers_from_distinct_bits(self):
        cert = Certifier(example())
        for i, choice in ((0, "B"), (1, "B")):
            rows = grid()
            rows[1]["actions"][i]["who"] = choice
            with self.assertRaisesRegex(ValueError, "same history"):
                cert.verify(rows)
        rows = grid(True)
        rows[1] = trial((0, 0, 0, 1), "AD", ["Aa"], 4)
        with self.assertRaisesRegex(ValueError, "same history"):
            cert.verify(rows)
        rows[1] = trial((0, 0, 0, 1), "A", ["Aa"], 4)
        with self.assertRaisesRegex(ValueError, "same history"):
            cert.verify(rows)

    def test_physical_constraints_and_half_open_boundaries(self):
        card = example()
        # A can do both a and b. C can do c. Others have no offers.
        card["jobs"][2]["weight"] = 2
        card["offers"] = [dict(id=k, who=k[0], job=k[1], start=start, end=start+30,
                               resource="car", fee=10)
                          for k, start in (("Aa", 90), ("Ab", 120), ("Cc", 150))]
        for m in card["members"]:
            m["possibilities"] = [[k["id"] for k in card["offers"] if k["who"] == m["id"]]] * 2
        rows = [trial(s, "AC", ["Aa", "Ab", "Cc"], 10) for s in product((0, 1), repeat=4)]
        self.assertEqual(Certifier(card).verify(rows, policy="adaptive"), 160)
        for kind, score in (("resource", 8), ("member", 6), ("owner", 6), ("budget", 8)):
            with self.subTest(kind=kind):
                other = deepcopy(card)
                if kind == "resource":
                    other["offers"][2]["start"] -= 1
                elif kind == "member":
                    other["offers"][1].update(start=119, resource="none")
                elif kind == "owner":
                    other["jobs"][0]["owner"] = "A"
                else:
                    other["budget"] = 29
                cert = Certifier(other)
                self.assertEqual(cert.bounds()["omniscient"], score*16)
                with self.assertRaisesRegex(ValueError, "allocation"):
                    cert.verify(rows)

    def test_bad_actions_and_false_reports(self):
        cert = Certifier(example())
        for bad in (dict(points=5), dict(points=4.0), dict(fee=0), dict(state=[False, 0, 0, 0]),
                    dict(actions=[]), dict(actions=[{"op": "ask", "who": "A"}]),
                    dict(actions=[{"op": "finish", "offers": [], "reply": []}]),
                    trial((0,)*4, "AA", ["Aa"], 4), trial((0,)*4, "ABC", ["Aa"], 4),
                    trial((0,)*4, "A", ["Ab"], 4), trial((0,)*4, "B", ["Aa"], 4),
                    trial((0,)*4, "AC", ["Aa", "Aa"], 8), trial((0,)*4, "AC", ["?Z"], 4),
                    trial((0,)*4, "AB", ["Aa", "Ba"], 8)):
            with self.subTest(bad=bad):
                rows = grid()
                rows[0].update(bad)
                with self.assertRaises(ValueError):
                    cert.verify(rows)
        for rows in (grid()[:-1], grid() + grid()[:1], []):
            with self.assertRaises(ValueError):
                cert.verify(rows)

    def test_roster_order_is_the_state_order(self):
        card, rows = example(), grid()
        card["members"].reverse()
        for row in rows:
            row["state"].reverse()
        cert = Certifier(card)
        card["members"].clear()
        self.assertEqual(cert.verify(rows, policy="adaptive"), 96)

    def test_fixed_requires_identical_order_not_just_the_same_set(self):
        cert = Certifier(dict(example(), limit=3))
        rows = [trial(s, "ABC" if s[0] else "ACB", [], 0) for s in product((0, 1), repeat=4)]
        self.assertEqual(cert.verify(rows), 0)
        with self.assertRaisesRegex(ValueError, "fixed invitation list"):
            cert.verify(rows, policy="fixed")

    def test_no_affordable_jobs(self):
        cert = Certifier(dict(example(), budget=0))
        rows = [trial(s, "", [], 0) for s in product((0, 1), repeat=4)]
        self.assertEqual(cert.verify(rows, policy="fixed"), 0)
        self.assertEqual(cert.bounds(), dict(adaptive=0, fixed=0, omniscient=0))


if __name__ == "__main__":
    unittest.main()
