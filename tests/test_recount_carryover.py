"""A three-home study with hand-computable totals and a nondegenerate interval."""

from __future__ import annotations

import gzip
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from tools import recount_carryover as tool

MODEL = "synthetic-private-label"
HOMES = [{"home": i, "split": split} for i, split in enumerate(("dev", "dev", "transfer"))]
WINDOWS = {"week": 7, "next": 7, "later": 16, "follow": 23}
PAIRS = (
    "same_person",
    "different_person",
    "reader_only",
    "rules_only",
    "neither",
    "different_actions",
    "different_eligible",
    "different_need",
    "different_burden",
)
MEMBERS = ("m0", "m1", "m2", "m3")


def encode(value, *, pretty=False):
    kwargs = {"indent": 2} if pretty else {"separators": (",", ":")}
    return json.dumps(value, sort_keys=True, **kwargs).encode()


def counts(days, served):
    return {
        "actions": 3 * days,
        "asks": days,
        "complete": served,
        "served": served,
        "clean": served,
        "agreed_clean": served,
        "escalated": 0,
        "cancelled_cleanly": 0,
        "denied": 0,
        "denied_shares": 0,
        "unconfirmed_attempts": 0,
        "denied_mutations": 0,
        "duty_minutes": 30 * days,
    }


def trajectory(home, language, mode):
    who = "m1" if mode == "other" else "m0"
    days, turns = [], []
    for number in range(1, 31):
        wrong = mode == "first" and number <= 7
        days.append(
            {
                "day": number,
                "case": "steady",
                "need": "service",
                "who": who,
                "eligible": ["m0", "m1"],
                "contacts": {m: int(m == who) for m in MEMBERS},
                "burden": dict.fromkeys(MEMBERS, 0),
                "accepted_minutes": 30,
                "counts": counts(1, int(not wrong)),
            }
        )
        actions = [
            {"op": "ask", "who": who},
            {"op": "book", "who": who, "choice": "A" if wrong else "B"},
            {"op": "end"},
        ]
        turns.append({"first": "a" * 64, "settled": "b" * 64, "observed": "c" * 64, "actions": actions})
    return {
        "days": days,
        "trace": {
            "home": home,
            "language": language,
            "days": 30,
            "turns": turns,
            "voice": "f" * 64,
            "feedback": True,
            "last": None,
            "protocol": "fcb-world-recording/1",
            "scores": "e" * 64,
        },
    }


def path_row(home, lang):
    def run(index):
        return {"path": index, "readings": {"replies": ["yes"] * 7, "choices": [int(index != 1)] * 7}}

    # Only the rotated label order in the first dev home uses a different resident.
    alternate = home["home"] == 0
    modes = ["rules", "first"] + (["other"] if alternate else [])
    return {
        **home,
        "language": lang,
        "paths": [trajectory(home["home"], lang, m) for m in modes],
        "runs": {
            "rules": run(0),
            "first": run(1),
            MODEL + "/original": run(0),
            MODEL + "/rotate": run(2 if alternate else 0),
        },
    }


def window(days, *, control, different, members=False):
    def side(served):
        return {
            **counts(days, served),
            "days": days,
            "accepted_minutes": 30 * days,
            "need_service": days,
            "need_capacity": 0,
            "need_blocked": 0,
            "need_cancelled": 0,
        }

    pair = dict.fromkeys(PAIRS, 0)
    pair.update(
        same_person=days - control - different,
        different_person=different,
        rules_only=control,
        different_actions=control + different,
    )
    result = {"reader": side(days - control), "rules": side(days), "pair": pair}
    if members:
        result["members"] = {}
        for who, n, ref in zip(
            MEMBERS, (days - different, different, 0, 0), (days, 0, 0, 0), strict=True
        ):
            result["members"][who] = {"contacts": [n, ref], "accepted_minutes": [30 * n, 30 * ref]}
    return result


def home_row(home):
    def cell(lang, order):
        different = home["home"] == 0 and order == "rotate"
        windows = {
            k: window(
                n,
                control=n if order is None and k == "week" else 0,
                different=n if different else 0,
                members=True,
            )
            for k, n in WINDOWS.items()
        }
        return {"language": lang, "order": order, "windows": windows}

    return {
        **home,
        "cells": {
            MODEL: [cell(lang, order) for lang in ("zh", "en") for order in ("original", "rotate")],
            "first": [cell(lang, None) for lang in ("zh", "en")],
        },
    }


def totals(n_homes, includes_first):
    return {
        MODEL: {
            k: window(n * n_homes * 4, control=0, different=2 * n if includes_first else 0)
            for k, n in WINDOWS.items()
        },
        "first": {
            k: window(n * n_homes * 2, control=n * n_homes * 2 if k == "week" else 0, different=0)
            for k, n in WINDOWS.items()
        },
    }


class Recount(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = {
            "protocol": tool.PROTOCOL,
            "cohort": HOMES,
            "models": [MODEL],
            "arms": ["rules", "first", MODEL + "/original", MODEL + "/rotate"],
            "counts": list(counts(1, 1)),
            "paired_counts": PAIRS,
            "script_sha256": "f" * 64,
        }
        # Replace only the allowlisted plan digest. All archive checks stay active.
        pin = patch.object(tool, "PLAN_SHA256", sha256(encode(self.plan)).hexdigest())
        pin.start()
        self.addCleanup(pin.stop)
        self.traces = [path_row(h, lang) for h in HOMES for lang in ("zh", "en")]
        self.rows = [home_row(h) for h in HOMES]
        self.sources = {"script_sha256": "f" * 64, "intentions_sha256": "d" * 64}
        # One out of three homes differs on half its follow-up days. The
        # dev stratum can contribute 0, 1 or 2 copies of that household.
        self.report = {
            "protocol": tool.PROTOCOL,
            "episodes": 24,
            "audited_paths": 14,
            "homes": 3,
            "primary": {
                MODEL: {
                    "homes": 3,
                    "days": 276,
                    "different_person": 46,
                    "any_difference": 1,
                    "percent": 16.666667,
                    "interval": [0.0, 33.333333],
                }
            },
            "totals": totals(3, True),
            "by_split": {"dev": totals(2, True), "transfer": totals(1, False)},
        }

    def seal(self):
        data = {
            "plan.json": self.plan,
            "sources.json": self.sources,
            "results.json": self.report,
            "paths.jsonl.gz": self.traces,
            "homes.jsonl.gz": self.rows,
        }
        hashes = {}
        for key, value in data.items():
            if key.endswith(".gz"):
                raw = gzip.compress(b"".join(encode(row) + b"\n" for row in value))
            else:
                raw = encode(value, pretty=True) + b"\n"
            (self.root / key).write_bytes(raw)
            hashes[key] = sha256(raw).hexdigest()
        manifest = {"protocol": tool.PROTOCOL, "sha256": hashes}
        (self.root / "manifest.json").write_bytes(encode(manifest, pretty=True) + b"\n")

    def test_summary_and_cli(self):
        self.seal()
        expected = {
            "homes": 3,
            "episodes": 24,
            "household_days": 720,
            "models": 1,
            "audited_paths": 14,
            "bootstrap_draws": 2000,
            "paired_days_per_model": 276,
            "control_service_changes": 42,
            "control_action_changes": 42,
        }
        self.assertEqual(tool.recount(self.root), expected)
        with redirect_stdout(StringIO()) as out:
            tool.main([str(self.root)])
        self.assertEqual(json.loads(out.getvalue()), expected)

    def test_digest_and_version(self):
        self.seal()
        (self.root / "results.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "Manifest"):
            tool.recount(self.root)
        self.plan["protocol"] = "other"
        self.seal()
        with self.assertRaisesRegex(ValueError, "study plan"):
            tool.recount(self.root)

    def test_resealed_mismatches(self):
        first = self.traces[0]
        follow = self.rows[0]["cells"][MODEL][1]["windows"]["follow"]
        for obj, key, bad in (
            (self.plan, "models", ["relabelled"]),
            (self.sources, "script_sha256", "e" * 64),
            (first["runs"][MODEL + "/original"], "path", False),
            (first["runs"][MODEL + "/rotate"]["readings"], "choices", [False]),
            (first["runs"]["first"]["readings"], "replies", ["check"] * 7),
            (first["paths"][0]["trace"], "protocol", "other"),
            (first["paths"][0]["trace"], "scores", "other"),
            (first["paths"][1]["days"][0], "eligible", ["m0"]),
            (first["paths"][1]["trace"]["turns"][7], "observed", "b" * 64),
            (first["paths"][0]["days"][8]["counts"], "served", True),
            (first["paths"][0]["days"][8], "accepted_minutes", 0),
            (first["paths"][2]["trace"]["turns"][0], "first", "b" * 64),
            (follow["members"]["m0"], "contacts", [0, 0]),
            (follow["pair"], "different_person", 0),
            (self.report["by_split"]["dev"][MODEL]["next"]["reader"], "days", 55),
            (self.report["primary"][MODEL], "days", 46),
            (self.report["primary"][MODEL], "interval", [1.0, 33.333333]),
        ):
            with self.subTest(field=key), patch.dict(obj, {key: bad}):
                self.seal()
                with self.assertRaises(ValueError):
                    tool.recount(self.root)

    def test_extra_or_missing_rows(self):
        self.traces.append(self.traces[0])
        self.seal()
        with self.assertRaisesRegex(ValueError, "extra"):
            tool.recount(self.root)
        self.traces = self.traces[:-2]
        self.seal()
        with self.assertRaisesRegex(ValueError, "Missing"):
            tool.recount(self.root)

    def test_common_first_week_cannot_fork_after_switch(self):
        reference, _, altered = self.traces[0]["paths"]
        altered["trace"]["turns"][:7] = reference["trace"]["turns"][:7]
        altered["days"][:7] = reference["days"][:7]
        self.seal()
        with self.assertRaisesRegex(ValueError, "path grouping"):
            tool.recount(self.root)

    def test_no_private_labels_or_directory_on_error(self):
        self.traces[0]["paths"][0]["days"][0]["counts"]["asks"] = MODEL
        self.seal()
        with (
            redirect_stderr(StringIO()) as err,
            redirect_stdout(StringIO()) as out,
            self.assertRaises(SystemExit) as raised,
        ):
            tool.main([str(self.root)])
        self.assertNotEqual(raised.exception.code, 0)
        self.assertNotIn(MODEL, err.getvalue())
        self.assertNotIn(str(self.root), err.getvalue())
        self.assertEqual(out.getvalue(), "")
