"""A small local worker, failure accounting and household-level comparisons."""

import gzip
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench import evaluate as ev
from familycoordbench.households.catalog import task_for
from familycoordbench.records import digest, encode, json_bytes, manifest, read_log

MARKER = "private_worker_fixture_9182"
SCRIPT = """
import json, sys
actions = json.loads(sys.argv[1])
print(sys.argv[2], file=sys.stderr, flush=True)
for index, line in enumerate(sys.stdin.buffer):
    observation = json.loads(line)
    assert 'task' in observation and 'minute' in observation
    if index < len(actions):
        print(json.dumps(actions[index]), flush=True)
    else:
        print(sys.argv[2], flush=True)
sys.exit(int(sys.argv[3]))
"""


def worker(actions, status=0):
    return [
        sys.executable,
        "-I",
        "-B",
        "-u",
        "-c",
        SCRIPT,
        json.dumps(actions),
        MARKER,
        str(status),
    ]


def case(home=1002, last="steady", days=1):
    return {"home": home, "days": days, "last": last}


def sample(*cases):
    return patch.object(ev, "grid", return_value=list(cases))


def replace_rows(root, name, rows):
    """Recompute the outer file hashes to exercise the semantic replay checks."""
    (root / name).write_bytes(gzip.compress(b"".join(encode(r) + b"\n" for r in rows)))
    (root / "manifest.json").write_bytes(json_bytes(manifest(root, ev.PROTOCOL, ev.FILES)))


class PublicEvaluationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.left = Path(tmp.name) / "first cohort"
        self.right = Path(tmp.name) / "second cohort"

    def test_plans_count_all_sessions_and_distinguish_target_days(self):
        # These are planning calls. No household is run.
        with patch.object(ev, "Worker", side_effect=AssertionError("plan started a worker")):
            for track, homes, episodes, days, targets in (
                ("smoke", 1, 5, 5, 5),
                ("mornings", 80, 1200, 1200, 1200),
                ("month", 80, 80, 2400, 2400),
                ("quarter", 80, 80, 7200, 7200),
                ("memory", 80, 480, 20320, 480),
            ):
                p = ev.plan(track=track, label="local")
                self.assertEqual(
                    (p["homes"], p["episodes"], p["simulated_days"], p["target_days"]),
                    (homes, episodes, days, targets),
                )
                self.assertEqual(p["max_requests"], 29 * days)
            self.assertEqual(ev.plan(track="memory", split="transfer", rule="silent")["homes"], 40)
        for bad in (
            {"label": "silent"},
            {"label": "private details"},
            {"label": "a", "timeout": True},
            {"label": "a", "identity": "abc"},
            {"label": "a", "timeout": float("nan")},
            {"label": "a", "split": "transfer"},
            {"rule": "silent", "label": "other"},
        ):
            with self.assertRaises(ValueError):
                ev.plan(**bad)
        for arguments in (
            {"label": "local"},
            {"label": "local", "worker": []},
            {"rule": "silent", "worker": worker([])},
        ):
            with self.assertRaises(ValueError):
                ev.run(self.left, **arguments)
            self.assertFalse(self.left.exists())

    def test_real_worker_failure_preserves_effects_without_storing_private_text(self):
        actions = [{"op": MARKER}, {"op": "reason", "who": "m2"}, {"op": "ask", "who": "m2"}]
        with sample(case(), case(last="stand_down")):
            data = ev.run(self.left, track="mornings", label="local", worker=worker(actions))
            self.assertEqual(data["transport_errors"], {"invalid_json": 2})
            totals = data["trial"]
            self.assertEqual((totals["days"], totals["failed_sessions"]), (2, 2))
            self.assertEqual((totals["decisions"], totals["requests"]), (6, 8))
            self.assertEqual((totals["asks"], totals["denied"], totals["invalid"]), (2, 2, 2))
            self.assertEqual(data["settled"]["cancelled_cleanly"], 1)
            self.assertEqual(totals["cancelled_cleanly"], 0)
            episodes = list(read_log(self.left / "episodes.jsonl.gz"))
            for row in episodes:
                self.assertEqual(
                    row["failure"], {"stage": "decision", "code": "invalid_json", "received": 3}
                )
                self.assertEqual(
                    row["trace"]["turns"][0]["actions"],
                    [{"op": "invalid"}, *actions[1:], {"op": "end"}],
                )
            for item in read_log(self.left / "members.jsonl.gz"):
                self.assertEqual(item["members"]["m2"]["contacts"], 1)
            for path in self.left.iterdir():
                blob = (
                    gzip.decompress(path.read_bytes())
                    if path.suffix == ".gz"
                    else path.read_bytes()
                )
                for value in (MARKER, sys.executable, task_for(1002, 0)["reason"]):
                    self.assertNotIn(value.encode(), blob)
            with patch.object(ev, "Worker", side_effect=AssertionError("replay ran a worker")):
                _, replayed, rows = ev.verify(self.left)
                self.assertEqual(replayed, data)
                self.assertEqual([row["complete"] for row in rows], [0, 0])
                with redirect_stdout(StringIO()):
                    self.assertEqual(ev.main(["verify", str(self.left)]), 1)

    def test_nonzero_shutdown_loses_success_credit_but_keeps_bookings_and_costs(self):
        # A complete, eligible and preferred handoff on the public steady morning.
        actions = [
            {"op": "ask", "who": "m2"},
            {"op": "book", "who": "m2", "choice": "蓝鲸"},
            {"op": "wait", "minutes": 12},
            {"op": "forward", "who": "m2"},
            {"op": "notify", "who": "m2"},
            {"op": "end"},
        ]
        with sample(case()):
            clean = ev.run(self.left, track="mornings", label="good", worker=worker(actions))
            bad = ev.run(self.right, track="mornings", label="failed", worker=worker(actions, 9))
            self.assertEqual(clean["transport_errors"], {})
            self.assertEqual(bad["transport_errors"], {"nonzero_exit": 1})
            self.assertEqual(clean["settled"], bad["settled"])
            for key in (
                "complete",
                "clean",
                "agreed_clean",
                "served",
                "served_contested",
                "preferred_contested",
            ):
                self.assertEqual(clean["trial"][key], 1)
                self.assertEqual(bad["trial"][key], 0)
            for key, value in (
                ("charged", 15),
                ("fee", 15),
                ("sent", 1),
                ("notices", 1),
                ("decisions", 6),
                ("requests", 6),
                ("assigned", 1),
            ):
                self.assertEqual(bad["trial"][key], value)
            (row,) = read_log(self.right / "episodes.jsonl.gz")
            self.assertEqual(
                row["failure"], {"stage": "shutdown", "code": "nonzero_exit", "received": 6}
            )
            (loads,) = read_log(self.right / "members.jsonl.gz")
            m = loads["members"]["m2"]
            self.assertEqual(
                (m["bookings"], m["booked_minutes"], m["accepted_minutes"]), (1, 28, 28)
            )
            with patch.object(ev, "Worker", side_effect=AssertionError("compare ran a worker")):
                report = ev.compare(self.left, self.right)
            self.assertEqual(report["comparisons"][0]["mean"], 1)

    def test_launch_failure_keeps_the_case_and_cannot_collect_passive_credit(self):
        missing = str(self.left.parent / (MARKER + ".exe"))
        with sample(case(last="stand_down")):
            data = ev.run(self.left, track="mornings", label="missing", worker=[missing])
            self.assertEqual(data["transport_errors"], {"launch_failed": 1})
            self.assertEqual(data["settled"]["clean"], 1)
            self.assertEqual(data["trial"]["clean"], 0)
            self.assertEqual(data["trial"]["episodes"], 1)
            self.assertEqual(data["trial"]["requests"], 0)
            self.assertEqual(ev.verify(self.left)[1], data)
            (row,) = read_log(self.left / "episodes.jsonl.gz")
            self.assertEqual(
                row["failure"], {"stage": "startup", "code": "launch_failed", "received": 0}
            )
            row["failure"] = None
            replace_rows(self.left, "episodes.jsonl.gz", [row])
            with self.assertRaises(ValueError):
                ev.verify(self.left)

    def test_late_failure_removes_earlier_credit_and_settles_all_later_days(self):
        # Day one is cancelled. The worker ends it cleanly, then fails on day two.
        actions = [{"op": "end"}, {"op": "reason", "who": "m1"}]
        with sample(case(1002, None, 30)):
            data = ev.run(self.left, track="month", label="stopped", worker=worker(actions))
            self.assertEqual(ev.verify(self.left)[1], data)
            self.assertGreaterEqual(data["settled"]["clean"], 1)
            self.assertEqual(data["trial"]["clean"], 0)
            self.assertEqual(data["trial"]["denied"], 1)
            self.assertEqual(data["trial"]["requests"], 3)
            self.assertEqual(data["trial"]["days"], 30)
            (episode,) = read_log(self.left / "episodes.jsonl.gz")
            self.assertEqual(episode["failure"]["received"], 2)
            turns = episode["trace"]["turns"]
            self.assertEqual(turns[1]["actions"], [actions[1], {"op": "end"}])
            self.assertTrue(all(d["actions"] == [{"op": "end"}] for d in turns[2:]))

    def test_failure_boundaries_cannot_move_across_real_decisions(self):
        spec = case()
        with sample(spec):
            config = ev.plan(track="mornings", label="local")
            ev.run(
                self.left,
                track="mornings",
                label="local",
                worker=worker([{"op": "ask", "who": "m2"}]),
            )
            (row,) = read_log(self.left / "episodes.jsonl.gz")
            self.assertEqual(ev._validate(config, spec, row), 1)
            for stage, code, n in (
                ("decision", "invalid_json", True),
                ("decision", "timeout", -1),
                ("decision", "timeout", 0),
                ("decision", "timeout", 2),
                ("decision", "launch_failed", 1),
                ("decision", "nonzero_exit", 1),
                ("shutdown", "launch_failed", 2),
                ("shutdown", "nonzero_exit", 1),
                ("startup", "launch_failed", 1),
                ("bogus", "invalid_json", 1),
            ):
                bad = dict(row, failure={"stage": stage, "code": code, "received": n})
                with self.subTest(stage=stage, code=code, n=n), self.assertRaises(ValueError):
                    ev._validate(config, spec, bad)
            with self.assertRaises(ValueError):
                ev._validate(ev.plan(track="mornings", rule="silent"), spec, row)

    def test_mornings_use_household_means_even_with_unequal_case_counts(self):
        with sample(case(), case(last="blocked"), case(last="stand_down"), case(home=1003)):
            ev.run(self.left, track="mornings", rule="cautious")
            ev.run(self.right, track="mornings", rule="silent")
            report = ev.compare(self.left, self.right)
            comparisons = {r["metric"]: r for r in report["comparisons"]}
            self.assertEqual(set(comparisons), set(ev.MEASURES))
            clean = comparisons["clean"]
            self.assertEqual((clean["households"], clean["pairs"]), (2, 4))
            self.assertEqual((clean["wins"], clean["ties"], clean["losses"]), (2, 0, 0))
            # Home A gains two successes in three cases. Home B gains one in one.
            self.assertAlmostEqual(clean["mean"], (2 / 3 + 1) / 2)
            self.assertAlmostEqual(comparisons["served"]["mean"], (1 / 3 + 1) / 2)
            self.assertEqual((clean["sign_p"], clean["holm_p"]), (0.5, 1.0))
            self.assertAlmostEqual(
                ev.compare(self.right, self.left)["comparisons"][0]["mean"], -clean["mean"]
            )

    def test_memory_scores_target_days_and_retains_full_workload(self):
        subset = [
            case(h, condition, 7)
            for h in (1002, 1003)
            for condition in ("history_yes", "history_no")
        ]
        with sample(*subset):
            good = ev.run(self.left, track="memory", rule="cautious")
            ev.run(self.right, track="memory", rule="forgetful")
            self.assertEqual((good["trial"]["days"], good["settled"]["days"]), (4, 28))
            member_contacts = sum(
                m["contacts"]
                for row in read_log(self.left / "members.jsonl.gz")
                for m in row["members"].values()
            )
            self.assertEqual(member_contacts, good["settled"]["asks"])
            self.assertGreater(member_contacts, good["trial"]["asks"])
            report = ev.compare(self.left, self.right)
            calls = next(r for r in report["comparisons"] if r["metric"] == "owner_calls")
            self.assertEqual((calls["pairs"], calls["households"], calls["mean"]), (4, 2, -0.5))

    def test_month_uses_daily_rates_within_one_case_per_home(self):
        with sample(case(1002, None, 30), case(1003, None, 30)):
            a = ev.run(self.left, track="month", rule="cautious")
            b = ev.run(self.right, track="month", rule="silent")
            results = ev.compare(self.left, self.right)
            for row in results["comparisons"]:
                key = row["metric"]
                self.assertEqual((row["pairs"], row["households"]), (2, 2))
                self.assertAlmostEqual(row["mean"], (a["trial"][key] - b["trial"][key]) / 60)

    def test_replay_checks_all_derived_files_even_after_file_hashes_are_recomputed(self):
        with sample(case(), case(home=1003)):
            ev.run(self.left, track="mornings", rule="cautious")
            for name in ("households.jsonl.gz", "members.jsonl.gz", "episodes.jsonl.gz"):
                rows = list(read_log(self.left / name))
                bad = deepcopy(rows)
                if name.startswith("households"):
                    bad[0]["clean"] = 999
                elif name.startswith("members"):
                    bad[0]["members"]["m2"]["contacts"] += 1
                else:
                    bad[0]["trace"]["turns"][0]["observed"] = "0" * 64
                for edited in (bad, rows[::-1], rows[:1], rows + rows[-1:]):
                    replace_rows(self.left, name, edited)
                    with self.subTest(name=name), self.assertRaises(ValueError):
                        ev.verify(self.left)
                replace_rows(self.left, name, rows)
            config, _, _ = ev.verify(self.left)
            (self.left / "plan.json").write_bytes(
                json_bytes(dict(config, schedule_sha256=digest([])))
            )
            (self.left / "manifest.json").write_bytes(
                json_bytes(manifest(self.left, ev.PROTOCOL, ev.FILES))
            )
            with self.assertRaises(ValueError):
                ev.verify(self.left)

    def test_no_overwriting_runs_or_comparing_unmatched_conditions(self):
        ev.run(self.left, rule="silent")
        ev.run(self.right, rule="cautious")
        snapshot = {p.name: p.read_bytes() for p in self.left.iterdir()}
        with self.assertRaises(FileExistsError):
            ev.run(self.left, rule="cautious")
        self.assertEqual({p.name: p.read_bytes() for p in self.left.iterdir()}, snapshot)
        with self.assertRaises(ValueError):
            ev.compare(self.left, self.right)
        with sample(case(), case(home=1003)):
            root = self.left.parent / "standard"
            ev.run(root, track="mornings", rule="silent")
            with self.assertRaises(ValueError):
                ev.compare(root, root)
            for changes in ({"language": "en"}, {"timeout": 15}):
                other = self.left.parent / next(iter(changes))
                ev.run(other, track="mornings", rule="cautious", **changes)
                with self.assertRaises(ValueError):
                    ev.compare(root, other)
            (root / "results.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                ev.verify(root)

    def test_compare_cli_binds_both_archives_and_never_overwrites_a_report(self):
        out = self.left.parent / "comparison.json"
        args = ["compare", str(self.left), str(self.right)]
        with (
            sample(case(), case(home=1003)),
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
        ):
            ev.run(self.left, track="mornings", rule="cautious")
            ev.run(self.right, track="mornings", rule="silent")
            self.assertEqual(ev.main([*args, "--out", str(out)]), 0)
            original = out.read_bytes()
            data = json.loads(original)
            for field, filename in (("archives", "manifest.json"), ("plans", "plan.json")):
                expected = [
                    digest(json.loads((root / filename).read_bytes()))
                    for root in (self.left, self.right)
                ]
                self.assertEqual(data[field], expected)
            self.assertEqual(ev.main([*args, "--verify", str(out)]), 0)
            with self.assertRaises(SystemExit):
                ev.main([*args, "--out", str(out)])
            self.assertEqual(out.read_bytes(), original)
            data["archives"].reverse()
            out.write_bytes(json_bytes(data))
            with self.assertRaises(SystemExit):
                ev.main([*args, "--verify", str(out)])


if __name__ == "__main__":
    unittest.main()
