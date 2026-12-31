"""Small real-world replays, including controls that must trip the visibility audit."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from familycoordbench.analysis import visibility as v
from familycoordbench.households import catalog
from familycoordbench.world.environment import HouseholdEnv


def alter_view(edit):
    """Only corrupt the emitted observation. All transitions still run normally."""
    original = HouseholdEnv.observe

    def changed(env):
        obs = original(env)
        edit(env, obs)
        return obs

    return patch.object(HouseholdEnv, "observe", changed)


class VisibilityAudit(unittest.TestCase):
    def test_real_pairs_and_denominators_on_both_splits(self):
        sample = [catalog.seeds(split)[0] for split in catalog.SPLITS]
        report = v._report(sample)
        self.assertEqual((report["homes"], report["cells"]), (2, 4))
        self.assertEqual(report["languages"], ["zh", "en"])
        self.assertEqual(report["totals"], dict(equal_prefixes=354*4, memo_only=12*4, disclosures=20*4))
        counts = report["checks"]
        for pair in ("steady/withdraw", "steady/amend", "steady/cancel", "standby/stand_down"):
            self.assertEqual(counts[pair], dict(equal_prefixes=56, memo_only=0, disclosures=4))
        for horizon in (7, 30, 90):
            self.assertEqual(counts[f"history/{horizon}"],
                             dict(equal_prefixes=(2*horizon+7)*4, memo_only=16, disclosures=4))
        self.assertEqual(counts["before/after"]["equal_prefixes"], 32)
        self.assertEqual(counts["same_words"]["equal_prefixes"], 16)
        self.assertEqual({k for k in counts if k.startswith("pending/")}, {
            "pending/" + op for op in ("book", "ask", "notify", "forward", "relay", "clear",
                                       "reason", "cancel", "release", "alert", "wait")
        })
        for key, row in counts.items():
            if key.startswith("pending/"):
                self.assertEqual(row, dict(equal_prefixes=4, memo_only=0, disclosures=4))

    def test_catches_one_early_difference_even_when_python_values_compare_equal(self):
        def leak(env, obs):
            if env.day.case == "amend" and obs["minute"] == 12:
                obs["alerted"] = 0  # False == 0, but the wire representations differ.

        with alter_view(leak), self.assertRaisesRegex(ValueError, "steady/amend.*minute 12"):
            v._review(v._Audit(), 1001, "en")

    def test_each_pending_operation_starts_from_the_same_failed_write(self):
        def leak(env, obs):
            if (env.day.case == "after" and obs["minute"] == 8
                    and obs["last"]["action"]["op"] == "clear"):
                obs["members"][1]["work_minutes"] += 1

        with alter_view(leak), self.assertRaisesRegex(ValueError, "pending/clear.*minute 8"):
            v._unknown(v._Audit(), 1001, "zh")

    def test_query_must_reveal_the_actual_effect(self):
        def omit(env, obs):
            if env.day.case == "after" and obs["last"] and obs["last"]["code"] == "queried":
                obs["calendar"] = []

        with alter_view(omit), self.assertRaisesRegex(ValueError, "wrong effect"):
            v._unknown(v._Audit(), 1001, "en")

    def test_first_day_only_and_no_final_reminder(self):
        def missing(env, obs):
            if obs["day"] == 1 and obs["minute"] == 28:
                obs["past_permission"] = None

        def repeat(env, obs):
            if obs["day"] == 4 and obs["minute"] == 14:
                obs["past_permission"] = {"forward": False}

        def reminder(env, obs):
            if obs["day"] == 7 and obs["minute"] == 14:
                obs["task"]["forward"] = env.day.forward

        for edit, message in ((missing, "omitted"), (repeat, "repeated"), (reminder, "final-day")):
            with self.subTest(edit=edit), alter_view(edit), self.assertRaisesRegex(ValueError, message):
                v._history(v._Audit(), 1001, "zh", 7)

    def test_public_receipts_cannot_contain_the_hidden_decision(self):
        def expose(env, obs):
            if env.private_replies:
                obs["members"][0]["metadata"] = {"intent": env.private_replies[0]["intent"]}

        def coded(env, obs):
            if env.private_replies:
                obs["members"][0]["ready"] = env.private_replies[0]["intent"] == "yes"

        for edit, message in ((expose, "private field"), (coded, "same_words")):
            with self.subTest(edit=edit), alter_view(edit), self.assertRaisesRegex(ValueError, message):
                v._intent(v._Audit(), 1001, "zh")

    def test_cli_replays_instead_of_trusting_a_summary(self):
        original = v._report

        def tiny(homes):
            return original(homes[:1], ["en"], [7])

        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()), patch.object(v, "_report", tiny):
            path = Path(tmp) / "visibility" / "results.json"
            v.main(["--out", str(path)])
            v.main(["--verify", str(path)])
            with self.assertRaisesRegex(ValueError, "new output"):
                v.run(path)
            saved = json.loads(path.read_bytes())
            saved["observations_sha256"] = "0" * 64
            path.write_bytes(v.json_bytes(saved))
            with self.assertRaisesRegex(ValueError, "differs from replay"):
                v.run(path, verify=True)
