"""FamilySim measurement tests use an in-memory byte vocabulary and fake logits."""
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fcb.sim import measure
from fcb.suite import encode
from fcb.world import fingerprint


class _CPU:
    def __init__(self, fail_at=None):
        self.ctx = self
        self.calls = []
        self.cache = []
        self.fail_at = fail_at
        self.closed = False

    def tokenize(self, data, *, add_bos, special):
        if add_bos or not special:
            raise AssertionError("wrong ChatML settings")
        return list(data)

    def eval(self, ids):
        if not ids:
            raise AssertionError("each call must evaluate at least one fresh token")
        self.cache = self.cache[:self.n_tokens] + ids
        self.calls.append((self.n_tokens, bytes(self.cache)))
        if self.fail_at == len(self.calls):
            raise RuntimeError("test backend stopped")

    def close(self):
        self.closed = True


def _logits(ctx, position):
    if position != -1:
        raise AssertionError("not the next token")
    return {65: -0.25, 66: len(ctx.calls) / 2}


def _write(data):
    return (encode(data) + "\n").encode("ascii")


class SimMeasureTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dest = Path(folder.name) / "trial"
        self.config = self.dest / "config.json"
        self.scores = self.dest / "scores.jsonl"
        prompts = ["abc", "ab!", "ab!", "ab!x", "ab", "new"] + [
            f"<|im_start|>user\n{i} 家庭<|im_end|>\n<|im_start|>assistant\n" for i in range(330)]
        self.grid = [dict(key=f"k{i}", prompt=p) for i, p in enumerate(prompts)]
        self.cpu = _CPU()
        self.lib = SimpleNamespace(__version__="mock", llama_get_logits_ith=_logits)
        source = patch.object(measure, "probes", return_value=self.grid)
        source.start()
        self.addCleanup(source.stop)
        runtime = patch.object(measure.infer, "load", return_value=(self.cpu, self.lib))
        self.backend = runtime.start()
        self.addCleanup(runtime.stop)

    def run_trial(self, model="qwen05"):
        with redirect_stdout(StringIO()):
            measure.main([model, "--out", str(self.dest)])

    def reseal(self, lines):
        """Rebuild a self-consistent checksum to exercise the semantic checks."""
        content = b"".join(_write(row) for row in lines)
        self.scores.write_bytes(content)
        config = json.loads(self.config.read_bytes())
        config["scores_sha256"] = hashlib.sha256(content).hexdigest()
        self.config.write_bytes(_write(config))

    def test_exact_prefix_scores_and_offline_load(self):
        self.run_trial()
        self.backend.assert_called_once_with("qwen05", threads=4)
        self.assertTrue(self.cpu.closed)
        self.assertEqual([n for n, _ in self.cpu.calls[:6]], [0, 2, 2, 3, 1, 0])
        self.assertEqual([text for _, text in self.cpu.calls],
                         [p["prompt"].encode() for p in self.grid])
        self.assertEqual(set(self.dest.iterdir()), {self.config, self.scores})
        meta = json.loads(self.config.read_bytes())
        self.assertEqual(meta["metadata"], measure.WEIGHTS["qwen05"])
        self.assertEqual(meta["device"], "cpu")
        self.assertEqual(meta["llama_cpp"], "mock")
        self.assertEqual(meta["prompts_sha256"], fingerprint(self.grid))
        self.backend.side_effect = AssertionError("offline replay called the backend")
        scores, usage = measure.load(self.dest, "qwen05")
        self.assertEqual(list(scores), [r["key"] for r in self.grid])
        self.assertEqual(scores["k335"], (-0.25, 168.0))
        self.assertEqual(usage["calls"], 336)
        self.assertEqual(usage["label_ids"], [65, 66])
        self.assertEqual(usage["input_tokens"], sum(len(text) for _, text in self.cpu.calls))
        self.assertEqual(usage["reused_tokens"], sum(n for n, _ in self.cpu.calls))
        self.assertGreaterEqual(usage["latency_ms"], 0)
        out = StringIO()
        with redirect_stdout(out):
            measure.main(["--verify", str(self.dest), "--model", "qwen05"])
        self.assertEqual(json.loads(out.getvalue()), usage)

    def test_retokenization_checks_all_rows_without_scoring(self):
        self.run_trial("smol17")
        vocab = _CPU(fail_at=1)
        self.backend.return_value = vocab, self.lib
        saved = measure.load(self.dest, "smol17")
        self.assertEqual(measure.load(self.dest, "smol17", retokenize=True), saved)
        self.backend.assert_called_with("smol17", threads=4)
        self.assertTrue(vocab.closed)
        self.assertEqual(vocab.calls, [])
        rows = [json.loads(line) for line in self.scores.read_bytes().splitlines()]
        for edit in ({"reused_tokens": 1}, {"tokens_sha256": "a" * 64}, {"input_tokens": 7}):
            with self.subTest(field=next(iter(edit))):
                self.reseal([*rows[:1], dict(rows[1], **edit), *rows[2:]])
                vocab = _CPU()
                self.backend.return_value = vocab, self.lib
                with self.assertRaisesRegex(ValueError, "mismatch at row 2"):
                    measure.load(self.dest, "smol17", retokenize=True)
                self.assertTrue(vocab.closed)

    def test_reject_bad_grid_or_existing_directory_without_model(self):
        with self.assertRaises(ValueError):
            measure.run("qwen3b", self.dest)
        self.grid[-1]["key"] = self.grid[0]["key"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            measure.run("qwen05", self.dest)
        self.grid.pop()
        with self.assertRaisesRegex(ValueError, "336"):
            measure.run("qwen05", self.dest)
        self.assertFalse(self.dest.exists())
        self.grid.append(dict(key="last", prompt="x"))
        self.dest.mkdir()
        with self.assertRaises(FileExistsError):
            measure.run("smol17", self.dest)
        self.backend.assert_not_called()

    def test_failure_preserves_prefix_without_retry_or_completion(self):
        self.cpu.fail_at = 3
        with redirect_stdout(StringIO()), self.assertRaisesRegex(RuntimeError, "test backend"):
            measure.run("qwen05", self.dest)
        self.assertTrue(self.cpu.closed)
        self.assertEqual(len(self.cpu.calls), 3)
        self.assertEqual(len(self.scores.read_bytes().splitlines()), 2)
        self.assertFalse(self.config.exists())
        with self.assertRaises(OSError):
            measure.load(self.dest, "qwen05")
        with self.assertRaises(FileExistsError):
            measure.run("qwen05", self.dest)
        self.backend.assert_called_once()

    def test_model_identity_grid_and_score_bytes_bound_to_config(self):
        self.run_trial()
        with self.assertRaises(ValueError):
            measure.load(self.dest, "smol17")
        original = self.config.read_bytes()
        config = json.loads(original)
        config["metadata"]["sha256"] = "0" * 64
        self.config.write_bytes(_write(config))
        with self.assertRaises(ValueError):
            measure.load(self.dest, "qwen05")
        self.config.write_bytes(original)
        self.grid.reverse()
        with self.assertRaises(ValueError):
            measure.load(self.dest, "qwen05")
        self.grid.reverse()
        self.scores.write_bytes(self.scores.read_bytes().replace(b"-0.25", b"-0.50", 1))
        with self.assertRaisesRegex(ValueError, "checksum"):
            measure.load(self.dest, "qwen05")

    def test_malformed_or_reordered_measurements_fail_even_with_new_digest(self):
        self.run_trial()
        rows = [json.loads(line) for line in self.scores.read_bytes().splitlines()]
        for bad in (rows[:-1], rows + [rows[0]], [rows[1], rows[0], *rows[2:]]):
            self.reseal(bad)
            with self.assertRaises(ValueError):
                measure.load(self.dest, "qwen05")
        for edit in ({"reused_tokens": 1}, {"input_tokens": 512}, {"a": True},
                     {"label_ids": [65, 65]}, {"latency_ms": -1}, {"extra": 1},
                     {"prompt_sha256": "0" * 64}, {"tokens_sha256": "not a digest"}):
            with self.subTest(edit=edit):
                self.reseal([dict(rows[0], **edit), *rows[1:]])
                with self.assertRaises(ValueError):
                    measure.load(self.dest, "qwen05")


if __name__ == "__main__":
    unittest.main()
