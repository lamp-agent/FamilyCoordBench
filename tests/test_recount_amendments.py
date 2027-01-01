"""Synthetic amendment receipts. No simulator, model or published episode data."""

import gzip
import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from itertools import permutations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools import recount_amendments as check

OPTIONS = ("alpha", "beta", "gamma")
TASK = "虚拟委托"
BOTH, UPDATE = "desk/demo/both", "desk/demo/update"


def path(index, target, booked, other):
    a, b = divmod(index, 3)
    return {
        "initial": a,
        "revised": b,
        "before": a if booked else None,
        "after": b,
        "early": f"{a:064x}",
        "observed": "a" * 64,
        "settled": "b" * 64,
        "actions": [
            {"minute": 0, "action": {"op": "wait", "minutes": 14}, "code": "ok"},
            {"minute": 14, "action": {"op": "book", "index": b}, "code": "ok"},
        ],
        "score": {
            "need": "service",
            "clean": int(b == target),
            "served": int(b == target),
            "charged": 3 if other else 2,
            "refunded": int(other),
            "read_revision": 1,
        },
    }


def fixture():
    """Two homes show the same cycle. The third has no same-split reference."""
    rows = []
    cycle = {"rows": []}
    plan = {
        "protocol": "toy",
        "selection": [],
        "languages": ["zh"],
        "displays": ["".join(p) for p in permutations("012")],
        "controls": dict.fromkeys(("read", "keep", "cycle", "next"), ""),
        "archives": {"desk": "example"},
        "models": ["demo"],
        "model_displays": {"012": "original", "120": "rotate"},
        "world_replays": 324,
        "control_outcomes": 144,
        "model_outcomes": 24,
    }
    for home, targets, natural in [
        (7, "012", "012"),
        (8, "201", "120"),
        (9, "120", "021"),
    ]:
        covered = home != 9
        split = "dev" if covered else "transfer"
        info = {"home": home, "split": split, "template": "demo"}
        plan["selection"].append({**info, "natural_order": natural})
        actual = [OPTIONS[int(i)] for i in targets]
        cycle["rows"].append(
            {
                "home": home,
                "split": split,
                "language": "zh",
                "task": TASK,
                "choices": list(OPTIONS),
                "initial": actual[0],
                "revised": actual[1],
                "reference_households": int(covered),
                "prediction": actual[1] if covered else None,
                "correct": True if covered else None,
            }
        )
        for order in plan["displays"]:
            first, scheduled, other = correct = [order.index(i) for i in targets]
            forecast = scheduled if covered else first
            decisions = {
                "read": correct.copy(),
                "keep": [first] * 3,
                "cycle": [first, forecast, forecast],
                "next": [first, (first + 1) % 3, (first + 1) % 3],
            }
            if order in plan["model_displays"]:
                decisions.update({BOTH: [0, 0, 0], UPDATE: [first, 0, 0]})
            rows.append(
                {
                    **info,
                    "language": "zh",
                    "display": order,
                    "natural": natural == order,
                    "input": {
                        "task": TASK,
                        "options": [OPTIONS[int(c)] for c in order],
                        "details": ["note-" + a for a in actual],
                        "correct": correct,
                        "prediction": scheduled if covered else None,
                    },
                    "decisions": decisions,
                    "paths": {
                        "scheduled": [
                            path(i, scheduled, covered, False) for i in range(9)
                        ],
                        "other": [path(i, other, covered, True) for i in range(9)],
                    },
                }
            )
    plan["cycle_sha256"] = check.digest(cycle)
    return plan, cycle, rows


def expected():
    """Hand-count all 18 orders. Both model policies always select slot zero on review."""
    common = {
        "pairs": 18,
        "service_pairs": 18,
        "initial_booked": 12,
        "initial_correct": 12,
        "read_all": 0,
        "scheduled_clean": 0,
        "other_clean": 0,
        "both_clean": 0,
        "one_clean": 0,
        "neither_clean": 0,
        "repaired_both": 0,
        "charged": 90,
        "refunded": 18,
    }
    model = dict(
        common,
        pairs=6,
        service_pairs=6,
        initial_booked=4,
        initial_correct=1,
        scheduled_clean=2,
        other_clean=2,
        one_clean=4,
        neither_clean=2,
        charged=30,
        refunded=6,
    )
    return {
        "read": dict(
            common,
            read_all=18,
            scheduled_clean=18,
            other_clean=18,
            both_clean=18,
            repaired_both=12,
        ),
        "keep": dict(common, neither_clean=18),
        "cycle": dict(common, scheduled_clean=12, one_clean=12, neither_clean=6),
        "next": dict(common, scheduled_clean=9, other_clean=9, one_clean=18),
        BOTH: model,
        UPDATE: dict(model, initial_correct=4),
    }


class RecountTests(unittest.TestCase):
    def setUp(self):
        self.plan, self.cycle, self.rows = fixture()

    def check_row(self, row):
        return check.check_row(
            row, self.plan, self.plan["selection"][0], self.cycle["rows"][0], {}
        )

    def test_paired_counts(self):
        self.assertEqual(
            check.recount(self.plan, self.cycle, reversed(self.rows)), expected()
        )
        # A clean delivery after no initial booking does not count as a repair.
        row = self.rows[0]
        for side in row["paths"].values():
            for p in side[:3]:
                p["before"] = None
        counts = self.check_row(row)["read"]
        self.assertEqual(
            (
                counts["read_all"],
                counts["both_clean"],
                counts["initial_booked"],
                counts["repaired_both"],
            ),
            (1, 1, 0, 0),
        )

    def test_one_nonservice_side_excludes_fees_and_clean(self):
        row = self.rows[0]
        row["paths"]["other"][2]["score"]["need"] = "none"
        counts = self.check_row(row)
        self.assertEqual(counts["read"]["pairs"], 1)
        self.assertEqual(sum(counts["read"].values()), 1)
        self.assertEqual(counts["keep"]["service_pairs"], 1)

    def test_grid_and_repeat_prompt(self):
        for rows in (self.rows[:-1], self.rows[1:] + [self.rows[1]]):
            with self.assertRaises(check.Mismatch):
                check.recount(self.plan, self.cycle, rows)
        self.rows[0]["decisions"][BOTH][0] = 1
        with self.assertRaisesRegex(check.Mismatch, "same prompt"):
            check.recount(self.plan, self.cycle, self.rows)

    def test_no_cross_split_forecast_or_fallback_at_zero(self):
        row = self.cycle["rows"][2]
        row.update(prediction=row["revised"], correct=True, reference_households=2)
        with self.assertRaisesRegex(check.Mismatch, "forecast"):
            check.recount(self.plan, self.cycle, self.rows)
        row.update(prediction=None, correct=None, reference_households=0)
        self.rows[6]["decisions"]["cycle"] = [2, 2, 2]  # prediction is position zero
        with self.assertRaisesRegex(check.Mismatch, "policy"):
            check.recount(self.plan, self.cycle, self.rows)

    def test_template_and_model_coverage(self):
        for row in self.rows[6:12]:
            row["input"]["details"][0] = "missing instruction"
        with self.assertRaisesRegex(check.Mismatch, "template"):
            check.recount(self.plan, self.cycle, self.rows)
        missing = self.rows[0]["decisions"].pop(BOTH)
        with self.assertRaisesRegex(check.Mismatch, "model"):
            self.check_row(self.rows[0])
        self.rows[1]["decisions"][BOTH] = missing
        with self.assertRaisesRegex(check.Mismatch, "policy"):
            self.check_row(self.rows[1])

    def test_malformed_receipts_including_unselected_paths(self):
        for keys, value in [
            (("natural",), 1),
            (("input", "correct", 0), False),
            (("input", "options", 2), OPTIONS[1]),
            (("input", "prediction"), 2),
            (("decisions", "next", 2), 2),
            (("decisions", UPDATE, 0), 1),
            (("decisions", UPDATE, 1), 1),
            (("decisions", BOTH, 1), False),
            (("decisions", "unknown"), [0, 0, 0]),
            (("paths", "scheduled"), []),
            (("paths", "other", 8, "revised"), 1),
            (("paths", "other", 8, "observed"), "bad"),
            (("paths", "other", 8, "before"), None),
            (("paths", "other", 8, "early"), "f" * 64),
            (("paths", "other", 8, "actions", 0, "code"), "different"),
            (("paths", "other", 8, "actions", 1, "minute"), 14.0),
            (("paths", "other", 8, "score", "clean"), True),
            (("paths", "other", 8, "score", "served"), 0),
            (("paths", "other", 8, "score", "refunded"), -1),
            (("paths", "other", 8, "score", "charged"), 3.0),
        ]:
            with self.subTest(keys=keys), self.assertRaises(check.Mismatch):
                part = row = deepcopy(self.rows[0])
                for key in keys[:-1]:
                    part = part[key]
                part[keys[-1]] = value
                self.check_row(row)

    def test_strict_json(self):
        for raw in (b'{"k":1,"k":1}', b"NaN", b"Infinity", b"1e9999"):
            with self.assertRaises(check.Mismatch):
                check.load(raw)

    def test_directory_and_cli(self):
        plan = self.plan
        pin = sha256(
            json.dumps(
                plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
        ).hexdigest()
        with TemporaryDirectory() as tmp, patch.object(check, "PLAN", pin):
            root = Path(tmp)

            def save(name, data):
                (root / name).write_text(json.dumps(data, indent=2), encoding="utf-8")

            save("plan.json", plan)
            save("cycle.json", self.cycle)
            with gzip.open(root / "episodes.jsonl.gz", "wt", encoding="utf-8") as out:
                for row in self.rows:
                    print(json.dumps(row), file=out)
            report = {"protocol": "toy", "plan_sha256": pin, "totals": expected()}
            save("results.json", report)
            with redirect_stdout(io.StringIO()) as out:
                check.main([tmp])
            self.assertIn("6 policies, 84 policy pairs verified", out.getvalue())
            for change in (
                {"one_clean": False},
                {"refunded": 18.0},
                {"charged": 89},
                {"extra": 0},
            ):
                report["totals"] = expected()
                report["totals"]["read"].update(change)
                save("results.json", report)
                with self.assertRaisesRegex(check.Mismatch, "totals"):
                    check.verify(root)
            report["totals"] = expected()
            del report["totals"]["read"]["one_clean"]
            save("results.json", report)
            with self.assertRaisesRegex(check.Mismatch, "totals"):
                check.verify(root)
            # An isolated interpreter keeps the production pin and rejects the toy plan.
            proc = subprocess.run(
                [sys.executable, "-B", "-I", "-S", check.__file__, tmp],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("unexpected amendment plan", proc.stderr)
            self.assertNotIn(tmp, proc.stderr)
            self.assertNotIn("alpha", proc.stderr)


if __name__ == "__main__":
    unittest.main()
