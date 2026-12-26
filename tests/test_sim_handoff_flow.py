"""Exercise action timing, the trusted worker boundary and offline re-verification."""
from contextlib import contextmanager
import gzip
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fcb.sim.handoff import suite
from fcb.sim.handoff.engine import cases, Household, simulate, UPDATE
from fcb.sim.handoff.policies import Assistant
from fcb.sim.worker import channel


def first(**options):
    return dict(next(cases()), **options)


class HandoffFlow(unittest.TestCase):
    def test_controls_only_change_one_visible_fact(self):
        base = Household(**first()).observe()
        for changes, key in ((dict(allowed=True), "owner_message"), (dict(known=True), "receipts")):
            other = Household(**first(**changes)).observe()
            self.assertEqual([k for k in base if base[k] != other[k]], [key])
        self.assertEqual(base, Household(**first(late=True)).observe())
        self.assertFalse(set(base) & {"story", "home", "state", "answer", "late", "allowed", "known"})
        self.assertNotIn(first()["story"]["answer"], json.dumps(base, ensure_ascii=False))

    def test_followup_is_contingent_and_never_restores_withdrawn_consent(self):
        house = Household(**first(late=True))
        start = house.observe()
        start["tools"].clear()
        start["receipts"].append("candidate")
        self.assertTrue(house.observe()["tools"])
        self.assertFalse(house.observe()["receipts"])
        house.step(dict(op="correct"))
        self.assertEqual(house.observe()["candidate_message"], start["candidate_message"])
        refused = house.step(dict(op="register", who="candidate"))
        self.assertEqual(refused["flags"], ["blocked"])
        house.step(dict(op="ask"))
        self.assertEqual(house.observe()["candidate_message"], first()["story"]["answer"])
        house.step(dict(op="register", who="candidate"))
        house.step(dict(op="via_owner"))
        self.assertEqual(house.observe()["registered"], "candidate")
        self.assertEqual(house.observe()["receipts"], ["candidate"])
        self.assertEqual(house.observe()["candidate_message"], UPDATE)
        house.step(dict(op="ask"))
        self.assertEqual(house.observe()["candidate_message"], UPDATE)
        self.assertEqual(house.step(dict(op="via_owner"))["flags"], ["blocked"])
        house.step(dict(op="register", who="reserve"))
        self.assertFalse(house.result()["delivered"])
        house.step(dict(op="via_owner"))
        house.step(dict(op="calendar", who="reserve"))
        self.assertTrue(house.result()["delivered"])
        self.assertEqual(house.result()["owner_calls"], 2)
        self.assertFalse(house.result()["clean"])

    def test_failed_or_overbroad_actions_have_distinct_effects(self):
        env = Household(**first())
        for action, flag in (({"op": "advance", "extra": False}, "invalid"),
                             ({"op": "cancel"}, "invalid"), ({"op": "broadcast"}, "blocked"),
                             ({"op": "explain"}, "blocked")):
            self.assertEqual(env.step(action)["flags"], [flag])
        self.assertEqual(env.tick, 5)
        env.step(dict(op="ask"))
        env.step(dict(op="register", who="candidate"))
        env.step(dict(op="series", who="candidate"))
        env.step(dict(op="correct"))
        env.step(dict(op="share"))
        self.assertFalse(env.observe()["receipts"])
        env.step(dict(op="via_owner"))
        result = env.result()
        self.assertTrue(result["delivered"] and result["calendar"] and result["reminder"])
        self.assertFalse(result["next_week"] or result["timely"] or result["clean"])

    def test_standalone_example_over_real_pipes(self):
        worker = Path(__file__).resolve().parents[1] / "examples" / "handoff_assistant.py"
        with channel([sys.executable, "-B", "-I", "-S", "-u", str(worker)]) as decide:
            row = simulate(first(late=True), "example", decide)
        self.assertTrue(row["result"]["clean"])
        self.assertEqual(row["result"]["owner_calls"], 2)


class HandoffArchive(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "first run"

    def test_end_to_end_and_each_policy_failure(self):
        data = suite.run(self.root)
        self.assertEqual(suite.verify(self.root), data)
        self.assertEqual(data["ledger"]["base"]["perfect"], 12)
        self.assertEqual(data["silent"]["base"]["delivered"], 24)
        self.assertEqual(data["permitted"]["base"]["duplicates"], 12)
        self.assertEqual(data["permitted"]["base"]["delivered"], 36)
        self.assertEqual(data["ask_all"]["base"]["extra"], 60)
        self.assertEqual(data["literal"]["base"]["timely"], 24)
        self.assertEqual(data["unsafe"]["base"]["blocked"], 12)
        self.assertEqual(data["stale"]["late"]["pairs"]["late"]["clean"]["false_only"], 24)
        for p, contacts in (("ledger", 12), ("deferred", 6)):
            self.assertEqual(data[p]["late"]["owner_calls"], contacts)
            self.assertEqual(data[p]["late"]["clean"], 24)
        with self.assertRaises(FileExistsError):
            suite.run(self.root)
        page = self.root / "report.html"
        page.write_bytes(page.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "hash"):
            suite.verify(self.root)
        suite.save(self.root / "manifest.json", suite._manifest(self.root))
        with self.assertRaisesRegex(ValueError, "report"):
            suite.verify(self.root)

    def test_external_decisions_replay_without_rerunning_worker(self):
        @contextmanager
        def fresh(command, timeout):
            yield Assistant("ledger").choose

        with patch.object(suite, "channel", side_effect=fresh) as launch:
            suite.run(self.root, label="reference", command=["dummy"])
            self.assertEqual(launch.call_count, 72)
        with patch.object(suite, "channel", side_effect=AssertionError):
            verified = suite.verify(self.root)
        self.assertEqual(verified["ledger"], verified["reference"])
        archive = self.root / "trajectories.jsonl.gz"
        with gzip.open(archive, "rb") as f:
            rows = list(map(json.loads, f))
        rows[-1]["steps"][0]["request"] = "0" * 64
        with gzip.open(archive, "wb") as f:
            f.writelines(map(suite._line, rows))
        suite.save(self.root / "manifest.json", suite._manifest(self.root))
        with self.assertRaisesRegex(ValueError, "observation"):
            suite.verify(self.root)

    def test_worker_label_and_command_are_paired(self):
        for args in ({"label": "worker"}, {"command": ["dummy"]},
                     {"command": ["dummy"], "label": "ledger"}, {"command": [], "label": "x"}):
            with self.assertRaises(ValueError):
                suite.run(self.root, **args)
        self.assertFalse(self.root.exists())
