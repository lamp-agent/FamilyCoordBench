"""Portable replay results must be readable without starting any benchmark code."""

import json
import unittest
from contextlib import redirect_stderr
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from study import attempt_report as ar
from study import attempts
from study import replication as rep
from study import replication_diff as traces
from tests.test_replication_integrity import receipt


def _records(result):
    token = ar.digest(result)
    artifacts = {
        "receipt": result,
        "codes": {
            "protocol": rep.CODES_PROTOCOL,
            "receipt_sha256": token,
            "verifier": 0,
            "matches": dict.fromkeys(rep.LANGUAGES, 0),
            "checks": dict.fromkeys(rep.WORLD, 0),
        },
        "traces": {
            "protocol": traces.PROTOCOL,
            "receipt_sha256": token,
            "matches": {k: traces._summary(m) for k, m in result["matches"].items()},
        },
    }
    return artifacts


def _entry(index, result):
    records = _records(result)
    return {
        "number": index,
        "status": "matched",
        "exit_code": 0,
        "elapsed_ms": 542,
        "records": records,
        "sha256": {key: ar.digest(v) for key, v in records.items()},
        "runtime": {"bits": 64, "python": [3, 12, 8], "system": "Linux"},
    }


def _example():
    result = receipt()
    return {
        "protocol": ar.PROTOCOL,
        "target": {k: result[k] for k in ("commit", "scope", "package_sha256")},
        "attempts": [_entry(i, result) for i in (1, 2)],
    }


class AttemptReportTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / "report.json"
        self.sample = _example()
        self.raw = rep._encoded(self.sample)
        self.file.write_bytes(self.raw)

    def test_validate_all_reports_without_a_worker(self):
        reference = self.root / "reference.json"
        reference.write_bytes(rep._encoded(receipt()))
        with (
            patch.object(rep, "_launch") as launch,
            patch.object(rep, "_package") as source,
        ):
            rows = attempts.check(
                self.file,
                scope="world",
                sha=sha256(self.raw).hexdigest(),
                expect=("A" * 40, "B" * 64),
                reference=reference,
            )
            source.assert_not_called()
            launch.assert_not_called()
        self.assertTrue(rows["all_matched"])
        self.assertEqual(rows["counts"], {"matched": 2})
        self.assertEqual([r["checks"] for r in rows["attempts"]], [3, 3])
        self.assertEqual(rows["files_checked"], len(rep.REQUIRED))

    def test_same_score_internally_can_still_disagree_with_reference(self):
        ref = receipt()
        for side in ("published", "rebuilt"):
            ref["matches"]["en"][side]["immediate.asks"] += 1
        summary = ar.validate(self.sample, reference=ref)
        self.assertFalse(summary["all_matched"])
        for row in summary["attempts"]:
            self.assertEqual(row["differences"], {})
            self.assertEqual(
                row["reference_differences"]["between"][
                    "matches.en.rebuilt.immediate.asks"
                ],
                [44, 43],
            )
        ref["files_checked"] += 1
        with self.assertRaises(ValueError):
            ar.validate(self.sample, reference=ref)

    def test_uninformative_reference_must_match_the_release(self):
        for k, value in (("commit", "b" * 40), ("package_sha256", "a" * 64)):
            with self.assertRaises(ValueError):
                ar.validate(self.sample, reference={**receipt(), k: value})

    def test_canonical_data_and_only_matching_digest(self):
        for content in (
            self.raw + b" ",
            self.raw.replace(b'"target": {', b'"target": {}, "target": {', 1),
            json.dumps({**self.sample, "notes": "private"}).encode(),
            self.raw[:-12],
        ):
            self.file.write_bytes(content)
            with self.assertRaises(ValueError):
                attempts.check(self.file)
        # A valid alternative history also needs its own separately recorded digest.
        self.sample["attempts"].pop()
        self.file.write_bytes(rep._encoded(self.sample))
        with self.assertRaises(ValueError):
            attempts.check(self.file, sha=sha256(self.raw).hexdigest())

    def test_reports_require_a_nonempty_consecutive_account(self):
        for change in (
            lambda d: d.update(protocol="old"),
            lambda d: d.update(attempts=[]),
            lambda d: d.update(identity_verified=True),
            lambda d: d["target"].update(address="private"),
            lambda d: d["attempts"].pop(0),
            lambda d: d["attempts"].reverse(),
            lambda d: d["attempts"][0].update(exit_code=False),
            lambda d: d["attempts"][0].update(elapsed_ms=False),
            lambda d: d["attempts"][0].update(number=True),
            lambda d: d["attempts"][0].update(number=1.0),
            lambda d: d["attempts"][0].update(elapsed_ms=-1),
            lambda d: d["attempts"][0].update(
                status="unfinished", exit_code=None, elapsed_ms=None
            ),
            lambda d: d["attempts"][1]["runtime"].update(host="my hostname"),
            lambda d: d["attempts"][1]["runtime"].update(system="free text"),
            lambda d: d["attempts"][1]["runtime"].update(python=[3, 11, "private"]),
            lambda d: d["attempts"][1]["sha256"].update(receipt="f" * 64),
        ):
            data = deepcopy(self.sample)
            change(data)
            with self.assertRaises(ValueError):
                ar.validate(data)

    def test_validate_even_when_all_artifact_digests_are_recalculated(self):
        for change in (
            lambda b: b.pop("traces"),
            lambda b: b["codes"].update(receipt_sha256="a" * 64),
            lambda b: b["traces"].update(receipt_sha256="a" * 64),
            lambda b: b["codes"]["checks"].update(world=1),
            lambda b: b["codes"]["matches"].update(zh=None),
            lambda b: b["traces"]["matches"]["en"].update(first={"kind": "unreadable"}),
            lambda b: b["traces"]["matches"]["en"].update(trace=["f" * 64] * 2),
            lambda b: b["receipt"]["checks"].update(world="failed"),
            lambda b: b["receipt"].update(comment="unapproved metadata"),
        ):
            data = deepcopy(self.sample)
            item = data["attempts"][0]
            change(item["records"])
            item["sha256"] = {k: ar.digest(v) for k, v in item["records"].items()}
            with self.assertRaises(ValueError):
                ar.validate(data)

    def test_a_result_cannot_claim_a_different_release_or_scope(self):
        for key, val in (
            ("scope", "all"),
            ("commit", "d" * 40),
            ("package_sha256", "e" * 64),
        ):
            data = deepcopy(self.sample)
            data["target"][key] = val
            with self.assertRaises(ValueError):
                ar.validate(data)

    def test_no_result_directory_or_user_values_in_errors(self):
        for args in (
            ["check", self.root / "participant-file.json"],
            [
                "export",
                self.root / "participant-account",
                "--out",
                self.root / "new.json",
            ],
            ["check", self.file, "--scope", "participant-detail"],
        ):
            with (
                redirect_stderr(StringIO()) as stream,
                self.assertRaises(SystemExit) as ctx,
            ):
                attempts.main([str(v) for v in args])
            self.assertEqual(ctx.exception.code, 2)
            self.assertNotIn(str(self.root), stream.getvalue())
            self.assertNotIn("participant", stream.getvalue())

    def test_ordinary_desktop_files_do_not_enter_an_export(self):
        folder = self.root / "attempts"
        with patch.object(rep, "run", side_effect=KeyboardInterrupt):
            attempts.run(folder, expect=("a" * 40, "c" * 64))
        (folder / ".DS_Store").write_bytes(b"do not share")
        (folder / "0001" / "desktop.ini").write_bytes(b"not for sharing")
        output = self.root / "record.json"
        details = attempts.export(folder, output)
        self.assertFalse(details["all_matched"])
        self.assertIsNone(details["files_checked"])
        data = output.read_bytes()
        self.assertNotIn(b"do not share", data)
        self.assertNotIn(b"not for sharing", data)
        self.assertNotIn(b"_utc", data)
        with self.assertRaises(FileExistsError):
            attempts.export(folder, output)
        with self.assertRaises(ValueError):
            attempts.export(folder, folder / "unexpected.json")
        self.assertEqual(output.read_bytes(), data)
