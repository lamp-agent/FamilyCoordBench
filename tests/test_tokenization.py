"""Small, offline token audits with a vocabulary that has no inference methods."""
from contextlib import ExitStack, nullcontext, redirect_stdout
from hashlib import sha256
from io import StringIO
from itertools import islice
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from familycoordbench.analysis.replicates import compare
from familycoordbench.experiments import contacts, forecast, instructions, intentions, recovery, runtime
from familycoordbench.records import digest, encode, manifest, store
from tools import check_tokenization as checker


class Vocabulary:
    def __init__(self):
        self.metadata = {"tokenizer.chat_template": "fixture"}
        self.close = Mock()
        self.split = False

    def tokenize(self, raw, *, add_bos, special):
        if special is not True:
            raise AssertionError("expected special tokens")
        prefix = [100000] if add_bos else []
        return prefix + list(map(ord, raw.decode())) + ([0] if self.split and raw.endswith(b"B") else [])


class Recorder:
    """Fabricate a deterministic first-letter recording for a temporary study."""
    def __init__(self, model, settings):
        pin = runtime._gguf_spec(model, None)
        pin.pop("file")
        self.metadata = dict(**pin, **settings, model=model, backend="gguf", device="cpu",
                             version="0.3.19", expected_version="0.3.19", runtime="llama-cpp-python",
                             n_batch=512, python="3.12", platform="fixture", repeat_penalty=1.0,
                             temperature=0.0, add_bos=model == "phi3mini", template_sha256=digest("fixture"))

    def choose(self, *prompt, labels):
        text = runtime.render_prompt(*prompt, self.metadata["template"])
        ids = ([100000] if self.metadata["add_bos"] else []) + list(map(ord, text))
        return dict(mode="logits", choice=labels[0], raw=labels[0], finish_reason="scored",
                    logits={s: float(s == labels[0]) for s in labels}, label_ids={s: ord(s) for s in labels},
                    input_tokens=len(ids), output_tokens=0, max_tokens=0, latency_ms=1.0,
                    prompt_sha256=runtime.prompt_sha256(*prompt), tokens_sha256=digest(ids),
                    rendered_sha256=sha256(text.encode()).hexdigest())


class TokenizationTests(unittest.TestCase):
    def setUp(self):
        st = self.stack = ExitStack()
        self.addCleanup(st.close)
        self.root = Path(st.enter_context(TemporaryDirectory())).resolve()
        self.vocab = Vocabulary()
        self.lib = SimpleNamespace(Llama=Mock(return_value=self.vocab), __version__="0.3.19")
        st.enter_context(patch.dict(sys.modules, llama_cpp=self.lib))
        st.enter_context(patch.object(runtime, "LOCAL", self.root / "weights"))
        st.enter_context(patch.object(runtime, "_load_gguf", side_effect=AssertionError("no inference")))
        self.ensure = st.enter_context(patch.object(checker.weights, "ensure", return_value="verified"))
        st.enter_context(patch.object(instructions, "items", return_value=list(islice(instructions.items(), 2))))
        cells = [("script", "zh", "brief", "yes", "交给我吧。")]
        st.enter_context(patch.object(intentions, "_cells", return_value=cells))
        st.enter_context(patch.object(intentions, "PROMPTS_SHA256",
                                      digest([t["prompt"] for t in intentions._trials(cells)])))
        st.enter_context(patch.object(recovery, "cohort", return_value=[1031]))
        st.enter_context(patch.object(contacts, "specs", return_value=[(1031, contacts.VALUES[0], "original")]))
        st.enter_context(patch.object(forecast, "seeds", return_value=[1000]))

    def record(self, name, model="qwen05", *, platform="fixture"):
        study = checker.STUDIES[name]
        folder = self.root / name
        if not folder.exists():
            study.prepare(folder)
        readers = study in (instructions, intentions)
        recorder = Recorder(model, study.SETTINGS if readers else study.CONFIG)
        recorder.metadata["platform"] = platform
        with patch.object(study, "open_runtime", return_value=nullcontext(recorder)), redirect_stdout(StringIO()):
            study.collect(folder, model)
        return folder / model / ("responses.jsonl" if readers else "decisions.jsonl")

    def test_five_studies_rebuild_visible_prompts_and_open_one_vocabulary(self):
        paths = {name: self.record(name) for name in checker.STUDIES}
        before = {name: p.read_bytes() for name, p in paths.items()}
        out = StringIO()
        with redirect_stdout(out):
            checker.main([str(self.root), "--model", "qwen05", "--complete"])
        report = json.loads(out.getvalue())["studies"]
        self.assertEqual(set(report), set(paths))
        for name, p in paths.items():
            self.assertTrue(report[name]["complete"])
            self.assertFalse(report[name]["sealed"])
            self.assertIsNone(report[name]["manifest_sha256"])
            self.assertEqual(report[name]["selected_sha256"]["qwen05/" + p.name],
                             sha256(before[name]).hexdigest())
            self.assertEqual(report[name]["records"], len(before[name].splitlines()))
            self.assertEqual(p.read_bytes(), before[name])
        self.assertEqual(report["contacts"]["records"], 3)
        self.assertEqual(report["contacts"]["label_ids"], {s: [ord(s)] for s in "ABCD"})
        self.assertEqual(report["recovery"]["label_ids"], {s: [ord(s)] for s in "ABCDEF"})
        self.assertEqual(report["forecast"]["template_sha256"], digest("fixture"))
        self.lib.Llama.assert_called_once()
        self.assertIs(self.lib.Llama.call_args.kwargs["vocab_only"], True)
        self.assertEqual(self.lib.Llama.call_args.kwargs["n_gpu_layers"], 0)
        self.ensure.assert_called_once_with(runtime.LOCAL, "qwen05", download=False)
        self.vocab.close.assert_called_once()

    def test_fresh_seals_link_each_token_receipt_to_its_comparison(self):
        self.stack.enter_context(patch.object(intentions, "GGUF", ("qwen05",)))
        roots = {"left": self.root / "left run", "right": self.root / "right run"}
        receipts = {}
        for side, root in roots.items():
            self.root = root
            path = self.record("intentions", platform=side)
            folder = root / "intentions"
            intentions.finalize(folder, verify=False)
            receipt = checker.verify(root, "qwen05", complete=True)["intentions"]
            self.assertTrue(receipt["sealed"])
            files = [folder / "plan.json", path.parent / "metadata.json", path]
            self.assertEqual(receipt["selected_sha256"], {
                p.relative_to(folder).as_posix(): sha256(p.read_bytes()).hexdigest() for p in files})
            receipts[side] = receipt
        pair = compare(roots["left"], roots["right"], studies=["intentions"])["studies"]["intentions"]
        self.assertFalse(pair["identical_manifest"])
        self.assertTrue(pair["models"]["qwen05"]["environment_changed"])
        self.assertTrue(pair["totals"]["full_choice_match"])
        for side, receipt in receipts.items():
            self.assertEqual(receipt["manifest_sha256"], pair[side + "_manifest_sha256"])
            self.assertEqual(receipt["selected_sha256"]["plan.json"], pair["plan_sha256"])
            self.assertEqual(receipt["model_sha256"], pair["models"]["qwen05"]["model_sha256"])

    def test_changed_unsealed_log_does_not_get_a_stale_receipt(self):
        path = self.record("instructions")
        inspect = checker._readers

        def concurrent_change(*args):
            result = inspect(*args)
            path.write_bytes(path.read_bytes().replace(b'"latency_ms":1.0', b'"latency_ms":2.0'))
            return result

        with patch.object(checker, "_readers", side_effect=concurrent_change), self.assertRaisesRegex(
                ValueError, "changed during tokenization"):
            checker.verify(self.root, "qwen05")

    def test_reader_and_adaptive_prefixes_are_identified_without_repair(self):
        for name in ("instructions", "contacts", "recovery", "forecast"):
            with self.subTest(name=name):
                path = self.record(name)
                line = path.read_bytes().splitlines(keepends=True)[0]
                path.write_bytes(line)
                report = checker.verify(self.root, "qwen05", studies=[name])[name]
                self.assertEqual(report["records"], 1)
                self.assertFalse(report["complete"])
                with self.assertRaisesRegex(ValueError, "incomplete"):
                    checker.verify(self.root, "qwen05", studies=[name], complete=True)
                path.write_bytes(line[:-1])
                with self.assertRaises(ValueError):
                    checker.verify(self.root, "qwen05", studies=[name])
                self.assertEqual(path.read_bytes(), line[:-1])

    def test_complete_checks_planned_studies_unless_scoped_explicitly(self):
        for model in ("smol360", "qwen05"):
            self.record("instructions", model)
        contacts.prepare(self.root / "contacts")
        with self.assertRaisesRegex(ValueError, "contacts: missing model"):
            checker.verify(self.root, "smol360", complete=True)
        self.ensure.assert_not_called()
        out = StringIO()
        with redirect_stdout(out):
            checker.main([str(self.root), "--model", "smol360", "--model", "qwen05",
                          "--study", "instructions", "--complete"])
        reports = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([r["model"] for r in reports], ["smol360", "qwen05"])
        self.assertTrue(all(list(r["studies"]) == ["instructions"] for r in reports))
        self.assertEqual(self.vocab.close.call_count, 2)

    def test_changed_token_fields_and_non_single_letter_fail(self):
        for name in ("intentions", "contacts"):
            path = self.record(name)
            lines = path.read_bytes().splitlines(keepends=True)
            for key in ("label_ids", "input_tokens", "tokens_sha256"):
                item = json.loads(lines[0])
                row = item["record"]
                row[key] = dict(row[key], A=12345) if key == "label_ids" else (
                    1 if key == "input_tokens" else "f" * 64)
                damaged = encode(item) + b"\n" + b"".join(lines[1:])
                path.write_bytes(damaged)
                with self.assertRaisesRegex(ValueError, key):
                    checker.verify(self.root, "qwen05", studies=[name])
                self.assertEqual(path.read_bytes(), damaged)
            path.write_bytes(b"".join(lines))
        self.vocab.split = True
        with self.assertRaisesRegex(ValueError, "distinct token"):
            checker.verify(self.root, "qwen05", studies=["contacts"])

    def test_bos_template_and_version_match_the_actual_vocabulary(self):
        for model in ("qwen3_4", "phi3mini"):
            self.record("instructions", model)
            result = checker.verify(self.root, model)["instructions"]
            self.assertEqual(result["add_bos"], model == "phi3mini")
        self.vocab.metadata["tokenizer.ggml.add_bos_token"] = "false"
        with self.assertRaisesRegex(ValueError, "add_bos"):
            checker.verify(self.root, "phi3mini")
        self.vocab.metadata["tokenizer.chat_template"] = "changed"
        with self.assertRaisesRegex(ValueError, "template_sha256"):
            checker.verify(self.root, "qwen3_4")
        self.lib.__version__ = "different"
        with self.assertRaisesRegex(ValueError, "version"):
            checker.verify(self.root, "qwen3_4")

    def test_seal_detects_changes_even_to_unscored_fields(self):
        path = self.record("instructions")
        folder = self.root / "instructions"
        store(folder / "manifest.json", manifest(folder, instructions.PROTOCOL, (
            "plan.json", "qwen05/metadata.json", "qwen05/responses.jsonl")))
        self.assertTrue(checker.verify(self.root, "qwen05")["instructions"]["sealed"])
        path.write_bytes(path.read_bytes().replace(b'"latency_ms":1.0', b'"latency_ms":2.0'))
        with self.assertRaisesRegex(ValueError, "manifest"):
            checker.verify(self.root, "qwen05")

    def test_missing_model_or_ineligible_study_never_loads_a_vocabulary(self):
        for alias, studies in (("ollama", None), ("qwen05", None), ("qwen3_4", ["recovery"])):
            with self.assertRaises(ValueError):
                checker.verify(self.root, alias, studies=studies)
        self.ensure.assert_not_called()
        self.record("instructions")
        self.ensure.side_effect = ValueError("digest mismatch")
        with self.assertRaisesRegex(ValueError, "digest"):
            checker.verify(self.root, "qwen05")
        self.lib.Llama.assert_not_called()
