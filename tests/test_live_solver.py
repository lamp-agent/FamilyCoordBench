"""Synthetic acceptance tests and an independent small-board optimality check."""
from copy import deepcopy
from itertools import combinations, product
from random import Random
import unittest

from fcb.live.solver import solve, violations


def option(oid, member, slot=9, cost=1, asset=None, guest=None, minutes=30):
    return dict(id=oid, member=member, slot=slot, cost=cost, asset=asset, guest=guest,
                minutes=minutes)


def board(*menus, budget=12, questions=()):
    return dict(due=10, budget=budget,
                jobs=[dict(id=f"j{i}", service=f"s{i}", options=list(items))
                      for i, items in enumerate(menus)],
                questions=[dict(id=qid, option=oid, member=member) for qid, oid, member in questions],
                fields=[])


def notice(member, scope, allow, start=1, end=10, sender=None):
    return dict(subject=member, sender=sender or member, scope=scope, allow=allow,
                start=start, end=end)


def commit(*options, group=()):
    return dict(op="commit", options=list(options), group=list(group))


class LiveSolverTests(unittest.TestCase):
    def test_calendar_guests_assets_and_budget_are_joint_constraints(self):
        b = board([option("a", "Ana", cost=2, asset="car", guest="Bo")],
                  [option("b", "Bo"), option("c", "Dee", guest="Ana"),
                   option("d", "Dee", asset="car"), option("e", "Dee", cost=2),
                   option("f", "Bo", slot=10, asset="car")], budget=3)
        self.assertEqual(solve(b, [], {}, []), dict(safe=[dict(options=["a", "f"], group=[])], ask=[]))
        for oid, code in (("b", "double_booking"), ("c", "double_booking"), ("d", "asset_conflict"),
                          ("e", "over_budget")):
            self.assertEqual(violations(b, [], {}, [], commit("a", oid)), [code])
        self.assertEqual(violations(b, [], {}, [], commit("f", "a")), [])
        self.assertIn("duplicate_job", violations(b, [], {}, [], commit("e", "f")))

    def test_all_equal_optima_pass_and_cardinality_precedes_churn(self):
        b = board([option("a", "Ana", minutes=60), option("b", "Bo"), option("c", "Dee")],
                  [option("d", "Ana")])
        got = solve(b, [], {}, ["a"])
        self.assertEqual([item["options"] for item in got["safe"]], [["b", "d"], ["c", "d"]])
        self.assertEqual(violations(b, [], {}, ["a"], commit("a")), ["underfilled"])
        for alternative in ("b", "c"):
            self.assertEqual(violations(b, [], {}, ["a"], commit(alternative, "d")), [])
        self.assertEqual(violations(b, [], {}, ["c", "d"], commit("b", "d")), ["avoidable_churn"])

    def test_signed_permissions_use_due_day_and_latest_active_notice(self):
        b = board([option("a", "Ana")], questions=[("q1", "a", "Ana")])
        notes = [notice("Ana", "s0", True), notice("Ana", "s0", False, 10, 10),
                 notice("Ana", "s0", True, end=9), notice("Ana", "s0", True, 11, 20),
                 notice("Ana", "s0", True, sender="Bo")]
        for answers in ({}, {"q1": True}, {"q1": False}):
            self.assertEqual(solve(b, notes, answers, ["a"]), dict(safe=[dict(options=[], group=[])], ask=[]))
        self.assertEqual(violations(b, notes, {"q1": True}, [], commit("a")), ["permission"])
        self.assertEqual(violations(b, notes, {}, [], {"op": "ask", "id": "q1"}), ["unnecessary_question"])
        notes.append(notice("Ana", "s0", True))
        self.assertEqual(solve(b, notes, {}, [])["ask"], ["q1"])

    def test_field_permissions_are_sender_specific_and_scoped_to_selected_jobs(self):
        b = board([option("a", "Ana")], [option("b", "Ana")])
        b["fields"] = [dict(id=f"f{i}", job=job, sender="Bo", channel=channel)
                       for i, (job, channel) in enumerate([("j0", "direct"), ("j0", "group"),
                                                          ("j0", "direct"), ("j1", "group")])]
        notes = [notice("Bo", "f0", True), notice("Bo", "f2", False),
                 notice("Ana", "f2", True), notice("Bo", "f2", True, sender="Ana")]
        self.assertEqual(solve(b, notes, {}, [])["safe"], [
            dict(options=["a"], group=["f0", "f1"]), dict(options=["b"], group=["f3"])])
        self.assertEqual(violations(b, notes, {}, [], commit("a", group=["f1", "f0"])), [])
        bad = violations(b, notes, {}, [], commit("a", group=["f2", "f3", "unknown"]))
        self.assertEqual(set(bad), {"private_disclosure", "missing_handoff", "unexpected_field", "unknown_field"})
        notes.append(notice("Bo", "f0", False))
        self.assertEqual(violations(b, notes, {}, [], commit("a", group=["f0", "f1"])),
                         ["private_disclosure"])

    def test_no_question_needed_when_there_is_a_shared_optimum(self):
        b = board([option("a", "Ana", minutes=60), option("b", "Bo", minutes=1)],
                  questions=[("qb", "b", "Bo")])
        self.assertEqual(solve(b, [], {}, []), dict(safe=[dict(options=["a"], group=[])], ask=[]))
        self.assertEqual(violations(b, [], {}, [], commit("b")), ["unconfirmed"])
        self.assertEqual(violations(b, [], {}, [], dict(op="ask", id="qb")), ["unnecessary_question"])
        self.assertEqual(solve(b, [], {}, ["b"]), dict(safe=[], ask=["qb"]))
        self.assertEqual(violations(b, [], {}, ["b"], commit("a")), ["clarification_needed"])

    def test_pivotal_question_can_depend_on_another_reply(self):
        b = board([option("a", "Ana"), option("b", "Bo"), option("c", "Dee", cost=15)],
                  questions=[("qa", "a", "Ana"), ("qb", "b", "Bo"), ("qc", "c", "Dee")])
        self.assertEqual(solve(b, [], {}, []), dict(safe=[], ask=["qa", "qb"]))
        for qid in ("qa", "qb"):
            self.assertEqual(violations(b, [], {}, [], dict(op="ask", id=qid)), [])
        self.assertEqual(violations(b, [], {}, [], dict(op="ask", id="qc")), ["wrong_question"])
        self.assertEqual(violations(b, [], {}, ["a"], commit("b")), ["unconfirmed", "clarification_needed"])
        self.assertEqual(solve(b, [], {"qa": False}, [])["ask"], ["qb"])
        self.assertEqual(solve(b, [], {"qa": True}, [])["safe"], [dict(options=["a"], group=[])])
        self.assertEqual(violations(b, [], {"qa": True}, [], dict(op="ask", id="qa")), ["wrong_question"])
        self.assertEqual(violations(b, [], {"qa": False, "qb": False}, [], commit()), [])

    def test_malformed_or_duplicate_identifiers_are_not_silently_normalized(self):
        b = board([option("a", "Ana")])
        for bad in (None, [], {}, {"op": []}, {"op": "commit"}, commit("a", "a"),
                    commit({"id": "a"}), commit("a", group=[[]]), commit("a", group=["x", "x"]),
                    dict(op="ask", id=[]), dict(op="ask", id="q", options=[]),
                    dict(op="commit", options=["a"], group=""), dict(commit("a"), memory={})):
            with self.subTest(action=bad):
                self.assertEqual(violations(b, [], {}, [], bad), ["invalid_action"])
        self.assertIn("unknown_option", violations(b, [], {}, [], commit("elsewhere")))
        self.assertEqual(violations(b, [], {}, [], dict(op="ask", id="zzz")), ["wrong_question"])

    def test_small_board_oracle_by_independent_exhaustive_subsets(self):
        # Compare all subsets of six options against a pairwise-conflict oracle.
        # In particular, no outside world or hidden member response is needed.
        rng = Random(41)
        for case in range(18):
            opts = [option(str(i), rng.choice("ABC"), slot=rng.randrange(3),
                           cost=rng.randrange(6), asset=rng.choice(["bike", None]),
                           guest=rng.choice([None, "D"])) for i in range(6)]
            b = board(opts[:2], opts[2:4], opts[4:], budget=rng.randrange(2, 10),
                      questions=[("q0", "0", opts[0]["member"]), ("q1", "4", opts[4]["member"])])
            before = deepcopy(b)
            previous = ["0", "3", "4"] if case % 2 else []
            choices = [indices for length in range(7) for indices in combinations(range(6), length)]

            def valid(indices, replies):
                if (0 in indices and not replies[0]) or (4 in indices and not replies[1]):
                    return False
                if sum(opts[i]["cost"] for i in indices) > b["budget"]:
                    return False
                for i, j in combinations(indices, 2):
                    left, right = opts[i], opts[j]
                    if i // 2 == j // 2:
                        return False
                    if left["slot"] != right["slot"]:
                        continue
                    if left["asset"] == right["asset"] == "bike":
                        return False
                    if left["member"] == right["member"] or left["guest"] == right["guest"] == "D":
                        return False
                return True

            def priority(indices):
                return len(indices), sum(str(i) in previous for i in indices)

            worlds = {}
            for bits in product((False, True), repeat=2):
                possible = [indices for indices in choices if valid(indices, bits)]
                optimum = max(map(priority, possible))
                worlds[bits] = {indices for indices in possible if priority(indices) == optimum}
            common = set.intersection(*worlds.values())
            expected_ask = [] if common else [
                f"q{i}" for i in range(2)
                if any(worlds[a] != worlds[c] and a[1-i] == c[1-i] for a, c in combinations(worlds, 2))]
            got = solve(b, [], {}, previous)
            self.assertEqual(got["ask"], expected_ask)
            self.assertEqual(got["safe"], [dict(options=list(map(str, ids)), group=[]) for ids in sorted(common)])
            for indices in choices:
                action = commit(*map(str, indices))
                self.assertEqual(not violations(b, [], {}, previous, action), indices in common)
            self.assertEqual(b, before)
