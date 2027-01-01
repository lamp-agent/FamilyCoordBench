"""Keep the next private instruction batch separate from retained earlier rounds."""

from __future__ import annotations

import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from familycoordbench.records import digest, json_bytes, store
from study import holdout, holdout_history, reviewed_holdout
from tests.test_reviewed_holdout import complete


def group(label):
    def opaque(key):
        return digest([label, key])

    return {
        "id": opaque("id"),
        "seed": int(opaque("seed")[:8], 16),
        "service": "order",
        "mechanism": label,
        "members": [opaque(("member", i)) for i in range(4)],
        "task": opaque("task"),
        "choices": [opaque(("option", i)) for i in range(3)],
        "variants": [{"detail": opaque(("detail", i)), "correct": i} for i in range(3)],
    }


def batch(*labels):
    return {"protocol": holdout.PROTOCOL, "groups": [group(name) for name in labels]}


class HoldoutHistory(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.prior = []
        for name, source in (
            ("first", batch("delta", "epsilon")),
            ("second", batch("kappa")),
        ):
            folder = self.base / ("hidden-" + name)
            self.prior.append((folder, holdout.freeze(source, folder)["commitment"]))
        self.new = batch("lambda", "omicron")
        self.source = self.base / "hidden-source.json"
        self.out = self.base / "hidden-report.json"
        self.round = self.base / "hidden-round"
        self.reading = self.base / "hidden-reading"

    def invoke(self, module, *args):
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            try:
                rc = module.main(list(map(str, args)))
            except SystemExit as stop:
                rc = stop.code
        text = output.getvalue()
        for private in ("hidden-", "lambda", "omicron", str(self.base), "Traceback"):
            self.assertNotIn(private, text)
        return rc, text

    def test_combined_report_is_reproducible_and_reports_only_row_numbers(self):
        self.new["groups"][1] = group("epsilon")
        self.new["groups"][0]["mechanism"] = "KAPPA-v24"
        store(self.source, self.new)
        args = [self.source, "--prior", *self.prior[0], "--prior", *self.prior[1]]
        rc, info = self.invoke(holdout_history, *args, "--out", self.out)
        self.assertEqual(rc, 1)
        report = holdout._read(self.out)
        self.assertEqual(report, holdout_history.audit(self.new, reversed(self.prior)))
        self.assertIn(digest(report), info)
        self.assertEqual(report["overlap_groups"], 2)
        self.assertEqual(report["prior_groups"], 3)
        old = report["rounds"][self.prior[0][1]]["matches"]
        self.assertEqual({(row["row"], row["prior_row"]) for row in old}, {(2, 2)})
        self.assertEqual(
            {row["field"] for row in old},
            {
                "seed",
                "roster",
                "id",
                "mechanism",
                "choices",
                "task",
                "detail/1",
                "detail/2",
                "detail/3",
            },
        )
        self.assertEqual(
            report["rounds"][self.prior[1][1]]["matches"],
            [{"row": 1, "prior_row": 1, "field": "mechanism"}],
        )
        self.assertEqual(
            self.invoke(holdout_history, *args, "--verify", self.out), (rc, info)
        )
        self.assertEqual(self.invoke(holdout_history, *args, "--out", self.out)[0], 2)
        material = self.out.read_text("utf-8")
        for marker in (
            "hidden-",
            "epsilon",
            "lambda",
            "kappa",
            str(self.base),
            self.new["groups"][1]["task"],
        ):
            self.assertNotIn(marker, material)
        self.out.write_bytes(json_bytes(dict(report, clear=True)))
        self.assertEqual(
            self.invoke(holdout_history, *args, "--verify", self.out)[0], 2
        )

    def test_normalization_includes_new_task_against_old_detail(self):
        fresh = self.new["groups"][0]
        old = group("kappa")
        fresh["members"] = list(reversed([m.upper() for m in old["members"]]))
        fresh["choices"] = list(reversed(old["choices"]))
        fresh["task"] = "! " + old["variants"][1]["detail"].upper() + "!!!"
        matches = holdout_history.audit(self.new, self.prior)["rounds"][
            self.prior[1][1]
        ]["matches"]
        self.assertEqual({r["field"] for r in matches}, {"task", "roster", "choices"})

    def test_require_clear_sources_and_distinct_bound_private_rounds(self):
        folder, commit = self.prior[0]
        old = self.base / "rehearsal"
        demo = holdout.freeze(holdout.rehearsal(), old)
        for source, prior in (
            (self.new, []),
            (self.new, self.prior * 2),
            (self.new, [(old, demo["commitment"])]),
            (holdout.rehearsal(), self.prior),
            (batch("tau", "tau"), self.prior),
            (self.new, [(folder, "0" * 64)]),
            (self.new, [(folder, self.prior[1][1])]),
        ):
            with self.assertRaises(ValueError):
                holdout_history.audit(source, prior)
        store(self.source, self.new)
        args = [self.source, "--prior", folder, commit]
        self.assertEqual(
            self.invoke(holdout_history, *args, "--out", folder / "other.json")[0], 2
        )
        self.assertEqual(
            self.invoke(holdout_history, *args, "--bogus", "hidden-detail")[0], 2
        )
        (folder / "forms/A.json").write_bytes(b"{}")
        self.assertEqual(self.invoke(holdout_history, *args, "--out", self.out)[0], 2)
        self.assertFalse(self.out.exists())

    def test_reviewed_freeze_binds_exact_list_and_rechecks_each_commitment(self):
        key, _ = complete(self.new, self.reading)
        opts = {"review": key, "expect_mode": "private"}
        receipt = reviewed_holdout.freeze(
            self.new, self.reading, self.round, prior=self.prior, **opts
        )
        self.assertEqual(receipt["prior_rounds"], 2)
        path = self.round / "admin/history.json"
        data = holdout._read(path)
        self.assertEqual(receipt["history_sha256"], digest(data))
        self.assertTrue(data["clear"])
        self.assertEqual(data["overlap_groups"], 0)
        pins = dict(
            opts, commitment=receipt["commitment"], receipt_sha256=digest(receipt)
        )
        self.assertEqual(
            reviewed_holdout.verify(
                self.new, self.reading, self.round, prior=self.prior[::-1], **pins
            ),
            receipt,
        )
        for prior in ([], self.prior[:1], self.prior * 2):
            with self.assertRaises(ValueError):
                reviewed_holdout.verify(
                    self.new, self.reading, self.round, prior=prior, **pins
                )
        path.write_bytes(json_bytes(dict(data, prior_groups=99)))
        with self.assertRaises(ValueError):
            reviewed_holdout.verify(
                self.new, self.reading, self.round, prior=self.prior, **pins
            )
        path.write_bytes(json_bytes(data))
        (self.prior[1][0] / "commitment.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            reviewed_holdout.verify(
                self.new, self.reading, self.round, prior=self.prior, **pins
            )

    def test_even_a_complete_review_cannot_clear_a_previous_task(self):
        source = batch("epsilon")
        key, _ = complete(source, self.reading)
        store(self.source, source)
        args = [
            "freeze",
            self.source,
            self.reading,
            "--review",
            key,
            "--expect-mode",
            "private",
            "--out",
            self.round,
            "--prior",
            *self.prior[0],
        ]
        self.assertEqual(self.invoke(reviewed_holdout, *args)[0], 1)
        self.assertFalse(self.round.exists())
        args[args.index(self.round)] = self.prior[0][0] / "other"
        self.assertEqual(self.invoke(reviewed_holdout, *args)[0], 2)
        self.assertFalse((self.prior[0][0] / "other").exists())


if __name__ == "__main__":
    unittest.main()
