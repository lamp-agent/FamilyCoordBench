"""Exercise contact receipt collection with synthetic records on the public menus."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from familycoordbench.analysis import contact_receipts as receipts
from familycoordbench.experiments import runtime
from familycoordbench.records import (
    digest,
    encode,
    json_bytes,
    manifest,
    read_log,
    store,
)

ROOT = Path(__file__).resolve().parents[1]
FIRST, BOUNDARY, FEES = receipts.PLANS


def _metadata(alias, plan):
    spec = runtime._gguf_spec(alias, None)
    del spec["file"]
    return {
        **spec,
        **plan["settings"],
        "model": alias,
        "device": "cpu",
        "backend": "gguf",
        "platform": "Synthetic",
        "python": "3.12",
        "add_bos": False,
        "n_batch": 512,
        "temperature": 0.0,
        "repeat_penalty": 1.0,
        "runtime": "llama-cpp-python",
        "version": "0.3.19",
        "expected_version": "0.3.19",
        "template_sha256": digest(["synthetic", alias]),
    }


def _log(folder, plan, menus, alias):
    """Vary scores, tokens and label IDs separately across the three archives."""
    model = folder / alias
    model.mkdir()
    meta = _metadata(alias, plan)
    store(model / "metadata.json", meta)
    binding = digest([plan, meta])
    base = 49 if alias == "smol360" else 32
    if alias == "qwen3b" and folder.name == FEES:
        base += 1
    ids = {k: base + i for i, k in enumerate("ABC")}
    values = {"A": 2, "B": 1, "C": 0}
    if alias == "smol360":
        if folder.name == BOUNDARY:
            values["A"] = 3
        if folder.name == FEES:
            values["B"] = 4
    letter = max(values, key=values.get)
    drift = alias == "qwen15" and folder.name == BOUNDARY
    count, tokens = len(menus), 120 + receipts.MODELS.index(alias)
    with (model / "decisions.jsonl").open("wb") as dst:
        for n, menu in enumerate(menus, 1):
            prompt = menu["prompt"]
            rendered = runtime.render_prompt(*prompt, "chatml")
            record = {
                "choice": letter,
                "raw": letter,
                "logits": values,
                "label_ids": ids,
                "mode": "logits",
                "finish_reason": "scored",
                "latency_ms": n / 1000,
                "input_tokens": tokens,
                "output_tokens": 0,
                "max_tokens": 0,
                "tokens_sha256": digest([alias, menu["id"], drift]),
                "prompt_sha256": runtime.prompt_sha256(*prompt),
                "rendered_sha256": sha256(rendered.encode()).hexdigest(),
            }
            dst.write(
                encode(
                    {
                        "run_sha256": binding,
                        "labels": "ABC",
                        "prompt": menu["id"],
                        "record": record,
                    }
                )
                + b"\n"
            )
    cost = {
        "calls": count,
        "decisions": count,
        "input_tokens": count * tokens,
        "output_tokens": 0,
        "latency_us": count * (count + 1) // 2,
    }
    return cost, {
        "records": count,
        "input_tokens": cost["input_tokens"],
        "complete": True,
        "sealed": True,
        "model_sha256": meta["sha256"],
        "add_bos": False,
        "template": "chatml",
        "template_sha256": meta["template_sha256"],
        "llama_cpp": "0.3.19",
        "label_ids": {k: [v] for k, v in ids.items()},
    }


def _archives(root):
    evidence = {alias: {} for alias in receipts.MODELS}
    for name in receipts.PLANS:
        folder = root / name
        folder.mkdir()
        for file in receipts.DESIGN:
            shutil.copyfile(ROOT / "results" / name / file, folder / file)
        plan = json.loads((folder / "plan.json").read_bytes())
        menus = list(read_log(folder / "menus.jsonl.gz"))
        policies = {}
        for alias in receipts.MODELS:
            cost, evidence[alias][name] = _log(folder, plan, menus, alias)
            policies[alias] = {"cost": cost}
        store(
            folder / "results.json",
            {
                "protocol": plan["protocol"],
                "plan_sha256": digest(plan),
                "policies": policies,
            },
        )
        seal = manifest(folder, plan["protocol"], receipts.FILES)
        store(folder / "manifest.json", seal)
        for alias, panel in evidence.items():
            names = ("plan.json", alias + "/metadata.json", alias + "/decisions.jsonl")
            panel[name].update(
                selected_sha256={key: seal["sha256"][key] for key in names},
                manifest_sha256=sha256(
                    (folder / "manifest.json").read_bytes()
                ).hexdigest(),
            )
    return [{"model": k, "studies": v} for k, v in reversed(evidence.items())]


def _write(path, rows):
    path.write_bytes(b"\xef\xbb\xbf" + b"".join(encode(row) + b"\r\n" for row in rows))


class ContactReceiptsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.evidence = _archives(cls.root)
        cls.source = cls.root / "vocabulary.jsonl"
        _write(cls.source, cls.evidence)

    def replace(self, path, data):
        self.addCleanup(path.write_bytes, path.read_bytes())
        path.write_bytes(data)

    def cli(self, *extra):
        return subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "familycoordbench.analysis.contact_receipts",
                str(self.root),
                str(self.source),
                *extra,
            ],
            cwd=ROOT,
            capture_output=True,
            check=False,
            timeout=90,
        )

    def test_cli_replays_all_twelve_logs_and_checks_the_same_report(self):
        out = self.root / "table.json"
        result = self.cli("--out", str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(out.read_bytes())
        self.assertEqual(
            data["vocabulary"], {r["model"]: r["studies"] for r in self.evidence}
        )
        self.assertEqual(data["totals"]["calls"], 19968)
        self.assertEqual(data["totals"]["input_tokens"], 4992 * sum(range(120, 124)))
        self.assertEqual(data["totals"]["output_tokens"], 0)
        elapsed = sum(n * (n + 1) // 2 for n in (2040, 1152, 1800))
        self.assertEqual(data["models"]["qwen3b"]["latency_us"], elapsed)
        self.assertEqual(data["totals"]["latency_ms"], 4 * elapsed / 1000)
        self.assertEqual(data["distinct_prompts"], 4728)
        self.assertEqual(data["prompts_by_study_count"], {"1": 4470, "2": 252, "3": 6})
        self.assertEqual(data["studies"][FEES]["totals"]["calls"], 7200)
        self.assertEqual([p["prompts"] for p in data["overlap"]], [114, 120, 36, 6])
        ab, ac, bc, abc = [p["models"] for p in data["overlap"]]
        self.assertEqual(ab["smol360"]["same_choice"], 114)
        self.assertEqual(ab["smol360"]["changed_logits"], 114)
        self.assertEqual(ab["smol360"]["max_abs_logit_change"], 1)
        self.assertEqual(ac["smol360"]["different_choice"], 120)
        self.assertEqual(bc["smol360"]["different_choice"], 36)
        self.assertEqual(abc["smol360"]["max_abs_logit_change"], 3)
        self.assertEqual(abc["smol360"]["differences"][0]["choices"], ["A", "A", "B"])
        self.assertEqual(abc["qwen05"]["identical_logits"], 6)
        self.assertEqual(abc["qwen05"]["differences"], [])
        self.assertEqual(abc["qwen15"]["tokenization_changed"], 6)
        self.assertEqual(abc["qwen3b"]["label_ids_changed"], 6)
        for alias in ("qwen15", "qwen3b"):
            self.assertEqual(abc[alias]["comparable_logits"], 0)
            self.assertIsNone(abc[alias]["max_abs_logit_change"])
        self.assertNotIn(b"im_start", out.read_bytes())
        self.assertNotIn(str(self.root).encode(), out.read_bytes())
        self.assertEqual(self.cli("--verify", str(out)).returncode, 0)
        self.assertNotEqual(self.cli("--out", str(out)).returncode, 0)
        out.write_bytes(b"stale")
        self.assertNotEqual(self.cli("--verify", str(out)).returncode, 0)

    def test_duplicate_or_missing_proofs_are_rejected(self):
        bad = self.root / "invalid.jsonl"
        for rows in (self.evidence[:-1], self.evidence + self.evidence[:1]):
            _write(bad, rows)
            with self.assertRaises(ValueError):
                receipts.collect(self.root, bad)
        data = deepcopy(self.evidence)
        del data[0]["studies"][FEES]
        _write(bad, data)
        with self.assertRaises(ValueError):
            receipts.collect(self.root, bad)
        bad.write_bytes(b'{"model":"foo","model":"bar"}\n')
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            receipts.collect(self.root, bad)

    def test_vocabulary_is_bound_to_the_archive_and_model(self):
        bad = self.root / "mismatched.jsonl"
        for field, value in (
            ("sealed", False),
            ("complete", 1),
            ("label_ids", {}),
            ("selected_sha256", {}),
            ("manifest_sha256", "a" * 64),
            ("model_sha256", "b" * 64),
            ("input_tokens", 10),
        ):
            rows = deepcopy(self.evidence)
            rows[-1]["studies"][FIRST][field] = value
            _write(bad, rows)
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(ValueError, "receipt differs"),
            ):
                receipts.collect(self.root, bad)

    def test_resealed_costs_are_checked_against_raw_microseconds(self):
        folder = self.root / FIRST
        path = folder / "results.json"
        report = json.loads(path.read_bytes())
        report["policies"]["smol360"]["cost"]["latency_us"] += 1
        self.replace(path, json_bytes(report))
        self.replace(
            folder / "manifest.json",
            json_bytes(manifest(folder, report["protocol"], receipts.FILES)),
        )
        with self.assertRaisesRegex(ValueError, "contact costs"):
            receipts.collect(self.root, self.source)

    def test_resealing_a_reordered_log_cannot_change_the_question_schedule(self):
        folder = self.root / FIRST
        path = folder / "smol360" / "decisions.jsonl"
        lines = path.read_bytes().splitlines(keepends=True)
        lines[0], lines[1] = lines[1], lines[0]
        self.replace(path, b"".join(lines))
        protocol = json.loads((folder / "plan.json").read_bytes())["protocol"]
        self.replace(
            folder / "manifest.json",
            json_bytes(manifest(folder, protocol, receipts.FILES)),
        )
        with self.assertRaisesRegex(ValueError, "decision schedule"):
            receipts.collect(self.root, self.source)

    def test_inconsistent_seal_or_changed_log_never_creates_a_partial_table(self):
        folder = self.root / FIRST
        dst = self.root / "unfinished.json"
        raw = folder / "smol360" / "decisions.jsonl"
        original = raw.read_bytes()
        self.replace(raw, b"not a complete study\n")
        result = self.cli("--out", str(dst))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(dst.exists())
        self.assertNotIn(str(self.root).encode(), result.stderr)
        raw.write_bytes(original)
        self.replace(folder / "manifest.json", b"{}")
        with self.assertRaises(ValueError):
            receipts.collect(self.root, self.source)
