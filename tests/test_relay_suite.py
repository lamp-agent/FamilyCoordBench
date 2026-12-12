"""Offline checks using test doubles. No model files or remote calls."""
from contextlib import redirect_stdout
from copy import deepcopy
import gzip
import hashlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fcb.live.policies import lookahead
from fcb.live.engine import simulate
from fcb.live.statistics import summarize
from fcb.live.suite import plan
from fcb.relay import suite
from fcb.relay.infer import tokenize
from fcb.relay.protocol import probes, MODELS, voices, specification
from fcb.relay.readers import load_scores, voice_keys, decisions, require_grid
from fcb.suite import encode, save, read_records
from fcb.world import fingerprint


class RelayTests(unittest.TestCase):
    def test_frozen_text_and_no_side_labels(self):
        frozen = specification()
        self.assertEqual(frozen["bank_sha256"], "89e1810a46b080a3656532e725f19c39de520a9967b6f30bb68438668c941f49")
        self.assertEqual(frozen["prompt_sha256"], "c4432874574d6606a32ad4a1813c729e8755fd330be41611ceea83b2c6efb637")
        grid = probes()
        self.assertEqual(len(set(p["key"] for p in grid)), 288)
        self.assertEqual(len(set(p["text"] for p in grid)), 144)
        for p in grid:
            prompt = p["prompt"]
            self.assertIn("Member: " + p["text"] + "<|im_end|>", prompt)
            self.assertNotIn(p["voice"], prompt)
            self.assertNotIn("gold", prompt)
            self.assertIn("Reply " + p["order"][0] + " if they agree", prompt)

    def test_label_token_boundaries(self):
        class Stub:
            def tokenize(self, text, **kwargs):
                return list(text)
        class Split(Stub):
            def tokenize(self, text, **kwargs):
                return list(text)+([3] if text.endswith(b"B") else [])
        self.assertEqual(tokenize(Stub(), "abc"), ([97, 98, 99], [65, 66]))
        with self.assertRaises(ValueError):
            tokenize(Split(), "abc")

    def test_groups_require_exact_equivalence_and_no_truth_in_memory(self):
        voice = voices()[2]
        keys = voice_keys(voice)
        oracle = {k: voice[k[0]]["yes"] == k[1] for k in keys}
        deny = dict.fromkeys(oracle, False)
        readers = {"good": oracle, "same": dict(oracle), "deny": deny}
        self.assertEqual([g[0] for g in suite.groups(voice, readers)], [["good", "same"], ["deny"]])
        rows = []
        for branch in ("base", "prior_veto", "budget", "decline"):
            row = suite.episode(voice, oracle, 102, branch)
            typed = simulate(lookahead, seed=102, days=90, branch=branch, policy_name="relay")
            self.assertEqual(row, typed)
            self.assertTrue(row["summary"]["passed"])
            rows.append(row)
        self.assertEqual(summarize(rows), summarize(map(suite._project, rows)))
        denied = suite.episode(voice, deny, 102, "base")
        self.assertTrue(any(n["allow"] for n in denied["trace"][0]["observation"]["notices"]))
        estimates = denied["trace"][1]["observation"]["memory"]["notes"]
        self.assertTrue(estimates)
        self.assertFalse(any(n[-1] for n in estimates))
        self.assertFalse(denied["summary"]["passed"])


def fixture(folder, name):
    model = folder/name
    model.mkdir(parents=True)
    save(model/"config.json", dict(model=name, metadata=MODELS[name], spec=specification(),
                                   threads=4, device="cpu", seed=42, add_bos=False, llama_cpp="test"))
    raw = []
    for n, q in enumerate(probes()):
        raw.append(dict(key=q["key"], a=2.0, b=1.0, label_ids=[1, 2], tokens_sha256=fingerprint(n),
                        input_tokens=37, reused_tokens=0 if n % 48 == 0 else 20, latency_ms=1.0))
    write_rows(model/"scores.jsonl", raw)
    return raw


def write_rows(path, rows):
    path.write_bytes("".join(encode(row)+"\n" for row in rows).encode("ascii"))


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.evidence = self.root/"input"
        self.name = next(iter(MODELS))
        self.raw = fixture(self.evidence, self.name)
        stub = patch("fcb.relay.readers.require_grid")
        stub.start()
        self.addCleanup(stub.stop)

    def test_pinned_inputs_ignore_scores_but_reject_uniform_relabeling(self):
        root = Path(__file__).resolve().parents[1]/"results"/"relay90"/"evidence"
        for name in MODELS:
            data = [json.loads(line) for line in (root/name/"scores.jsonl").read_bytes().splitlines()]
            data[0]["a"] = -7
            require_grid(name, data)
            for row in data:
                row["label_ids"] = [888888, 999999]
            with self.assertRaisesRegex(ValueError, "token grid"):
                require_grid(name, data)

    def test_malformed_inference_is_not_missing_at_random(self):
        rows, usage = load_scores(self.evidence, self.name)
        self.assertEqual(usage["trials"], 288)
        for decision in decisions(rows).values():
            self.assertEqual(decision, {"AB": True, "BA": False, "balanced": False})
        for change in ("dropped", "swapped", "duplicate", "key", "label_ids", "input_tokens",
                       "latency_ms", "reused_tokens", "tokens_sha256"):
            with self.subTest(change=change):
                altered = deepcopy(self.raw)
                if change == "dropped":
                    altered.pop()
                elif change == "swapped":
                    altered.reverse()
                elif change == "duplicate":
                    altered[5] = altered[4]
                else:
                    new = dict(key="wrong", label_ids=[3, 3], input_tokens=True, latency_ms=-1,
                               reused_tokens=20, tokens_sha256=altered[1]["tokens_sha256"])
                    altered[0][change] = new[change]
                write_rows(self.evidence/self.name/"scores.jsonl", altered)
                with self.assertRaises(ValueError):
                    load_scores(self.evidence, self.name)

    def test_replay_checks_actions_after_resealing(self):
        for name in list(MODELS)[1:]:
            fixture(self.evidence, name)
        out = self.root/"run"
        short = dict(suite.design(), live=plan(1, days=30, branches=["base", "prior_veto"], start=100))
        with patch.object(suite, "design", return_value=short), redirect_stdout(StringIO()):
            tables = suite.process(out, evidence=self.evidence)
            self.assertEqual(tables["condition_episodes"], 42)
            self.assertLess(tables["distinct_trajectories"], 42)
            self.assertEqual(suite.process(out), tables)
            log = self.root/"inspect.json"
            suite.inspect(out, "oracle", 100, "base", log)
            transcript = json.loads(log.read_bytes())
            notice = transcript["turns"][0]["public"]["notices"][0]
            self.assertIn("text", notice)
            self.assertNotIn("allow", notice)
            with self.assertRaises(FileExistsError):
                suite.process(out, evidence=self.evidence)
            path = out/"episodes.jsonl.gz"
            rows = list(read_records(path))
            rows[0]["record"]["trace"][0]["action"] = {"op": "ignored"}
            path.write_bytes(gzip.compress("".join(encode(r)+"\n" for r in rows).encode(), mtime=0))
            with self.assertRaisesRegex(ValueError, "manifest"):
                suite.check_files(out)
            manifest = json.loads((out/"manifest.json").read_bytes())
            manifest["sha256"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
            save(out/"manifest.json", manifest)
            with self.assertRaisesRegex(ValueError, "trajectory"):
                suite.process(out)
