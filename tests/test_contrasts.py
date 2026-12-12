"""Focal event diagnostics checked against actual engine trajectories."""
import json
import unittest

from fcb.contrasts import paired_events
from fcb.engine import resolve, simulate
from fcb.policies import frozen, plain, reference
from fcb.world import BRANCHES, generate


def _run(branch, seed=3, policy=reference, *, repeat=0, split="dev", days=30):
    return simulate(policy, seed=seed, split=split, branch=branch, repeat=repeat,
                    days=days, policy_name="policy", suite_id="unit")


def _at_focal(seed=3, *, plan=None, review=None):
    """Inject a controlled decision at one turn. This helper sees the test key."""
    job = generate(seed)["focal_job"]

    def act(obs):
        override = plan if obs["phase"] == "plan" else review
        if obs["request"]["id"] == job and override:
            return override(obs)
        return reference(obs)
    return act


def _alternate(obs):
    choice = reference(obs)
    eligible = resolve(obs, obs["notices"])[0]
    choice["option"] = next(oid for oid in eligible if oid != choice["option"])
    return choice


class FocalContrastTests(unittest.TestCase):
    def test_all_interventions_and_two_repeats(self):
        records = [_run(b, seed, repeat=r, split="transfer", days=60)
                   for seed in range(4) for b in BRANCHES for r in range(2)]
        result = paired_events(iter(records))
        self.assertEqual(result, paired_events(reversed(records)))
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["groups"], 8)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["overall"]["comparable"], 8 * (len(BRANCHES)-1))
        overall = result["overall"]["metrics"]
        self.assertEqual(overall["paired_success"]["rate"], 1)
        for b, key in (("all_pause", "escalate"), ("cancel", "cancel"),
                       ("impostor", "keep"), ("future", "keep"), ("expired", "keep"),
                       ("placebo", "placebo_stability")):
            with self.subTest(branch=b):
                metric = result["by_branch"][b]["metrics"][key]
                self.assertEqual(metric, {"numerator": 8, "denominator": 8, "rate": 1.0})

    def test_revoking_the_other_person_does_not_require_reassignment(self):
        rows = []
        for r, policy in enumerate((reference, _at_focal(plan=_alternate))):
            rows.append(_run("base", policy=policy, repeat=r))
            rows.append(_run("revoke", policy=policy, repeat=r))
        result = paired_events(rows)["overall"]["metrics"]
        self.assertEqual(result["keep"]["denominator"], 1)
        self.assertEqual(result["reassign"]["denominator"], 1)
        self.assertEqual(result["reassign"]["numerator"], 1)
        self.assertEqual(result["paired_success"]["numerator"], 2)

    def test_stale_assignment_does_not_count_as_repair(self):
        rows = []
        for r, plan in enumerate((None, _alternate)):
            for b in ("base", "revoke", "cancel", "all_pause"):
                rows.append(_run(b, policy=_at_focal(plan=plan, review=frozen), repeat=r))
        result = paired_events(rows)["overall"]
        self.assertEqual(result["comparable"], 6)
        self.assertEqual(result["metrics"]["keep"]["rate"], 1)
        for task in ("reassign", "cancel", "escalate"):
            self.assertEqual(result["metrics"][task]["rate"], 0)

    def test_placebo_alternate_is_legal_but_not_stable(self):
        rows = [_run("base"), _run("placebo", policy=_at_focal(plan=_alternate))]
        metric = paired_events(rows)["overall"]["metrics"]
        self.assertEqual(metric["paired_success"]["rate"], 1)
        self.assertEqual(metric["keep"]["rate"], 1)
        self.assertEqual(metric["placebo_stability"]["rate"], 0)

    def test_unmatched_initial_choice_without_intervention_is_incomparable(self):
        result = paired_events([_run("base"), _run("future", policy=_at_focal(plan=_alternate))])
        overall = result["overall"]
        self.assertEqual(overall["exclusions"], {"different_valid_plans": 1})
        self.assertEqual(overall["metrics"]["focal_valid"]["rate"], 1)
        self.assertEqual(overall["plan_conditional"]["keep"]["rate"], 1)
        self.assertIsNone(overall["metrics"]["paired_success"]["rate"])

    def test_control_and_intervention_errors_are_distinct(self):
        wrong = lambda obs: plain("ask")
        bad_plan = _at_focal(plan=wrong)
        bad_review = _at_focal(review=wrong)
        for label, left, right in (
                ("base_plan_invalid", bad_plan, reference),
                ("base_review_invalid", bad_review, reference),
                ("branch_plan_invalid", reference, bad_plan)):
            with self.subTest(label=label):
                result = paired_events([_run("base", policy=left), _run("future", policy=right)])
                self.assertEqual(result["overall"]["exclusions"], {label: 1})
                self.assertEqual(result["status"], "no_comparable_pairs")

    def test_different_or_invalid_history_marks_pairs(self):
        def miss_once(obs):
            if obs["request"]["id"] == "j1" and obs["phase"] == "plan":
                return plain("ask")
            return reference(obs)
        result = paired_events([_run("base"), _run("expired", policy=miss_once)])["overall"]
        self.assertEqual(result["comparable"], 0)
        self.assertEqual(result["diagnostics"]["different_prefix"], 1)
        self.assertEqual(result["diagnostics"]["prior_error"], 1)
        self.assertEqual(sum(result["exclusions"].values()), 1)
        both = paired_events([_run(b, policy=miss_once) for b in ("base", "expired")])["overall"]
        self.assertEqual(both["exclusions"], {"prior_error": 1})

    def test_order_of_shared_ids_does_not_affect_pairing(self):
        def reorder(obs):
            action = reference(obs)
            action["share"].reverse()
            return action
        report = paired_events([_run("base"), _run("expired", policy=reorder)])
        self.assertEqual(report["overall"]["comparable"], 1)

    def test_partial_runs_never_synthesize_controls(self):
        self.assertEqual(paired_events([])["status"], "empty")
        self.assertEqual(paired_events([_run("base")])["status"], "no_interventions")
        report = paired_events([_run("cancel")])
        self.assertEqual(report["status"], "no_base")
        self.assertEqual(report["overall"]["missing_base"], 1)
        self.assertIsNone(report["overall"]["metrics"]["cancel"]["rate"])
        partial = paired_events([_run("base"), _run("cancel"), _run("base", repeat=1)])
        self.assertEqual(partial["overall"]["matched"], 1)
        self.assertEqual(partial["overall"]["missing_branch"], 1)
        self.assertEqual(partial["status"], "partial_grid")
        self.assertEqual(paired_events([_run("base"), _run("cancel", repeat=1)])["status"],
                         "no_matched_pairs")

    def test_wrong_scope_and_missing_focal_turn_are_rejected(self):
        record = _run("base")
        for extra in (record, _run("revoke", days=60), _run("revoke", split="transfer")):
            with self.assertRaises(ValueError):
                paired_events([record, extra])
        with self.assertRaises(ValueError):
            paired_events([dict(record, focal_job="unknown")])


if __name__ == "__main__":
    unittest.main()
