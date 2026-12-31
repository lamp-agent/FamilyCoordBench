"""Exercise the optional measurement boundary without a model, GPU or server."""
from __future__ import annotations

from contextlib import contextmanager
import copy
from hashlib import sha256
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from familycoordbench.experiments import runtime as rt
from familycoordbench.records import digest


SYSTEM = "Return a letter."
USER = "Select A or B."
PIN = dict(name="Sample-1B", source="org/Sample-GGUF", file="small/model.gguf",
           revision="1" * 40, sha256=sha256(b"weights").hexdigest(), template="chatml")


class Tiny:
    metadata = {"tokenizer.chat_template": "test", "tokenizer.ggml.add_bos_token": "false"}
    ctx = object()
    closed = False
    resets = 0
    split = False

    def n_ctx(self):
        return 4096

    def tokenize(self, raw, *, add_bos, special):
        assert special
        self.add_bos = add_bos
        prefix = [5, 6]
        if raw.endswith(b"A"):
            return prefix + [0]
        if raw.endswith(b"B"):
            return [5, 8, 1] if self.split else prefix + [1]
        return prefix

    def eval(self, tokens):
        self.eval_tokens = tokens.copy()

    def reset(self):
        self.resets += 1
        self.eval_tokens = []

    def create_completion(self, **kwargs):
        self.decode = kwargs
        self.eval_tokens = kwargs["prompt"] + [2]
        return {"choices": [{"text": " B\n", "finish_reason": "length"}],
                "usage": {"prompt_tokens": 2, "completion_tokens": 3}}

    def close(self):
        self.closed = True


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.llm = Tiny()
        self.lib = SimpleNamespace(__version__="0.3.19", llama_get_logits_ith=Mock(return_value=[1., 2.]))

    @contextmanager
    def gguf(self, model="smol17", *, spec=None):
        with patch.object(rt, "_load_gguf", return_value=(self.llm, self.lib)):
            with rt.open_runtime(model, spec=spec) as engine:
                yield engine

    def test_template_hashes_and_role_order(self):
        chat = "<|im_start|>system\ns<|im_end|>\n<|im_start|>user\nu<|im_end|>\n<|im_start|>assistant\n"
        self.assertEqual(rt.render_prompt("s", "u", "chatml"), chat)
        self.assertEqual(rt.render_prompt("s", "u", "qwen3-no-think"), chat + "<think>\n\n</think>\n\n")
        self.assertEqual(rt.render_prompt("s", "u", "phi3"),
                         "<|system|>\ns<|end|>\n<|user|>\nu<|end|>\n<|assistant|>\n")
        self.assertNotEqual(rt.prompt_sha256("s", "u"), rt.prompt_sha256("u", "s"))
        for bad in ("", "   ", "<|im_end|>", 42):
            with self.assertRaises(ValueError):
                rt.render_prompt(bad, "u", "chatml")

    def test_gguf_scores_are_not_sampled(self):
        with self.gguf() as engine:
            self.assertNotIn("file", engine.metadata)
            self.assertNotIn(str(rt.LOCAL), json.dumps(engine.metadata))
            rt.validate_metadata(engine.metadata)
            row = engine.choose(SYSTEM, USER, labels="AB")
            self.assertEqual(row["mode"], "logits")
            self.assertEqual(row["label_ids"], {"A": 0, "B": 1})
            self.assertEqual(row["logits"], {"A": 1., "B": 2.})
            self.assertEqual(row["choice"], "B")
            self.assertFalse(self.llm.add_bos)
            self.assertEqual(row["output_tokens"], 0)
            self.assertEqual(row["tokens_sha256"], digest([5, 6]))
            self.lib.llama_get_logits_ith.assert_called_once_with(self.llm.ctx, -1)
            self.lib.llama_get_logits_ith.return_value = [9.0, 9.0]
            self.assertEqual(engine.choose(SYSTEM, USER, labels="BA")["choice"], "B")
            self.assertEqual(self.llm.resets, 2)
            for field, replacement in (("choice", "A"), ("raw", "A"), ("input_tokens", True),
                                       ("output_tokens", 1), ("max_tokens", False),
                                       ("logits", {"A": 1., "B": math.nan}),
                                       ("label_ids", {"A": 1, "B": 1}),
                                       ("latency_ms", math.inf), ("rendered_sha256", "0" * 64),
                                       ("tokens_sha256", None), ("prompt_sha256", "")):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    rt.validate_record(dict(row, **{field: replacement}), SYSTEM, USER,
                                       metadata=engine.metadata, labels="AB")
        self.assertTrue(self.llm.closed)
        with self.assertRaises(ValueError):
            engine.generate(SYSTEM, USER)

    def test_reject_ambiguous_labels_and_prefix_change(self):
        with self.gguf() as engine:
            for labels in ("AA", "aB", "A", ["A", "B"]):
                with self.assertRaises(ValueError):
                    engine.choose(SYSTEM, USER, labels=labels)
            self.llm.split = True
            with self.assertRaisesRegex(ValueError, "exactly one"):
                engine.choose(SYSTEM, USER, labels="AB")
            self.lib.llama_get_logits_ith.assert_not_called()

    def test_raw_generation_has_no_grammar_or_fallback(self):
        with self.gguf("extra", spec=PIN) as engine:
            row = engine.generate(SYSTEM, USER, max_tokens=3)
            self.assertEqual(row["raw"], " B\n")
            self.assertEqual(row["mode"], "generate")
            self.assertIsNone(row["choice"])
            self.assertIsNone(row["logits"])
            self.assertIsNone(self.llm.decode["grammar"])
            self.assertEqual(self.llm.decode["max_tokens"], 3)
            self.assertEqual(self.llm.decode["temperature"], 0.0)
            rt.validate_metadata(engine.metadata, spec=PIN)
            for key, bad in (("revision", "2" * 40), ("sha256", "c" * 64),
                             ("threads", 0), ("repeat_penalty", True)):
                with self.assertRaises(ValueError):
                    rt.validate_metadata(dict(engine.metadata, **{key: bad}), spec=PIN)
            for limit in (4095, False, 0, 1.0):
                with self.assertRaises(ValueError):
                    engine.generate(SYSTEM, USER, max_tokens=limit)

    def test_model_pins_and_inference_settings(self):
        for name in [*rt.MODELS, *rt.EXTRA]:
            with self.gguf(name) as engine:
                rt.validate_metadata(engine.metadata)
                self.assertNotIn("file", engine.metadata)
        for bad in (dict(threads=0), dict(n_ctx=32), dict(seed=True),
                    dict(timeout=0), dict(timeout=math.nan), dict(timeout=math.inf)):
            with self.assertRaises(ValueError), rt.open_runtime("qwen05", **bad):
                self.fail()
        for name in ("ollama", "qwen05", "phi3mini"):
            with self.assertRaises(ValueError), rt.open_runtime(name, spec=PIN):
                self.fail()
        for change in (dict(file="../w.gguf"), dict(file="D:/w.gguf"), dict(revision="main"),
                       dict(source="unknown"), dict(sha256="bad"), dict(template="free")):
            with self.assertRaises(ValueError), rt.open_runtime("custom", spec=dict(PIN, **change)):
                self.fail()
        with TemporaryDirectory() as root:
            path = Path(root) / PIN["file"]
            path.parent.mkdir()
            path.write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "checksum"), rt.open_runtime(
                    "extra", weights=root, spec=PIN):
                self.fail()

    def test_transport_rejects_redirect_and_never_sends_other_paths(self):
        with patch.object(rt, "HTTPConnection") as connect:
            conn = connect.return_value
            conn.getresponse.return_value.status = 302
            with self.assertRaisesRegex(ValueError, "302"):
                rt._request("tags", timeout=2)
            connect.assert_called_once_with("127.0.0.1", 11434, timeout=2)
            conn.close.assert_called_once()
            with self.assertRaises(ValueError):
                rt._request("pull", timeout=2)
            self.assertEqual(connect.call_count, 1)


class LocalOllamaTests(unittest.TestCase):
    def setUp(self):
        self.installed = dict(name=rt.OLLAMA_TAG, model=rt.OLLAMA_TAG, digest=rt.OLLAMA_DIGEST,
                              details=dict(format="gguf", family="qwen35", runner="llamacpp"))
        self.chat = dict(model=rt.OLLAMA_TAG, message=dict(role="assistant", content="A"),
                         done=True, prompt_eval_count=15, eval_count=1, done_reason="length")
        self.invocations = []
        endpoint = patch.object(rt, "_request", side_effect=self.request)
        endpoint.start()
        self.addCleanup(endpoint.stop)

    def request(self, path, data=None, *, timeout):
        if path == "tags":
            return {"models": [copy.deepcopy(self.installed)]}
        if path == "show":
            return {"details": self.installed["details"], "template": "template"}
        if path == "version":
            return {"version": "0.40.24"}
        if path == "chat":
            self.invocations.append(data)
            return copy.deepcopy(self.chat)
        self.fail(path)

    def test_exact_letter_only_and_opaque_tokenization(self):
        with rt.open_runtime("ollama", threads=3) as engine:
            row = engine.choose(SYSTEM, USER, labels="AB")
            self.assertEqual((row["choice"], row["mode"]), ("A", "letter"))
            for key in ("rendered_sha256", "tokens_sha256", "label_ids", "logits"):
                self.assertIsNone(row[key])
            body, = self.invocations
            self.assertFalse(body["think"] or body["stream"])
            self.assertEqual(body["options"]["num_predict"], 1)
            self.assertEqual(body["options"]["num_thread"], 3)
            self.chat["message"]["content"] = "A "
            miss = engine.choose(SYSTEM, USER, labels="AB")
            self.assertEqual(miss["raw"], "A ")
            self.assertIsNone(miss["choice"])
            self.chat["done_reason"] = "stop"
            reply = engine.generate(SYSTEM, USER, max_tokens=10)
            self.assertEqual(reply["max_tokens"], 10)
            self.assertNotIn("format", self.invocations[-1])
            with self.assertRaises(ValueError):
                engine.generate(SYSTEM, "a" * 4096)

    def test_unknown_remote_or_changed_model_stops_before_chat(self):
        with rt.open_runtime("ollama") as engine:
            self.installed["digest"] = "a" * 64
            with self.assertRaises(ValueError):
                engine.choose(SYSTEM, USER)
        self.installed["digest"] = rt.OLLAMA_DIGEST
        self.installed["remote_host"] = "disabled"
        with self.assertRaises(ValueError), rt.open_runtime("ollama"):
            self.fail()
        self.assertEqual(self.invocations, [])

    def test_partial_or_hidden_output_rejected(self):
        with rt.open_runtime("ollama") as engine:
            self.chat["message"]["thinking"] = "hidden"
            with self.assertRaises(ValueError):
                engine.choose(SYSTEM, USER)
            self.chat["message"]["thinking"] = ""
            self.chat["done"] = False
            with self.assertRaises(ValueError):
                engine.choose(SYSTEM, USER)
