"""Check participant-facing prompts and the independently sealed development trial."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fcb.arena import alternatives, play, protocol, suite
from fcb.arena.grading import audit_record
from fcb.arena.metrics import summarize
from fcb.live.world import generate
from fcb.suite import read_records
from fcb.world import fingerprint

FOLDER = suite.ROOT/"results"/"arena90"


class ScreenTests(unittest.TestCase):
    def test_frozen_allocations(self):
        plan = protocol.design()
        self.assertEqual(fingerprint(plan), suite.PLAN_SHA)
        self.assertEqual(len(plan["worlds"]), 48)
        self.assertEqual(Counter(plan["treatment"].values()), Counter(dict.fromkeys(protocol.INTERVENTIONS, 4)))
        for batch in plan["batches"].values():
            self.assertEqual(sum(branch == "base" for _, branch in batch), 3)
            self.assertEqual(len({seed for seed, _ in batch}), 6)
            self.assertCountEqual((plan["treatment"][str(seed)] for seed, _ in batch), protocol.INTERVENTIONS)

    def test_alias_decoder_preserves_bad_and_duplicate_decisions(self):
        board = generate(302, 90, "base")["cycles"][0]["board"]
        options, fields, asks = protocol.aliases(board)
        self.assertEqual(protocol.decode(board, "/"), dict(op="commit", options=[], group=[]))
        self.assertEqual(protocol.decode(board, "AA/aa")["options"], [next(iter(options))]*2)
        self.assertEqual(protocol.decode(board, "AA/aa")["group"], [next(iter(fields))]*2)
        self.assertEqual(protocol.decode(board, "Z/z")["group"], ["!z"])
        self.assertEqual(protocol.decode(board, "?Z"), dict(op="ask", id="!Z"))
        self.assertEqual(protocol.decode(board, "?"+options[next(iter(asks))])["id"],
                         next(iter(asks.values())))
        self.assertEqual(protocol.decode(board, "invented"), {})

    def test_screens_hide_interventions_and_replies_preserve_distractors(self):
        a, _ = play.episode(323, "base", 1, ["/"]*16)
        b, _ = play.episode(323, "prior_veto", 1, ["/"]*16)
        self.assertEqual(a[:-1], b[:-1])
        self.assertNotEqual(a[-1], b[-1])
        for text in a:
            for token in ("Answer ", "prior_veto", "world_hash", "branch=", "violations", "seed="):
                self.assertNotIn(token, text)
        self.assertIn("[4-8]", a[0])
        self.assertIn("DUE 9", a[0])
        # The same first screen cannot reveal which private reply will arrive.
        c, _ = play.episode(323, "decline", 1, ["/"]*16)
        self.assertEqual(a, c)

    def test_numbering_header_stale_and_semantic_errors(self):
        with TemporaryDirectory() as root:
            first = play.submit(root, "B")
            self.assertIn(protocol.RULES, first)
            tag = first.splitlines()[0].split()[-1]
            for response in ("1:A/ 1:A/", "6:X", "bad"):
                with self.assertRaises(ValueError):
                    play.submit(root, "B", tag, response)
            raw = "1:bad 2:/ 3:/ 4:/ 5:/ 6:/"
            again = play.submit(root, "B", tag, raw)
            self.assertNotIn(protocol.RULES, again)
            with self.assertRaises(ValueError):
                play.submit(root, "B", tag, raw)
            data = play.read(Path(root)/"B.jsonl")
            self.assertEqual(len(data), 1)
            self.assertEqual(data[0]["raw"], raw)
            for key in ("prompt", "chain"):
                altered = deepcopy(data)
                altered[0][key] = "changed"
                with self.assertRaises(ValueError):
                    play.replay("B", altered)


class TrialTests(unittest.TestCase):
    def test_incomplete_collections_and_worker_failures(self):
        with TemporaryDirectory() as temp:
            path = Path(temp)
            with self.assertRaisesRegex(ValueError, "eight"):
                suite.submitted(path, "trial")
            (path/"transport").mkdir()
            (path/"transport"/"status.json").write_text('{"state":"aborted"}', encoding="utf8")
            with self.assertRaisesRegex(ValueError, "cleanly"):
                suite.submitted(path, "trial")
            with self.assertRaises(FileExistsError):
                suite.process(path, source=path, label="trial")
        with self.assertRaises(ValueError):
            suite._validate("oracle")

    def test_first_session_seal_and_materialized_records(self):
        entries = play.read(FOLDER/"inputs"/"A.jsonl")
        packet, completed = play.replay("A", entries)
        self.assertFalse(packet["indices"])
        receipt = json.loads((suite.ROOT/"results"/"arena-session-receipt.json").read_bytes())
        self.assertEqual(packet["chain"], receipt["slots"]["A"]["final_chain"])
        self.assertEqual(suite.sha(FOLDER/"inputs"/"A.jsonl"), receipt["sha256"]["A.jsonl"])
        for record in completed:
            audit_record(record)
        altered = deepcopy(entries)
        altered[-1]["submitted_utc"] = "2099-12-01T00:00:00+00:00"
        new, _ = play.replay("A", altered)
        self.assertNotEqual(packet["chain"], new["chain"])

    def test_single_reference_ignores_order_and_preserves_distinct_valid_actions(self):
        records = read_records(FOLDER/"episodes.jsonl.gz")
        row = next(records)
        records.close()
        action = {"op": "commit", "options": ["b", "a"], "group": ["x", "x"]}
        self.assertEqual(alternatives._normalize(action),
                         {"op":"commit", "options":["a","b"], "group":["x","x"]})
        before = alternatives.analyze([row])[row["policy"]]
        self.assertGreater(before["false_negatives"], 0)
        self.assertEqual(before["legal"] - before["lex_first"], before["false_negatives"])
        self.assertEqual(before["decisions"], len(row["trace"])-1)

    def test_leave_one_session_out_excludes_both_paired_histories(self):
        summary = json.loads((FOLDER/"results.json").read_bytes())["policies"][0]
        data = suite.sensitivity(summary)
        self.assertEqual(sum(data["overall"].values()), 24)
        self.assertEqual(set(data["omit_slot"]), set(protocol.SLOTS))
        for slot, block in protocol.assignments().items():
            retained = sum(r["pair_passed"] for r in summary["household_rows"]
                           if r["seed"] not in dict(block))
            self.assertEqual(data["omit_slot"][slot]["both"], retained)
            self.assertEqual(data["omit_slot"][slot]["pair_pass_rate"], retained/18)

    def test_compressed_log_checks_all_records_and_extras(self):
        with TemporaryDirectory() as root:
            path = Path(root)/"test.gz"
            rows = {"trial": [{"x": True}, {"x": 1}]}
            suite._write_logs(path, rows, False)
            suite._write_logs(path, rows, True)
            for value in ({"trial": [{"x": True}]}, {"trial": [{"x": 1}, {"x": 1}]}):
                with self.assertRaises(ValueError):
                    suite._write_logs(path, value, True)
