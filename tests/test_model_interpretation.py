"""Text-only model readers, with a tiny simulated logit source for all IO tests."""
from collections import Counter
from contextlib import ExitStack, redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from familycoordbench.experiments import intentions as study, runtime
from familycoordbench.records import digest, encode, json_bytes


class ReplyGridTests(unittest.TestCase):
    def test_frozen_inputs_and_only_visible_information(self):
        spec, cells, trials = study._design()
        self.assertEqual(spec["prompts_sha256"],
                         "de9f92a02dd9df2dded6f0dc8afd4e12a03da9477abb01db2d119bacee9c6026")
        self.assertEqual(spec["inputs_sha256"],
                         "46d931a0255f7fdd95ee63c6ffda6c36c2230debd0c303c5ecc15bd75cb36bc3")
        self.assertEqual(len(set(spec["models"])), 10)
        self.assertEqual((spec["n_ctx"], spec["threads"], spec["seed"]), (512, 6, 42))
        self.assertEqual(Counter(source for source, *_ in cells),
                         {"script": 48, "qwen05": 48, "qwen3b": 48})
        self.assertEqual((spec["cells"], spec["distinct_replies"], spec["trials"]), (144, 136, 272))
        self.assertEqual(Counter(t["key"][0] for t in trials), {"zh": 128, "en": 144})
        self.assertEqual(len({t["prompt"] for t in trials}), 272)
        shuffled = [("hidden", lang, "private", "different", text)
                    for _, lang, _, _, text in reversed(cells)]
        self.assertEqual(study._trials(shuffled), trials)
        for first, rotated in zip(trials[::2], trials[1::2], strict=True):
            lang, _, order = first["key"]
            self.assertEqual((order, rotated["key"][-1]), ("original", "rotate"))
            self.assertEqual(first["text"], rotated["text"])
            self.assertEqual(first["prompt"][0], rotated["prompt"][0])
            self.assertEqual(first["prompt"][0], study.SYSTEMS[lang])
            left, right = (item["prompt"][1].rsplit("\n", 4) for item in (first, rotated))
            self.assertEqual(left[0], right[0])
            self.assertTrue(left[0].endswith("\n" + first["text"] + "\n"))
            choices = [s[3:] for s in left[1:]]
            self.assertEqual([s[3:] for s in right[1:]], choices[1:] + choices[:1])
        with patch.dict(study.OPTIONS["en"], yes="Different wording"), self.assertRaises(ValueError):
            study.plan()

    def test_exact_pairs_keep_whitespace_language_and_line_breaks(self):
        pairs = [("en", "OK"), ("en", "OK "), ("zh", "OK"), ("zh", "\nOK\n"), ("zh", "OK")]
        trials = study._trials([("script", lang, "brief", "yes", text) for lang, text in pairs])
        self.assertEqual(len(trials), 8)
        self.assertEqual({(t["key"][0], t["text"]) for t in trials}, set(pairs))

    def test_actual_slot_ceiling_and_majority_control(self):
        cells = study._cells()
        decoded = {(lang, text, order): "decline" for _, lang, _, _, text in cells
                   for order in study.ORDERS}
        rows = [dict(input_tokens=17, output_tokens=0, latency_ms=0.125)] * len(decoded)
        result = study.score(cells, decoded, rows)
        self.assertEqual(result["cost"], dict(input_tokens=4624, output_tokens=0,
                                              calls=272, latency_us=34000))
        self.assertEqual(result["conflicting_targets"], 1)
        self.assertEqual(result["max_target_matches"], 143)
        self.assertEqual(result["unique"]["all"]["same_decision"], 136)
        self.assertEqual(result["unique"]["all"]["same_letter"], 0)
        self.assertEqual(result["all"]["both_orders_match"], 96)
        self.assertEqual(result["all"]["original"]["missed_confirmation"], 24)
        self.assertEqual(result["all"]["rotate"]["false_confirmation"], 0)
        self.assertEqual(len(result["groups"]), 6)
        for group in result["groups"].values():
            self.assertEqual(group["cells"], 24)
            self.assertEqual(group["original"]["matches"], 16)


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        # Two texts, three slots, four probes. Never load a model or write to a results tree.
        cells = [("script", "en", "brief", "yes", "I'll do it."),
                 ("qwen05", "zh", "brief", "check", "好的，我明白了。"),
                 ("qwen3b", "zh", "warm", "withdraw", "好的，我明白了。")]
        small_hash = digest([t["prompt"] for t in study._trials(cells)])
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "example run"
        self.model = "qwen05"
        self.log = self.root / self.model / "responses.jsonl"
        self.meta = self.root / self.model / "metadata.json"
        llm = Mock(metadata={}, ctx=object())
        llm.n_ctx.return_value = 512
        llm.tokenize.side_effect = lambda raw, **_: list(raw)
        llm.eval.side_effect = lambda tokens: setattr(llm, "eval_tokens", tokens)
        self.values = {ord(c): 70.0 - ord(c) for c in "ABCD"}
        self.logits = Mock(return_value=self.values)
        lib = SimpleNamespace(__version__="0.3.19", llama_get_logits_ith=self.logits)
        self.load = Mock(return_value=(llm, lib))
        self.output = io.StringIO()
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(runtime, "_load_gguf", self.load))
        stack.enter_context(patch.object(study, "_cells", return_value=cells))
        stack.enter_context(patch.object(study, "PROMPTS_SHA256", small_hash))
        stack.enter_context(redirect_stdout(self.output))
        study.main(["prepare", str(self.root)])
        self.assertIn(small_hash, self.output.getvalue())

    def test_prefix_resume_and_position_bias(self):
        self.logits.side_effect = [self.values, RuntimeError("interrupt")]
        with self.assertRaisesRegex(RuntimeError, "interrupt"):
            study.collect(self.root, self.model)
        first = self.log.read_bytes()
        self.assertEqual(len(first.splitlines()), 1)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            study.decisions(self.root, self.model)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            study.finalize(self.root, verify=False)
        self.assertFalse((self.root / "results.json").exists())
        self.logits.side_effect = None
        study.main(["run", str(self.root), self.model])
        study.collect(self.root, self.model)
        self.assertEqual(self.load.call_count, 2)
        self.assertEqual(self.logits.call_count, 5)
        self.assertTrue(self.log.read_bytes().startswith(first))
        answers = study.decisions(self.root, self.model)
        self.assertEqual(len(answers), 4)
        self.assertEqual(answers["zh", "好的，我明白了。", "original"], "yes")
        self.assertEqual(answers["zh", "好的，我明白了。", "rotate"], "check")
        self.assertEqual(answers["en", "I'll do it.", "original"], "yes")
        spec, cells, trials = study._design()
        _, rows = study._prefix(self.root, self.model, spec, trials)
        stats = study.score(cells, answers, rows)
        self.assertEqual(stats["unique"]["all"]["same_letter"], 2)
        self.assertEqual(stats["unique"]["all"]["same_decision"], 0)
        self.assertEqual(stats["unique"]["all"]["lost_yes"], 2)
        self.assertEqual(stats["all"]["original"]["false_confirmation"], 2)
        self.assertEqual(stats["all"]["rotate"]["missed_confirmation"], 1)
        self.assertEqual(stats["all"]["rotate"]["matrix"]["decline"]["check"], 1)
        self.assertEqual(stats["all"]["both_orders_match"], 0)
        self.assertEqual(stats["cost"]["calls"], 4)

    def test_invalid_log_never_resumes_or_returns_decisions(self):
        study.collect(self.root, self.model)
        data = self.log.read_bytes()
        lines = data.splitlines(keepends=True)
        row = json.loads(lines[0])
        mismatched = dict(row, record=dict(row["record"], prompt_sha256="0" * 64))
        changed = dict(row, record=dict(row["record"], choice="C"))
        for damaged in (data[:-1], data + lines[-1], lines[1] + lines[0] + b"".join(lines[2:]),
                        encode(mismatched) + b"\n" + b"".join(lines[1:]),
                        encode(changed) + b"\n" + b"".join(lines[1:]),
                        encode(dict(row, run_sha256="0" * 64)) + b"\n" + b"".join(lines[1:])):
            self.log.write_bytes(damaged)
            with self.assertRaises(ValueError):
                study.decisions(self.root, self.model)
            with self.assertRaises(ValueError):
                study.collect(self.root, self.model)
            self.assertEqual(self.log.read_bytes(), damaged)
        self.assertEqual(self.load.call_count, 1)

    def test_model_plan_and_budget_are_bound(self):
        for method in (study.collect, study.decisions):
            with self.assertRaises(ValueError):
                method(self.root, "ollama")
        self.load.assert_not_called()
        study.collect(self.root, self.model)
        meta = json.loads(self.meta.read_bytes())
        for change in (dict(seed=14), dict(threads=4), dict(n_ctx=513), dict(version="0.3.18"),
                       dict(model="smol17"), dict(sha256="f" * 64)):
            self.meta.write_bytes(json_bytes(dict(meta, **change)))
            with self.assertRaises(ValueError):
                study.decisions(self.root, self.model)
        self.meta.write_bytes(json_bytes(meta))
        (self.root / "plan.json").write_bytes(json_bytes(dict(study.plan(), protocol="other")))
        with self.assertRaises(ValueError):
            study.decisions(self.root, self.model)
        with self.assertRaises(ValueError):
            study.collect(self.root, self.model)

    def test_same_template_logs_cannot_be_swapped(self):
        other = "qwen3b"
        for model in (self.model, other):
            study.collect(self.root, model)
        other_dir = self.root / other
        meta = json.loads(self.meta.read_bytes())
        peer = json.loads((other_dir / "metadata.json").read_bytes())
        self.assertEqual(meta["template"], peer["template"])
        self.assertNotEqual(meta["sha256"], peer["sha256"])
        self.log.write_bytes((other_dir / "responses.jsonl").read_bytes())
        for method in (study.collect, study.decisions):
            with self.assertRaisesRegex(ValueError, "wrong trial, run"):
                method(self.root, self.model)
        self.assertEqual(self.load.call_count, 2)

    def test_cli_seal_verify_and_detect_edits_without_weights(self):
        for model in study.GGUF:
            study.collect(self.root, model)
        self.assertEqual(self.logits.call_count, 40)
        self.load.side_effect = AssertionError("replay attempted to load a model")
        study.main(["seal", str(self.root)])
        study.main(["verify", str(self.root)])
        self.assertIn("10 checkpoints, 40 decisions", self.output.getvalue())
        self.assertEqual(len(study.decisions(self.root, self.model)), 4)
        with self.assertRaisesRegex(ValueError, "sealed"):
            study.collect(self.root, self.model)
        lines = self.log.read_bytes().splitlines(keepends=True)
        row = json.loads(lines[0])
        row["record"]["latency_ms"] += 1
        row["record"]["latency_ms"] = round(row["record"]["latency_ms"], 3)
        self.log.write_bytes(encode(row) + b"\n" + b"".join(lines[1:]))
        with self.assertRaisesRegex(ValueError, "manifest"):
            study.decisions(self.root, self.model)
        with self.assertRaisesRegex(ValueError, "manifest"):
            study.finalize(self.root, verify=True)


if __name__ == "__main__":
    unittest.main()
