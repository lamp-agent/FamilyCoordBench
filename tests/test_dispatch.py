"""Pair and verify disposable synthetic blank forms only. No participants or returns."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, time, timedelta, timezone
from io import StringIO
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from unittest.mock import patch

from study import briefing, dispatch, distribution


class DispatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sandbox = TemporaryDirectory()
        cls.addClassCleanup(sandbox.cleanup)
        root = Path(sandbox.name)
        cls.source, cls.package = root / "blank", root / "envelopes"
        cls.deletion = datetime.now(timezone.utc).date() + timedelta(days=30)
        cls.digest = distribution.prepare(
            cls.source, out=cls.package, mode="human", keep_until=str(cls.deletion)
        )["digest"]
        manifest = json.loads((cls.package / "admin/manifest.json").read_bytes())
        cls.entries = manifest["entries"]
        cls.demo_source, cls.demo_package = root / "trial", root / "trial-envelopes"
        cls.demo_digest = distribution.prepare(cls.demo_source, out=cls.demo_package)["digest"]

    def setUp(self):
        sandbox = TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name)
        self.config = self.root / "local-only.json"
        self.notes, self.out = self.root / "notices", self.root / "paired"
        self.args = self.source, self.package, self.config, self.notes, self.out
        self.settings = briefing.template()
        self.settings.update(dict.fromkeys(briefing._FIELDS, "虚构测试安排"))
        self.settings.update(distribution_digest=self.digest, contact="local-only@example.invalid")
        self.settings["compensation"] = dict.fromkeys(briefing._PAY, "虚构测试补偿")
        due = datetime.combine(self.deletion - timedelta(days=10), time(16)).astimezone()
        for row in self.settings["groups"].values():
            row.update(
                minutes=12,
                return_by=due.isoformat(timespec="minutes"),
                withdraw_through=str(self.deletion - timedelta(days=1)),
                delete_on=str(self.deletion),
            )
        # Some groups share a page. A different duration splits out one group of the same task.
        self.settings["groups"]["members-03"]["minutes"] = 23
        self.write_settings()
        briefing.prepare(*self.args[:-1], expected_digest=self.digest)

    def write_settings(self):
        self.config.write_text(json.dumps(self.settings, ensure_ascii=False), encoding="utf-8")

    def prepare(self):
        return dispatch.prepare(*self.args, expected_digest=self.digest)

    def verify(self, receipt):
        return dispatch.verify(*self.args, expected_digest=self.digest, expected_dispatch_digest=receipt)

    def cli(self, *args, fails=False):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            if fails:
                with self.assertRaises(SystemExit) as error:
                    dispatch.main(list(map(str, args)))
                self.assertEqual(error.exception.code, 2)
            else:
                dispatch.main(list(map(str, args)))
        text = output.getvalue()
        for private in (
            str(self.root),
            self.config.name,
            self.settings["contact"],
            "secret-name",
            *[entry["code"] for entry in self.entries],
        ):
            self.assertNotIn(private, text)
        if not fails:
            return json.loads(text)

    def test_only_exact_group_notice_and_original_zip_for_each_code(self):
        args = (*self.args, "--digest", self.digest)
        receipt = self.cli("prepare", *args)
        self.assertEqual(self.cli("verify", *args, "--dispatch-digest", receipt["digest"]), receipt)
        self.assertEqual(
            set(receipt),
            {"version", "mode", "groups", "envelopes", "digest", "distribution_digest", "briefing_digest"},
        )
        self.assertEqual((receipt["mode"], receipt["groups"], receipt["envelopes"]), ("human", 6, 12))
        self.assertEqual(receipt["distribution_digest"], self.digest)
        index = json.loads((self.notes / "admin/index.json").read_bytes())["groups"]
        self.assertEqual(len(set(index.values())), 4)
        expected = {}
        for entry in self.entries:
            code = entry["code"]
            folder = self.out / code
            expected[folder / "01-先提供/知情说明.html"] = (self.notes / index[entry["group"]]).read_bytes()
            expected[folder / f"02-同意后提供/{code}.zip"] = (self.package / entry["envelope"]).read_bytes()
        self.assertEqual({p: p.read_bytes() for p in self.out.rglob("*") if p.is_file()}, expected)
        self.assertEqual({p.name for p in self.out.iterdir()}, {e["code"] for e in self.entries})

    def test_extras_swaps_damage_and_missing_files_fail_closed(self):
        receipt = self.prepare()["digest"]
        with self.assertRaises(ValueError):
            self.verify(None)
        with self.assertRaises(ValueError):
            self.verify(self.digest)
        first, second = [e["code"] for e in self.entries if e["group"] == "members-01"]
        other = next(e["code"] for e in self.entries if e["group"] == "members-03")
        packet = self.out / first / f"02-同意后提供/{first}.zip"
        note = self.out / first / "01-先提供/知情说明.html"
        for file, wrong in (
            (packet, self.out / second / f"02-同意后提供/{second}.zip"),
            (note, self.out / other / "01-先提供/知情说明.html"),
        ):
            original = file.read_bytes()
            file.write_bytes(wrong.read_bytes())
            with self.assertRaises(ValueError) as error:
                self.verify(receipt)
            self.assertNotIn(file.name, str(error.exception))
            file.write_bytes(original[:-1])
            with self.assertRaises(ValueError):
                self.verify(receipt)
            file.unlink()
            with self.assertRaises(ValueError):
                self.verify(receipt)
            file.write_bytes(original)
        extra = note.parent / "secret-name"
        extra.write_bytes(b"extra")
        self.cli("verify", *self.args, "--digest", self.digest, "--dispatch-digest", receipt, fails=True)
        extra.unlink()
        (self.out / "unused").mkdir()
        with self.assertRaises(ValueError):
            self.verify(receipt)

    def test_changed_valid_notices_require_a_new_receipt_even_when_index_is_unchanged(self):
        old = self.prepare()
        self.settings["contact"] = "different@example.invalid"
        self.write_settings()
        newer = self.root / "new-notices"
        briefing.prepare(self.source, self.package, self.config, newer, expected_digest=self.digest)
        self.assertEqual(
            (newer / "admin/index.json").read_bytes(), (self.notes / "admin/index.json").read_bytes()
        )
        args = self.source, self.package, self.config, newer, self.root / "new-paired"
        new = dispatch.prepare(*args, expected_digest=self.digest)
        self.assertNotEqual(old["briefing_digest"], new["briefing_digest"])
        self.assertNotEqual(old["digest"], new["digest"])
        with self.assertRaises(ValueError):
            dispatch.verify(*args, expected_digest=self.digest, expected_dispatch_digest=old["digest"])

    def test_revalidate_inputs_before_export_and_do_not_read_unknown_paths(self):
        with self.assertRaises(ValueError):
            dispatch.prepare(*self.args, expected_digest="0" * 64)
        for n, value in enumerate(("待填", "仅供演练，无实际安排")):
            self.settings["organizer"] = value
            self.write_settings()
            unapproved = self.root / f"invalid-{n}"
            # Even byte-identical pages cannot replace validation of the live configuration.
            briefing._save(unapproved, briefing._documents(self.settings, "human")[0])
            with self.assertRaises(ValueError):
                dispatch.prepare(*self.args[:3], unapproved, self.out, expected_digest=self.digest)
        self.settings["organizer"] = "虚构测试安排"
        self.write_settings()
        altered = self.root / "changed"
        copytree(self.package, altered)
        (altered / self.entries[0]["envelope"]).write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            dispatch.prepare(self.source, altered, *self.args[2:], expected_digest=self.digest)
        index = self.notes / "admin/index.json"
        changed = json.loads(index.read_bytes())
        changed["groups"]["members-03"] = "../secret-name"
        index.write_text(json.dumps(changed), encoding="utf-8")
        self.cli("prepare", *self.args, "--digest", self.digest, fails=True)
        self.assertFalse(self.out.exists())

    def test_recheck_deadline_at_dispatch_and_before_handout(self):
        receipt = self.prepare()
        deadline = self.settings["groups"]["members-01"]["return_by"]
        with patch.object(dispatch, "datetime") as clock:
            clock.now.return_value = datetime.fromisoformat(deadline)
            with self.assertRaises(ValueError):
                self.verify(receipt["digest"])
            with self.assertRaises(ValueError):
                dispatch.prepare(*self.args[:-1], self.root / "late", expected_digest=self.digest)
        self.assertFalse((self.root / "late").exists())

    def test_no_overwrite_or_partial_output_after_failed_write(self):
        for occupied in (
            self.notes / "inside",
            self.source / "inside",
            self.package / "inside",
            self.notes,
        ):
            with self.assertRaises(ValueError):
                dispatch.prepare(*self.args[:-1], occupied, expected_digest=self.digest)
        write = briefing._write

        def corrupt(path, data):
            write(path, data[:-1])

        with patch.object(briefing, "_write", side_effect=corrupt), self.assertRaises(ValueError):
            self.prepare()
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob(".dispatch-*")))
        receipt = self.prepare()
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertEqual(self.verify(receipt["digest"]), receipt)

    def test_demo_is_distinct_and_cannot_use_formal_materials(self):
        args = self.demo_source, self.demo_package, self.out
        demo = self.cli("demo", *args, "--digest", self.demo_digest)
        self.assertEqual(demo["mode"], "demo")
        self.assertEqual(
            self.cli(
                "verify-demo", *args, "--digest", self.demo_digest, "--dispatch-digest", demo["digest"]
            ),
            demo,
        )
        self.assertEqual(len(list(self.out.iterdir())), 12)
        for folder in self.out.iterdir():
            self.assertRegex(folder.name, "^仅供演练-[a-f0-9]{16}$")
            html = (folder / "01-先提供/知情说明.html").read_text(encoding="utf-8")
            self.assertIn("请勿发放或交回", html)
            self.assertNotIn(self.settings["contact"], html)
        target = self.root / "unused"
        with self.assertRaises(ValueError):
            dispatch.demo(self.source, self.package, target, expected_digest=self.digest)
        with self.assertRaises(ValueError):
            dispatch.prepare(*args[:2], self.config, self.notes, target, expected_digest=self.demo_digest)
        self.assertFalse(target.exists())

    def test_cli_hides_bad_arguments_config_and_paths(self):
        self.cli("secret-name", fails=True)
        self.cli("prepare", *self.args, "--secret-name", self.settings["contact"], fails=True)
        self.cli("verify", *self.args, "--digest", self.digest, fails=True)
        self.config.write_text(
            '{"secret-name": "local-only@example.invalid", "secret-name": 1}', encoding="utf-8"
        )
        self.cli("prepare", *self.args, "--digest", self.digest, fails=True)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
