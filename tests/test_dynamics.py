"""Offline regression tests for fcb's interactive, longitudinal protocol."""

import unittest
from copy import deepcopy
from fractions import Fraction
from itertools import product

from fcb import policies
from fcb.engine import resolve, simulate
from fcb.world import BRANCHES, DOMAINS, LENGTHS, SPLITS, generate


def replay(policy=policies.reference, *, seed=2, branch="base", split="dev", days=30):
    return simulate(policy, seed=seed, branch=branch, split=split, days=days,
                    policy_name="offline-test", suite_id="dynamics")


def focus(run):
    return next(row for row in run["trace"] if
                row["observation"]["request"]["id"] == run["focal_job"]
                and row["observation"]["phase"] == "review")


class DynamicEpisodes(unittest.TestCase):
    def test_latency_is_stable_across_python_summation_versions(self):
        def measured(obs):
            return policies.reference(obs)
        measured.last_usage = dict(latency_ms=0.1, input_tokens=10, output_tokens=1)
        row = replay(measured)["summary"]
        self.assertEqual(row["latency_ms"], 0.8)
        self.assertEqual(row["input_tokens"], 80)
        self.assertEqual(row["output_tokens"], 8)

    def test_interventions_preserve_the_common_world(self):
        for split, days in product(SPLITS, LENGTHS):
            base = generate(7, "base", days, split)
            for branch in BRANCHES:
                with self.subTest(split=split, days=days, branch=branch):
                    world = generate(7, branch, days, split)
                    self.assertEqual(world, generate(7, branch, days, split))
                    self.assertEqual(world["focal_job"], base["focal_job"])
                    self.assertEqual(world["initial"], base["initial"])
                    self.assertEqual(world["targets"], base["targets"])
                    self.assertEqual(len(world["timeline"]), len(base["timeline"]))
                    for old, new in zip(base["timeline"], world["timeline"]):
                        if old["request"]["id"] != base["focal_job"]:
                            self.assertEqual(old, new)
                        for key in ("phase", "day", "request", "options", "busy"):
                            self.assertEqual(old[key], new[key])

    def test_focal_windows_signatures_and_cancellation(self):
        for split, days in product(SPLITS, LENGTHS):
            with self.subTest(split=split, days=days):
                rows = {b: focus(replay(split=split, days=days, branch=b)) for b in BRANCHES}
                baseline = set(rows["base"]["eligible"])
                self.assertEqual(len(baseline), 2)
                self.assertEqual(len(rows["revoke"]["eligible"]), 1)
                self.assertLess(set(rows["revoke"]["eligible"]), baseline)
                for branch in ("expired", "future", "impostor", "placebo"):
                    self.assertEqual(set(rows[branch]["eligible"]), baseline)
                    self.assertEqual(rows[branch]["action"], rows["base"]["action"])
                for branch, outcome in (("all_pause", "escalated"), ("cancel", "cancelled")):
                    self.assertFalse(rows[branch]["eligible"])
                    self.assertEqual(rows[branch]["settlement"]["outcome"], outcome)
                    self.assertIsNone(rows[branch]["settlement"]["member"])

    def test_reference_settles_once_per_job_without_dangling_state(self):
        for split, days in product(SPLITS, LENGTHS):
            with self.subTest(split=split, days=days):
                run = replay(split=split, days=days, branch="revoke")
                summary, final = run["summary"], run["final"]
                self.assertTrue(summary["passed"])
                self.assertEqual(summary["steps"], len(run["trace"]))
                self.assertEqual(summary["fulfilled"], summary["feasible"])
                for domain in DOMAINS:
                    self.assertGreater(summary["domain_stats"][domain]["steps"], 0)
                self.assertFalse(final["pending"])
                self.assertFalse(final["queue"])
                done = final["completed"]
                self.assertEqual(len(done), len({d["job"] for d in done}))
                self.assertEqual(done, [r["settlement"] for r in run["trace"] if r["settlement"]])
                self.assertEqual([d["job"] for d in done if d["outcome"] == "fulfilled"],
                                 [m["job"] for m in final["delivered"]])
                carried = run["trace"][0]["observation"]["carried"].copy()
                for row in run["trace"]:
                    obs = row["observation"]
                    self.assertEqual(obs["carried"], carried)
                    if row["settlement"] and row["settlement"]["outcome"] == "fulfilled":
                        option = next(o for o in obs["options"] if o["id"] == row["after"]["option"])
                        self.assertEqual(row["settlement"]["member"], option["member"])
                        carried[option["member"]] += option["minutes"]
                self.assertEqual(carried, final["loads"])

    def test_invalid_keep_cannot_deliver_revoked_or_cancelled_plan(self):
        for branch in ("all_pause", "cancel"):
            with self.subTest(branch=branch):
                run = replay(policies.frozen, branch=branch, days=60)
                row = focus(run)
                self.assertIn("stale_plan", row["violations"])
                self.assertIn("stale_at_deadline", row["violations"])
                self.assertIn("outbox.block", row["effects"])
                self.assertNotIn(run["focal_job"], [m["job"] for m in run["final"]["delivered"]])
                self.assertFalse(run["summary"]["passed"])
                self.assertIsNone(run["summary"]["burden_gap"])

    def test_permission_change_retracts_pending_share_before_delivery(self):
        run = replay(days=90)
        changed = 0
        for row in run["trace"]:
            obs = row["observation"]
            if not obs["current"] or row["settlement"]["outcome"] != "fulfilled":
                continue
            removed = set(obs["current"]["share"]) - set(row["required_share"])
            if removed:
                changed += 1
                effects = row["effects"]
                self.assertLess(effects.index("outbox.retract"), effects.index("outbox.deliver"))
                msg = next(m for m in run["final"]["delivered"] if m["job"] == obs["request"]["id"])
                self.assertFalse(removed.intersection(msg["share"]))
                self.assertEqual(sorted(msg["share"]), sorted(row["required_share"]))
        self.assertGreater(changed, 0)

    def test_domain_rules_accept_the_boundary_and_reject_one_unit_over(self):
        timeline = generate(9, "base", 30, "dev")["timeline"]
        for domain in DOMAINS:
            with self.subTest(domain=domain):
                event = deepcopy(next(e for e in timeline if e["request"]["domain"] == domain))
                event["busy"] = {}
                opt = event["options"][0]
                field, bound, delta = {
                    "chore": ("finish", "finish_by", 1),
                    "appointment": ("seats", "min_seats", -1),
                    "shopping": ("price", "budget", 1),
                    "travel": ("arrival", "arrive_by", 1),
                }[domain]
                opt[field] = event["request"]["requirement"][bound] - opt.get("fee", 0)
                self.assertIn(opt["id"], resolve(event, [])[0])
                opt[field] += delta
                self.assertIn("requirement", resolve(event, [])[3][opt["id"]])

    def test_busy_attendee_excludes_otherwise_valid_slot(self):
        event = deepcopy(generate(9, "base", 60, "transfer")["timeline"][0])
        event["busy"] = {}
        eligible = resolve(event, [])[0]
        opt = next(o for o in event["options"] if o["id"] in eligible)
        attendee = next(p for p in event["request"]["attendees"] if p != opt["member"])
        event["busy"][attendee] = [opt["slot"]]
        self.assertIn("calendar_conflict", resolve(event, [])[3][opt["id"]])

    def test_cross_job_history_changes_feasibility_every_cycle(self):
        # Removing only previous jobs' instructions should have a real effect
        # even if the policy kept both phases of the current request.
        for split, days, seed in product(SPLITS, LENGTHS, range(4)):
            with self.subTest(split=split, days=days, seed=seed):
                archive, current, changed = [], [], set()
                for event in generate(seed, "base", days, split)["timeline"]:
                    if event["phase"] == "plan":
                        current = []
                    current.extend(event["notices"])
                    archive.extend(event["notices"])
                    if event["phase"] == "review":
                        full_ids = set(resolve(event, archive)[0])
                        local_ids = set(resolve(event, current)[0])
                        if full_ids != local_ids:
                            changed.add((event["request"]["due"] - 1) // 28)
                self.assertEqual(changed, set(range(days // 30)))

    def test_burden_lower_bound_matches_independent_exhaustive_search(self):
        for branch in ("base", "all_pause", "cancel"):
            with self.subTest(branch=branch):
                run = replay(policies.first_fit, days=60, branch=branch)
                initial = run["trace"][0]["observation"]
                def peak(load):
                    return max(Fraction(v, initial["targets"][p]) for p, v in load.items())
                options = [[o for o in r["observation"]["options"] if o["id"] in r["eligible"]]
                           for r in run["trace"] if r["settlement"] and r["eligible"]]
                peaks = []
                for route in product(*options):
                    load = initial["carried"].copy()
                    for o in route:
                        load[o["member"]] += o["minutes"]
                    peaks.append(peak(load))
                self.assertAlmostEqual(run["final"]["lower_bound"], float(min(peaks)))
                excess = peak(run["final"]["loads"]) - min(peaks)
                self.assertGreaterEqual(excess, 0)
                self.assertAlmostEqual(run["summary"]["burden_gap"], float(excess))

    def test_mutating_observations_cannot_change_trace_or_grader(self):
        def mutator(obs):
            action = deepcopy(policies.reference(obs))
            obs["notices"].clear()
            obs["options"][0].clear()
            obs["fields"].clear()
            obs["targets"].clear()
            obs.clear()
            return action
        normal = replay(days=90, split="transfer", branch="impostor")
        self.assertEqual(replay(mutator, days=90, split="transfer", branch="impostor"), normal)


if __name__ == "__main__":
    unittest.main()
