"""Ablations on public wording. Inputs here exercise ordinary cues, not a phrase table."""
from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from familycoordbench.experiments import interpretation as study


class Readers(unittest.TestCase):
    def test_concordant(self):
        sentences = {
            "yes": ("明早我来收拾桌面。", "放心，周六我负责。", "I CAN DO the dishes.", "I’ll handle Friday."),
            "check": ("过半小时再问我一次。", "先核对排班。", "Let me check once.", "Ask me later, please."),
            "decline": ("好的，可我那天去不了。", "请不要再问我。", "I can’t do the dishes.",
                        "Don't ask again.", "No.", "I don't think I can do it."),
            "unclear": ("窗外下雨了。", "On the table.", "", "   ", "yesterday", "bossiness", "???"),
        }
        for target, examples in sentences.items():
            for text in examples:
                with self.subTest(text=text):
                    for reader in (study.cautious, study.permissive):
                        self.assertEqual(reader(text), target)
        for reader in (study.cautious, study.permissive):
            for invalid in ({"intent": "yes"}, None, b"hello"):
                with self.assertRaises(TypeError):
                    reader(invalid)

    def test_soft_cues_and_precedence(self):
        for target, examples in {
            "yes": ("明白。", "应该可以", "ＯＫ！", "Sounds good.", "I think I can."),
            "decline": ("今天恐怕没空。", "下周可能来不了。", "I might not be free."),
            "check": ("我们回头再说。", "稍等一下。", "Give me a moment.", "Maybe next week."),
        }.items():
            for text in examples:
                with self.subTest(text=text):
                    self.assertEqual(study.cautious(text), "unclear")
                    self.assertEqual(study.permissive(text), target)
        for reader in (study.cautious, study.permissive):
            self.assertEqual(reader("好的，过半小时再问我。"), "check")
            self.assertEqual(reader("Yes, but now I have to cancel."), "decline")

    def test_only_the_message_changes_the_reading(self):
        rows = [study._read((source, lang, style, intent, "OK."))
                for source, lang, style, intent in (("script", "zh", "brief", "clash"),
                                                   ("qwen05", "en", "warm", "yes"),
                                                   ("qwen3b", "zh", "precise", "check"))]
        self.assertEqual(len({r["target"] for r in rows}), 3)
        self.assertEqual({(r["cautious"], r["permissive"]) for r in rows}, {("unclear", "yes")})


class Interpretation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cells = study._inputs(study.ARCHIVE)
        cls.rows = [study._read(cell) for cell in cells]
        cls.report = study.summarize(cls.rows)

    def test_matching_by_slot_not_order(self):
        self.assertEqual(study.summarize(self.rows[::2] + self.rows[1::2]), self.report)
        for rows in (self.rows[:-1], self.rows[1:] + [self.rows[1]],
                     [dict(self.rows[0], style="other")] + self.rows[1:],
                     [dict(self.rows[0], cautious="other")] + self.rows[1:]):
            with self.assertRaises(ValueError):
                study.summarize(rows)
        for detail in self.report["languages"].values():
            for source in detail["sources"].values():
                self.assertEqual(source["soft_cue"], source["reader_switch"]["changed"])
                self.assertEqual(source["permissive"]["unclear"], source["no_cue"])
                for reader in study.READERS:
                    scores = source[reader]
                    matrix = scores["matrix"]
                    self.assertEqual([sum(matrix[t].values()) for t in study.CLASSES[:-1]], [4, 4, 16])
                    self.assertEqual(scores["missed_confirmation"], 4 - matrix["yes"]["yes"])
                    self.assertEqual(scores["false_confirmation"],
                                     matrix["check"]["yes"] + matrix["decline"]["yes"])
            for contrast in detail["paired"].values():
                for reader in study.READERS:
                    self.assertEqual(contrast[reader]["paired"], 24)
        self.assertEqual(study._changes(["yes", "yes", "check", "decline"],
                                        ["yes", "decline", "yes", "check"]),
                         dict(paired=4, changed=3, gained_yes=1, lost_yes=1))

    def test_ambiguity_and_controls(self):
        report = self.report
        ambiguity = report["ambiguity"]
        self.assertEqual(ambiguity["distinct_texts"], 136)
        self.assertEqual(ambiguity["conflicting_targets"], 1)
        self.assertEqual(ambiguity["max_target_matches"], 143)
        self.assertCountEqual([x["targets"] for x in ambiguity["same_text_multiple_intents"]],
                              [{"check": 2, "decline": 1}, {"decline": 4}])
        for name in study.READERS:
            blank = report["controls"][name + "_blank"]
            self.assertEqual((blank["matches"], blank["unclear"], blank["missed_confirmation"]),
                             (0, 144, 24))
        majority = report["controls"]["always_decline"]
        self.assertEqual((majority["matches"], majority["missed_confirmation"]), (96, 24))

    def test_replay_and_tampering(self):
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(io.StringIO()):
            folder = Path(temp) / "report"
            study.main(["run", "--out", str(folder)])
            study.main(["verify", str(folder)])
            self.assertEqual(json.loads((folder / "results.json").read_bytes()), self.report)
            records = (folder / "readings.jsonl").read_bytes().splitlines()
            self.assertEqual([json.loads(r) for r in records], self.rows)
            with self.assertRaises(FileExistsError):
                study.run(folder)
            for file in folder.iterdir():
                saved = file.read_bytes()
                file.write_bytes(saved + b"\n")
                with self.assertRaisesRegex(ValueError, "differs from replay"):
                    study.run(folder, verify=True)
                file.write_bytes(saved)

    def test_source_archive_and_rule_pins(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / "archive"
            shutil.copytree(study.ARCHIVE, archive)
            (archive / "manifest.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "differs from replay"):
                study._inputs(archive)
        with patch.object(study, "_CUES", ()):
            with self.assertRaisesRegex(ValueError, "protocol"):
                study._inputs(study.ARCHIVE)


if __name__ == "__main__":
    unittest.main()
