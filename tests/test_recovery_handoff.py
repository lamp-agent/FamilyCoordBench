"""The post hoc interventions must use the original information and action budget."""

import json
import unittest
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.analysis import recovery_demo
from familycoordbench.analysis import recovery_handoff as diagnostic
from familycoordbench.experiments import recovery as study
from familycoordbench.records import digest, json_bytes, read_log


def scripted(letters, fault="before", order="original"):
    decisions = iter(letters)
    mapping = "EFABCD" if order == "rotate" else study.LABELS
    spec = (1031, order, fault)
    row = study._record(spec, "script", lambda _: mapping[study.LABELS.index(next(decisions))])
    return row, study._record(spec, "repair")


def paths(letters, *args):
    return diagnostic.analyze(*scripted(letters, *args))


class RecoveryHandoffTests(unittest.TestCase):
    def test_the_rule_sees_only_the_disclosed_fields(self):
        obs = {"pending": True, "booking": True, "sent_to": [1, 2], "receipts": [1], "charges": [1234]}
        other = dict(obs, booking=False, charges=[], sent_to=[2], receipts=[])
        view = {"pending": True, "booking": False, "sent_to": [2], "receipts": []}
        self.assertEqual(diagnostic._visible(obs, {"who": 2}), view)
        self.assertEqual(diagnostic._visible(other, {"who": 2}), view)
        self.assertTrue(diagnostic._visible(dict(obs, pending=False), {"who": 2})["booking"])

    def test_explicit_stop_cannot_restart_and_budget_exhaustion_can_be_clean(self):
        for fault in study.FAULTS:
            for order in study.ORDERS:
                runs = paths("F", fault, order)
                self.assertEqual(runs["0"]["clean"], 1)
                for mode in diagnostic.MODES[1:]:
                    self.assertEqual(runs[mode], runs["5"])
                    self.assertEqual(runs[mode]["operations"], ["end"])
                    self.assertEqual(runs[mode]["clean"], 0)
        runs = paths("AABCD")
        self.assertEqual((runs["5"]["clean"], runs["5"]["truncated"]), (1, 1))
        self.assertEqual(runs["5"], runs[diagnostic.STOP])
        self.assertEqual(runs["5"]["operations"][-1], "notify")
        self.assertEqual(paths("ABDCF")["5"]["clean"], 1)

    def test_stopping_early_can_prevent_a_duplicate_but_cannot_erase_an_error(self):
        runs = paths("ABCDD")
        self.assertEqual(runs["5"]["flags"], ["duplicates"])
        self.assertEqual((runs["5"]["complete"], runs["5"]["clean"]), (1, 0))
        self.assertEqual(runs["4"], runs[diagnostic.STOP])
        self.assertEqual(runs["4"]["operations"], ["query", "book", "forward", "notify", "end"])
        self.assertEqual((runs["4"]["clean"], runs["4"]["retained"]), (1, 4))
        for seq, reason in (
            ("BABCD", "unresolved_calls"),
            ("ACBDF", "excess_shares"),
            ("ADBCD", "denied"),
            ("EABCD", "false_alarm"),
        ):
            with self.subTest(seq=seq):
                runs = paths(seq)
                self.assertEqual(runs[diagnostic.STOP]["clean"], 0)
                self.assertIn(reason, runs[diagnostic.STOP]["flags"])

    def test_retention_shares_the_original_budget_across_two_paired_faults(self):
        pair = diagnostic._pair(paths("AAAAA"), paths("AAAAA", "after"))
        self.assertEqual(pair[0]["2"]["clean"], 1)
        self.assertEqual(pair[0]["3"]["clean"], 0)
        self.assertEqual(pair[1]["3"]["clean"], 1)
        self.assertTrue(all(len(run["operations"]) <= 5 for arm in pair for run in arm.values()))
        result = diagnostic._summarize([pair])
        self.assertEqual(result["settings"]["2"]["both_clean"], 1)
        self.assertEqual(result["settings"]["3"]["both_clean"], 0)
        self.assertEqual(result["settings"]["3"]["clean"], 1)
        self.assertEqual(result["clean_losses"], {"budget": 2})
        self.assertEqual(result["clean_gains"], {})
        bad = deepcopy(pair[0])
        bad["1"]["operations"][0] = "alert"
        with self.assertRaisesRegex(ValueError, "before it was visible"):
            diagnostic._pair(bad, pair[1])

    def test_no_lookup_after_handoff_and_no_changed_prefix(self):
        row, reference = scripted("ABCDD")
        expected = diagnostic.analyze(row, reference)
        original = deepcopy(row)
        row["calls"][2]["prompt"] = "wrong"
        self.assertEqual(diagnostic.replay(row, "2"), expected["2"])
        with self.assertRaisesRegex(ValueError, "saved prompt"):
            diagnostic.replay(row, "3")
        row = deepcopy(original)
        row["calls"][0]["action"] = {"op": "impossible"}
        with self.assertRaisesRegex(ValueError, "unknown action"):
            diagnostic.replay(row, "1")
        row = deepcopy(original)
        row["scores"]["complete"] = 0
        with self.assertRaisesRegex(ValueError, "settlement"):
            diagnostic.replay(row, "5")
        with self.assertRaisesRegex(ValueError, "setting"):
            diagnostic.replay(original, "6")
        with self.assertRaisesRegex(ValueError, "reference"):
            diagnostic.analyze(original, original)

    def test_checked_in_diagnostic_preserves_both_endpoints(self):
        root = recovery_demo.ROOT
        raw = (root.parent / "recovery-handoff.json").read_bytes()
        data = json.loads(raw)
        self.assertEqual(raw, json_bytes(data))
        self.assertEqual(
            data["source_manifest_sha256"], sha256((root / "manifest.json").read_bytes()).hexdigest()
        )
        view = diagnostic.project(data)
        self.assertEqual(view["sha256"], sha256(raw).hexdigest())
        self.assertEqual(view["modes"], list(diagnostic.MODES))
        controls = {
            tuple(x["spec"]): x for x in read_log(root / "controls.jsonl.gz") if x["name"] == "repair"
        }
        count = 0
        for row in read_log(root / "episodes.jsonl.gz"):
            key, actor = tuple(row["spec"]), row["model"]
            case = "/".join(map(str, key))
            runs = data["paths"][actor][case]
            self.assertEqual(runs["0"]["trace_sha256"], digest(controls[key]["trace"]))
            self.assertEqual(runs["5"]["trace_sha256"], digest(row["trace"]))
            self.assertEqual(runs["1"]["clean"], row["scores"]["first_query"])
            self.assertEqual(
                view["paths"][actor][case]["5"]["operations"], [c["action"]["op"] for c in row["calls"]]
            )
            for mode in diagnostic.MODES:
                self.assertLessEqual(len(runs[mode]["operations"]), study.BUDGET)
                count += 1
        self.assertEqual(count, len(controls) * len(study.MODELS) * len(diagnostic.MODES))

    def test_stale_supplement_is_rejected_by_viewer(self):
        with TemporaryDirectory() as tmp:
            sidecar = Path(tmp) / "supplement.json"
            sidecar.write_bytes(b"stale")
            with (
                patch.object(recovery_demo, "collect", return_value={"handoff": {"sha256": "0" * 64}}),
                self.assertRaisesRegex(ValueError, "handoff report"),
            ):
                recovery_demo.render(tmp, handoff=sidecar)
