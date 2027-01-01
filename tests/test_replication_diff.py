"""Synthetic traces and stub launches. No model, archive replay or network."""

import gzip
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.records import encode
from study import replication as rep
from study import replication_diff as diff
from tests.test_replication_integrity import receipt


def rows():
    turn = {
        "first": "1" * 64,
        "actions": [{"op": "wait", "minutes": 1}, {"op": "end"}],
        "observed": "2" * 64,
        "settled": "3" * 64,
    }
    return [
        {
            "arm": name,
            "record": {
                "home": 1000,
                "protocol": "fcb-world-recording/1",
                "days": 30,
                "last": None,
                "language": "zh",
                "feedback": True,
                "voice": "4" * 64,
                "turns": [deepcopy(turn) for _ in range(30)],
                "scores": "5" * 64,
            },
        }
        for name in rep.RULES
    ]


def trace(records, *, mtime=1, spaced=False):
    lines = [json.dumps(r).encode() if spaced else encode(r) for r in records]
    return gzip.compress(b"\n".join(lines) + b"\n", mtime=mtime)


class TraceDiffTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.public, self.fresh = self.root / "reference", self.root / "local"
        self.public.mkdir()
        self.fresh.mkdir()
        self.reference = trace(rows())

    def compare(self, rebuilt):
        self.receipt = receipt()
        match = self.receipt["matches"]["zh"]
        for side, folder, raw in (
            ("published", self.public, self.reference),
            ("rebuilt", self.fresh, rebuilt),
        ):
            (folder / rep.FILES["trace"]).write_bytes(raw)
            match[side]["trace"] = sha256(raw).hexdigest()
            match[side]["decoded_trace"] = sha256(gzip.decompress(raw)).hexdigest()
        self.receipt["diagnosis"] = rep._issues(self.receipt)
        return diff.capture(match, self.public, self.fresh)

    def test_compression_and_serialization_are_separate_from_action_changes(self):
        self.assertEqual(self.compare(self.reference)["status"], "identical")
        changed = self.compare(trace(rows(), mtime=9))
        self.assertEqual(changed["status"], "compression_only")
        self.assertIsNone(changed["first"])
        self.assertEqual(
            self.compare(trace(rows(), spaced=True))["first"], {"kind": "serialization"}
        )
        match = self.receipt["matches"]["zh"]
        match["rebuilt"]["decoded_trace"] = None
        self.assertEqual(diff.capture(match, None, None)["status"], "unavailable")
        for status in ("failed", "skipped"):
            match["status"] = status
            self.assertEqual(diff.capture(match, None, None)["status"], status)

    def test_only_actions_have_a_step_number(self):
        for field, kind in (
            ("first", "opening"),
            ("observed", "observations"),
            ("settled", "settlement"),
            ("scores", "scores"),
            ("home", "configuration"),
        ):
            records = rows()
            record = records[2]["record"]
            expected = {"kind": kind, "rule": "immediate"}
            if field in ("scores", "home"):
                record[field] = 1001 if field == "home" else "b" * 64
            else:
                record["turns"][29][field] = "a" * 64
                expected["day"] = 30
            with self.subTest(field=field):
                self.assertEqual(self.compare(trace(records))["first"], expected)

    def test_unexpected_labels_and_changed_snapshots_are_never_echoed(self):
        records = rows()
        self.assertEqual(
            self.compare(trace(records[:-1]))["first"], {"kind": "structure"}
        )
        records[0]["arm"] = "hidden-label"
        self.assertEqual(self.compare(trace(records))["first"], {"kind": "structure"})
        (self.fresh / rep.FILES["trace"]).write_bytes(self.reference)
        result = diff.capture(self.receipt["matches"]["zh"], self.public, self.fresh)
        self.assertEqual(result["first"], {"kind": "unreadable"})

    def test_attachment_binds_original_bytes_coordinates_and_both_traces(self):
        records = rows()
        day = records[1]["record"]["turns"][2]
        day["actions"].insert(1, {"op": "book", "who": "m1", "choice": "hidden-value"})
        day["observed"] = "a" * 64
        records[2]["record"]["turns"][0]["first"] = "b" * 64
        zh = self.compare(trace(records))
        self.assertEqual(
            zh["first"], {"kind": "action", "rule": "reactive", "day": 3, "action": 2}
        )
        matches = {
            "zh": zh,
            "en": diff.capture(self.receipt["matches"]["en"], None, None),
        }
        original = rep._encoded(self.receipt)
        ref, path = self.root / "receipt.json", self.root / "hidden-filename.json"
        ref.write_bytes(original)
        pin = diff.write(path, original, matches)
        with self.assertRaises(FileExistsError):
            diff.write(path, original, matches)
        self.assertEqual(
            diff.details(ref, path, expected_sha256=pin)["matches"], matches
        )
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(diff.main([str(ref), str(path), "--sha256", pin]), 1)
        self.assertNotIn("hidden-", path.read_text() + output.getvalue())
        ref.write_bytes(original + b" ")
        with self.assertRaises(ValueError):
            diff.details(ref, path)
        ref.write_bytes(original)
        saved = rep._read(path)
        for field, value in (
            ("day", True),
            ("day", 31),
            ("action", 0),
            ("action", 30),
            ("rule", "hidden-value"),
            ("extra", "hidden-value"),
        ):
            wrong = deepcopy(saved)
            wrong["matches"]["zh"]["first"][field] = value
            path.write_bytes(rep._encoded(wrong))
            with self.assertRaises(ValueError):
                diff.details(ref, path)
        wrong = deepcopy(saved)
        wrong["matches"]["zh"]["decoded_trace"][1] = "0" * 64
        path.write_bytes(rep._encoded(wrong))
        with self.assertRaises(ValueError):
            diff.details(ref, path)
        # Even an in-range day edit must disagree with the separately saved digest.
        saved["matches"]["zh"]["first"]["day"] = 4
        path.write_bytes(rep._encoded(saved))
        with (
            redirect_stderr(StringIO()) as errors,
            self.assertRaises(SystemExit) as stop,
        ):
            diff.main([str(ref), str(path), "--sha256", pin])
        self.assertEqual(stop.exception.code, 2)
        self.assertNotIn("hidden-", errors.getvalue())

    def test_same_attempt_keeps_receipt_and_exit_codes_unchanged(self):
        info = receipt()
        package = {
            k: info[k] for k in ("files_checked", "commit", "package_sha256", "changes")
        }
        records = rows()
        records[0]["record"]["turns"][0]["actions"][0] = {"op": "query"}
        rebuilt = trace(records)

        def save_match(folder, raw):
            folder.mkdir(parents=True)
            for key, filename in rep.FILES.items():
                if key == "trace":
                    data = raw
                elif key == "scores":
                    counts = {**dict.fromkeys(rep.METRICS, 0), "days": 30}
                    data = encode(dict.fromkeys(rep.RULES, counts))
                else:
                    data = b"{}"
                (folder / filename).write_bytes(data)

        for name in rep.LANGUAGES.values():
            save_match(self.root / "results" / name, self.reference)

        def launch(*args, **kwargs):
            if args[0] == "verify_local.py":
                checks = [
                    {"name": n, "status": "passed", "exit_code": 0} for n in rep.WORLD
                ]
                Path(args[-1]).write_bytes(
                    rep._encoded({"checks": checks, "ok": True, "scope": "world"})
                )
            else:
                save_match(Path(args[-1]), rebuilt)
            return 0

        path = self.root / "attachment.json"
        ref, codes = self.root / "receipt.json", self.root / "codes.json"
        with (
            patch.object(rep, "ROOT", self.root),
            patch.object(rep, "_package", return_value=(package, True)),
            patch.object(rep, "_launch", side_effect=launch) as calls,
        ):
            for invalid in (ref, codes, codes / "inner", self.public):
                with self.assertRaises(ValueError):
                    rep.run(ref, trace_diff=invalid, exit_codes=codes)
            calls.assert_not_called()
            baseline = self.root / "baseline"
            rep.run(baseline, exit_codes=self.root / "baseline-codes")
            with redirect_stdout(StringIO()) as out:
                code = rep.main(
                    [
                        "run",
                        "--out",
                        str(ref),
                        "--exit-codes",
                        str(codes),
                        "--trace-diff",
                        str(path),
                    ]
                )
            self.assertEqual(code, 1)
            self.assertEqual(calls.call_count, 6)
        self.assertEqual(ref.read_bytes(), baseline.read_bytes())
        self.assertEqual(
            codes.read_bytes(), (self.root / "baseline-codes").read_bytes()
        )
        pin = json.loads(out.getvalue())["trace_diff_sha256"]
        saved = diff.details(ref, path, expected_sha256=pin)
        self.assertEqual(saved["matches"]["en"]["first"]["action"], 1)
        self.assertEqual(
            set(saved["differences"]),
            {"zh.trace", "zh.decoded_trace", "en.trace", "en.decoded_trace"},
        )


if __name__ == "__main__":
    unittest.main()
