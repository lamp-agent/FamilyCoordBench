"""Only disposable, synthetic forms, distributions and contacts are used."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from datetime import date, datetime, time, timedelta, timezone
from io import StringIO
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from unittest.mock import patch

from study import briefing, briefing_check, distribution


def _snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _deadline(day):
    return (
        datetime.combine(day, time(12, 30)).astimezone().isoformat(timespec="minutes")
    )


class BriefingCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sandbox = TemporaryDirectory()
        cls.addClassCleanup(sandbox.cleanup)
        cls.root = Path(sandbox.name)
        cls.source, cls.package = (
            cls.root / "source-private",
            cls.root / "package-private",
        )
        cls.deletion = datetime.now(timezone.utc).date() + timedelta(days=30)
        receipt = distribution.prepare(
            cls.source,
            out=cls.package,
            mode="human",
            keep_until=cls.deletion.isoformat(),
        )
        cls.digest = receipt["digest"]
        cls.other_digest = ("1" if cls.digest[0] == "0" else "0") + cls.digest[1:]
        cls.settings = briefing.template()
        cls.settings.update(dict.fromkeys(briefing._FIELDS, "虚构安排甲"))
        cls.settings.update(
            distribution_digest=cls.digest, contact="canary@example.invalid"
        )
        cls.settings["compensation"] = dict.fromkeys(briefing._PAY, "无")
        for row in cls.settings["groups"].values():
            row.update(
                minutes=12,
                return_by=_deadline(cls.deletion - timedelta(days=7)),
                withdraw_through=str(cls.deletion - timedelta(days=1)),
                delete_on=str(cls.deletion),
            )

    def setUp(self):
        sandbox = TemporaryDirectory(dir=self.root)
        self.addCleanup(sandbox.cleanup)
        self.work = Path(sandbox.name)
        self.config = self.work / "canary-personal.json"
        self.draft = deepcopy(self.settings)
        self.args = [
            str(self.source),
            str(self.package),
            str(self.config),
            "--digest",
            self.digest,
        ]

    def save(self):
        self.config.write_text(
            json.dumps(self.draft, ensure_ascii=False), encoding="utf-8"
        )

    def expect(self, code, *, missing=(), invalid=(), args=None):
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            actual = briefing_check.main(self.args if args is None else args)
        self.assertEqual(actual, code)
        self.assertEqual(errors.getvalue(), "")
        status = ("valid", "incomplete", "input_error")[code]
        self.assertEqual(
            json.loads(output.getvalue()),
            {"status": status, "missing": list(missing), "invalid": list(invalid)},
        )

    def test_valid_config_checks_original_without_rendering_or_writing(self):
        self.save()
        before = _snapshot(self.root)
        with (
            patch.object(briefing, "_documents", side_effect=AssertionError),
            patch.object(briefing, "_validate", wraps=briefing._validate) as validate,
        ):
            self.expect(0)
        validate.assert_called_once()
        self.assertEqual(validate.call_args.args[0], self.draft)
        self.assertEqual(_snapshot(self.root), before)

    def test_blank_template_lists_every_leaf_once(self):
        self.draft = briefing.template()
        self.save()
        missing = [
            "distribution_digest",
            *briefing._FIELDS,
            *(f"compensation.{key}" for key in briefing._PAY),
            *(
                f"groups.{group}.{field}"
                for group in distribution.GROUPS
                for field in ("minutes", "return_by", "withdraw_through", "delete_on")
            ),
        ]
        self.expect(1, missing=missing)

    def test_reports_concurrent_problems_without_reflecting_values(self):
        self.draft.update(organizer=" ", purpose="待填", storage="private\ntext")
        self.draft["compensation"].update(stop="", withdraw="〔canary〕")
        self.draft["groups"]["timing-01"].update(
            minutes=False,
            return_by="2030-13-03T13:20+08:00",
            withdraw_through=None,
            delete_on="2030-15-01",
        )
        self.draft["groups"]["members-03"].update(
            minutes=None,
            return_by=" ",
            withdraw_through=str(self.deletion),
        )
        self.draft["groups"]["world-01"].update(
            minutes=1.25, return_by=_deadline(self.deletion)
        )
        self.save()
        before = _snapshot(self.root)
        self.expect(
            1,
            missing=[
                "organizer",
                "compensation.stop",
                "groups.timing-01.withdraw_through",
                "groups.members-03.minutes",
                "groups.members-03.return_by",
            ],
            invalid=[
                "purpose",
                "storage",
                "compensation.withdraw",
                "groups.timing-01.minutes",
                "groups.timing-01.return_by",
                "groups.timing-01.delete_on",
                "groups.members-03.withdraw_through",
                "groups.world-01.minutes",
                "groups.world-01.return_by",
            ],
        )
        self.assertEqual(_snapshot(self.root), before)

    def test_independent_date_checks_use_package_and_host_time(self):
        offset = self.draft["groups"]["timing-01"]["return_by"]
        other_zone = "+02:00" if offset.endswith("+01:00") else "+01:00"
        self.draft["groups"]["timing-01"].update(
            return_by=offset[:-6] + other_zone,
            delete_on=str(self.deletion + timedelta(days=1)),
            withdraw_through=str(self.deletion),
        )
        self.draft["groups"]["members-01"].update(return_by=_deadline(date(2001, 1, 1)))
        self.draft["groups"]["members-02"].update(return_by=offset[:-6])
        self.draft["groups"]["members-03"].update(return_by="9999-12-31T23:59-10:00")
        self.draft["groups"]["members-04"].update(return_by={"private": 1})
        self.draft["groups"]["world-01"].update(withdraw_through="2030-13-31")
        self.save()
        self.expect(
            1,
            invalid=[
                "groups.timing-01.return_by",
                "groups.timing-01.withdraw_through",
                "groups.timing-01.delete_on",
                "groups.members-01.return_by",
                "groups.members-02.return_by",
                "groups.members-03.return_by",
                "groups.members-04.return_by",
                "groups.world-01.withdraw_through",
            ],
        )

    def test_input_errors_hide_unknown_keys_malformed_shapes_and_duplicate_values(self):
        for data in (
            "[]",
            "null",
            '"private"',
            '{"contact":"canary","contact":"second"}',
            "{private",
            json.dumps(dict(self.draft, private_name="private")),
            json.dumps(dict(self.draft, groups=["private"])),
            json.dumps(dict(self.draft, compensation=None)),
            json.dumps(dict(self.draft, version="private")),
            json.dumps(dict(self.draft, distribution_digest=self.other_digest)),
            json.dumps(dict(self.draft, purpose=float("inf"))),
            " " * 65537,
        ):
            with self.subTest(size=len(data)):
                self.config.write_text(data, encoding="utf-8")
                self.expect(2)
        for change in (
            lambda c: c.pop("purpose"),
            lambda c: c["groups"].update({"private-group": {}}),
            lambda c: c["groups"].update({"world-01": None}),
            lambda c: c["groups"]["members-01"].update(private_field="sensitive"),
            lambda c: c["compensation"].update(private_field="sensitive"),
        ):
            self.draft = deepcopy(self.settings)
            change(self.draft)
            self.save()
            self.expect(2)

    def test_bad_arguments_digest_and_paths(self):
        self.expect(2)  # No configuration file.
        self.save()
        for args in (
            self.args[:-2],
            self.args + ["--canary"],
            self.args + ["--digest", self.digest],
            self.args[:-1] + ["private-digest"],
            self.args[:-1] + [self.other_digest],
            [*self.args[:2], str(Path(briefing.__file__)), *self.args[3:]],
            [
                *self.args[:2],
                str(self.source / "timing-01" / "admin.json"),
                *self.args[3:],
            ],
        ):
            self.expect(2, args=args)

    def test_checks_mode_integrity_and_version_even_on_blank_drafts(self):
        self.draft = briefing.template()
        self.save()
        demo, packed = self.work / "demo", self.work / "packed"
        summary = distribution.prepare(demo, out=packed, mode="demo")
        self.expect(
            2,
            args=[
                str(demo),
                str(packed),
                str(self.config),
                "--digest",
                summary["digest"],
            ],
        )
        damaged = copytree(self.package, self.work / "damaged")
        next((damaged / "envelopes").iterdir()).write_bytes(b"private-change")
        self.expect(2, args=[self.args[0], str(damaged), *self.args[2:]])
        _, entries = distribution._verified(
            self.source, self.package, "human", self.digest
        )
        for change in (
            {"version": "fcb-review-distribution/1", "mode": "human"},
            {"version": distribution.VERSION, "mode": "demo"},
        ):
            with patch.object(
                distribution, "_verified", return_value=(change, entries)
            ):
                self.expect(2)


if __name__ == "__main__":
    unittest.main()
