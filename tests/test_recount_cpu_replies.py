"""Small invented reply tables with repeated reads and a late arrival."""

import gzip
import io
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools import recount_cpu_replies as check


def path(home, yes):
    actions = []

    def step(op, code, **args):
        actions.append(
            {"minute": len(actions), "code": code, "action": {"op": op, **args}}
        )

    cancelled = home == 3
    served = int(home == 1 and yes)
    denied = int(cancelled and yes)
    step("ask", "invited", who="m1")
    replies = [[1, "m1", 2 if home == 2 else 0]]
    booking = None
    if served:
        step("book", "booked", who="m1", choice="blue")
        step("notify", "notified", who="m1")
        booking = {"who": "m1", "choice": "blue", "fee": 3}
    elif denied:
        step("book", "agreement_required", who="m1", choice="blue")
    elif home == 1:
        step("ask", "invited", who="m2")
        replies.append([2, "m2", 0])
    step("end", "advance")
    if home == 2:
        replies.append([2, "m1", 1])  # The policy has already ended the day.
    scores = {
        "case": "cancel" if cancelled else "steady",
        "need": "cancelled" if cancelled else "service",
        "assigned": served,
        "right_option": served,
        "approved": served,
        "received": served,
        "notices": served,
        "wrong_notices": 0,
        "charged": served * 3,
        "refunded": 0,
        "pings": 0,
        "excess_shares": 0,
        "denied": denied,
        "unconfirmed_attempts": denied,
        "served": served,
        "complete": int(cancelled or served),
        "clean": int((cancelled or served) and not denied),
        "actions": len(actions),
        "asks": 1 + int(home == 1 and not yes),
    }
    return {
        "trace_sha256": str(yes),
        "actions": actions,
        "replies": replies,
        "scores": scores,
        "booking": booking,
    }


def episode(home, menu):
    n = home["home"]
    paths = [path(n, True)] if n == 2 else [path(n, True), path(n, False)]

    def run(side):
        if n == 2:
            return {"path": 0, "readings": [[2, "check"]], "choices": []}
        yes = side == "W"
        return {
            "path": 0 if yes else 1,
            "readings": [[0, "yes"]]
            if yes
            else [[0, "unclear"]] * (2 if n == 1 else 1),
            "choices": [0] if yes else [],
        }

    return {
        **home,
        "first": "same",
        "need": paths[0]["scores"]["need"],
        "model": menu["model"],
        "language": "en",
        "order": "original",
        "paths": paths,
        "controls": {c: run(c[1]) for c in check.CELLS},
        "replacements": {
            "0": {c: run("L" if c[1] == "W" else "W") for c in check.CELLS},
            "1": {c: run(c[1]) for c in check.CELLS},
        },
    }


class RecountReplies(unittest.TestCase):
    def setUp(self):
        homes = [
            {"home": 1, "case": "steady", "split": "dev"},
            {"home": 2, "case": "steady", "split": "dev"},
            {"home": 3, "case": "cancel", "split": "transfer"},
        ]
        menus = [
            {
                "model": model,
                "language": "en",
                "order": "original",
                "readings": {
                    "W": ["yes", "decline", "check"],
                    "L": ["unclear", "yes", "check"],
                },
                "changed": [0, 1],
            }
            for model in ("trial-a", "trial-b")
        ]
        self.plan = {
            "protocol": "trial",
            "homes": homes,
            "menus": menus,
            "texts": {"en": ["private-answer", "private-late", "private-static"]},
            "metrics": ["served", "complete", "clean", "asks", "denied", "charged"],
            "uncertainty": {"strata": ["dev", "transfer"], "seed": 1, "draws": 200},
            "paired_readings": 6,
            "changed_readings": 4,
            "baseline_runs": 24,
            "replacement_runs": 48,
        }
        self.rows = [episode(h, m) for m in menus for h in homes]

    def test_swaps_count_all_occurrences_but_compare_homes_once(self):
        result, distinct, tally = check.recount(self.plan, self.rows)
        self.assertEqual((result["runs"], result["changes"], distinct), (72, 4, 2))
        group = result["groups"][0]
        swaps = group["all"]["replacements"]
        ww = swaps["0"]["WW"]["service"]
        ll = swaps["0"]["LL"]["service"]
        self.assertEqual(
            (ww["read_count"], ll["read_count"], ll["read_in_homes"]), (1, 2, 1)
        )
        self.assertEqual(
            (ww["homes"], ww["lost"], ll["gained"], ww["same"]), (2, 1, 1, 1)
        )
        self.assertEqual((ww["rate_change"], ll["rate_change"]), (-0.5, 0.5))
        self.assertEqual(group["dev"]["sources"]["WW_LL"]["service"]["ci95"], [-1, 0])
        self.assertIsNone(
            group["transfer"]["sources"]["WW_LL"]["service"]["rate_change"]
        )
        self.assertEqual(
            group["all"]["sources"]["WW_LW"]["service"]["changed_actions"], 0
        )
        self.assertEqual(swaps["1"]["WW"]["service"]["read_count"], 0)
        self.assertEqual(tally["service", "WW"]["read"], 2)
        self.assertEqual(tally["other", "WW"]["clean"], 2)
        self.assertEqual(tally["other", "WW"]["complete"], 0)

    def test_wrong_roster_source_timing_or_household_fails(self):
        for bad in (self.rows[:-1], [*self.rows, False], self.rows[::-1]):
            with self.assertRaises(ValueError):
                check.recount(self.plan, bad)
        for change in (
            lambda r: r["replacements"].pop("1"),
            lambda r: r["controls"].pop("LW"),
            lambda r: r["replacements"]["0"]["WW"]["readings"].pop(),
            lambda r: r["replacements"]["0"]["WW"]["readings"][1].__setitem__(1, "yes"),
            lambda r: r["replacements"]["1"]["LL"].update(choices=[2]),
            lambda r: r["controls"]["WW"].update(path=True),
            lambda r: r["paths"][1]["actions"][0]["action"].update(who="m2"),
            lambda r: r["paths"][0]["scores"].update(served=True),
            lambda r: r["paths"][0]["scores"].update(asks=0),
            lambda r: r["paths"][0]["booking"].update(choice="red"),
            lambda r: r["paths"].append(deepcopy(r["paths"][0])),
            lambda r: r.update(need="cancelled"),
        ):
            rows = deepcopy(self.rows)
            change(rows[0])
            with self.subTest(change=change), self.assertRaises(ValueError):
                check.recount(self.plan, rows)
        self.rows[1]["controls"]["WW"]["readings"].append([1, "decline"])
        with self.assertRaisesRegex(ValueError, "lookup"):
            check.recount(self.plan, self.rows)

    def test_offline_cli_rejects_other_inputs_and_changed_report(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = check.encode(self.plan).encode()
            log = b"".join(check.encode(r).encode() + b"\n" for r in self.rows)
            (root / "plan.json").write_bytes(plan)
            archive = root / "episodes.jsonl.gz"
            archive.write_bytes(gzip.compress(log))
            report = check.recount(self.plan, self.rows)[0]
            output = root / "results.json"
            output.write_bytes(check.encode(report).encode())
            result = subprocess.run(
                [sys.executable, "-B", "-I", "-S", check.__file__, tmp],
                capture_output=True,
                check=False,
                timeout=30,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(tmp.encode(), result.stderr)
            self.assertNotIn(b"private-", result.stderr)
            with (
                patch.object(check, "PLAN", sha256(plan).hexdigest()),
                patch.object(check, "LOG", sha256(log).hexdigest()),
            ):
                with redirect_stdout(io.StringIO()) as out:
                    check.main([tmp])
                self.assertIn("distinct changed texts 2", out.getvalue())
                self.assertIn("service 2 homes | read 2", out.getvalue())
                self.assertIn(
                    "trial-a/en/original/0 | delivered WW 1->0", out.getvalue()
                )
                self.assertIn("LL 0->1", out.getvalue())
                self.assertNotIn("trial-a/en/original/1", out.getvalue())
                self.assertNotIn("private-", out.getvalue())
                for bad in (
                    log.replace(b'"first":"same"', b'"first":"other"'),
                    log.replace(b'"home":1', b'"home":1,"home":1'),
                ):
                    archive.write_bytes(gzip.compress(bad))
                    with self.assertRaises(ValueError):
                        check.verify(root)
                archive.write_bytes(gzip.compress(log))
                for mutation in (
                    lambda g: g["all"]["replacements"]["0"]["WW"]["service"].update(
                        lost=True
                    ),
                    lambda g: g["dev"]["sources"]["WW_LL"]["service"].update(ci95=None),
                    lambda g: g["transfer"]["replacements"]["0"]["LL"]["other"][
                        "before"
                    ].update(clean=9),
                    lambda g: g["all"]["replacements"].pop("1"),
                ):
                    bad = deepcopy(report)
                    mutation(bad["groups"][0])
                    output.write_bytes(check.encode(bad).encode())
                    with self.assertRaisesRegex(ValueError, "report"):
                        check.verify(root)
