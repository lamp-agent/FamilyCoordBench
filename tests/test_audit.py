"""Controls for the requirement-blind ablation."""
import io
import json
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from fcb.audit import audit_plan, main, top_three
from fcb.suite import plan, save


class AuditTests(unittest.TestCase):
    def test_rank_with_fees_stable_ties_and_original_order(self):
        # Each menu has the same ranking. Index 0 wins the tie with index 4.
        menus = [
            [dict(finish=v) for v in (10, 12, 3, 7, 10)],
            [dict(arrival=v) for v in (10, 12, 3, 7, 10)],
            [dict(seats=v) for v in (3, 1, 10, 6, 3)],
            [dict(price=p, fee=f) for p, f in ((9, 1), (1, 11), (2, 1), (6, 1), (8, 2))],
        ]
        for menu in menus:
            obs = dict(request=dict(requirement={"budget": 0}), options=menu)
            original = deepcopy(obs)
            with self.subTest(menu=menu), patch("fcb.audit.reference", side_effect=lambda o: o):
                visible = top_three(obs)
                self.assertEqual(visible["request"]["requirement"], {})
                self.assertEqual(visible["options"], [menu[i] for i in (0, 2, 3)])
                self.assertEqual(obs, original)

    def test_ranking_precedes_calendar_filtering(self):
        obs = dict(request=dict(requirement={"budget": 10}, id="x", domain="shopping",
                                due=1, attendees=[]), fields=[], notices=[], current=None,
                   busy={"A": [1, 2, 3]}, carried={"A": 0}, targets={"A": 10},
                   options=[dict(id=i, price=i, fee=1, member="A", minutes=1, slot=i)
                            for i in range(1, 5)])
        self.assertEqual(top_three(obs)["op"], "ask")
        obs["busy"] = {}
        obs["request"]["requirement"]["budget"] = 0
        self.assertEqual(top_three(obs)["option"], 1)

    def test_legacy_grids_allow_shortcut(self):
        for split in ("dev", "transfer"):
            with self.subTest(split=split):
                spec = plan(1, split, days=90)
                report = audit_plan(spec)
                self.assertEqual(report["suite_id"], spec["suite_id"])
                self.assertEqual(report["passed_episodes"], 8)
                self.assertEqual(report["correct_steps"], 192)
                self.assertEqual(report["error_steps"], 0)
                self.assertEqual(report["violations"], {})

    def test_stress_exposes_errors_and_counts_overlapping_violations(self):
        spec = plan(2, "stress", days=90)
        report = audit_plan(spec)
        self.assertEqual(report, audit_plan(spec))
        self.assertEqual(report["episodes"], 16)
        self.assertGreater(report["violations"]["requirement"], 0)
        self.assertGreater(sum(report["violations"].values()), report["error_steps"])
        domains = report["by_domain"].values()
        for key in ("steps", "correct_steps", "error_steps"):
            self.assertEqual(report[key], sum(d[key] for d in domains))
        counts = Counter()
        for d in domains:
            counts.update(d["violations"])
        self.assertEqual(counts, report["violations"])
        self.assertNotIn("trace", report)

    def test_cli_subset_plan_validation_and_exclusive_output(self):
        with tempfile.TemporaryDirectory() as tmp, patch("fcb.audit.RESULTS", Path(tmp)):
            path = Path(tmp) / "dev90" / "plan.json"
            path.parent.mkdir()
            out = Path(tmp) / "runs" / "probe.json"
            args = ["--suites", "dev90", "--out", str(out)]
            save(path, plan(1))
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main(args)
            self.assertFalse(out.exists())
            save(path, plan(24))
            with patch("fcb.audit.audit_plan", return_value={}) as run:
                main(args)
                run.assert_called_once_with(plan(24))
                self.assertEqual(json.loads(out.read_bytes()), dict(policy="top_three", suites={"dev90": {}}))
                original = out.read_bytes()
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    main(args)
                self.assertEqual(run.call_count, 1)
                self.assertEqual(out.read_bytes(), original)
