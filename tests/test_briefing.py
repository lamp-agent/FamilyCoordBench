"""Disposable synthetic fixtures only. No existing study files or participant returns."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from datetime import date, datetime, time, timedelta, timezone
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from study import briefing, distribution


def _snapshot(directory):
    return {p.relative_to(directory): p.read_bytes() for p in directory.rglob("*") if p.is_file()}


def _local_deadline(day):
    return datetime.combine(day, time(18, 15)).astimezone().isoformat(timespec="minutes")


class BriefingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sandbox = TemporaryDirectory()
        cls.addClassCleanup(sandbox.cleanup)
        tmp = Path(sandbox.name)
        cls.source, cls.package = tmp / "synthetic-sources", tmp / "synthetic-envelopes"
        cls.now = datetime.now(timezone.utc)
        cls.deletion = cls.now.date() + timedelta(days=30)
        # Exercise the human mode gate with ephemeral blank synthetic forms, no people.
        receipt = distribution.prepare(cls.source, out=cls.package, mode="human",
                                       keep_until=cls.deletion.isoformat())
        cls.digest = receipt["digest"]
        _, cls.entries = distribution._verified(cls.source, cls.package, "human", cls.digest)
        cls.materials = _snapshot(cls.package)

    def setUp(self):
        sandbox = TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.work = Path(sandbox.name)
        self.config, self.out = self.work / "local.json", self.work / "notes"
        self.args = self.source, self.package, self.config, self.out
        self.flags = dict(expected_digest=self.digest)
        self.settings = briefing.template()
        self.settings.update(distribution_digest=self.digest, organizer="虚构测试组甲",
                             contact="briefing-only@example.invalid", purpose="测试阅读体验。",
                             custodian="虚构保管人乙", access="虚构审阅员丙可查看去名的选择",
                             storage="仅保存在虚构的受限设备", return_channel="虚构的回收渠道丁",
                             withdrawal_method="通过原邀请渠道向虚构组织者说明表格代号。")
        self.settings["compensation"] = dict(
            participate="本例无报酬", decline="不参加不发放", stop="退出不发放", withdraw="撤回不追索")
        for group in self.settings["groups"]:
            self.settings["groups"][group] = dict(
                minutes=12, return_by=_local_deadline(self.deletion - timedelta(days=10)),
                withdraw_through=str(self.deletion - timedelta(days=1)), delete_on=str(self.deletion))

    def fill(self):
        briefing.write_template(self.config)
        self.config.write_text(json.dumps(self.settings, ensure_ascii=False), encoding="utf-8")

    def test_blank_local_template_and_no_guessing(self):
        briefing.write_template(self.config)
        blank = json.loads(self.config.read_bytes())
        self.assertEqual(blank["distribution_digest"], "")
        self.assertTrue(all(not blank[k] for k in briefing._FIELDS))
        self.assertEqual(set(blank["groups"]), set(distribution.GROUPS))
        self.assertFalse(any(blank["compensation"].values()))
        self.assertTrue(all(not any(s.values()) for s in blank["groups"].values()))
        with self.assertRaises(FileExistsError):
            briefing.write_template(self.config)
        with self.assertRaises(ValueError):
            briefing.prepare(*self.args, **self.flags)
        self.assertFalse(self.out.exists())
        with self.assertRaises(ValueError):
            briefing.write_template(Path(briefing.__file__).parent / "not-private.json")

    def test_offline_notices_keep_contacts_out_of_other_artifacts(self):
        self.settings["organizer"] = '测试组 <script>never()</script> & "虚构"'
        self.fill()
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            for command in ("prepare", "verify"):
                briefing.main([command, *map(str, self.args), "--digest", self.digest])
        for line in output.getvalue().splitlines():
            self.assertEqual(json.loads(line), dict(mode="human", documents=3, groups=6))
        index = json.loads((self.out / "admin" / "index.json").read_bytes())
        files = set(index["groups"].values())
        self.assertEqual(len(files), 3)
        self.assertEqual(len(index["groups"]), 6)
        self.assertEqual(index["distribution_digest"], self.digest)
        for name in files:
            html = (self.out / name).read_text(encoding="utf-8")
            self.assertIn("&lt;script&gt;never()&lt;/script&gt;", html)
            for needed in ("年满 18 周岁", "独立阅读简体中文", "未接触过本组题目或结果", "独立完成",
                           "请勿用同题的演练版试填", "设备检查页", "表格代号", "跳过", "随时关闭",
                           "UTC" + self.settings["groups"]["timing-01"]["return_by"][-6:],
                           "18:15", "管理时区", str(self.deletion), self.settings["contact"],
                           *self.settings["compensation"].values()):
                self.assertIn(needed, html)
            for word in ("<script", "href=", "src=", "<form", "mailto:", "FamilyCoordBench",
                         "首选", "正确答案", "模型结果", self.digest, *distribution.GROUPS,
                         *self.entries.keys()):
                self.assertNotIn(word, html)
        for field in ("contact", "custodian", "access", "storage", "return_channel"):
            self.assertNotIn(self.settings[field], json.dumps(index, ensure_ascii=False) + output.getvalue())
            self.assertFalse(any(self.settings[field].encode() in data for data in self.materials.values()))
        self.assertEqual(_snapshot(self.package), self.materials)

    def test_group_specific_duration_and_byte_check(self):
        self.settings["groups"]["members-03"]["minutes"] = 23
        self.fill()
        self.assertEqual(briefing.prepare(*self.args, **self.flags)["documents"], 4)
        mapping = json.loads((self.out / "admin" / "index.json").read_bytes())["groups"]
        self.assertNotEqual(mapping["members-03"], mapping["members-04"])
        path = self.out / mapping["members-03"]
        self.assertIn("23 分钟", path.read_text(encoding="utf-8"))
        path.write_bytes(path.read_bytes() + b"\n")
        with self.assertRaises(ValueError):
            briefing.verify(*self.args, **self.flags)
        with self.assertRaises(ValueError):
            briefing.prepare(*self.args, **self.flags)

    def test_no_unfilled_fields_expired_dates_or_shortened_withdrawal(self):
        def reject(update):
            edited = deepcopy(self.settings)
            update(edited)
            with self.assertRaises(ValueError):
                briefing._validate(edited, self.digest, self.entries, self.now)

        for field in briefing._FIELDS:
            reject(lambda c: c.update({field: " "}))
        for field in briefing._PAY:
            reject(lambda c: c["compensation"].pop(field))
        reject(lambda c: c.update(participant="unexpected identity field"))
        reject(lambda c: c.update(distribution_digest="0" * 64))
        reject(lambda c: c.update(contact="〔待填〕"))
        reject(lambda c: c.update(purpose="两行\n文字"))
        reject(lambda c: c["groups"].pop("members-01"))
        for attrs in (dict(minutes=False), dict(minutes=0), dict(minutes=2.5),
                      dict(return_by=_local_deadline(date(2000, 1, 1))),
                      dict(return_by=_local_deadline(self.deletion)),
                      dict(return_by=f"{self.deletion - timedelta(days=2)}T12:00"),
                      dict(withdraw_through=str(self.deletion - timedelta(days=2))),
                      dict(withdraw_through=str(self.deletion)),
                      dict(delete_on=str(self.deletion + timedelta(days=1)))):
            reject(lambda c: c["groups"]["world-01"].update(attrs))

    def test_management_clock_requires_its_own_offset_and_an_open_window(self):
        for hours in (0, 8):
            zone = timezone(timedelta(hours=hours))

            def local(value):
                return value.replace(tzinfo=zone) if value.tzinfo is None else value.astimezone(zone)

            with self.subTest(hours=hours), patch.object(briefing, "_local", side_effect=local):
                row = self.settings["groups"]["timing-01"]
                final_minute = datetime.combine(self.deletion, time.min, zone) - timedelta(minutes=1)
                row["return_by"] = final_minute.isoformat(timespec="minutes")
                briefing._schedule("timing-01", row, str(self.deletion), self.now)
                with self.assertRaisesRegex(ValueError, "当前时间"):
                    briefing._schedule("timing-01", row, str(self.deletion), final_minute)
                row["return_by"] = (final_minute + timedelta(minutes=1)).isoformat(timespec="minutes")
                with self.assertRaisesRegex(ValueError, "删除日之前"):
                    briefing._schedule("timing-01", row, str(self.deletion), self.now)
                # This appears to be the last day, but the host has already started deletion.
                row["return_by"] = f"{self.deletion - timedelta(days=1)}T23:59-01:00"
                with self.assertRaisesRegex(ValueError, "管理机"):
                    briefing._schedule("timing-01", row, str(self.deletion), self.now)
                # Even a wrong offset that keeps the same date must be rejected.
                row["return_by"] = f"{self.deletion - timedelta(days=2)}T10:00+01:00"
                with self.assertRaisesRegex(ValueError, "管理机"):
                    briefing._schedule("timing-01", row, str(self.deletion), self.now)

    def test_daylight_change_uses_each_deadlines_offset_and_rejects_a_skipped_hour(self):
        # A synthetic civil clock jumps from 01:59 to 03:00. No host timezone changes.
        before, after = timezone(timedelta(hours=-5)), timezone(timedelta(hours=-4))
        transition = datetime(2030, 3, 10, 7, tzinfo=timezone.utc)

        def local(value):
            if value.tzinfo is None:
                return value.replace(tzinfo=after if value.date() > transition.date() else before)
            return value.astimezone(before if value < transition else after)

        now = datetime(2030, 3, 1, tzinfo=timezone.utc)
        row = self.settings["groups"]["world-01"]
        row.update(return_by="2030-03-09T18:15-05:00", withdraw_through="2030-03-11", delete_on="2030-03-12")
        with patch.object(briefing, "_local", side_effect=local):
            briefing._schedule("world-01", row, row["delete_on"], now)
            page = briefing._page(self.settings, "world-01", "human").decode()
            self.assertIn("2030-03-09 18:15（UTC-05:00）", page)
            self.assertIn("2030-03-09 23:15 UTC", page)
            self.assertIn("结束时为 UTC-04:00", page)
            self.assertIn("2030-03-12 04:00 UTC", page)
            row["return_by"] = "2030-03-11T18:15-04:00"
            briefing._schedule("world-01", row, row["delete_on"], now)
            for wrong in ("2030-03-11T18:15-05:00", "2030-03-10T02:30-05:00", "2030-03-10T02:30-04:00"):
                row["return_by"] = wrong
                with self.assertRaisesRegex(ValueError, "管理机"):
                    briefing._schedule("world-01", row, row["delete_on"], now)

    def test_dispatch_binding_mode_and_redacted_errors(self):
        self.fill()
        with self.assertRaises(ValueError):
            briefing.prepare(*self.args, expected_digest="0" * 64)
        for summary in (dict(version="fcb-review-distribution/1", mode="human"),
                        dict(version=distribution.VERSION, mode="demo")):
            with patch.object(distribution, "_verified", return_value=(summary, self.entries)):
                with self.assertRaises(ValueError):
                    briefing.prepare(*self.args, **self.flags)
        self.config.write_text('{"contact":"sensitive","contact":"other"}', encoding="utf-8")
        stream = StringIO()
        with redirect_stdout(stream), redirect_stderr(stream), self.assertRaises(SystemExit):
            briefing.main(["prepare", *map(str, self.args), "--digest", self.digest])
        self.assertNotIn("sensitive", stream.getvalue())
        self.assertNotIn(str(self.config), stream.getvalue())
        self.assertFalse(self.out.exists())

    def test_demo_contains_no_questionnaires_or_live_instructions(self):
        with patch.object(distribution, "_verified", side_effect=AssertionError):
            report = briefing.demo(self.out)
        self.assertEqual(report, dict(mode="demo", groups=6, documents=3))
        self.assertEqual(len(_snapshot(self.out)), 4)
        for page in self.out.rglob("*.html"):
            data = page.read_text(encoding="utf-8")
            self.assertIn("本地演练", data)
            self.assertIn("请勿发放或交回", data)
            self.assertNotIn("<script", data)
            self.assertNotIn("<input", data)
            for entry in self.entries.values():
                self.assertNotIn(entry.public["cards"][0]["text"], data)


if __name__ == "__main__":
    unittest.main()
