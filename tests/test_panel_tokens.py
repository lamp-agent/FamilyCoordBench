"""Verify all three fixed question schedules with a vocabulary that cannot run inference."""

from __future__ import annotations

import json
import unittest
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.experiments import contacts
from familycoordbench.experiments.decisions import ChoiceLog
from familycoordbench.records import (
    digest,
    encode,
    json_bytes,
    manifest,
    store,
    write_log,
)
from tests.test_tokenization import Recorder, Vocabulary
from tools import check_panel_tokens as tool


class PanelVocabulary(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.vocab = Vocabulary()
        pins = {}
        with redirect_stdout(StringIO()):
            for name, (study, _) in tool.PANELS.items():
                base = self.root / name
                base.mkdir()
                menus = []
                for i in range(3):
                    prompt = ["Choose one", name + str(i)]
                    menus.append({"prompt": prompt, "id": digest(prompt)})
                spec = {
                    "protocol": study.PROTOCOL,
                    "labels": "ABC",
                    "menus": 3,
                    "menus_sha256": digest(menus),
                }
                store(base / "plan.json", spec)
                write_log(base / "menus.jsonl.gz", menus)
                pins[name] = study, digest(spec)
                for model in contacts.MODELS:
                    log = ChoiceLog(
                        base,
                        model,
                        Recorder(model, contacts.CONFIG),
                        plan=spec,
                        settings=contacts.CONFIG,
                    )
                    for row in menus:
                        log.choose(row["prompt"], "ABC")
                    log.complete()
                self.seal(name)
        self.enter(patch.dict(tool.PANELS, pins))
        self.stack = self.enter(
            patch.object(
                tool.checker,
                "vocabulary",
                side_effect=lambda *_: nullcontext((self.vocab, "0.3.19")),
            )
        )
        self.enter(
            patch.object(
                tool.runtime, "_load_gguf", side_effect=AssertionError("no inference")
            )
        )

    def enter(self, context):
        result = context.start()
        self.addCleanup(context.stop)
        return result

    def seal(self, name):
        base = self.root / name
        files = [
            f.relative_to(base).as_posix()
            for f in base.rglob("*")
            if f.is_file() and f.name != "manifest.json"
        ]
        protocol = tool.PANELS[name][0].PROTOCOL
        (base / "manifest.json").write_bytes(
            json_bytes(manifest(base, protocol, files))
        )

    def test_cli_creates_and_verifies_four_rows_with_selected_files(self):
        out = self.root / "tokens.jsonl"
        with redirect_stdout(StringIO()):
            tool.main([str(self.root), "--out", str(out)])
            self.assertEqual(self.stack.call_count, 4)
            before = out.read_bytes()
            tool.main([str(self.root), "--verify", str(out)])
        self.assertEqual(before, out.read_bytes())
        rows = [json.loads(s) for s in before.splitlines()]
        self.assertEqual([x["model"] for x in rows], list(contacts.MODELS))
        for row in rows:
            self.assertEqual(row["studies"].keys(), tool.PANELS.keys())
            for counts in row["studies"].values():
                self.assertTrue(counts["sealed"] and counts["complete"])
                self.assertEqual(counts["records"], 3)
                self.assertEqual(counts["label_ids"], {"A": [65], "B": [66], "C": [67]})
                self.assertEqual(len(counts["selected_sha256"]), 3)
        self.assertNotIn(str(self.root).encode(), before)

    def test_reject_incomplete_or_invalid_selected_log_even_when_resealed(self):
        name = "contact-fees"
        path = self.root / name / contacts.MODELS[-1] / "decisions.jsonl"
        lines = path.read_bytes().splitlines(keepends=True)
        path.write_bytes(b"".join(lines[:-1]))
        with self.assertRaisesRegex(ValueError, "manifest"):
            tool.collect(self.root)
        self.seal(name)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            tool.collect(self.root)
        row = json.loads(lines[0])
        row["record"]["tokens_sha256"] = "7" * 64
        path.write_bytes(encode(row) + b"\n" + b"".join(lines[1:]))
        self.seal(name)
        with self.assertRaisesRegex(ValueError, "tokens_sha256"):
            tool.collect(self.root)

    def test_reject_different_prompt_list_and_changed_tokenizer(self):
        self.vocab.split = True
        with self.assertRaisesRegex(ValueError, "distinct token"):
            tool.collect(self.root)
        self.vocab.split = False
        path = self.root / "second-contact" / "menus.jsonl.gz"
        write_log(self.root / "other.gz", [])
        path.write_bytes((self.root / "other.gz").read_bytes())
        self.seal("second-contact")
        with self.assertRaisesRegex(ValueError, "prompt list"):
            tool.collect(self.root)

    def test_pin_each_published_question_grid(self):
        folder = Path(__file__).resolve().parents[1] / "results"
        for name, (study, _) in tool.PANELS.items():
            spec = json.loads((folder / name / "plan.json").read_bytes())
            self.assertEqual(
                digest(spec),
                (
                    {
                        "second-contact": tool.second_cards,
                        "contact-boundary": tool.boundary_view,
                        "contact-fees": tool.fee_view,
                    }[name]
                ).PLAN,
            )
            self.assertEqual(spec["protocol"], study.PROTOCOL)
            self.assertEqual(spec["labels"], "ABC")
            self.assertEqual(spec["models"], list(contacts.MODELS))
            self.assertEqual(spec["settings"], dict(contacts.CONFIG))
