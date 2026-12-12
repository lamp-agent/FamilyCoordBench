"""No native backend or model files are needed for the direct scheduling tests."""
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fcb.forks import gguf
from fcb.world import fingerprint


class ByteModel:
    """Mimic causal prefix matching and the option of a backend cold fallback."""
    def __init__(self, **settings):
        self.settings = settings
        self.history = []
        self.n_tokens = 0
        self.closed = self.fallback = False
        self.raw, self.reason = "ZZ/xx", "stop"
        self.prefills = []

    def tokenize(self, data, *, add_bos, special):
        assert add_bos is False and special is True
        return list(data)

    @property
    def eval_tokens(self):
        return self.history[:self.n_tokens]

    def eval(self, tokens):
        self.history = self.eval_tokens + tokens
        self.n_tokens = len(self.history)

    def create_completion(self, **request):
        self.request = request
        ids = request["prompt"]
        if self.fallback:
            self.n_tokens = 0
        assert ids[:self.n_tokens] == self.eval_tokens
        self.prefills.append(ids[self.n_tokens:])
        self.eval(self.prefills[-1])
        self.eval(list(self.raw.encode()))
        count = request["max_tokens"] if self.reason == "length" else len(self.raw)
        return dict(choices=[dict(text=self.raw, finish_reason=self.reason)],
                    usage=dict(prompt_tokens=len(ids), completion_tokens=count))

    def close(self):
        self.closed = True


class DirectInferenceTests(unittest.TestCase):
    def setUp(self):
        grammar = SimpleNamespace(from_string=lambda s, verbose: s)
        lib = SimpleNamespace(Llama=ByteModel, LlamaGrammar=grammar)
        backend = patch.object(gguf, "_backend", return_value=lib)
        self.backend = backend.start()
        self.addCleanup(backend.stop)

    def test_only_the_fixed_prefix_can_be_reused(self):
        with patch.object(gguf, "_weights", return_value="/private/path"):
            with gguf.open_model("qwen05") as session:
                model = session._llm
                self.assertEqual(model.settings, dict(model_path="/private/path", n_ctx=2048, n_batch=512,
                                                      n_threads=4, n_threads_batch=4, n_gpu_layers=0,
                                                      chat_format="chatml", seed=42, verbose=False))
                self.assertNotIn("/private/", json.dumps(session.metadata))
                self.assertEqual(session.metadata["sha256"], gguf.MODELS["qwen05"]["sha256"])
                prompt = "Rules\n\nFirst board \u03b2"
                ids = list(("<|im_start|>user\n" + prompt + "<|im_end|>\n<|im_start|>assistant\n").encode())
                first = session.infer(prompt)
                self.assertEqual(model.request, dict(prompt=ids, max_tokens=32, temperature=0.0,
                                                     seed=42, repeat_penalty=1.0, grammar=gguf.GRAMMAR))
                self.assertGreaterEqual(first.pop("latency_ms"), 0)
                self.assertEqual(first, dict(choice="ZZ/xx", raw="ZZ/xx", finish_reason="stop",
                                             input_tokens=len(ids), output_tokens=5, reused_tokens=0,
                                             tokens_sha256=fingerprint(ids)))
                fixed = len(b"<|im_start|>user\nRules\n\n")
                self.assertEqual(session.infer(prompt)["reused_tokens"], fixed)
                self.assertEqual(model.prefills[-1], ids[fixed:])
                self.assertEqual(session.infer("Rules\n\nSecond board")["reused_tokens"], fixed)
                model.fallback = True
                self.assertEqual(session.infer(prompt)["reused_tokens"], 0)
                model.fallback = False
                self.assertEqual(session.infer("New rules\n\nThird board")["reused_tokens"], 0)
                self.assertEqual(session.infer(prompt)["reused_tokens"], 0)
        self.assertTrue(model.closed)

    def test_no_answer_filtering_and_no_whitespace_repair(self):
        for raw in ("?Z", "AC/bce", "/", "/z", "ZZZZ/" + "x"*20):
            self.assertEqual(gguf._choice(raw, "stop"), raw)
        for raw in ("", " /", "?AA", "?a", "ABCDE/", "/" + "a"*21, "A/a\n", "a/a"):
            self.assertEqual(gguf._choice(raw, "stop"), "invalid")
        with patch.object(gguf, "_weights", return_value="mock"):
            with gguf.open_model("smol17") as session:
                session._llm.reason = "length"
                item = session.infer("A board")
                self.assertEqual((item["choice"], item["raw"], item["finish_reason"]),
                                 ("invalid", "ZZ/xx", "length"))
                self.assertEqual(session.infer("A board")["reused_tokens"], 0)

    def test_reject_truncation_and_release_on_exception(self):
        with patch.object(gguf, "_weights", return_value="mock"):
            with self.assertRaisesRegex(ValueError, "generation budget"):
                with gguf.open_model("qwen3b") as session:
                    session.infer("x"*2016)
            self.assertTrue(session._llm.closed)
            self.assertFalse(session._llm.prefills)

    def test_reject_configuration_or_weight_mismatch_before_loading(self):
        for model, threads in (("qwen05", 8), ("other", 4)):
            with self.assertRaises(ValueError), gguf.open_model(model, threads):
                self.fail("unexpected model load")
        with patch.object(Path, "open", return_value=BytesIO(b"wrong weights")):
            with self.assertRaisesRegex(ValueError, "fingerprint"), gguf.open_model("qwen05"):
                self.fail("unexpected model load")
        self.backend.assert_not_called()

    def test_metadata_replay_needs_no_weights(self):
        with patch.object(gguf, "_weights", side_effect=AssertionError):
            for name in gguf.MODELS:
                metadata = gguf._metadata(name)
                self.assertEqual(gguf.verify_metadata(json.loads(json.dumps(metadata)), name), metadata)
                for field in metadata:
                    bad = dict(metadata)
                    del bad[field]
                    with self.subTest(model=name, missing=field), self.assertRaises(ValueError):
                        gguf.verify_metadata(bad, name)
                for key, value in (("sha256", "0"*64), ("add_bos", 0), ("temperature", False),
                                   ("threads", 4.0), ("seed", 41), ("file", "private_path")):
                    with self.subTest(field=key), self.assertRaises(ValueError):
                        gguf.verify_metadata(dict(metadata, **{key: value}), name)
            with self.assertRaises(ValueError):
                gguf.verify_metadata({}, "unknown")
        self.backend.assert_not_called()

    def test_offline_answer_validation_retains_invalid_actions(self):
        row = dict(choice="ZZ/zz", raw="ZZ/zz", finish_reason="stop", latency_ms=1.024,
                   tokens_sha256="a"*64, input_tokens=2016, reused_tokens=70, output_tokens=3)
        self.assertEqual(gguf.validate(row), row)
        for update in (dict(raw=" ZZ/zz"), dict(raw="", output_tokens=0),
                       dict(finish_reason="length", output_tokens=32)):
            item = dict(row, choice="invalid", **update)
            self.assertEqual(gguf.validate(item), item)
        for changes in (dict(extra=True), dict(input_tokens=2017), dict(input_tokens=-1),
                        dict(reused_tokens=True), dict(reused_tokens=-1), dict(reused_tokens=2016),
                        dict(output_tokens=3.0), dict(output_tokens=6), dict(output_tokens=0),
                        dict(output_tokens=32), dict(output_tokens=33), dict(finish_reason="other"),
                        dict(finish_reason="length"), dict(raw="AZ/zz"), dict(choice="invalid"),
                        dict(choice=True), dict(raw=None), dict(raw="\ud800", choice="invalid"),
                        dict(latency_ms=-1), dict(latency_ms=float("inf")), dict(latency_ms=True),
                        dict(latency_ms=float("nan")), dict(latency_ms=0.0001),
                        dict(tokens_sha256="F"*64), dict(tokens_sha256="a"*63)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                gguf.validate(dict(row, **changes))
        self.backend.assert_not_called()


if __name__ == "__main__":
    unittest.main()
