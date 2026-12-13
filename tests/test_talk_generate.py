"""Talk CLI and archive tests. Use only fake cases and a byte-level toy backend."""
from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fcb.talk import generate
from fcb.suite import encode
from fcb.world import fingerprint


_RAW = "  先问我。\n<|im_end|>\r\n再确认\t "


def _prompt(case, previous):
    body = "第一轮" if previous is None else "第二轮 " + json.dumps(previous, ensure_ascii=False)
    return f"<|im_start|>user\n{case['id']} {body}<|im_end|>\n<|im_start|>assistant\n"


class _Fake:
    def __init__(self, fail_at=None):
        self.fail_at = fail_at
        self.eval_tokens = [9999]
        self.reset_count = 0
        self.inputs = []
        self.closed = False
        self.tokenized = []

    def reset(self):
        self.reset_count += 1
        self.eval_tokens = []

    def tokenize(self, data, *, add_bos, special):
        if add_bos or not special:
            raise AssertionError("unexpected ChatML settings")
        self.tokenized.append(data)
        return list(data)

    def create_completion(self, *, prompt, temperature, repeat_penalty, seed, grammar, max_tokens):
        if self.eval_tokens or (temperature, repeat_penalty, seed, grammar, max_tokens) != (
                0.0, 1.0, 42, None, 48):
            raise AssertionError("history reuse or generation settings changed")
        self.inputs.append(bytes(prompt).decode("utf8"))
        i = len(self.inputs)
        if i == self.fail_at:
            raise RuntimeError("fake failure")
        text = {1: "", 2: " \n ", 3: _RAW, 4: "中" * 48}.get(i, "好的")
        output = {1: 0, 2: 3, 3: 16, 4: 48}.get(i, 2)
        self.eval_tokens = [*prompt, 9876]
        return dict(choices=[dict(text=text, finish_reason="length" if output == 48 else "stop")],
                    usage=dict(prompt_tokens=len(prompt), completion_tokens=output))

    def close(self):
        self.closed = True


class TalkGenerateTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "mock trial"
        self.config = self.out / "config.json"
        self.turns = self.out / "turns.jsonl"
        self.grid = [dict(id=f"case-{i}") for i in range(48)]
        self.fake, self.lib = _Fake(), SimpleNamespace(__version__="test")
        for p in (patch.object(generate, "cases", return_value=self.grid),
                  patch.object(generate, "prompt", side_effect=_prompt)):
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(generate.infer, "load", return_value=(self.fake, self.lib))
        self.backend = p.start()
        self.addCleanup(p.stop)

    def produce(self):
        with redirect_stdout(StringIO()):
            generate.main(["qwen3b", "--out", str(self.out)])

    def replace_rows(self, rows):
        data = b"".join((encode(row) + "\n").encode("ascii") for row in rows)
        self.turns.write_bytes(data)
        config = json.loads(self.config.read_bytes())
        config["turns_sha256"] = hashlib.sha256(data).hexdigest()
        self.config.write_bytes((encode(config) + "\n").encode("ascii"))

    def test_independent_turns_preserve_raw_and_reconstruct_empty_first_reply(self):
        self.produce()
        self.backend.assert_called_once_with("qwen3b", threads=4)
        self.assertTrue(self.fake.closed)
        self.assertEqual(self.fake.reset_count, 96)
        self.assertEqual(len(self.fake.inputs), 96)
        self.assertEqual(self.fake.inputs[:4], [
            _prompt(self.grid[0], None), _prompt(self.grid[0], ""),
            _prompt(self.grid[1], None), _prompt(self.grid[1], _RAW),
        ])
        self.assertEqual(set(self.out.iterdir()), {self.config, self.turns})
        self.assertEqual(len(self.turns.read_bytes().splitlines()), 96)
        config = json.loads(self.config.read_bytes())
        self.assertEqual(config["state"], "complete")
        self.assertEqual(config["metadata"], generate.WEIGHTS["qwen3b"])
        self.assertEqual(config["cases_sha256"], fingerprint(self.grid))
        self.backend.side_effect = AssertionError("offline load called the backend")
        rows, usage = generate.load(self.out, "qwen3b")
        self.assertEqual([row["raw"] for row in rows[:4]], ["", " \n ", _RAW, "中"*48])
        self.assertEqual([row["turn"] for row in rows], [1, 2]*48)
        self.assertEqual([row["id"] for row in rows], [c["id"] for c in self.grid for _ in range(2)])
        for text, row in zip(self.fake.inputs, rows, strict=True):
            self.assertEqual(row["prompt_sha256"], fingerprint(text))
            self.assertEqual(row["tokens_sha256"], fingerprint(list(text.encode("utf8"))))
        self.assertEqual((usage["calls"], usage["empty"], usage["truncated"]), (96, 1, 1))
        self.assertEqual(usage["reused_tokens"], 0)
        self.assertEqual(usage["output_tokens"], 3 + 16 + 48 + 2*92)
        self.assertEqual(usage["input_tokens"], sum(map(len, self.fake.tokenized)))
        self.assertGreaterEqual(usage["latency_ms"], 0)
        output = StringIO()
        with redirect_stdout(output):
            generate.main(["--verify", str(self.out), "--model", "qwen3b"])
        self.assertEqual(json.loads(output.getvalue()), usage)

    def test_retokenize_checks_every_input_without_generation(self):
        self.produce()
        vocab = _Fake(fail_at=1)
        self.backend.return_value = vocab, self.lib
        output = StringIO()
        with redirect_stdout(output):
            generate.main(["--verify", str(self.out), "--model", "qwen3b", "--retokenize"])
        self.assertEqual(vocab.tokenized, self.fake.tokenized)
        self.assertEqual(vocab.inputs, [])
        self.assertTrue(vocab.closed)
        rows, _ = generate.load(self.out, "qwen3b")
        rows[-1]["tokens_sha256"] = "0"*64
        self.replace_rows(rows)
        vocab = _Fake(fail_at=1)
        self.backend.return_value = vocab, self.lib
        with self.assertRaisesRegex(ValueError, "tokenization mismatch at turn 96"):
            generate.load(self.out, "qwen3b", retokenize=True)
        self.assertTrue(vocab.closed)

    def test_backend_failure_keeps_prefix_no_retry_and_no_resume(self):
        self.fake.fail_at = 3
        with redirect_stdout(StringIO()), self.assertRaisesRegex(RuntimeError, "fake failure"):
            generate.run("qwen05", self.out)
        self.backend.assert_called_once_with("qwen05", threads=4)
        self.assertTrue(self.fake.closed)
        self.assertEqual(len(self.fake.inputs), 3)
        self.assertEqual(len(self.turns.read_bytes().splitlines()), 2)
        config = json.loads(self.config.read_bytes())
        self.assertEqual((config["state"], config["completed_turns"]), ("failed", 2))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            generate.load(self.out, "qwen05")
        with self.assertRaises(FileExistsError):
            generate.run("qwen05", self.out)
        self.backend.assert_called_once()

    def test_lost_process_retains_odd_prefix_without_repeating_a_reply(self):
        self.produce()
        prefix = self.out.parent / "prefix"
        prefix.mkdir()
        first_three = b"".join(self.turns.read_bytes().splitlines(keepends=True)[:3])
        (prefix / "turns.jsonl").write_bytes(first_three)
        new = self.out.parent / "resumed"
        model = _Fake()
        self.backend.return_value = model, self.lib
        with redirect_stdout(StringIO()):
            generate.run("qwen3b", new, prefix=prefix)
        self.assertEqual(len(model.inputs), 93)
        self.assertEqual(model.inputs[0], _prompt(self.grid[1], _RAW))
        self.assertTrue((new / "turns.jsonl").read_bytes().startswith(first_three))
        generate.load(new, "qwen3b")
        with self.assertRaises(ValueError):
            generate._prefix(new, self.grid, model)
        for damaged in (first_three[:-1], b"", first_three.replace(b"case-0", b"case-1")):
            (prefix / "turns.jsonl").write_bytes(damaged)
            with self.assertRaises(ValueError):
                generate._prefix(prefix, self.grid, model)

    def test_overflow_aborts_without_silently_truncating_input(self):
        with patch.object(generate, "prompt", return_value="x"*465):
            with self.assertRaisesRegex(ValueError, "reply budget"):
                generate.run("qwen05", self.out)
        self.assertEqual(self.fake.inputs, [])
        self.assertEqual(self.turns.read_bytes(), b"")
        self.assertTrue(self.fake.closed)
        self.assertEqual(json.loads(self.config.read_bytes())["state"], "failed")

    def test_reject_changed_checksum_model_and_case_grid(self):
        with self.assertRaises(ValueError):
            generate.run("smol17", self.out)
        self.grid[-1]["id"] = self.grid[0]["id"]
        with self.assertRaises(ValueError):
            generate.run("qwen05", self.out)
        self.backend.assert_not_called()
        self.grid[-1]["id"] = "last"
        self.produce()
        with self.assertRaises(ValueError):
            generate.load(self.out, "qwen05")
        self.grid.reverse()
        with self.assertRaises(ValueError):
            generate.load(self.out, "qwen3b")
        self.grid.reverse()
        self.turns.write_bytes(self.turns.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "checksum"):
            generate.load(self.out, "qwen3b")

    def test_reject_wrong_history_order_counts_or_shape_after_resealing(self):
        self.produce()
        rows, _ = generate.load(self.out, "qwen3b")
        changed = [*rows[:2], dict(rows[2], raw="原文变了"), *rows[3:]]
        for bad in (rows[:-1], rows + rows[:1], [rows[1], rows[0], *rows[2:]], changed):
            self.replace_rows(bad)
            with self.assertRaises(ValueError):
                generate.load(self.out, "qwen3b")
        for edit in ({"turn": True}, {"input_tokens": 465}, {"output_tokens": 49},
                     {"reused_tokens": 1}, {"finish_reason": "length"}, {"extra": 1},
                     {"latency_ms": -1}, {"raw": 5}, {"tokens_sha256": "x"}):
            with self.subTest(field=next(iter(edit))):
                self.replace_rows([dict(rows[0], **edit), *rows[1:]])
                with self.assertRaises(ValueError):
                    generate.load(self.out, "qwen3b")


if __name__ == "__main__":
    unittest.main()
