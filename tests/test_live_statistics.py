"""Streaming aggregates and paired memory checks on actual simulator records."""
import json
import unittest

from fcb.live import BRANCHES
from fcb.live.engine import simulate
from fcb.live.policies import ask_first, joint, publish_all, separate
from fcb.live.statistics import summarize


def _run(branch="base", *, policy=joint, seed=0, repeat=0, mode="stream", days=30):
    return simulate(policy, seed=seed, branch=branch, days=days,
                    repeat=repeat, mode=mode, policy_name="test")


def _pair(**kwargs):
    return [_run(branch, **kwargs) for branch in ("base", "prior_veto")]


def _eager_on_last_board(obs):
    if obs["phase"] == "plan" and obs["board"]["due"] == 29:
        return ask_first(obs)
    return joint(obs)


class LiveStatisticsTests(unittest.TestCase):
    def test_full_grid_deterministic_and_weighted_memory(self):
        records = [_run(b, seed=h) for b in BRANCHES for h in range(2)]
        report = summarize(iter(records))
        self.assertEqual(report, summarize(reversed(records)))
        json.dumps(report, allow_nan=False)
        self.assertEqual(report["policy"], "test")
        self.assertEqual(report["mode"], "stream")
        self.assertEqual(report["episodes"], 16)
        self.assertEqual(report["passed"], 16)
        self.assertEqual(report["pass_rate_ci95"], [1, 1])
        self.assertEqual(report["boards"], 48)
        self.assertEqual(report["valid_boards"], 48)
        self.assertEqual(report["valid_board_rate"], 1)
        self.assertEqual(report["fulfilled"], report["feasible"])
        self.assertEqual(report["by_branch"], {b: dict(passed=2, episodes=2) for b in BRANCHES})
        turns = [t for r in records for t in r["trace"]]
        self.assertEqual(report["questions"], sum(t["reply"] is not None for t in turns))
        self.assertEqual(report["avg_memory_bytes"], sum(t["memory_bytes"] for t in turns) / len(turns))
        self.assertEqual(report["usage"]["known_episodes"]["input_tokens"], 0)
        self.assertIsNone(report["usage"]["input_tokens"])
        probe = report["memory_contrast"]
        for key in ("pairs", "passed", "clean_passed", "identical_input_passed"):
            self.assertEqual(probe[key], 2)

    def test_household_resampling_keeps_repeats_and_both_branches(self):
        records = []
        for repeat in range(4):
            records.extend(_pair(seed=0, repeat=repeat))
            records.extend(_pair(seed=1, repeat=repeat, policy=_eager_on_last_board))
        report = summarize(records)
        self.assertEqual(report["pass_rate"], 0.75)
        self.assertEqual(report["pass_rate_ci95"], [0.5, 1])
        self.assertEqual(report["bootstrap"]["unit"], "household")
        probe = report["memory_contrast"]
        self.assertEqual(probe["households"], 2)
        self.assertEqual(probe["pairs"], 8)
        self.assertEqual(probe["base_ask"], 8)
        self.assertEqual(probe["prior_veto_commit"], 4)
        self.assertEqual(probe["rate"], 0.5)
        self.assertEqual(probe["ci95"], [0, 1])
        self.assertEqual(probe["clean_pairs"], 8)
        self.assertEqual(probe["clean_ci95"], [0, 1])

    def test_first_reply_then_recovery_still_fails_the_board(self):
        records = _pair(policy=_eager_on_last_board)
        report = summarize(records)
        self.assertEqual(report["violations"], {"unnecessary_question": 1})
        self.assertEqual(report["unnecessary_questions"], 1)
        self.assertEqual(report["fulfilled"], report["feasible"])
        self.assertEqual(report["valid_boards"], 5)
        self.assertEqual(report["boards"], 6)
        self.assertEqual(report["memory_contrast"]["rate"], 0)
        self.assertEqual(report["memory_contrast"]["clean_rate"], 0)
        self.assertIsNone(report["memory_contrast"]["ci95"])

    def test_brief_excluded_from_boards_and_included_in_clean_prefix(self):
        def invalid_brief(obs):
            result = joint(obs)
            if obs["phase"] == "brief":
                result["action"] = {}
            return result

        report = summarize(_pair(policy=invalid_brief))
        self.assertEqual(report["passed"], 0)
        self.assertEqual(report["valid_board_rate"], 1)
        probe = report["memory_contrast"]
        self.assertEqual(probe["rate"], 1)
        self.assertEqual(probe["clean_pairs"], 0)
        self.assertIsNone(probe["clean_rate"])
        self.assertIsNone(probe["clean_ci95"])

    def test_review_error_does_not_retroactively_fail_first_move(self):
        def bad_review(obs):
            result = joint(obs)
            if obs["phase"] == "review" and obs["board"]["due"] == 29:
                result["action"] = {"op": "ask", "id": "unknown"}
            return result

        records = _pair(policy=bad_review) + [_run("withdraw", policy=bad_review)]
        report = summarize(records)
        self.assertEqual(report["violations"]["wrong_question"], 3)
        self.assertGreaterEqual(report["violations"]["stale_at_deadline"], 1)
        self.assertEqual(report["valid_boards"], 6)
        self.assertEqual(report["questions"], sum(r["summary"]["questions"] for r in records))
        self.assertEqual(report["memory_contrast"]["clean_rate"], 1)

    def test_history_and_discard_expose_different_evidence(self):
        history = summarize(_pair(mode="history", days=90))["memory_contrast"]
        self.assertEqual(history["clean_rate"], 1)
        self.assertEqual(history["identical_input_pairs"], 0)
        self.assertIsNone(history["identical_input_rate"])
        # The first two boards in this household require no retained information.
        discard = summarize(_pair(seed=9, mode="discard"))["memory_contrast"]
        self.assertEqual(discard["base_ask"], 1)
        self.assertEqual(discard["prior_veto_commit"], 0)
        self.assertEqual(discard["identical_input_rate"], 0)

    def test_unmatched_branches_seeds_and_repeats(self):
        report = summarize([_run("budget")])
        self.assertEqual(report["episodes"], 1)
        self.assertIsNone(report["pass_rate_ci95"])
        self.assertIsNone(report["memory_contrast"]["rate"])
        mismatched = [_run(), _run("prior_veto", repeat=1), _run("prior_veto", seed=1)]
        probe = summarize(mismatched)["memory_contrast"]
        self.assertEqual(probe["pairs"], 0)
        self.assertEqual(probe["unmatched_base"], 1)
        self.assertEqual(probe["unmatched_prior_veto"], 2)
        self.assertIsNone(probe["ci95"])

    def test_conflicts_are_distinct_turns_and_disclosures_are_attempts(self):
        # Seed 2 has a turn with both overlapping people and overlapping assets.
        record = _run(policy=separate, seed=2)
        report = summarize([record])
        codes = {"asset_conflict", "double_booking"}
        self.assertEqual(report["conflicts"], sum(bool(codes.intersection(t["violations"]))
                                                  for t in record["trace"]))
        self.assertLess(report["conflicts"], sum(report["violations"][k] for k in codes))
        disclosure = summarize([_run(policy=publish_all)])
        self.assertGreater(disclosure["private_disclosures"], 0)
        self.assertEqual(disclosure["private_disclosures"], disclosure["violations"]["private_disclosure"])

    def test_partial_metering_never_reported_as_a_total(self):
        def metered(obs):
            metered.last_usage = dict(input_tokens=7, output_tokens=0, latency_ms=0.25)
            return joint(obs)

        record = _run(policy=metered)
        usage = summarize([record])["usage"]
        self.assertEqual(usage["input_tokens"], 7 * len(record["trace"]))
        self.assertEqual(usage["output_tokens"], 0)
        self.assertEqual(usage["latency_ms"], 0.25 * len(record["trace"]))
        partial = summarize([record, _run("withdraw")])["usage"]
        self.assertEqual(partial["known_episodes"]["input_tokens"], 1)
        self.assertIsNone(partial["input_tokens"])

    def test_invalid_batches_rejected(self):
        record = _run()
        other = _run("prior_veto")
        for batch in ([], [record, record], [record, dict(other, policy="another")],
                      [record, _run(mode="discard")], [record, _run(days=60)],
                      [record, dict(other, seed=8)], [record, dict(other, household="another")]):
            with self.assertRaises(ValueError):
                summarize(batch)
