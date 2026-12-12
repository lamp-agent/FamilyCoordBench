"""Exercise cold replay and offline verification with synthetic CPU readings."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from fcb.relay import coldcheck, infer
from fcb.relay.protocol import MODELS, probes, specification
from fcb.suite import encode, save
from fcb.world import fingerprint


class ColdCheckTests(unittest.TestCase):
    def setUp(self):
        grid = patch("fcb.relay.readers.require_grid")
        grid.start()
        self.addCleanup(grid.stop)
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root/"checks"/"cold.json"
        self.trials = probes()
        self.ids = {q["prompt"]: [i, 1, 2] for i, q in enumerate(self.trials)}
        self.rows = [dict(key=q["key"], a=1.0, b=1.0, label_ids=[32, 33], input_tokens=3,
                          reused_tokens=int(i % 48 != 0), latency_ms=1.0,
                          tokens_sha256=fingerprint(self.ids[q["prompt"]]))
                     for i, q in enumerate(self.trials)]
        for model in MODELS:
            folder = self.root/model
            folder.mkdir()
            save(folder/"config.json", dict(model=model, metadata=MODELS[model], spec=specification(),
                                           llama_cpp="mock", threads=4, device="cpu", seed=42, add_bos=False))
            self.write_scores(model)

        self.llms = [Mock() for _ in MODELS]
        lib = SimpleNamespace(__version__="mock")
        backend = patch.object(infer, "load", side_effect=[(llm, lib) for llm in self.llms])
        self.load = backend.start()
        self.addCleanup(backend.stop)

    def write_scores(self, model):
        data = "".join(encode(row) + "\n" for row in self.rows)
        (self.root/model/"scores.jsonl").write_bytes(data.encode("ascii"))

    def simulate(self):
        def tokenize(llm, prompt):
            ids = self.ids[prompt]
            if llm is self.llms[0] and ids[0] == 47:
                return [0, 9, 8], [31, 32]
            return ids, [32, 33]

        def measure(llm, lib, ids, labels, retain):
            self.assertEqual(retain, 0)
            self.assertEqual(llm.reset.call_count, llm.evaluated.call_count + 1)
            llm.evaluated()
            return (0.75, 1.5) if ids[0] == 0 else (1.0, 1.0)

        with patch.object(infer, "tokenize", tokenize), patch.object(infer, "measure", measure):
            return coldcheck.run(self.root, self.out)

    def test_cold_endpoints_include_disagreements(self):
        report = self.simulate()
        self.assertEqual(self.load.call_args_list, [call(model, threads=4) for model in MODELS])
        for model, llm in zip(MODELS, self.llms):
            llm.close.assert_called_once()
            self.assertEqual(llm.reset.call_count, 6)
            samples = report["models"][model]["samples"]
            self.assertEqual([s["key"] for s in samples], [q["key"] for q in self.trials[47::48]])
            self.assertTrue(all(s["original"]["reused_tokens"] == 1 for s in samples))
            self.assertTrue(all(s["cold"]["reused_tokens"] == 0 for s in samples))
        first = report["models"]["qwen05"]["samples"][0]
        self.assertEqual((first["original"]["argmax"], first["cold"]["argmax"]), ("A", "B"))
        self.assertEqual(report["summary"], dict(trials=18, label_ids_match=17, tokens_match=17,
                                                 argmax_match=17, max_abs_diff_a=0.25,
                                                 max_abs_diff_b=0.5, max_abs_diff=0.5))
        self.assertEqual(coldcheck.verify(self.out, self.root), report)
        data = self.out.read_bytes()
        with self.assertRaises(FileExistsError):
            coldcheck.run(self.root, self.out)
        self.assertEqual(self.out.read_bytes(), data)
        self.assertEqual(self.load.call_count, 3)

    def test_reject_missing_reuse_or_incomplete_grid_before_loading(self):
        self.rows[-1]["reused_tokens"] = 0
        self.write_scores("qwen3b")
        with self.assertRaisesRegex(ValueError, "reuse"):
            coldcheck.run(self.root, self.out)
        self.rows.pop()
        self.write_scores("qwen3b")
        with self.assertRaises(ValueError):
            coldcheck.run(self.root, self.out)
        self.load.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_verify_rebuilds_samples_and_aggregates(self):
        report = self.simulate()
        for path, value in [(("key",), "different"), (("original", "a"), 99),
                            (("cold", "a"), 1.25), (("cold", "b"), True),
                            (("cold", "reused_tokens"), 1), (("cold", "token_ids"), [9]),
                            (("cold", "label_ids"), [32, 32]), (("cold", "tokens_sha256"), "0"*64),
                            (("argmax_match",), True), (("max_abs_diff",), 0),
                            (("summary", "trials"), 17), (("models", "qwen3b", "samples"), []),
                            (("models", "smol17", "summary", "tokens_match"), 5)]:
            with self.subTest(path=path):
                altered = deepcopy(report)
                node = altered if path[0] in ("summary", "models") else altered["models"]["qwen05"]["samples"][0]
                for part in path[:-1]:
                    node = node[part]
                node[path[-1]] = value
                save(self.out, altered)
                with self.assertRaises(ValueError):
                    coldcheck.verify(self.out, self.root)
        save(self.out, report)
        self.rows[47]["a"] = 2.0
        self.write_scores("smol17")
        with self.assertRaises(ValueError):
            coldcheck.verify(self.out, self.root)

    def test_close_on_failed_measurement(self):
        with patch.object(infer, "tokenize", side_effect=ValueError("bad encoding")):
            with self.assertRaisesRegex(ValueError, "bad encoding"):
                coldcheck.run(self.root, self.out)
        self.llms[0].close.assert_called_once()
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
