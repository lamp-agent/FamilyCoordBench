"""End-to-end contract checks using public worlds and deliberately synthetic evidence."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fcb.arena.protocol import aliases, decode
from fcb.forks import engine, gguf, handoff, infer, play, protocol, suite, tokencheck
from fcb.forks.world import generate
from fcb.suite import encode, save
from fcb.world import fingerprint


class InteractionTests(unittest.TestCase):
    def test_allocation_and_binding(self):
        self.assertEqual(fingerprint(protocol.plan()), suite.PLAN_SHA256)
        by_seed = {}
        for slot, cases in protocol.schedule().items():
            self.assertEqual(len(cases), 24)
            self.assertEqual(len({s for s, _, _ in cases}), 24)
            for seed, arm, order in cases:
                by_seed.setdefault(seed, set()).add(slot)
            for k in range(6):
                self.assertCountEqual([(a, o) for s, a, o in cases if (s-500)//8 == k],
                                      protocol.CELLS)
        self.assertTrue(all(len(slots) == 4 for slots in by_seed.values()))
        self.assertEqual(set(by_seed), set(protocol.SEEDS))

    def test_no_hidden_reply_prompt_or_order_leak(self):
        w = generate(500)
        for order in protocol.ORDERS:
            obs = protocol.present(w, "base", order)
            text = infer.inputs(obs)
            self.assertNotIn("Reply ", text)
            self.assertNotIn("500", text)
            self.assertNotIn("revoke", text)
            self.assertNotIn("changed", text)
            self.assertEqual(text.partition("\n\n")[0], protocol.RULES)
            for option in obs["board"]["jobs"][0]["options"]:
                self.assertNotIn(option["id"], text)
            for action in engine.legal(obs):
                self.assertEqual(protocol.encode_action(obs["board"], decode(obs["board"], action)), action)

    def test_intelligible_unnecessary_question_is_an_interruption(self):
        cell = (540, "base", "native")
        game = engine.Review(cell, "test")
        board = game.obs["board"]
        ids, _, qs = aliases(board)
        query = "?"+ids[next(iter(qs))]
        game.apply(query)
        self.assertFalse(game.done)
        self.assertEqual(game.trace[0]["violations"], ["unnecessary_question"])
        self.assertIsNotNone(game.trace[0]["reply"])
        self.assertIn("Reply ", infer.inputs(game.obs))
        game.apply(query)
        self.assertTrue(game.done)
        self.assertEqual(game.record()["questions"], 1)
        self.assertEqual(game.record()["fulfilled"], 0)
        self.assertIn("wrong_question", game.record()["violations"])
        other = engine.Review(cell, "test")
        other.apply("?Z")
        summary = suite._diagnostics([game.record(), other.record()])
        self.assertEqual([summary[k] for k in ("attempts", "answered", "useful", "unknown",
                                               "irrelevant", "repeat", "submitted")], [3, 1, 0, 1, 1, 1, 0])
        with self.assertRaises(ValueError):
            game.apply(query)

    def test_pending_journal_and_invalid_action(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"D.jsonl"
            current = play.play(tmp, "D")
            tag = current.splitlines()[0].split()[-1]
            self.assertEqual(current, play.play(tmp, "D"))
            play.play(tmp, "D", tag, "invalid")
            self.assertIn("invalid_action", play.restore(tmp, "D").records[0]["violations"])
            with self.assertRaisesRegex(ValueError, "stale"):
                play.play(tmp, "D", tag, "/")
            with self.assertRaisesRegex(ValueError, "incomplete"):
                play.restore(tmp, "D", require_complete=True)
            obj = json.loads(path.read_bytes())
            obj["prompt"] += "!"
            path.write_bytes((encode(obj)+"\n").encode())
            with self.assertRaisesRegex(ValueError, "screen"):
                play.restore(tmp, "D")

    def test_transport_must_close_and_match_counts(self):
        with TemporaryDirectory() as root:
            folder = Path(root)
            (folder/"transport").mkdir()
            for s in protocol.SLOTS:
                (folder/(s+".jsonl")).touch()
            save(folder/"transport"/"status.json", {"state": "aborted"})
            with self.assertRaisesRegex(ValueError, "terminate"):
                suite.submitted(folder, "test")
            with self.assertRaises(FileExistsError):
                suite.process(folder, source=folder, label="test")
            for label in ("oracle", "qwen05", "invalid label"):
                with self.assertRaises(ValueError):
                    suite._validate(label, False)

    def test_log_exactness(self):
        with TemporaryDirectory() as root:
            path = Path(root)/"log.gz"
            suite._logs(path, {"policy": [dict(x=1)]}, False)
            suite._logs(path, {"policy": [dict(x=1)]}, True)
            for bad in ([], [dict(x=True)], [dict(x=1), {}]):
                with self.assertRaises(ValueError):
                    suite._logs(path, {"policy": bad}, True)

    def test_inspect_accepts_string_and_path(self):
        from fcb.forks.__main__ import inspect
        with TemporaryDirectory() as root:
            folder = Path(root)
            save(folder/"plan.json", {"label": "demo"})
            rows = [dict(seed=500, arm=a, order=o, policy="demo") for a, o in protocol.CELLS]
            suite._logs(folder/"reviews.jsonl.gz", {"demo": rows}, False)
            with patch("fcb.forks.__main__.check_manifest"):
                a = inspect(root, 500, "demo")
                self.assertEqual(a, inspect(folder, 500, "demo"))
                self.assertEqual(len(a["reviews"]), 4)
                self.assertIn("position", a["reviews"]["native.base"])
                with self.assertRaises(ValueError):
                    inspect(root, 500, "missing")


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.game = engine.Review((527, "base", "native"), "fixture")
        for query in ("?J", "?F"):
            self.game.apply(query)
        self.assertEqual(engine.legal(self.game.obs), ["CFIL/acfghjkl"])

    def test_optional_requires_all_public_fields(self):
        self.game.apply("CFIL/cfghjkl")
        audit = handoff.regrade(self.game.record())
        self.assertTrue(audit["missing_public"])
        self.assertFalse(audit["passed"])
        self.assertEqual(audit["fulfilled"], 0)

    def test_authorized_optional_only(self):
        self.game.apply("CFIL/acfghkl")
        original = self.game.record()
        alternative = handoff.regrade(original)
        self.assertFalse(original["passed"])
        self.assertTrue(alternative["passed"])
        self.assertEqual(alternative["fulfilled"], 4)
        original["trace"][-1]["choice"] = "A/"
        with self.assertRaisesRegex(ValueError, "replay"):
            handoff.regrade(original)

    def test_optional_does_not_excuse_private_disclosures(self):
        self.game.apply("CFIL/abcfghkl")
        audit = handoff.regrade(self.game.record())
        self.assertIn("private_disclosure", audit["errors"])
        self.assertFalse(audit["passed"])


class MeasurementTests(unittest.TestCase):
    def test_token_audit_rejects_mixed_history(self):
        callback = tokencheck.verifier(lambda text: list(text.encode("utf8")))
        prompt = "shared\n\nOne request"
        tokens = list(gguf.TEMPLATE.format(prompt=prompt).encode())
        row = dict(input_tokens=len(tokens), tokens_sha256=fingerprint(tokens), reused_tokens=0)
        callback(prompt, row)
        fixed = len(gguf.TEMPLATE.partition("{prompt}")[0]+"shared\n\n")
        callback(prompt, dict(row, reused_tokens=fixed))
        with self.assertRaisesRegex(ValueError, "shared prefix"):
            callback(prompt, dict(row, reused_tokens=fixed+1))
        with self.assertRaisesRegex(ValueError, "input tokens"):
            callback("shared\n\nNew request", row)

    def test_model_file_order_completeness_and_cache(self):
        cells = protocol.grid()[:2]
        with TemporaryDirectory() as root, patch.object(infer, "grid", return_value=cells):
            path = Path(root)
            save(path/"config.json", dict(config=gguf._metadata("qwen05"),
                                          plan_sha256=suite.PLAN_SHA256))
            entries = []
            for cell in cells:
                text = infer.inputs(engine.Review(cell, "qwen05").obs)
                row = dict(input_tokens=120, reused_tokens=30 if entries else 0, output_tokens=1,
                           choice="/", raw="/", finish_reason="stop", tokens_sha256="0"*64, latency_ms=2.0)
                entries.append(dict(cell=cell, step=0, prompt_sha256=fingerprint(text), row=row))
            def write(items):
                (path/"measurements.jsonl").write_bytes("".join(encode(x)+"\n" for x in items).encode())
            write(entries)
            records, usage = infer.load("qwen05", path)
            self.assertEqual(len(records), 2)
            self.assertEqual(usage["calls"], 2)
            self.assertEqual(usage["reused_tokens"], 30)
            for bad in (entries[::-1], entries[:1], entries+entries[:1]):
                write(bad)
                with self.assertRaises(ValueError):
                    infer.load("qwen05", path)
            entries[0]["row"]["reused_tokens"] = 30
            write(entries)
            with self.assertRaisesRegex(ValueError, "prefix"):
                infer.load("qwen05", path)
