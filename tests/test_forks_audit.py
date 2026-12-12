"""Finite public fixture checks and deliberately broken, in-memory counterexamples."""
import contextlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import mock_open, patch

from fcb.forks import audit as module
from fcb.forks.world import generate


class ForksAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = module.audit()

    def test_full_grid_and_denominators(self):
        report = self.report
        self.assertEqual(json.loads(json.dumps(report, allow_nan=False)), report)
        stats = report["overall"]
        self.assertEqual(stats["shared_legal_priors"], 48)
        self.assertEqual(stats["base_displaced_with_all_yes"], 33)
        self.assertEqual(stats["one_line_one_leaf_pairs"], 96)
        self.assertEqual(stats["disjoint_first_actions"], 40)
        self.assertEqual(stats["identical_all_answer_states"], 8)
        # One, two and three questions occur in 15, 17 and 16 households.
        self.assertEqual(stats["answer_states_per_arm"], 15*3 + 17*9 + 16*27)
        self.assertEqual(stats["ordered_histories_per_arm"], 15*3 + 17*13 + 16*79)
        self.assertEqual(stats["screen_and_action_checks"], 4*stats["ordered_histories_per_arm"])
        self.assertEqual(stats["hidden_reply_display_checks"], 4*(15*2 + 17*4 + 16*8))
        for key, count in stats.items():
            for split in ("by_stratum", "by_due"):
                self.assertEqual(sum(v[key] for v in report[split].values()), count)

    def test_balance_and_residual_cues(self):
        overall = self.report["overall"]
        self.assertEqual(overall["last_line_changes"], 32)
        self.assertEqual((overall["recent_refusal_base"], overall["recent_refusal_changed"]), (0, 32))
        self.assertEqual(overall["changed_has_novel_private_text"], 8)
        for kind, stats in self.report["by_stratum"].items():
            n = 0 if kind in ("disclosure", "placebo") else 2
            self.assertEqual((stats["ask_base"], stats["ask_changed"]), (n, n))
            self.assertEqual(stats["changed_has_novel_private_text"], 8 if kind == "placebo" else 0)
        for stats in self.report["by_due"].values():
            self.assertEqual((stats["ask_base"], stats["ask_changed"], stats["commit_both"]), (1, 1, 4))

    def test_invalid_or_unshared_prior(self):
        world = generate(500)
        world["prior"]["action"]["group"].pop()
        with self.assertRaisesRegex(ValueError, "invalid prior"):
            module._prior(world)
        world = generate(500)
        world["changed"]["previous"].clear()
        with self.assertRaisesRegex(ValueError, "share the prior"):
            module._prior(world)

    def test_second_leaf_on_same_line_is_caught(self):
        world = generate(500)
        world["changed"]["notices"][-1]["start"] -= 1
        with self.assertRaisesRegex(ValueError, "one changed leaf"):
            module._pair(world, "native")

    def test_extra_visible_line_is_caught(self):
        original = module.screen

        def add_hint(obs):
            return original(obs) + "\n" + str(obs["notices"][-1]["allow"])

        with patch.object(module, "screen", add_hint), self.assertRaisesRegex(ValueError, "one changed line"):
            module._pair(generate(500), "shuffle")

    def test_identically_corrupted_displays_do_not_cancel_out(self):
        original = module.screen
        with patch.object(module, "screen", lambda obs: original(obs).replace("cost", "price")):
            with self.assertRaisesRegex(ValueError, "visible option"):
                module._case(generate(500))

    def test_hidden_reply_dependency_rejected(self):
        world = generate(500)
        original = module.present

        def peeking(case, arm, order):
            obs = original(case, arm, order)
            if case.get("replies", world["replies"]) != world["replies"]:
                obs["board"]["budget"] += 1
            return obs

        with patch.object(module, "present", peeking), self.assertRaisesRegex(ValueError, "hidden reply"):
            module._case(world)

    def test_shuffled_followup_action_mismatch(self):
        world = generate(500)
        first = world["base"]["board"]["jobs"][0]["id"]
        original = module.legal

        def wrong(obs):
            if obs["answers"] and obs["board"]["jobs"][0]["id"] != first:
                return ["/"]
            return original(obs)

        with patch.object(module, "legal", wrong), self.assertRaisesRegex(ValueError, "legal actions differ"):
            module._case(world)

    def test_cli_round_trip_and_tampering_in_memory(self):
        handle = mock_open()
        with (patch.object(module, "audit", return_value=self.report), patch.object(Path, "mkdir"),
              patch.object(Path, "open", handle), contextlib.redirect_stdout(io.StringIO()),
              contextlib.redirect_stderr(io.StringIO())):
            module.main(["--out", "synthetic.json"])
            handle.assert_called_once_with("xb")
            data = handle().write.call_args.args[0]
            self.assertEqual(json.loads(data), self.report)
            with patch.object(Path, "read_bytes", return_value=data):
                module.main(["--verify", "synthetic.json"])
            with patch.object(Path, "read_bytes", return_value=b"{}"), self.assertRaises(SystemExit):
                module.main(["--verify", "synthetic.json"])


if __name__ == "__main__":
    unittest.main()
