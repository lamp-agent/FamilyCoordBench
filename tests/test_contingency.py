"""The model never sees the hidden branch. Verify observations as well as final totals."""
from copy import deepcopy
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from familycoordbench import contingency as c
from familycoordbench.analysis.contingency_bound import check_prefixes
from familycoordbench.records import json_bytes, manifest, read_log, write_log


class ForecastTests(unittest.TestCase):
    def test_rotation_changes_information_without_changing_the_people(self):
        weights = [c.forecast(1000, shift) for shift in range(3)]
        for member in weights[0]:
            self.assertEqual(sorted(w[member] for w in weights), [1, 3, 6])
        for invalid in (True, 1.0, -1, 3):
            with self.assertRaises(ValueError):
                c.forecast(1000, invalid)

    def test_receipt_order_and_eligibility_do_not_predict_the_departure(self):
        weights = c.forecast(1000, 0)
        early = {}
        for fault, leaving in product(c.FAULTS, weights):
            observations = []

            class Record:
                def __init__(self):
                    self.rule = c.Reference("forecast")

                def act(self, obs):
                    observations.append(deepcopy(obs))
                    return self.rule.act(obs)

            run = c.play(1000, weights, 12, fault, leaving, "en", agent=Record())
            before = [o for o in observations if o["minute"] < 14]
            self.assertTrue(before[-1]["receipts"])
            self.assertEqual(before, early.setdefault(fault, before))
            self.assertEqual(before[0]["withdrawal"], weights)
            self.assertTrue(all(o["task"]["candidates"] == sorted(weights) for o in observations))
            self.assertIn(leaving, observations[-1]["task"]["unavailable"])
            self.assertEqual(run["metrics"]["clean"], int(weights[leaving] != 1))
            self.assertEqual(run["metrics"]["missed_and_closed"], int(weights[leaving] == 1))
            self.assertEqual(run["metrics"]["excess_shares"], 0)
        cut = next(i for i, obs in enumerate(early["before"]) if obs["pending"])
        self.assertEqual(early["before"][:cut+1], early["after"][:cut+1])
        self.assertNotEqual(early["before"][cut+1], early["after"][cut+1])

    def test_incompatible_optima_are_achievable_separately_for_each_fault(self):
        spec = c.plan(home=1000)
        clean, aligned = [c._group(1000, 12, 0, rule, spec) for rule in ("forecast", "agreement")]
        for record in (clean, aligned):
            self.assertEqual(record["bounds_per_fault"]["pairs"], [[7, 7], [9, 0]])
            self.assertLess(record["histories"], sum(len(b["turns"]) for b in record["branches"]))
        self.assertEqual(clean["weighted"]["clean"], 18)
        self.assertEqual(clean["weighted"]["agreed_clean"], 0)
        self.assertEqual(aligned["weighted"]["clean"], 14)
        self.assertEqual(aligned["weighted"]["agreed_clean"], 14)
        branches = deepcopy(aligned["branches"])
        branches[1]["turns"][0]["action"] = {"op": "ask", "who": "other"}
        with self.assertRaisesRegex(ValueError, "same visible"):
            check_prefixes(branches)

    def test_all_policies_can_wait_if_the_sender_stays(self):
        for name in c.RULES:
            late = c._group(1000, 29, 0, name, c.plan(home=1000))
            score = late["weighted"]
            self.assertEqual(score["clean"], 20)
            self.assertEqual(score["agreed_clean"], 20)
            self.assertEqual(score["early_recipients"], 0)
            self.assertEqual(score["superseded_shares"], 0)

    def test_handoff_cannot_be_completed_by_waiting_or_warning(self):
        row = c._group(1000, 12, 0, "wait", c.plan(home=1000))
        self.assertEqual(row["weighted"]["alerts"], 20)
        for metric in ("clean", "served", "agreed_clean", "charged", "sent"):
            self.assertEqual(row["weighted"][metric], 0)

    def test_worker_replay_does_not_need_a_worker_and_discards_unknown_text(self):
        spec = c.plan(home=1000, label="candidate")

        class Guest:
            def act(self, obs):
                return {"op": "end"} if obs["minute"] else {"op": "unknown", "text": "do not save"}

        with patch.object(c, "Worker", side_effect=lambda *a, **k: c.nullcontext(Guest())) as start:
            result = c._group(1000, 12, 0, "candidate", spec, worker=["stub"])
            self.assertEqual(start.call_count, 6)
        self.assertNotIn("do not save", str(result))
        self.assertEqual(result["weighted"]["invalid"], 20)
        with patch.object(c, "Worker", side_effect=AssertionError):
            self.assertEqual(c._group(1000, 12, 0, "candidate", spec, saved=result), result)
            result["branches"][0]["turns"].pop()
            with self.assertRaisesRegex(ValueError, "short"):
                c._group(1000, 12, 0, "candidate", spec, saved=result)

    def test_archive_rejects_rewritten_actions_or_totals_even_with_new_digests(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "new run"
            result = c.run(folder, home=1000)
            self.assertEqual(c.verify(folder), result)
            self.assertEqual(result["episodes"], 144)
            self.assertEqual(result["tradeoffs"]["12"]["conflicting"], 1)
            self.assertEqual(result["totals"]["12"]["blind"]["clean"], 40)
            with self.assertRaisesRegex(ValueError, "plan.json"):
                c.verify(folder, full=True)
            original = list(read_log(folder / "episodes.jsonl.gz"))
            for name in ("observation", "metrics", "action", "branch", "weight"):
                entries = deepcopy(original)
                first = entries[0]
                branch = first["branches"][0]
                turn = branch["turns"][0]
                if name == "observation":
                    turn["observation"] = "e" * 64
                elif name == "metrics":
                    branch["metrics"]["charged"] += 1000
                elif name == "action":
                    turn["action"] = {"op": "end"}
                elif name == "branch":
                    first["branches"].reverse()
                else:
                    first["weighted"]["weight"] += 1
                new = Path(tmp) / "revised.gz"
                write_log(new, entries)
                new.replace(folder / "episodes.jsonl.gz")
                (folder / "manifest.json").write_bytes(json_bytes(manifest(folder, c.PROTOCOL, c.FILES)))
                with self.subTest(name=name), self.assertRaises(ValueError):
                    c.verify(folder)

    def test_invalid_labels_and_budget_rejected_before_a_session(self):
        for kwargs in ({"label": "agreement"}, {"label": "a b"}, {"timeout": 0}, {"timeout": False},
                       {"home": 2}, {"language": "de"}):
            with self.assertRaises(ValueError):
                c.plan(**kwargs)
