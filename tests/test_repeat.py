"""Offline checks for the original three file-bound recordings and their repeat."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from familycoordbench.experiments import instructions, repeat, runtime
from familycoordbench.experiments.decisions import ChoiceLog
from familycoordbench.records import digest, encode, json_bytes, store


class PilotRepeatTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.pilot, self.new = root / "first pass", root / "second pass"
        self.model = "smol360"
        (self.new / self.model).mkdir(parents=True)
        (self.pilot / self.model).mkdir(parents=True)
        self.trials = list(instructions.items())[:2]
        for name, value in (("items", lambda: iter(self.trials)), ("MODELS", (self.model,))):
            local = patch.object(repeat, name, value)
            local.start()
            self.addCleanup(local.stop)
        spec = runtime._gguf_spec(self.model, None)
        spec.pop("file")
        self.meta = dict(spec, **instructions.SETTINGS, add_bos=False, n_batch=512,
                         backend="gguf", device="cpu", model=self.model, python="3.11",
                         runtime="llama-cpp-python", version="0.3.19", expected_version="0.3.19",
                         repeat_penalty=1.0, temperature=0.0, platform="fixture", template_sha256="0"*64)
        for run in (self.pilot, self.new):
            store(run / self.model / "metadata.json", self.meta)
        store(self.new / "plan.json", instructions.plan())
        self.early = []
        self.bound = []
        for trial in self.trials:
            prompt = trial["prompt"]
            rendered = runtime.render_prompt(*prompt, self.meta["template"])
            record = dict(mode="logits", raw="B", choice="B", logits={"A": 1, "B": 2, "C": 1},
                          label_ids={"A": 8, "B": 9, "C": 10}, input_tokens=80, output_tokens=0,
                          latency_ms=0.25, max_tokens=0, tokens_sha256="4"*64, finish_reason="scored",
                          prompt_sha256=runtime.prompt_sha256(*prompt),
                          rendered_sha256=sha256(rendered.encode()).hexdigest())
            self.early.append(dict(key=trial["key"], record=record))
            self.bound.append(dict(key=trial["key"], record=deepcopy(record), metadata_sha256=digest(self.meta)))
        self.save()

    def test_wrong_library_version_never_starts_a_measurement(self):
        mismatch = dict(self.meta, version="0.3.20")
        runtime.validate_metadata(mismatch)
        fresh = self.new.parent / "fresh"
        instructions.prepare(fresh)
        with patch.object(instructions, "open_runtime") as engine:
            loaded = engine.return_value.__enter__.return_value
            loaded.metadata = mismatch
            with self.assertRaisesRegex(ValueError, "runtime"):
                instructions.collect(fresh, self.model)
            with self.assertRaisesRegex(ValueError, "runtime"):
                ChoiceLog(fresh, self.model, loaded, plan={}, settings=instructions.SETTINGS)
            loaded.choose.assert_not_called()
        self.assertFalse((fresh / self.model).exists())
        path = self.new / self.model / "metadata.json"
        path.write_bytes(json_bytes(mismatch))
        with self.assertRaisesRegex(ValueError, "runtime"):
            instructions._prefix(path.parent, self.model, self.trials)

    def save(self):
        for run, rows in ((self.pilot, self.early), (self.new, self.bound)):
            (run / self.model / "responses.jsonl").write_bytes(b"".join(encode(r)+b"\n" for r in rows))
        (self.pilot / "binding.json").write_bytes(json_bytes(repeat.binding(self.pilot)))

    def test_no_weights_and_three_distinct_measures(self):
        self.bound[0]["record"].update(choice="A", raw="A", logits={"A": 3, "B": 1, "C": 0})
        self.bound[1]["record"].update(tokens_sha256="5"*64)
        self.save()
        with patch.object(instructions, "open_runtime", side_effect=AssertionError):
            self.assertEqual(repeat.verify_pilot(self.pilot), {self.model: 2})
            results = repeat.process(self.pilot, self.new, verify=False)
            self.assertEqual(repeat.process(self.pilot, self.new, verify=True), results)
        self.assertEqual(results[self.model], dict(trials=2, identical_tokenization=1, same_choice=1,
                         same_logits=1, pilot_input=160, pilot_latency_us=500, max_abs_logit_change=2))
        (self.pilot / "results.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "manifest"):
            repeat.process(self.pilot, self.new, verify=True)

    def test_missing_observation_in_repeat_and_wrong_order_in_pilot(self):
        self.bound.pop()
        self.save()
        with self.assertRaises(ValueError):
            repeat.process(self.pilot, self.new, verify=False)
        self.early.reverse()
        self.save()
        with self.assertRaisesRegex(ValueError, "key"):
            repeat.verify_pilot(self.pilot)
        self.assertFalse((self.pilot / "manifest.json").exists())

    def test_checks_file_binding_and_recomputes_decisions(self):
        path = self.pilot / self.model / "responses.jsonl"
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "binding"):
            repeat.verify_pilot(self.pilot)
        self.early[0]["record"]["choice"] = "C"
        self.save()
        with self.assertRaisesRegex(ValueError, "response label"):
            repeat.verify_pilot(self.pilot)

    def test_repeat_must_match_its_own_metadata_and_the_earlier_run(self):
        self.bound[0]["metadata_sha256"] = "6"*64
        self.save()
        with self.assertRaisesRegex(ValueError, "binding"):
            repeat.process(self.pilot, self.new, verify=False)
        path = self.pilot / self.model / "metadata.json"
        changed = json.loads(path.read_bytes())
        changed["threads"] = 1
        path.write_bytes(json_bytes(changed))
        self.save()
        with self.assertRaisesRegex(ValueError, "budget"):
            repeat.verify_pilot(self.pilot)
        path.write_bytes(json_bytes(dict(self.meta, platform="other")))
        self.bound[0]["metadata_sha256"] = digest(self.meta)
        self.save()
        with self.assertRaisesRegex(ValueError, "settings"):
            repeat.process(self.pilot, self.new, verify=False)
