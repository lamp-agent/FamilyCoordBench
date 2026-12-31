"""Public API, submission path and matched experimental designs."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from familycoordbench.bridge import WorkerError
from familycoordbench.households.catalog import seeds
from familycoordbench.records import read_log
from familycoordbench.world import match, studies
from familycoordbench.world.agreements import outcomes
from familycoordbench.world.cli import main
from familycoordbench.world.policies import Rule
from familycoordbench.world.traces import record


class MatchTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "family study"

    def test_external_recording_replays_without_worker(self):
        worker = Path(__file__).resolve().parents[1] / "examples" / "world_assistant.py"
        data = match.run(self.root, home=1001, days=7, policies=["agreement"], label="demo",
                         worker=[sys.executable,"-B","-I","-S","-u",str(worker)])
        self.assertEqual(set(data), {"agreement","demo"})
        with patch.object(match, "Worker", side_effect=AssertionError("offline")):
            self.assertEqual(match.verify(self.root), data)
        self.assertNotIn(str(worker), (self.root/"match.json").read_text(encoding="utf8"))
        with self.assertRaises(FileExistsError):
            match.run(self.root)
        (self.root/"results.json").write_text("{}", encoding="utf8")
        with self.assertRaises(ValueError):
            match.verify(self.root)

    def test_failed_worker_is_not_a_result(self):
        with self.assertRaises(WorkerError):
            match.run(self.root, days=1, policies=[], label="test", worker=[
                sys.executable, "-I","-S","-c","print('not JSON')"])
        self.assertTrue((self.root/"failure.json").exists())
        self.assertFalse((self.root/"manifest.json").exists())
        with self.assertRaises(OSError):
            match.verify(self.root)
        with self.assertRaises(ValueError):
            match.run(self.root, label="cautious", worker=["irrelevant"])

    def test_invalid_output_not_repaired_or_retained(self):
        worker = [sys.executable, "-I","-S","-u","-c",
                  "import sys\nfor line in sys.stdin: print('{\"op\":\"secret-output\"}')"]
        result = match.run(self.root, policies=[], days=1, label="invalid", worker=worker)
        self.assertEqual(result["invalid"]["invalid"], 29)
        self.assertNotIn("secret-output", str(list(read_log(self.root/"episodes.jsonl.gz"))))
        self.assertEqual(match.verify(self.root), result)

    def test_cli_smoke(self):
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            main(["run","--out",str(self.root),"--days","1","--last","before"])
            main(["verify",str(self.root)])
            with self.assertRaises(SystemExit):
                main(["run","--out",str(self.root),"--worker"])
            with self.assertRaises(SystemExit):
                main(["run","--out",str(self.root),"--days","2"])

    def test_agreement_scoring_cannot_trade_service_for_a_low_load(self):
        _, agreed = record(1000, 90, Rule("agreement"))
        _, inactive = record(1000, 90, Rule("silent"))
        independent = outcomes(agreed)
        self.assertEqual(len({r["agreement"] for r in independent}), 4)
        self.assertTrue(any(r["contested"] for r in independent))
        self.assertEqual(sum(r["agreed_clean"] for r in outcomes(inactive)), 12)
        self.assertGreater(sum(r["agreed_clean"] for r in independent), 12)
        agreed._ledger[0]["agreement"]["kind"] = "anything"
        with self.assertRaises(ValueError):
            outcomes(agreed)


class DesignTests(unittest.TestCase):
    def test_full_grid_and_small_round_trip(self):
        design = studies.design
        for study, expected in {"history":60960, "matched":9000, "language":10080, "horizon":129600}.items():
            self.assertEqual(sum(s["days"] for s in design(study)), expected)
        homes = {seeds("dev")[0], seeds("transfer")[0]}
        def subset(name):
            for spec in design(name):
                if spec["home"] in homes and spec["days"] <= 7:
                    yield spec
        with patch.object(studies, "design", subset), TemporaryDirectory() as tmp:
            for name in ("matched", "history", "language"):
                folder = Path(tmp)/name
                meta = studies.process(folder, study=name)
                self.assertEqual(studies.process(folder, verify=True), meta)
                comparisons = json.loads((folder/"comparisons.json").read_bytes())
                self.assertEqual(comparisons["dev"][0]["households"], 1)
                self.assertEqual(meta["episodes"], len(list(subset(name))))
                with self.assertRaises(ValueError):
                    studies.process(folder, study="horizon", verify=True)

    def test_one_changed_event_can_identify_the_effect_of_a_grant(self):
        for lang in ("en","zh"):
            records = []
            for branch in ("history_yes","history_no"):
                data, env = record(1001, 7, Rule(), last=branch, language=lang)
                records.append((data["turns"],env.evaluate()[-1]))
            (allowed,a), (denied,b) = records
            self.assertEqual(allowed[-1]["first"], denied[-1]["first"])
            self.assertEqual(allowed[1:-1], denied[1:-1])
            self.assertNotEqual(allowed[0]["first"], denied[0]["first"])
            self.assertEqual(a["owner_calls"]+1, b["owner_calls"])
            self.assertEqual(a["clean"], b["clean"])
