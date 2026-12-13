"""Synthetic fixtures only. Never open the Talk archive or collect real ratings."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fcb.talk import calibrate as study, protocol, reader


def _grid():
    choices = dict(panel_a="BN", panel_b="BU", rule="UN", hold="UU", book="BB")
    for i in range(24):
        for arm in range(2):
            for writer in ("qwen05", "qwen3b"):
                token = f"{i}/{arm}/{writer[-1]}"
                yield dict(id="hidden-" + token, home=800+i//2, pair=f"pair{i}", arm=arm,
                           kind=protocol.KINDS[i//4], writer=writer, target="NU", choices=choices,
                           question=f"邀请{i}", first="答" + token, followup="追问",
                           second="次答" + token, fact="机密")


def _write(path, rows):
    path.write_bytes(b"".join(reader.encode(row)+b"\n" for row in rows))


def _read(folder, *actions):
    output = StringIO()
    with patch("builtins.input", side_effect=actions), redirect_stdout(output):
        reader.run(folder)
    return output.getvalue()


class CalibrationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.archive = self.tmp / "mock.jsonl"
        _write(self.archive, _grid())
        self.root = self.tmp / "batch"

    def prepare(self, **kwargs):
        self.codes = study.prepare(self.root, self.archive, **kwargs)
        self.code = next(iter(self.codes))
        self.first = self.folder(self.code)

    def folder(self, code, turn=1):
        return self.root / "outbox" / code / str(turn)

    def accept(self, directory):
        return study.accept(self.root, directory / "return.json", self.archive)

    def report(self):
        return study.report(self.root, self.archive)

    def submit(self, directory, choice):
        _read(directory, "DEMO", *([choice]*24), "EXPORT")
        return self.accept(directory)

    def test_only_visible_fields_balanced_and_randomized(self):
        self.prepare(copies=2)
        self.assertEqual(len(self.codes), 8)
        all_replies, numbers, orders = set(), set(), {}
        for code, group in self.codes.items():
            folder = self.folder(code)
            self.assertFalse(self.folder(code, 2).exists())
            self.assertEqual({p.name for p in folder.iterdir()}, {"reader.py", "packet.json"})
            packet = reader.load(folder / "packet.json")
            self.assertEqual(set(packet), {"version", "mode", "reader", "turn", "previous", "items"})
            items = packet["items"]
            self.assertTrue(all(set(x["text"]) == {"question", "first"} for x in items))
            answers = [x["text"]["first"] for x in items]
            if group in orders:
                self.assertCountEqual(answers, orders[group])
                self.assertNotEqual(answers, orders[group])
            orders[group] = answers
            all_replies.update(answers)
            numbers.update(x["number"] for x in items)
            self.assertEqual(len({x["text"]["question"] for x in items}), 24)
            for k in range(6):
                self.assertEqual({a.split("/", 1)[1] for a in answers if int(a[1:].split("/")[0])//4 == k},
                                 {"0/5", "0/b", "1/5", "1/b"})
        self.assertEqual(len(all_replies), 96)
        self.assertEqual(len(numbers), 8*24)
        self.assertEqual(self.report()["status"], "empty")
        with self.assertRaises(FileExistsError):
            self.prepare()

    def test_consent_checkpoint_release_and_recheck(self):
        self.prepare(mode="human")
        first = self.first
        self.assertNotIn("邀请0", _read(first, "DEMO"))
        self.assertFalse((first / "progress.json").exists())
        screen = _read(first, "YES", "invalid", "u", "Q")
        self.assertNotIn("次答", screen)
        self.assertNotIn("机密", screen)
        progress = reader.load(first / "progress.json")
        self.assertEqual(len(progress["votes"]), 1)
        self.assertNotIn("invalid", json.dumps(progress))
        with self.assertRaises(ValueError):
            study.accept(self.root, first / "progress.json", self.archive)
        self.assertFalse(self.folder(self.code, 2).exists())
        _read(first, "YES", *(["B"]*23), "")
        self.assertFalse((first / "return.json").exists())
        _read(first, "YES", "EXPORT")
        self.assertNotIn("邀请0", _read(first))
        second = self.accept(first)
        first_form = reader.load(first / "return.json")
        self.assertEqual(first_form["votes"][0][1], "U")
        self.assertEqual(self.report()["overall"]["review"]["forms"], 0)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.accept(first)
        packet = reader.load(second / "packet.json")
        self.assertEqual(packet["previous"], reader.digest(first_form))
        first_items = reader.load(first / "packet.json")["items"]
        self.assertCountEqual([protocol.visible(x["text"], 1) for x in packet["items"]],
                              [x["text"] for x in first_items])
        self.assertFalse({v[0] for v in first_form["votes"]} & {x["number"] for x in packet["items"]})
        self.assertIn("次答", _read(second, "YES", *(["S"]*24), "EXPORT"))
        self.assertIsNone(self.accept(second))
        report = self.report()
        self.assertEqual(report["status"], "unverified_submissions")
        self.assertFalse(report["verified_human_participation"])
        review = report["overall"]["review"]
        self.assertEqual((review["skipped"], review["votes"], review["covered_dialogues"]), (24, 0, 0))
        self.assertIsNone(review["comparisons"]["target"]["rate"])

    def test_coverage_is_not_overlap_and_pairs_use_all_valid_votes(self):
        self.prepare(copies=3)
        for code in list(self.codes)[:4]:
            second = self.submit(self.folder(code), "B")
            self.submit(second, "N")
        report = self.report()
        self.assertEqual(report["status"], "demonstration_only")
        initial = report["overall"]["initial"]
        self.assertEqual((initial["covered_dialogues"], initial["repeated_dialogues"]), (96, 0))
        self.assertIsNone(initial["same_dialogue_pairs"]["rate"])
        self.assertEqual(initial["comparisons"]["target"]["different"], 96)
        self.assertEqual(initial["comparisons"]["panel_a"]["same"], 96)
        self.assertEqual(report["overall"]["review"]["when_panels_differ"]["panel_a_only"], 96)
        self.assertEqual(report["overall"]["review"]["comparisons"]["panel_b"]["different"], 96)
        for i, answer in ((4, "B"), (8, "N")):
            self.submit(self.folder(list(self.codes)[i]), answer)
        block = self.report()["by_group"]["1"]["initial"]
        self.assertEqual((block["votes"], block["covered_dialogues"], block["repeated_dialogues"]),
                         (72, 24, 24))
        self.assertEqual(block["same_dialogue_pairs"], dict(same=24, different=48, total=72, rate=1/3))

    def test_reject_corruption_cross_batch_and_resealed_wrong_fields(self):
        self.prepare()
        _read(self.first, "DEMO", *(["U"]*24), "EXPORT")
        path = self.first / "return.json"
        form = reader.load(path)
        path.write_bytes(path.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.accept(self.first)
        other = self.tmp / "other"
        study.prepare(other, self.archive, mode="human")
        votes = form["votes"]
        for edit in ({"consent": 1}, {"mode": "human"}, {"turn": 2}, {"reader": "forged"},
                     {"packet_sha256": "f"*64}, {"votes": votes[1:]}, {"name": "forbidden"},
                     {"votes": [votes[1], *votes[1:]]}, {"votes": [[votes[0][0], "X"], *votes[1:]]}):
            with self.subTest(field=next(iter(edit))), self.assertRaises(ValueError):
                path.write_bytes(reader.sealed(dict(form, **edit)))
                self.accept(self.first)
        path.write_bytes(reader.sealed(form))
        with self.assertRaises(ValueError):
            study.accept(other, path, self.archive)
        second = self.accept(self.first)
        receipt, = (self.root / "accepted").iterdir()
        receipt.write_bytes(reader.sealed(dict(form, votes=[[votes[0][0], "B"], *votes[1:]])))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.report()
        receipt.unlink()
        self.assertTrue(second.is_dir())
        with self.assertRaisesRegex(ValueError, "missing sealed first"):
            self.report()

    def test_reject_archive_drift_duplicate_and_wrong_packet(self):
        rows = list(_grid())
        for bad in (rows[:-1], [rows[0], *rows[:-1]], [dict(rows[0], first=None), *rows[1:]],
                    [dict(rows[0], question="wrong"), *rows[1:]]):
            _write(self.archive, bad)
            with self.assertRaises(ValueError):
                self.prepare()
        _write(self.archive, rows)
        self.prepare()
        _write(self.archive, list(reversed(rows)))
        with self.assertRaisesRegex(ValueError, "archive"):
            self.report()
        _write(self.archive, rows)
        path = self.first / "packet.json"
        packet = reader.load(path)
        packet["items"][0]["text"]["second"] = "leak"
        path.write_bytes(reader.sealed(packet))
        with self.assertRaises(ValueError):
            _read(self.first, "DEMO")
        with self.assertRaisesRegex(ValueError, "changed packet"):
            self.report()

    def test_recover_only_missing_material_after_first_receipt(self):
        self.prepare()
        second = self.submit(self.first, "N")
        original = self.report()
        packet, script = second / "packet.json", second / "reader.py"
        raw = packet.read_bytes()
        packet.unlink()
        with self.assertRaises(FileNotFoundError):
            self.report()
        script.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "changed packet"):
            study.report(self.root, self.archive, restore_missing=True)
        self.assertFalse(packet.exists())
        script.unlink()
        second.rmdir()
        self.assertEqual(study.report(self.root, self.archive, restore_missing=True), original)
        self.assertEqual(packet.read_bytes(), raw)
        self.assertEqual(script.read_bytes(), (self.first / "reader.py").read_bytes())
        self.assertFalse(self.folder(list(self.codes)[1], 2).exists())

    def test_offline_reader_and_cli(self):
        args = [str(self.root), "--archive", str(self.archive)]
        stream = StringIO()
        with redirect_stdout(stream):
            study.main(["prepare", *args])
        folder = self.folder(next(iter(json.loads(stream.getvalue()))))
        run = subprocess.run([sys.executable, "-I", "-S", "-X", "utf8", str(folder / "reader.py")],
                             input="DEMO\n"+"N\n"*24+"EXPORT\n", text=True, encoding="utf8",
                             capture_output=True, cwd=self.tmp, check=True, timeout=15)
        self.assertNotIn("次答", run.stdout)
        output = self.tmp / "report.json"
        with redirect_stdout(StringIO()):
            study.main(["accept", *args, str(folder / "return.json")])
            study.main(["report", *args, "--out", str(output)])
        self.assertEqual(reader.load(output), self.report())


if __name__ == "__main__":
    unittest.main()
