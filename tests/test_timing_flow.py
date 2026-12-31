from copy import deepcopy
from itertools import product
from pathlib import Path
import sys
import tempfile
import unittest

from fcb.sim.worker import channel
from familycoordbench.records import json_bytes, manifest
from familycoordbench.timing.design import STORIES, UPDATE, scenarios
from familycoordbench.timing.engine import Clock, run_clock
from familycoordbench.timing.policies import Policy
from familycoordbench.timing import study


def case(**kw):
    return dict(next(scenarios()), **kw)


def apply(clock, *ops):
    for op in ops:
        clock.step(op if isinstance(op, dict) else {"op": op})


class TimedStudy(unittest.TestCase):
    def test_design_and_all_hindsight_certificates(self):
        self.assertEqual(study.plan()["cases"], 144)
        cert = study.certificate()
        self.assertEqual(sum(r["actions"] is None for r in cert), 12)
        self.assertTrue(all(not r["case"]["shock"] or r["case"]["short"]
                            for r in cert if not r["actions"]))

    def test_no_information_about_future_shock_or_hidden_cutoff(self):
        for h in STORIES:
            visible = []
            for short, shock in product((False, True), repeat=2):
                inputs = []
                policy = Policy("adaptive")
                def observe(view):
                    inputs.append(view)
                    return policy.choose(view)
                run_clock(case(home=h, notice=False, short=short, shock=shock), observe)
                visible.append(inputs)
            self.assertTrue(all(a[:6] == visible[0][:6] for a in visible))
            self.assertEqual(len({str(a[6]) for a in visible}), 4)
            self.assertFalse(set(visible[0][0]) & {"home", "short", "shock", "route", "feasible"})

    def test_arrivals_and_withdrawal_are_ordered(self):
        env = Clock(case(shock=True))
        apply(env, "ask")
        self.assertEqual(env.observe()["pending"][0]["due"], 2)
        self.assertEqual(env.observe()["events"][-1]["kind"], "read")
        apply(env, "correct", {"op": "register", "who": "candidate"},
              {"op": "calendar", "who": "candidate"}, "via_owner")
        self.assertFalse(env.observe()["receipts"])
        apply(env, "wait")
        self.assertEqual(env.observe()["receipts"], ["candidate"])
        self.assertEqual(env.observe()["candidate_message"], UPDATE)
        self.assertEqual([e["kind"] for e in env.events], ["receipt", "close", "withdraw"])
        apply(env, {"op": "register", "who": "reserve"},
              {"op": "calendar", "who": "reserve"}, "alert", "wait", "wait", "wait")
        self.assertTrue(env.outcome()["escalated"])
        self.assertFalse(env.outcome()["ready"])

    def test_delayed_confirmation_cannot_undo_a_newer_withdrawal(self):
        env = Clock(case(shock=True))
        apply(env, *(["wait"] * 5), "ask", "wait")
        self.assertEqual(env.observe()["candidate_message"], UPDATE)
        self.assertEqual(env.helper, "reserve")
        self.assertFalse(env.timely)

    def test_late_send_does_not_create_receipt_or_backdate_readiness(self):
        for send, moment, expected in (("via_owner", 4, True), ("via_owner", 5, False),
                                       ("via_owner", 6, False), ("share", 11, True)):
            env = Clock(case(home=801, route="direct" if send == "share" else "owner"))
            apply(env, {"op": "register", "who": "candidate"})
            apply(env, *(["wait"] * (moment - 1)), send, *(["wait"] * (11 - moment)))
            self.assertEqual(env.outcome()["ready"], expected)
            self.assertEqual(env.outcome()["stale"], 1)
            self.assertFalse(env.outcome()["served"])
            with self.assertRaises(ValueError):
                env.step({"op": "wait"})

    def test_primary_and_negative_controls(self):
        rows = list(study._collect(None))
        totals, pairs = study.summarize(rows)
        self.assertEqual(len(rows), 1008)
        self.assertEqual(totals["defer"]["owner"]["served"], 24)
        self.assertEqual(totals["defer"]["direct"]["served"], 48)
        self.assertEqual(totals["quiet"]["reserve"]["served"], 24)
        self.assertEqual(totals["optimistic"]["owner"]["unannounced_cutoff_loss"], 6)
        self.assertEqual(totals["optimistic"]["owner"]["known_cutoff_loss"], 0)
        for name, requests in (("adaptive", 54), ("early", 60)):
            r = totals[name]["owner"]
            self.assertEqual((r["served"], r["impossible_alerted"], r["owner_calls"]),
                             (36, 12, requests))
        self.assertEqual(pairs["adaptive"]["owner"]["contrasts"]["hidden"]["same_inputs_before_review"], 12)
        self.assertEqual(pairs["adaptive"]["owner"]["contrasts"]["announced"]["same_actions_before_review"], 0)
        with self.assertRaises(ValueError):
            study.summarize(rows[:-1])
        with self.assertRaises(ValueError):
            study.summarize(rows + rows[:1])

    def test_isolated_worker_and_replay_do_not_need_hidden_inputs(self):
        script = Path(__file__).resolve().parents[1] / "examples" / "timing_assistant.py"
        with channel([sys.executable, "-B", "-I", "-S", "-u", str(script)]) as choose:
            row = study.episode(case(shock=True), "standalone", choose)
        self.assertTrue(row["result"]["clean"] and row["result"]["escalated"])
        self.assertEqual(study.episode(row["case"], "standalone", study._recorded(row)), row)
        damaged = deepcopy(row)
        damaged["steps"][4]["request"] = ""
        with self.assertRaises(ValueError):
            study.episode(row["case"], "standalone", study._recorded(damaged))

    def test_full_archive_and_altered_scores(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "test run"
            expected = study.process(root)
            self.assertEqual(expected, study.process(root, verify=True))
            with self.assertRaises(FileExistsError):
                study.process(root)
            (root / "pairs.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "manifest"):
                study.process(root, verify=True)
            (root / "manifest.json").write_bytes(json_bytes(manifest(root, study.PROTOCOL, study.FILES)))
            with self.assertRaisesRegex(ValueError, "pairs"):
                study.process(root, verify=True)
