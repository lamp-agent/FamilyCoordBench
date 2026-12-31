"""Only tiny synthetic decisions. No model or measured log is needed."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import call, patch

from familycoordbench.analysis import replicates as r
from familycoordbench.experiments import instructions, intentions, runtime
from familycoordbench.records import digest, encode, manifest, store

MODEL = "qwen05"


def metadata(second=False):
    info = runtime._gguf_spec(MODEL, None)
    info.pop("file")
    return dict(info, model=MODEL, python="3.12" if second else "3.10",
                platform="Linux" if second else "Windows", version="0.3.19", expected_version="0.3.19",
                runtime="llama-cpp-python", device="cpu", backend="gguf", add_bos=False,
                temperature=0.0, repeat_penalty=1.0, template_sha256=digest("fake template"),
                n_batch=512, **instructions.SETTINGS)


def decision(prompt, labels, *, changed=False):
    choice = labels[int(changed)]
    rendered = runtime.render_prompt(*prompt, "chatml")
    return dict(mode="logits", raw=choice, choice=choice, max_tokens=0,
                logits={k: 2.5 if k == choice else 0.0 for k in labels},
                label_ids={k: ord(k)+int(changed) for k in labels},
                tokens_sha256=digest([changed, prompt]), prompt_sha256=runtime.prompt_sha256(*prompt),
                rendered_sha256=sha256(rendered.encode()).hexdigest(), finish_reason="scored",
                input_tokens=9+int(changed), output_tokens=0, latency_ms=1.125)


class SyntheticArchives(unittest.TestCase):
    def setUp(self):
        stack = self.stack = ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(TemporaryDirectory()))
        self.left, self.right = self.tmp / "left run", self.tmp / "right run"
        self.log = StringIO()
        stack.enter_context(redirect_stdout(self.log))
        trials = [dict(key=["en", "demo", arm, i], prompt=("Pick.", f"Test {arm} {i}"),
                       order=[0, 1, 2], split="dev", mechanism="time")
                  for arm in instructions.ARMS for i in (-1, 0, 1, 2)]
        cells = [("script", "en", "brief", "check", "Let me check.")]
        stack.enter_context(patch.object(instructions, "items", return_value=trials))
        stack.enter_context(patch.object(intentions, "_cells", return_value=cells))
        stack.enter_context(patch.object(intentions, "PROMPTS_SHA256",
                                         digest([t["prompt"] for t in intentions._trials(cells)])))
        for reader in (instructions, intentions):
            stack.enter_context(patch.object(reader, "GGUF", (MODEL,)))
        stack.enter_context(patch.object(runtime, "_load_gguf", side_effect=AssertionError("unexpected model")))

    def readers(self, *, drift_only=False):
        for parent in (self.left, self.right):
            right = parent == self.right
            for name in r.DEFAULT:
                study, folder = r.STUDIES[name], parent / name
                study.prepare(folder)
                meta = metadata(right)
                (folder / MODEL).mkdir()
                store(folder / MODEL / "metadata.json", meta)
                if name == "intentions":
                    plan, _, trials = intentions._design()
                    binding = dict(run_sha256=intentions._identity(plan, MODEL, meta))
                else:
                    trials = instructions.items()
                    binding = dict(metadata_sha256=digest(meta))
                with (folder / MODEL / "responses.jsonl").open("xb") as stream:
                    for i, trial in enumerate(trials):
                        output = decision(trial["prompt"], study.LABELS, changed=right and i == 0)
                        if drift_only and right and i == 0:
                            output["raw"] = output["choice"] = "A"
                            output["logits"].update(A=2.0, B=0.0)
                        stream.write(encode(dict(binding, key=trial["key"], record=output)) + b"\n")
                study.finalize(folder, verify=False)

    def test_default_replays_both_real_validators_and_reports_costs(self):
        self.readers()
        report = r.compare(self.left, self.right)
        self.assertEqual(tuple(report["studies"]), r.DEFAULT)
        total = report["totals"]
        self.assertEqual((total["common"], total["left_only"], total["right_only"]), (14, 0, 0))
        for key in ("tokenization_changed", "label_ids_changed", "logits_changed", "choice_changed"):
            self.assertEqual(total[key], 2)
        self.assertEqual(total["max_abs_logit_change"], 2.5)
        self.assertEqual(total["same_choices"], 12)
        self.assertFalse(total["full_choice_match"])
        self.assertEqual(total["left_cost"], dict(calls=14, decisions=14, reused=0,
                                                input_tokens=126, output_tokens=0, latency_us=15750))
        self.assertEqual(total["right_cost"]["input_tokens"], 128)
        entry = report["studies"]["intentions"]["models"][MODEL]
        self.assertTrue(entry["environment_changed"])
        self.assertEqual(entry["environment"]["python"], {"left": "3.10", "right": "3.12"})
        self.assertEqual(len(entry["choice_examples"]), 1)
        self.assertNotIn(str(self.tmp), json.dumps(report))
        self.assertNotIn("Let me check.", json.dumps(report))

    def test_identity_is_a_log_comparison_and_tampering_stops_replay(self):
        self.readers()
        same = r.compare(self.left, self.left, studies=["intentions"])
        self.assertTrue(same["studies"]["intentions"]["identical_manifest"])
        self.assertTrue(same["totals"]["full_choice_match"])
        self.assertEqual(same["totals"]["max_abs_logit_change"], 0)
        path = self.right / "instructions" / MODEL / "responses.jsonl"
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaises(ValueError):
            r.compare(self.left, self.right)

    def test_cli_exposes_token_and_numeric_drift_even_when_choices_match(self):
        self.readers(drift_only=True)
        report = self.tmp / "comparison.json"
        for option in ("--out", "--verify"):
            out = StringIO()
            with redirect_stdout(out):
                r.main([str(self.left), str(self.right), option, str(report)])
            self.assertIn("0 changed choices", out.getvalue())
            self.assertIn("tokenization_changed=2", out.getvalue())
            self.assertIn("label_ids_changed=2", out.getvalue())
            self.assertIn("logits_changed=2", out.getvalue())
            self.assertIn("max_abs_logit_change=0.5", out.getvalue())
        out = StringIO()
        with redirect_stdout(out):
            r.main([str(self.left), str(self.right)])
        self.assertEqual(json.loads(out.getvalue()), json.loads(report.read_bytes()))

    def tools(self, study, *, mismatch=None):
        """Tiny dynamic study stubs. The source replay API must be called on each side."""
        module = r.STUDIES[study]
        self.stack.enter_context(patch.object(module, "MODELS", (MODEL,)))
        reports = {}
        for parent in (self.left, self.right):
            right = parent == self.right
            root = parent / study
            (root / MODEL).mkdir(parents=True)
            meta = metadata(right)
            plan = dict(models=[MODEL], protocol=module.PROTOCOL)
            if right and mismatch:
                if mismatch == "plan":
                    plan["changed"] = True
                else:
                    meta[mismatch] = "changed"
            store(root / "plan.json", plan)
            store(root / MODEL / "metadata.json", meta)
            inputs = [("common", "ABC"), ("new" if right else "old", "AB"),
                      ("same prompt", "BA" if right else "AB")]
            with (root / MODEL / "decisions.jsonl").open("xb") as stream:
                for text, labels in reversed(inputs) if right else inputs:
                    prompt = ("Select", text)
                    stream.write(encode(dict(prompt=digest(prompt), labels=labels,
                                             record=decision(prompt, labels))) + b"\n")
            cost = dict(calls=3, input_tokens=27, output_tokens=0, latency_us=3375,
                        decisions=5 if right else 3)
            if right:
                cost["reused"] = 2
            data = {MODEL: {"cost": cost}}
            reports[root] = {"policies": data} if study == "contacts" else data
            files = ("plan.json", MODEL + "/metadata.json", MODEL + "/decisions.jsonl")
            store(root / "manifest.json", manifest(root, module.PROTOCOL, files))

        def replay(folder, *, verify):
            self.assertTrue(verify)
            return reports[folder]

        return self.stack.enter_context(patch.object(module, "finalize", side_effect=replay))

    def test_branching_reorders_rows_and_excludes_changed_menus(self):
        names = ("recovery", "contacts", "forecast")
        stubs = {s: self.tools(s) for s in names}
        out = self.tmp / "comparison.json"
        cmd = [str(self.left), str(self.right), *(item for s in names for item in ("--study", s))]
        r.main(cmd + ["--out", str(out)])
        for name, verifier in stubs.items():
            self.assertEqual(verifier.call_args_list, [call(parent / name, verify=True)
                                                       for parent in (self.left, self.right)])
        data = json.loads(out.read_bytes())
        total = data["totals"]
        self.assertEqual((total["common"], total["left_only"], total["right_only"]), (3, 6, 6))
        self.assertEqual(total["choice_changed"], 0)
        self.assertFalse(total["full_choice_match"])
        self.assertEqual(total["left_cost"]["decisions"], 9)
        self.assertEqual(total["right_cost"]["decisions"], 15)
        self.assertEqual(total["right_cost"]["reused"], 6)
        r.main(cmd + ["--verify", str(out)])
        out.write_bytes(b"{}")
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            r.main(cmd + ["--verify", str(out)])
        self.assertEqual(error.exception.code, 2)
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            r.main(cmd + ["--out", str(out)])
        self.assertEqual(out.read_bytes(), b"{}")

    def test_separate_numeric_drift_from_token_and_choice_agreement(self):
        left = {(f"p{i}", "AB"): decision(("Read", str(i)), "AB") for i in range(3)}
        right = {key: dict(value) for key, value in left.items()}
        right["p0", "AB"]["tokens_sha256"] = digest("different token sequence")
        right["p1", "AB"]["label_ids"] = {"A": 24, "B": 25}
        right["p2", "AB"]["logits"] = {"A": 2.0, "B": 0.125}
        stats = r._differences(left, right)
        self.assertEqual(stats["tokenization_changed"], 1)
        self.assertEqual(stats["label_ids_changed"], 1)
        self.assertEqual(stats["logits_changed"], 1)
        self.assertEqual(stats["max_abs_logit_change"], 0.5)
        self.assertEqual(stats["choice_changed"], 0)
        self.assertTrue(stats["full_choice_match"])

    def test_plan_pin_budget_and_template_must_match(self):
        for field in ("plan", "sha256", "threads", "template_sha256", "version"):
            with self.subTest(field=field), TemporaryDirectory() as tmp:
                self.left, self.right = Path(tmp) / "one", Path(tmp) / "two"
                self.tools("forecast", mismatch=field)
                with self.assertRaises(ValueError):
                    r.compare(self.left, self.right, studies=["forecast"])

    def test_empty_overlap_duplicate_calls_and_bad_costs(self):
        row = decision(("Read", "One"), "AB")
        other = decision(("Read", "Two"), "AB")
        stats = r._differences({("one", "AB"): row}, {("two", "AB"): other})
        self.assertIsNone(stats["max_abs_logit_change"])
        self.assertFalse(stats["full_choice_match"])
        line = encode(dict(record=row)) + b"\n"
        with self.assertRaisesRegex(ValueError, "duplicate"):
            r._index(line+line, "AB", {})
        with self.assertRaisesRegex(ValueError, "costs"):
            r._index(line, "AB", {"calls": 19})
        for invalid in ([], ["unknown"], ["contacts", "contacts"]):
            with self.assertRaises(ValueError):
                r.compare(self.left, self.right, studies=invalid)


if __name__ == "__main__":
    unittest.main()
