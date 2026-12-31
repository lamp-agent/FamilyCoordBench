"""Check the exact study and deterministic offline submission path."""

import json
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.joint import study
from familycoordbench.joint.__main__ import main
from familycoordbench.records import json_bytes, manifest, read_log, write_log

ROOT = Path(__file__).resolve().parents[1]
CARD = dict(home=1008, limit=2, value=4)


class JointProtocol(unittest.TestCase):
    def test_full_design_and_priority_gain(self):
        grid = list(study.specifications(study.configuration()))
        self.assertEqual((len(set(grid)), len(grid)), (480, 480))
        self.assertEqual(set(ex[-1] for ex in grid), {"zh"})
        low, high = (study.one_card((1004, 2, value, "zh")) for value in (1, 4))
        row = study.priority_pair(low, high)
        self.assertEqual((row["common"], row["responsive"], row["gain"]), (176, 192, 16))
        self.assertEqual(row["split"], "dev")
        with self.assertRaises(ValueError):
            study.priority_pair(high, low)
        low["spec"][1] = 3
        with self.assertRaises(ValueError):
            study.priority_pair(low, high)

    def test_missing_priority_and_reserved_names(self):
        for options in [
            dict(limit=2),
            dict(value=1),
            dict(home=1000),
            dict(label="fixed"),
            dict(label="constructor"),
            dict(label="private text"),
            dict(language="x"),
        ]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                study.configuration(**options)

    def test_matched_pair_study_can_be_regenerated(self):
        with TemporaryDirectory() as d, patch.object(study, "seeds", return_value=(1004,)):
            root = Path(d) / "pairs"
            totals = study.process(root)
            self.assertEqual(totals["all"]["calendars"], 64)
            self.assertEqual(totals["all"]["pairs"], 2)
            self.assertEqual(totals, study.process(root, verify=True, full=True))
            with self.assertRaises(FileExistsError):
                study.process(root)
            self.rewrite(root, "priorities.jsonl.gz", lambda rows: rows[0].update(gain=0))
            with self.assertRaisesRegex(ValueError, "priority pair mismatch"):
                study.process(root, verify=True)

    def test_real_worker_matches_and_replays_without_code(self):
        with TemporaryDirectory() as d:
            root = Path(d) / "worker trial"
            command = [
                sys.executable,
                "-I",
                "-B",
                "-S",
                "-u",
                str(ROOT / "examples/joint_assistant.py"),
            ]
            with redirect_stdout(StringIO()):
                main(
                    [
                        "run",
                        "--language",
                        "en",
                        "--out",
                        str(root),
                        "--label",
                        "example",
                        "--worker",
                        *command,
                    ]
                )
            with patch.object(study, "Worker", side_effect=AssertionError("unexpected process")):
                totals = study.process(root, verify=True)["all"]
            self.assertEqual((totals["adaptive_points"], totals["fixed_points"]), (100, 96))
            self.assertEqual((totals["example_points"], totals["example_contacts"]), (56, 32))
            self.assertNotIn("assistant.py", (root / "plan.json").read_text())
            with self.assertRaisesRegex(ValueError, "complete reference"):
                study.process(root, verify=True, full=True)
            with self.assertRaises(ValueError):
                study.process(root, verify=True, worker=command)

            # Alter a private settlement in the stored witness, then rebuild the
            # file manifest. An independent replay still has to reject the change.
            def corrupt(rows):
                rows[0]["outcomes"]["example"][0]["ledger"] = "0" * 64

            self.rewrite(root, "cards.jsonl.gz", corrupt)
            with self.assertRaisesRegex(ValueError, "ledger mismatch"):
                study.process(root, verify=True)

    def rewrite(self, root, filename, mutate):
        path = root / filename
        rows = list(read_log(path))
        mutate(rows)
        path.unlink()
        write_log(path, rows)
        (root / "manifest.json").write_bytes(json_bytes(manifest(root, study.PROTOCOL, study.FILES)))

    def test_wrong_action_never_receives_a_sealed_score(self):
        with TemporaryDirectory() as d:
            root = Path(d) / "failed"
            worker = [
                sys.executable,
                "-I",
                "-B",
                "-S",
                "-uc",
                """import sys
for line in sys.stdin.buffer:
    print('{"op":"finish","offers":["unseen"]}',flush=True)
""",
            ]
            with self.assertRaises(ValueError):
                study.process(root, **CARD, worker=worker, label="broken")
            failure = json.loads((root / "failure.json").read_bytes())
            self.assertEqual(
                failure, dict(failure="invalid_policy", label="broken", completed_cards=0)
            )
            self.assertFalse((root / "manifest.json").exists())
            self.assertFalse((root / "results.json").exists())

    def test_verify_rejects_a_truncated_recording_with_new_hash(self):
        with TemporaryDirectory() as d:
            root = Path(d) / "reference"
            study.process(root, **CARD)
            self.rewrite(root, "cards.jsonl.gz", lambda rows: rows.pop())
            with self.assertRaises(ValueError):
                study.process(root, verify=True)


if __name__ == "__main__":
    unittest.main()
