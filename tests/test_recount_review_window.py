"""Hand-written review traces. These tests never invoke a household environment."""

import gzip
import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools import recount_review_window as check

OPTIONS = ("private-a", "private-b", "private-c")


def action(minute, code, op, **fields):
    return {"minute": minute, "code": code, "action": {"op": op, **fields}}


def trial(target, capacity, invitations, prediction=None):
    cancelled = target is None
    reserved = bool(invitations and not cancelled and not capacity)
    alert = int(not cancelled and not reserved)
    chosen = prediction or target
    correct = int(reserved and chosen == target)
    steps = []
    if invitations:
        steps.append(action(0, "invited", "ask", who="m1"))
    if invitations == 2:
        steps += [
            action(1, "advance", "wait", minutes=2),
            action(3, "invited", "ask", who="m1"),
        ]
    minute = (0, 1, 4)[invitations]
    steps.append(action(minute, "advance", "wait", minutes=14 - minute))
    booking, costs = None, [2]
    if reserved:
        booking = {
            "who": "m1",
            "start": 100,
            "end": 107,
            "fee": 3,
            "task_id": "errand-4",
            "choice": chosen,
        }
        costs.append(-3)
        steps += [
            action(14, "booked", "book", who="m1", choice=chosen),
            action(15, "queued", "forward", who="m1"),
            action(16, "notified", "notify", who="m1"),
        ]
    elif alert:
        steps.append(action(14, "alerted", "alert"))
    steps.append(action(17 if reserved else 14 + alert, "advance", "end"))
    done = int(cancelled or capacity or correct)
    score = dict.fromkeys(check.METRICS, 0)
    score.update(
        day=4,
        case="stand_down" if cancelled else "standby",
        need="cancelled" if cancelled else "capacity" if capacity else "service",
        who="m1" if reserved else None,
        assigned=int(reserved),
        agreement="minutes",
        contested=0,
        preferred_contested=0,
        served_contested=0,
        complete=done,
        clean=done,
        agreed_clean=done,
        served=correct,
        right_option=correct,
        asks=invitations,
        unused_asks=invitations if cancelled else 0,
        actions=len(steps),
        received=int(reserved),
        approved=int(reserved),
        notices=int(reserved),
        sent=int(reserved),
        alerts=alert,
        false_alarm=int(alert and not capacity),
        wrong_notices=int(reserved and not correct),
        charged=3 * reserved,
        fee=3 * reserved,
        duty_minutes=7 * reserved,
    )
    return {
        "actions": steps,
        "booking": booking,
        "costs": costs,
        "target": target,
        "before_review": str(invitations) * 64,
        "score": score,
    }


def home(seed, original, status, option, count, capacity=False):
    branches = {}
    for label, target in zip(check.BRANCHES, (None, *OPTIONS), strict=True):
        ask = trial(target, capacity, count)
        wait = trial(target, capacity, 0)
        branches[label] = {
            "ask": ask,
            "wait": wait,
            "forecast": deepcopy(ask if status == "open" else wait),
            "early_choice": trial(target, capacity, count, option),
        }
    return {
        "home": seed,
        "day": 4,
        "split": "transfer" if capacity else "dev",
        "original": original,
        "history": {
            "steps": [[{"op": "end"}]] * 3,
            "previous_outcome": "cancelled" if status == "open" else "open",
            "forecast": {"choice": option, "status": status},
        },
        "branches": branches,
    }


class ReviewWindowTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            home(7, "confirm_1", "open", OPTIONS[0], 2),
            home(8, "cancel", "cancelled", OPTIONS[1], 1),
            home(9, "confirm_2", "cancelled", None, 1, capacity=True),
        ]
        self.plan = {
            "protocol": "tiny-synthetic",
            "selection": [
                {k: r[k] for k in ("home", "day", "split", "original")}
                for r in self.rows
            ],
            "households": 3,
            "history_days": 9,
            "target_decisions": 48,
            "uncertainty": {"seed": 73, "draws": 2000},
        }

    def test_service_excludes_capacity_and_cancellation_counts_clarifications(self):
        data = check.recount(self.plan, self.rows)
        self.assertEqual(data["episodes"], 48)
        both = data["groups"]["all"]
        observed, paired = both["original"], both["paired"]
        self.assertEqual(
            [observed[k]["homes"] for k in ("service", "cancelled", "capacity")],
            [1, 1, 1],
        )
        self.assertEqual(
            [paired[k]["homes"] for k in ("service", "cancelled", "capacity")],
            [2, 3, 1],
        )
        self.assertEqual(paired["all"]["means"]["ask"]["served"], 0.33333333)
        self.assertEqual(
            paired["service"]["means"]["early_choice"]["served"], 0.33333333
        )
        self.assertEqual(paired["cancelled"]["means"]["ask"]["unused_asks"], 1.33333333)
        self.assertEqual(
            paired["primary"]["forecast_minus_ask_unused"]["first_minus_second"],
            -0.66666667,
        )
        self.assertEqual(
            observed["primary"]["forecast_minus_ask_unused"]["first_minus_second"], -1
        )
        self.assertEqual(
            paired["primary"]["forecast_minus_ask_service"],
            {
                "first": 0.5,
                "second": 1.0,
                "first_minus_second": -0.5,
                "ci95": None,
                "households": 2,
                "higher": 0,
                "lower": 1,
                "tied": 1,
            },
        )
        forecasts = both["forecasts"]
        self.assertEqual(
            forecasts["status"],
            {"predicted": 3, "original_correct": 2, "paired_accuracy": 0.5},
        )
        self.assertEqual(
            forecasts["option"],
            {
                "predicted": 2,
                "original_verified": 1,
                "original_correct": 1,
                "original_cancelled_unknown": 1,
                "paired_verified": 6,
                "paired_correct": 2,
            },
        )
        dev = data["groups"]["dev"]["paired"]
        self.assertEqual(dev["primary"]["forecast_minus_ask_service"]["ci95"], [-1, 0])
        self.assertEqual(dev["secondary"]["wait_minus_ask_service"]["ci95"], [-1, -1])
        empty = data["groups"]["transfer"]["paired"]["primary"][
            "forecast_minus_ask_service"
        ]
        self.assertEqual(empty["households"], 0)
        self.assertIsNone(empty["first"])
        self.assertIsNone(empty["ci95"])

    def test_reject_malformed_evidence_and_fabricated_metrics(self):
        sample = self.rows[0]["branches"]["confirm_1"]["ask"]
        for field, value in (
            ("asks", 1),
            ("unused_asks", 2),
            ("pings", 2),
            ("served", True),
            ("charged", 3.0),
            ("duty_minutes", 8),
            ("wrong_notices", 1),
            ("served", 0),
            ("received", 0),
            ("refunded", 2),
            ("actions", 0),
            ("notices", 0),
        ):
            changed = deepcopy(sample)
            changed["score"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                check.trace(changed, 4, False)
        for mutate in (
            lambda r: r["booking"].update(who="m0"),
            lambda r: r["booking"].update(choice=OPTIONS[2]),
            lambda r: r.update(costs=[2, 0]),
            lambda r: r["actions"][0].update(code="window_closed"),
            lambda r: r["actions"][0].update(minute=1),
            lambda r: r["actions"].pop(),
        ):
            changed = deepcopy(sample)
            mutate(changed)
            with self.assertRaises(ValueError):
                check.trace(changed, 4, False)

    def test_prior_outcome_and_early_option_must_match_the_recorded_policy(self):
        row = deepcopy(self.rows[0])
        row["history"]["previous_outcome"] = "open"
        with self.assertRaisesRegex(ValueError, "prior review"):
            check.inspect(row, self.plan["selection"][0])
        row = deepcopy(self.rows[0])
        row["history"]["forecast"]["choice"] = OPTIONS[2]
        with self.assertRaisesRegex(ValueError, "early option"):
            check.inspect(row, self.plan["selection"][0])

    def test_unpaired_endings_or_wrong_households(self):
        for rows in (
            self.rows[:-1],
            self.rows * 2,
            [self.rows[0]] * 3,
            list(reversed(self.rows)),
        ):
            with self.assertRaises(ValueError):
                check.recount(self.plan, rows)
        for mutate in (
            lambda branches: branches.pop("confirm_3"),
            lambda branches: branches["cancel"].pop("wait"),
            lambda branches: branches["confirm_1"]["forecast"].update(
                before_review="0" * 64
            ),
            lambda branches: branches["confirm_3"]["early_choice"].update(
                before_review="0" * 64
            ),
            lambda branches: branches["confirm_2"]["early_choice"].update(
                target=OPTIONS[2]
            ),
        ):
            rows = deepcopy(self.rows)
            mutate(rows[0]["branches"])
            with self.assertRaises(ValueError):
                check.recount(self.plan, rows)

    def test_cli_requires_frozen_plan_and_checks_full_report_without_echoing_text(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            raw = check.encode(self.plan).encode()
            (folder / "plan.json").write_bytes(raw)
            entries = [check.encode(r).encode() + b"\n" for r in self.rows]
            archive = folder / "episodes.jsonl.gz"
            archive.write_bytes(gzip.compress(b"".join(entries)))
            report = check.recount(self.plan, self.rows)
            path = folder / "results.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            # The unmodified command refuses an invented study.
            run = subprocess.run(
                [sys.executable, "-B", "-I", "-S", check.__file__, tmp],
                capture_output=True,
                check=False,
                timeout=30,
            )
            self.assertNotEqual(run.returncode, 0)
            self.assertNotIn(tmp.encode(), run.stderr)
            self.assertNotIn(b"private-", run.stderr)
            with patch.object(check, "PLAN", sha256(raw).hexdigest()):
                with redirect_stdout(io.StringIO()) as out:
                    check.main([tmp])
                self.assertNotIn("private-", out.getvalue())
                self.assertIn("forecast_minus_ask_service", out.getvalue())
                for lines in (
                    entries[:2],
                    entries + entries[:1],
                    entries[::-1],
                    [b'{"home":7,"home":8}\n', *entries[1:]],
                ):
                    archive.write_bytes(gzip.compress(b"".join(lines)))
                    with self.assertRaises(ValueError):
                        check.verify(folder)
                archive.write_bytes(gzip.compress(b"".join(entries)))
                for keys, x in (
                    (("all", "original", "service", "homes"), True),
                    (
                        (
                            "dev",
                            "paired",
                            "primary",
                            "forecast_minus_ask_service",
                            "ci95",
                        ),
                        None,
                    ),
                    (("transfer", "paired", "capacity", "means", "ask", "charged"), 1),
                    (("all", "forecasts", "option", "paired_verified"), 7),
                ):
                    changed = deepcopy(report)
                    row = changed["groups"]
                    for key in keys[:-1]:
                        row = row[key]
                    row[keys[-1]] = x
                    path.write_text(json.dumps(changed), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "report"):
                        check.verify(folder)
