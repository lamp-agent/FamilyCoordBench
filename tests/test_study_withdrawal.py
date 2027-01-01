"""Only locally generated demonstration returns. Never read a participant directory."""

import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from io import StringIO
from pathlib import Path
from shutil import copyfile, copytree
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from study import distribution, review_round, withdrawal
from tests.test_distribution import page_form, save
from tests.test_review_round import _answer


def indexes(source, target, names):
    (target / "admin").mkdir(parents=True)
    for name in names:
        copyfile(source / "admin" / name, target / "admin" / name)


class WithdrawalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        retained = TemporaryDirectory()
        cls.addClassCleanup(retained.cleanup)
        cls.base = Path(retained.name)
        cls.package = cls.base / "hidden-package"
        cls.archives = []
        cls.codes = {}
        # Keep only the relevant indexes. The temporary inbox and all votes
        # are already gone by the time the withdrawal command is exercised.
        with TemporaryDirectory() as scratch:
            folder = Path(scratch)
            source, package = folder / "source", folder / "distribution"
            inbox, judges = folder / "inbox", folder / "judges"
            inbox.mkdir()
            judges.mkdir()
            cls.pin = distribution.prepare(source, out=package)["digest"]
            indexes(package, cls.package, ("summary.json", "manifest.json"))
            for row in json.loads((package / "admin/manifest.json").read_bytes())[
                "entries"
            ]:
                with ZipFile(package / row["envelope"]) as archive:
                    form = page_form(archive.read("review.html").decode())
                group = row["group"]
                cls.codes[group] = row["code"]
                dispute = group in ("members-01", "world-01") and row["role"] == "B"
                save(inbox / (form["code"] + ".json"), _answer(form, dispute))

            for label, returned in (("first", None), ("current", judges)):
                root = folder / label
                review_round.score(
                    source,
                    package,
                    inbox,
                    root,
                    expected_digest=cls.pin,
                    judges=returned,
                )
                target = cls.base / ("hidden-" + label)
                indexes(root, target, ("manifest.json", "dispatch.json"))
                pin = sha256((target / "admin/manifest.json").read_bytes()).hexdigest()
                cls.archives.append((target, pin))
                if not returned:
                    table = json.loads((root / "admin/dispatch.json").read_bytes())
                    cls.judge = next(
                        key
                        for key, row in table.items()
                        if row["group"] == "members-01"
                    )
                    form = page_form(
                        (root / "judges" / cls.judge / "J.html").read_text("utf-8")
                    )
                    save(judges / "anonymous.json", _answer(form))

    def assess(self, code, *, rounds=None):
        return withdrawal.assess(
            self.package,
            code,
            expected_digest=self.pin,
            rounds=self.archives if rounds is None else rounds,
        )

    def invoke(self, code, *extra, mode="demo"):
        stream = StringIO()
        args = [str(self.package), "--digest", self.pin, "--mode", mode]
        for path, pin in self.archives:
            args.extend(["--round", str(path), pin])
        with (
            patch.object(withdrawal.sys, "stdin", StringIO(code + "\n")),
            redirect_stdout(stream),
            redirect_stderr(stream),
        ):
            try:
                status = withdrawal.main([*args, *map(str, extra)])
            except SystemExit as exit_code:
                status = exit_code.code
        output = stream.getvalue()
        for marker in (
            code,
            self.pin,
            self.judge,
            *self.codes,
            *self.codes.values(),
            *(p for _, p in self.archives),
            "hidden-",
            str(self.base),
            "Traceback",
            "votes",
        ):
            if marker:
                self.assertNotIn(marker, output)
        return status, output

    def test_historical_impact_without_any_ballots_or_inbox(self):
        def snapshot():
            return {
                p: (p.stat().st_mtime_ns, p.read_bytes())
                for p in self.base.rglob("*")
                if p.is_file()
            }

        before = snapshot()
        self.assertEqual(len(before), 6)
        primary = self.assess(self.codes["members-01"])
        self.assertEqual(
            primary,
            {
                "mode": "demo",
                "role": "primary",
                "rounds": ["primary_pending", "primary_adjudicated"],
            },
        )
        self.assertEqual(
            self.assess(self.codes["timing-01"])["rounds"], ["primary", "primary"]
        )
        self.assertEqual(
            self.assess(self.codes["world-01"])["rounds"], ["primary_pending"] * 2
        )
        self.assertEqual(
            self.assess(self.judge, rounds=reversed(self.archives)),
            {
                "mode": "demo",
                "role": "judge",
                "rounds": ["judge_returned", "judge_pending"],
            },
        )
        self.assertEqual(self.assess(self.judge, rounds=[])["role"], "unknown")
        self.assertEqual(self.assess(self.codes["world-01"], rounds=[])["rounds"], [])
        self.assertEqual(snapshot(), before)

    def test_terminal_and_optional_code_file_are_redacted(self):
        status, output = self.invoke(self.judge)
        self.assertEqual(status, 0)
        self.assertIn("本轮未纳入", output)
        self.assertIn("已纳入裁决", output)
        self.assertIn("备份", output)
        self.assertEqual(self.invoke("0" * 16)[0], 1)
        self.assertEqual(self.invoke("hidden-invalid")[0], 2)
        self.assertEqual(self.invoke(self.judge, "--hidden-value")[0], 2)
        self.assertEqual(self.invoke(self.judge, mode="human")[0], 2)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "hidden-code.txt"
            path.write_text(self.codes["members-01"] + "\n", encoding="utf-8-sig")
            self.assertEqual(self.invoke("", "--code-file", path)[0], 0)
            self.assertEqual(
                self.invoke("", "--code-file", path.parent / "hidden-missing")[0], 2
            )

    def test_wrong_digest_index_or_batch_cannot_yield_an_all_clear(self):
        with self.assertRaises(ValueError):
            self.assess(
                self.judge, rounds=[self.archives[0], (self.archives[1][0], "f" * 64)]
            )
        with TemporaryDirectory() as tmp:
            copied = Path(tmp) / "copy"
            copytree(self.base, copied)
            package = copied / self.package.name
            root, pin = self.archives[0]
            archive = copied / root.name
            for path in (
                package / "admin/summary.json",
                package / "admin/manifest.json",
                archive / "admin/manifest.json",
                archive / "admin/dispatch.json",
            ):
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.subTest(index=path.name), self.assertRaises(ValueError):
                    withdrawal.assess(
                        package,
                        self.judge,
                        expected_digest=self.pin,
                        rounds=[(archive, pin)],
                    )
                path.write_bytes(original)
            manifest = archive / "admin/manifest.json"
            changed = json.loads(manifest.read_bytes())
            changed["distribution_digest"] = "a" * 64
            manifest.write_bytes(json.dumps(changed).encode())
            other_pin = sha256(manifest.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                self.assess(self.judge, rounds=[(archive, other_pin)])

    def test_formal_blank_forms_need_explicit_mode_and_no_returns(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = root / "formal-blank"
            summary = distribution.prepare(
                root / "source",
                out=package,
                mode="human",
                keep_until=str(datetime.now(timezone.utc).date() + timedelta(days=10)),
            )
            code = json.loads((package / "admin/manifest.json").read_bytes())[
                "entries"
            ][0]["code"]
            with self.assertRaises(ValueError):
                withdrawal.assess(package, code, expected_digest=summary["digest"])
            self.assertEqual(
                withdrawal.assess(
                    package, code, mode="human", expected_digest=summary["digest"]
                ),
                {"mode": "human", "role": "primary", "rounds": []},
            )


if __name__ == "__main__":
    unittest.main()
