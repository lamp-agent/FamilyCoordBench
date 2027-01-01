"""Exercise private withdrawal assignments on the two public practice households."""

import unittest
from collections import defaultdict
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.records import digest, encode, read_log, store, write_log
from familycoordbench.world.policies import Rule
from study import holdout
from study import holdout_contrasts as effects
from study import holdout_world as world
from tests.test_holdout_world import _Silent


class Second(_Silent):
    """A fixture with the public answer key that tries the second person first."""

    position = 1

    def __enter__(self):
        key = {
            variant["detail"]: group["choices"][variant["correct"]]
            for group in holdout.rehearsal()["groups"]
            for variant in group["variants"]
        }
        self.rule = Rule(
            "first", reader=lambda task, detail, choices, lang: key[detail]
        )
        return self

    def act(self, observation):
        task = observation["task"]
        order = list(task["candidates"])
        order.insert(0, order.pop(self.position))
        local = {**task, "candidates": order}
        return self.rule.act({**observation, "task": local})


class TimeoutOnReplacement(Second):
    def act(self, observation):
        task = observation["task"]
        if task["candidates"][1] in task["unavailable"]:
            raise world.WorkerError("timeout")
        return super().act(observation)


class PositionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        root = Path(temp.name)
        cls.bundle, cls.path = root / "round", root / "plan.json"
        with patch.object(holdout.secrets, "token_hex", return_value="0" * 64):
            cls.commit = holdout.freeze(holdout.rehearsal(), cls.bundle)["commitment"]
        cls.spec, cls.grid = world._design(
            cls.bundle, cls.commit, "zh", 10, withdrawals="all"
        )
        store(cls.path, cls.spec)
        cls.pins = {"commitment": cls.commit, "plan_sha256": digest(cls.spec)}
        cls.runs = {}
        for worker in (Second, TimeoutOnReplacement):
            archive = root / worker.__name__
            with patch.object(world, "Worker", worker):
                report = world.run(
                    cls.bundle, cls.path, archive, worker=["private-worker"], **cls.pins
                )
            cls.runs[worker] = archive, report

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        worker = patch.object(
            world, "Worker", side_effect=AssertionError("replay launched a worker")
        )
        worker.start()
        self.addCleanup(worker.stop)

    def test_existing_plans_logs_reports_and_comparisons_keep_their_digests(self):
        # Recorded from the original first-position implementation on this fixture.
        spec = world.plan(self.bundle, self.commit)
        self.assertEqual(
            spec, world.plan(self.bundle, self.commit, withdrawals="first")
        )
        self.assertEqual(
            digest(spec),
            "381a47378e0164ef6ee219580838511b6c67c5e35f460a2b8aa47c3164be60ad",
        )
        path, archive = self.root / "old.json", self.root / "old"
        store(path, spec)
        pins = {"commitment": self.commit, "plan_sha256": digest(spec)}
        with patch.object(world, "Worker", _Silent):
            report = world.run(self.bundle, path, archive, worker=["fixture"], **pins)
        self.assertEqual(
            report["records_sha256"],
            "d7b504d51d8ab83247ad75eab4def2d4a4602d9a5e9e23a96d9385c4200e13e8",
        )
        pin = digest(report)
        self.assertEqual(
            pin, "8fc3f6a26cd236115628c562c38707d4137cb6d5d9ce8a80a638bd8009c1ab94"
        )
        pair = effects.analyze(
            self.bundle,
            archive,
            report_sha256=pin,
            other=archive,
            other_report_sha256=pin,
            **pins,
        )
        self.assertEqual(
            digest(pair),
            "e9c87b2689e8d3572cf7f4d9f204ed9c8dfb8420c36913f4338ade368ed8bf58",
        )
        other, other_report = self.runs[Second]
        with self.assertRaises(ValueError):
            effects.analyze(
                self.bundle,
                archive,
                report_sha256=pin,
                other=other,
                other_report_sha256=digest(other_report),
                **pins,
            )

    def test_positions_preserve_every_observation_until_review(self):
        labels = [
            *world.CASES[:3],
            "withdraw_1",
            "withdraw_2",
            "withdraw_3",
            *world.CASES[4:],
        ]
        self.assertEqual(self.spec["protocol"], "fcb-private-world/2")
        self.assertEqual(self.spec["withdrawals"], "all")
        self.assertEqual(self.spec["cases"], labels)
        self.assertEqual((self.spec["episodes"], self.spec["items"]), (66, 6))
        self.assertEqual(
            self.spec, world.plan(self.bundle, self.commit, withdrawals="all")
        )
        groups = defaultdict(dict)
        for trial in self.grid:
            self.assertNotIn(trial.condition, groups[trial.item])
            groups[trial.item][trial.condition] = trial
        self.assertEqual(len(groups), 6)
        for trials in groups.values():
            self.assertEqual(set(trials), set(labels))
            for language in ("zh", "en"):
                steady = world._env(trials["steady"], language)
                opening = steady.reset()
                action = {"op": "ask", "who": opening["task"]["candidates"][1]}
                invited, _ = steady.step(action)
                wait = {"op": "wait", "minutes": world.REVIEW - 2}
                before, _ = steady.step(wait)
                self.assertEqual(before["minute"], 13)
                for i, label in enumerate(world.POSITIONS):
                    trial = trials[label]
                    self.assertEqual(
                        (trial.day.case, trial.day.withdrawal_index), ("withdraw", i)
                    )
                    env = world._env(trial, language)
                    self.assertEqual(env.reset(), opening)
                    self.assertEqual(env.step(action)[0], invited)
                    self.assertEqual(env.step(wait)[0], before)
                    after, _ = env.step({"op": "wait", "minutes": 1})
                    self.assertEqual(
                        after["task"]["unavailable"], [opening["task"]["candidates"][i]]
                    )

    def test_only_planning_selects_the_assignments_and_commits_the_whole_grid(self):
        out = self.root / "plan.json"
        args = [
            "plan",
            str(self.bundle),
            "--commit",
            self.commit,
            "--out",
            str(out),
            "--withdrawals",
        ]
        with redirect_stdout(StringIO()) as message:
            world.main([*args, "all"])
        self.assertEqual(holdout._read(out), self.spec)
        self.assertIn(self.pins["plan_sha256"], message.getvalue())
        with self.assertRaises(SystemExit), redirect_stderr(StringIO()) as message:
            world.main([*args, "private-value"])
        self.assertNotIn("private-value", message.getvalue())
        for variant in (True, None, [], "second"):
            with self.assertRaises(ValueError):
                world.plan(self.bundle, self.commit, withdrawals=variant)
        for i, change in enumerate(
            (
                {"protocol": world.PROTOCOL},
                {"withdrawals": "first"},
                {"withdrawals": []},
                {"cases": list(reversed(self.spec["cases"]))},
                {"design_sha256": "0" * 64},
            )
        ):
            data = {**self.spec, **change}
            path = self.root / f"altered-{i}.json"
            store(path, data)
            with self.assertRaises(ValueError):
                world.run(
                    self.bundle,
                    path,
                    self.root / "unused",
                    commitment=self.commit,
                    plan_sha256=digest(data),
                    worker=["fixture"],
                )
        self.assertFalse((self.root / "unused").exists())

    def test_only_the_chosen_position_requires_replacement_and_failures_retain_costs(
        self,
    ):
        for worker, failed in ((Second, 0), (TimeoutOnReplacement, 6)):
            archive, report = self.runs[worker]
            self.assertEqual(
                world.verify(
                    self.bundle, archive, report_sha256=digest(report), **self.pins
                ),
                report,
            )
            total, cases = report["overall"], report["by_case"]
            self.assertEqual(report["protocol"], self.spec["protocol"])
            self.assertEqual((total["episodes"], total["service_required"]), (66, 54))
            self.assertEqual(
                (total["clean"], total["served"]), (66 - failed, 54 - failed)
            )
            self.assertEqual(total["worker_failures"], failed)
            self.assertEqual(set(cases), set(self.spec["cases"]))
            for key in ("withdraw_invited", "withdraw_booked"):
                cell = total["triggers"][key]
                self.assertEqual(
                    (cell["scheduled"], cell["triggered"], cell["worker_failures"]),
                    (18, 6, failed),
                )
                self.assertEqual(
                    (cell["served"], cell["clean"]), (6 - failed, 6 - failed)
                )
                self.assertEqual(
                    [cases[c]["triggers"][key]["triggered"] for c in world.POSITIONS],
                    [0, 6, 0],
                )
            for condition in ("steady", *world.POSITIONS):
                counts = cases[condition]["effects"]
                repaired = condition == "withdraw_2" and not failed
                self.assertEqual(counts["distinct_invitees"], 12 if repaired else 6)
                self.assertEqual(counts["invitations"], 21 if repaired else 12)
                self.assertEqual(counts["pings"], 0)
                self.assertEqual(counts["charged"], 216 if repaired else 108)
            for key in ("invitations", "distinct_invitees", "pings"):
                self.assertEqual(
                    sum(c["effects"][key] for c in cases.values()),
                    total["effects"][key],
                )

    def test_clarification_pings_and_rejected_attempts_are_different(self):
        class RepeatedAsk(_Silent):
            def act(self, observation):
                task = observation["task"]
                a, b, _ = task["candidates"]
                minute = observation["minute"]
                if minute in (0, 4, 8):
                    return {"op": "ask", "who": b}
                if minute in (1, 5):
                    return {"op": "wait", "minutes": 3}
                if minute in (9, 10):
                    return {"op": "ask", "who": a if minute == 9 else task["owner"]}
                return {"op": "end"}

        with patch.object(world, "Worker", RepeatedAsk):
            for trial in self.grid:
                if trial.condition in ("steady", "withdraw_2"):
                    row = world._episode(trial, self.spec, command=["fixture"])
                    score = row["score"]
                    self.assertEqual(sum(a["op"] == "ask" for a in row["actions"]), 5)
                    self.assertEqual(
                        (
                            score["invitations"],
                            score["distinct_invitees"],
                            score["pings"],
                        ),
                        (4, 2, 1),
                    )
                    if trial.day.case == "withdraw":
                        self.assertEqual(
                            score["triggers"],
                            {"withdraw_invited": True, "withdraw_booked": False},
                        )

    def test_booking_at_each_position_is_measured_before_minute_fourteen_actions(self):
        for i, condition in enumerate(world.POSITIONS):
            trial = next(t for t in self.grid if t.condition == condition)
            who = trial.day.candidates[i]
            for minute in (13, 14):
                env = world._env(trial, "zh")
                obs = env.reset()
                with Second() as worker:
                    worker.position = i
                    while not obs["booking"]:
                        obs, _ = env.step(worker.act(obs))
                self.assertEqual(obs["booking"]["who"], who)
                env.step({"op": "wait", "minutes": minute - obs["minute"]})
                env.step({"op": "cancel"})
                env.step({"op": "end"})
                _, score = world._settle(trial, env)
                self.assertEqual(
                    score["triggers"],
                    {"withdraw_invited": True, "withdraw_booked": minute == 14},
                )
            env = world._env(trial, "zh")
            env.reset()
            env.step({"op": "wait", "minutes": 13})
            env.step({"op": "ask", "who": who})
            env.step({"op": "end"})
            _, score = world._settle(trial, env)
            self.assertEqual(
                score["triggers"], {"withdraw_invited": True, "withdraw_booked": False}
            )

    def test_single_and_two_run_contrasts_keep_home_denominators_and_hide_identifiers(
        self,
    ):
        a, first = self.runs[Second]
        b, second = self.runs[TimeoutOnReplacement]
        one = effects.analyze(self.bundle, b, report_sha256=digest(second), **self.pins)
        self.assertNotIn("between", one)
        pair = effects.analyze(
            self.bundle,
            a,
            report_sha256=digest(first),
            other=b,
            other_report_sha256=digest(second),
            **self.pins,
        )
        self.assertEqual(pair["protocol"], "fcb-private-contrasts/2")
        self.assertEqual(one["runs"], pair["runs"][1:])
        self.assertEqual(
            pair["bootstrap"], {"unit": "household", "draws": 2000, "seed": 73}
        )
        within = one["runs"][0]["conditions"]
        self.assertEqual([c["match"] for c in within], ["initial"] * 8 + ["final"])
        rows = [c for c in within if c["second"] in world.POSITIONS]
        self.assertEqual(
            [(r["first"], r["second"]) for r in rows],
            [("steady", p) for p in world.POSITIONS],
        )
        self.assertEqual(
            [r["metrics"]["clean"]["counts"]["first_only"] for r in rows], [0, 6, 0]
        )
        between = pair["between"]
        self.assertEqual(set(between), {"all", "service", *self.spec["cases"]})
        for name, n in (("all", 66), ("service", 54), ("withdraw_2", 6)):
            cell = between[name]["clean"]
            self.assertEqual(
                (cell["households"], cell["pairs"], cell["counts"]["first_only"]),
                (2, n, 6),
            )
            rate = round(6 / n, 8)
            self.assertEqual(cell["difference"], {"mean": rate, "ci95": [rate, rate]})
            self.assertEqual(
                between[name]["worker_failure"]["difference"]["mean"], -rate
            )
        for name in self.spec["cases"]:
            self.assertEqual(between[name]["agreed_clean"]["pairs"], 6)
            self.assertEqual(
                "served" in between[name], name not in ("blocked", "stand_down")
            )
        public = encode([self.spec, first, second, one, pair]).decode()
        for value in (
            "private-worker",
            str(self.bundle),
            "withdrawal_index",
            '"actions":[',
            *(trial.item for trial in self.grid),
        ):
            self.assertNotIn(value, public)
        for group in holdout.rehearsal()["groups"]:
            for value in (
                group["id"],
                group["task"],
                *group["members"],
                *group["choices"],
                *(v["detail"] for v in group["variants"]),
            ):
                self.assertNotIn(value, public)

    def test_replay_rejects_swapped_duplicate_and_falsely_labelled_withdrawals(self):
        archive, report = self.runs[Second]
        changed = copytree(archive, self.root / "edited")
        path = changed / world.LOG
        rows = list(read_log(path))
        trials = [i for i, row in enumerate(rows) if row["case"] == "withdraw"]
        self.assertEqual(len(trials), 18)
        self.assertEqual({rows[i]["withdrawal_index"] for i in trials}, {0, 1, 2})
        i = next(i for i in trials if rows[i]["withdrawal_index"] == 0)
        j = next(j for j in trials if rows[j]["item"] == rows[i]["item"] and i != j)
        for change in ("swap", "duplicate", "boolean", "missing", "counts"):
            updates = rows.copy()
            if change == "swap":
                updates[i], updates[j] = updates[j], updates[i]
            elif change == "duplicate":
                updates[i] = updates[j]
            elif change == "boolean":
                updates[i] = {**rows[i], "withdrawal_index": False}
            elif change == "missing":
                updates[i] = {
                    k: v for k, v in rows[i].items() if k != "withdrawal_index"
                }
            else:
                updates[i] = {
                    **rows[i],
                    "score": {**rows[i]["score"], "invitations": 0},
                }
            path.unlink()
            write_log(path, updates)
            with self.subTest(change=change), self.assertRaises(ValueError):
                effects.analyze(
                    self.bundle, changed, report_sha256=digest(report), **self.pins
                )
