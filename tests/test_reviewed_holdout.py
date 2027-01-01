"""Exercise both protocols with synthetic pages and returns in temporary storage."""

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.records import digest, json_bytes, store
from study import holdout, holdout_review, holdout_world
from study import reviewed_holdout as checked
from tests.test_holdout_review import read_page


def synthetic_private():
    # Opaque fixture values exercise the formal source protocol without real tasks.
    group = {
        "id": digest("draft-group"),
        "seed": 93506,
        "service": "order",
        "mechanism": digest("draft-rule"),
        "members": [digest(["household", i]) for i in range(4)],
        "task": digest("draft-summary"),
        "choices": [digest(["option", i]) for i in range(3)],
        "variants": [{"detail": digest(["detail", i]), "correct": i} for i in range(3)],
    }
    return {"protocol": holdout.PROTOCOL, "groups": [group]}


def complete(source, reading, *, flagged=False):
    pin = holdout_review.start(source, reading)
    groups = {g["task"]: g for g in source["groups"]}
    for wave in holdout_review.WAVES:
        for reader in holdout_review.READERS:
            (page,) = (reading / "send" / wave).glob(reader + "-*.html")
            form = read_page(page)
            answers = []
            for card in form["cards"]:
                group = groups[card["task"]]
                if wave == "brief":
                    answers.append([] if flagged else [0, 1, 2])
                else:
                    variant = next(
                        v for v in group["variants"] if v["detail"] == card["detail"]
                    )
                    target = group["choices"][variant["correct"]]
                    answers.append([card["choices"].index(target)])
            store(
                reading / "inbox" / (form["code"] + ".json"),
                {"form": form, "answers": answers},
            )
        report = holdout_review.advance(source, reading, pin)
    return pin, report


class ReviewedFreezeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "hidden-freeze"
        self.reading = self.base / "hidden-round"
        self.source = holdout.rehearsal()

    def invoke(self, *args):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            try:
                code = checked.main(list(map(str, args)))
            except SystemExit as stop:
                code = stop.code
        for marker in (
            "hidden-",
            "Traceback",
            "crew-internal",
            self.source["groups"][0]["task"],
        ):
            self.assertNotIn(marker, output.getvalue())
        return code, output.getvalue()

    def test_rehearsal_is_explicit_and_compatible_with_ordinary_readers(self):
        review, report = complete(self.source, self.reading)
        src = self.base / "hidden-source.json"
        store(src, self.source)
        args = [src, self.reading, "--review", review]
        for mode in (
            [],
            ["--expect-mode", "private"],
            ["--expect-mode", "hidden-value"],
        ):
            self.assertEqual(
                self.invoke("freeze", *args, *mode, "--out", self.root)[0], 2
            )
            self.assertFalse(self.root.exists())
        mode = ["--expect-mode", "rehearsal"]
        code, output = self.invoke("freeze", *args, *mode, "--out", self.root)
        self.assertEqual(code, 0)
        receipt = holdout._read(self.root / checked.RECEIPT)
        ordinary = holdout._read(self.root / "commitment.json")
        expected = {
            "protocol": checked.PROTOCOL,
            "version": checked.__version__,
            "mode": "rehearsal",
            "holdout_protocol": holdout.REHEARSAL,
            "review_protocol": holdout_review.PROTOCOL,
            "source_sha256": digest(self.source),
            "review_sha256": review,
            "report_sha256": digest(report),
            "prior_rounds": 0,
            "history_sha256": None,
            "commitment": ordinary["commitment"],
        }
        self.assertEqual(receipt, expected)
        self.assertIn(digest(receipt), output)
        self.assertIn(ordinary["commitment"], output)
        self.assertNotIn(review, output)
        verify = [
            "verify",
            src,
            self.reading,
            self.root,
            "--review",
            review,
            "--commit",
            ordinary["commitment"],
            "--receipt-sha256",
            digest(receipt),
        ]
        self.assertEqual(self.invoke(*verify, *mode), (0, output))
        self.assertEqual(self.invoke(*verify, "--expect-mode", "private")[0], 2)
        plan = holdout_world.plan(self.root, ordinary["commitment"])
        self.assertEqual((plan["mode"], plan["episodes"]), ("rehearsal", 54))
        returns = self.base / "answers"
        returns.mkdir()
        for name in holdout.FORMS:
            packet = holdout._read(self.root / "forms" / f"{name}.json")
            for row in packet["items"]:
                row["selection"] = 0
            store(returns / f"{name}.json", packet)
        self.assertEqual(
            holdout.score(self.root, returns, ordinary["commitment"])["correct"], 2
        )

    def test_formal_mode_and_original_version_survive_upgrade(self):
        source = synthetic_private()
        source["groups"][0]["choices"][0] = (
            "長" * 201
        )  # Valid for the choice-only protocol.
        review, _ = complete(source, self.reading)
        opts = {"review": review, "expect_mode": "private"}
        with patch.object(checked, "__version__", "0.24.0.dev1"):
            receipt = checked.freeze(source, self.reading, self.root, **opts)
        self.assertEqual(receipt["mode"], "private")
        self.assertEqual(receipt["holdout_protocol"], holdout.PROTOCOL)
        pins = {
            **opts,
            "commitment": receipt["commitment"],
            "receipt_sha256": digest(receipt),
        }
        with patch.object(checked, "__version__", "1.1.0"):
            self.assertEqual(
                checked.verify(source, self.reading, self.root, **pins), receipt
            )
        with self.assertRaises(FileExistsError):
            checked.freeze(source, self.reading, self.root, **opts)
        for key in ("review", "commitment", "receipt_sha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                checked.verify(
                    source, self.reading, self.root, **{**pins, key: "0" * 64}
                )

    def test_incomplete_or_flagged_even_when_agreed_never_freezes(self):
        opening = self.base / "unanswered"
        digest_only = holdout_review.start(self.source, opening)
        review, report = complete(self.source, self.reading, flagged=True)
        self.assertEqual(report["disagreements"], 0)
        self.assertGreater(report["flagged_cases"], 0)
        src = self.base / "hidden-source.json"
        store(src, self.source)
        with patch.object(holdout, "freeze", side_effect=AssertionError):
            for folder, pin, status in (
                (opening, digest_only, 2),
                (self.reading, review, 1),
            ):
                code, _ = self.invoke(
                    "freeze",
                    src,
                    folder,
                    "--review",
                    pin,
                    "--expect-mode",
                    "rehearsal",
                    "--out",
                    self.root,
                )
                self.assertEqual(code, status)
                self.assertFalse(self.root.exists())
        self.assertFalse((opening / "send" / "detail-1").exists())

    def test_recheck_detects_changed_review_source_and_frozen_materials(self):
        review, _ = complete(self.source, self.reading)
        opts = {"review": review, "expect_mode": "rehearsal"}
        receipt = checked.freeze(self.source, self.reading, self.root, **opts)
        pins = {
            **opts,
            "commitment": receipt["commitment"],
            "receipt_sha256": digest(receipt),
        }
        for path in (
            self.reading / "admin" / "report.json",
            next((self.reading / "inbox").glob("*.json")),
            self.root / "admin" / "overlap.json",
            self.root / "forms" / "B.json",
            self.root / checked.RECEIPT,
        ):
            original = path.read_bytes()
            path.write_bytes(b"{}")
            with (
                self.subTest(name=path.name),
                self.assertRaises((LookupError, ValueError)),
            ):
                checked.verify(self.source, self.reading, self.root, **pins)
            path.write_bytes(original)
        other = self.base / "other"
        other_review, _ = complete(self.source, other)
        with self.assertRaises(ValueError):
            checked.verify(
                self.source, other, self.root, **{**pins, "review": other_review}
            )
        self.source["groups"][0]["seed"] += 1
        with self.assertRaises(ValueError):
            checked.freeze(self.source, self.reading, self.base / "stale", **opts)
        self.assertFalse((self.base / "stale").exists())

    def test_review_and_freeze_must_cover_the_same_source(self):
        review, _ = complete(self.source, self.reading)
        opts = {"review": review, "expect_mode": "rehearsal"}
        with self.assertRaises(ValueError):
            checked.freeze(self.source, self.reading, self.reading / "nested", **opts)
        receipt = checked.freeze(self.source, self.reading, self.root, **opts)
        another = holdout.rehearsal()
        another["groups"][0]["seed"] += 1
        ordinary = self.base / "ordinary"
        other = holdout.freeze(another, ordinary)
        # A misplaced attachment must fail even when both individual digests are valid.
        store(ordinary / checked.RECEIPT, receipt)
        with self.assertRaisesRegex(ValueError, "instructions differ"):
            checked.verify(
                self.source,
                self.reading,
                ordinary,
                **opts,
                commitment=other["commitment"],
                receipt_sha256=digest(receipt),
            )

    def test_unknown_version_protocol_and_extra_receipt_fields_fail_even_with_updated_digest(
        self,
    ):
        review, _ = complete(self.source, self.reading)
        opts = {"review": review, "expect_mode": "rehearsal"}
        receipt = checked.freeze(self.source, self.reading, self.root, **opts)
        for change in (
            {"version": "hidden-name"},
            {"protocol": "another/1"},
            {"mode": "private"},
            {"note": "hidden-name"},
            {"report_sha256": "9" * 64},
        ):
            altered = {**receipt, **change}
            (self.root / checked.RECEIPT).write_bytes(json_bytes(altered))
            with self.subTest(field=next(iter(change))), self.assertRaises(ValueError):
                checked.verify(
                    self.source,
                    self.reading,
                    self.root,
                    **opts,
                    commitment=receipt["commitment"],
                    receipt_sha256=digest(altered),
                )


if __name__ == "__main__":
    unittest.main()
