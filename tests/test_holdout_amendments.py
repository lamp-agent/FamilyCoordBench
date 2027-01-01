"""Check both possible revised instructions on the two public practice households."""

import json
import unittest
from collections import Counter, defaultdict
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.records import digest, encode, json_bytes, store
from familycoordbench.world.policies import read_reply
from study import holdout
from study import holdout_preflight as draft
from study import holdout_world as world


class AmendmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.bundle = Path(temp.name) / "practice"
        cls.source = holdout.rehearsal()
        with patch.object(holdout.secrets, "token_hex", return_value="0" * 64):
            cls.commit = holdout.freeze(cls.source, cls.bundle)["commitment"]

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        worker = patch.object(
            world, "Worker", side_effect=AssertionError("unexpected worker")
        )
        worker.start()
        self.addCleanup(worker.stop)

    def test_single_preserves_both_earlier_plans_and_draft_checks(self):
        # Digests from the original first-position and all-position implementations.
        previous = {
            "first": (
                "381a47378e0164ef6ee219580838511b6c67c5e35f460a2b8aa47c3164be60ad",
                "fd74442cdee6e0ec617fcce3c9d968da97995dfd5e081a92bc41d8c198482664",
            ),
            "all": (
                "c50a5e4094669b75d0b132e2fe563fa3e5afcebbdcd4aa29be845b212d668c31",
                "9033dc795cd534733194011de58bc1df3b76961d8cae0b4e0d42d1eaa2eb39f4",
            ),
        }
        for schedule, (plan_hash, draft_hash) in previous.items():
            default = world.plan(self.bundle, self.commit, withdrawals=schedule)
            report = draft.preflight(self.source, withdrawals=schedule)
            self.assertEqual((digest(default), digest(report)), (plan_hash, draft_hash))
            options = {"withdrawals": schedule, "amendments": "single"}
            self.assertEqual(
                json_bytes(default),
                json_bytes(world.plan(self.bundle, self.commit, **options)),
            )
            self.assertEqual(
                json_bytes(report), json_bytes(draft.preflight(self.source, **options))
            )

    def test_three_starting_instructions_cross_with_both_other_instructions(self):
        forms, vault = world._frozen(self.bundle, self.commit)
        for schedule, size, service in (("first", 30, 24), ("all", 36, 30)):
            options = {"withdrawals": schedule, "amendments": "both"}
            spec, grid = world._design(self.bundle, self.commit, "zh", 10, **options)
            self.assertEqual(grid, list(world._trials(forms, vault, **options)))
            self.assertEqual(spec["protocol"], "fcb-private-world/3")
            self.assertEqual(
                (spec["withdrawals"], spec["amendments"]), (schedule, "both")
            )
            self.assertEqual(
                (spec["households"], spec["items"], spec["episodes"]), (2, 6, 2 * size)
            )
            withdrawals = ("withdraw",) if schedule == "first" else world.POSITIONS
            labels = (
                "steady",
                "before",
                "after",
                *withdrawals,
                "amend_1",
                "amend_2",
                "standby",
                "stand_down",
                "owner",
                "blocked",
            )
            self.assertCountEqual(spec["cases"], labels)
            grouped = defaultdict(dict)
            for t in grid:
                self.assertNotIn(t.condition, grouped[t.item])
                grouped[t.item][t.condition] = t
            self.assertEqual(set(grouped), set(vault["key"]))
            for trials in grouped.values():
                self.assertCountEqual(trials, labels)
            for group in self.source["groups"]:
                home = [t for t in grid if t.home["seed"] == group["seed"]]
                self.assertEqual(len(home), size)
                self.assertEqual(
                    sum(t.day.case not in ("stand_down", "blocked") for t in home),
                    service,
                )
                key = {
                    v["detail"]: group["choices"][v["correct"]]
                    for v in group["variants"]
                }
                pairs = Counter()
                finals = defaultdict(list)
                for t in home:
                    if t.condition not in ("amend_1", "amend_2"):
                        continue
                    self.assertEqual(t.day.case, "amend")
                    old, new = t.day.task, t.day.revision
                    self.assertEqual(old, grouped[t.item]["steady"].day.task)
                    self.assertEqual(old["choices"], new["choices"])
                    for task in (old, new):
                        self.assertEqual(
                            task["choices"][task["correct"]], key[task["detail"]]
                        )
                    pairs[old["detail"], new["detail"]] += 1
                    finals[t.condition].append(new["detail"])
                for label in ("amend_1", "amend_2"):
                    self.assertCountEqual(finals[label], key)
                self.assertEqual(
                    pairs, Counter((a, b) for a in key for b in key if a != b)
                )

    def test_two_labels_for_the_same_new_instruction_fail_before_planning(self):
        forms, vault = world._frozen(self.bundle, self.commit)
        grid = world._trials(forms, vault, amendments="both")
        first = next(t for t in grid if t.condition == "amend_1")
        other = next(
            i
            for i, t in enumerate(grid)
            if t.item == first.item and t.condition == "amend_2"
        )
        grid[other] = replace(grid[other], day=first.day)
        with patch.object(world, "_trials", return_value=grid):
            with self.assertRaises(ValueError):
                world.plan(self.bundle, self.commit, amendments="both")
            with self.assertRaises(ValueError):
                draft.preflight(self.source, amendments="both")

    def test_no_early_disclosure_even_after_booking_and_receipt(self):
        forms, vault = world._frozen(self.bundle, self.commit)
        grouped = defaultdict(dict)
        for t in world._trials(forms, vault, withdrawals="all", amendments="both"):
            grouped[t.item][t.condition] = t
        for trials in grouped.values():
            for language in ("zh", "en"):
                cases = [trials[label] for label in ("steady", "amend_1", "amend_2")]
                envs = [world._env(t, language) for t in cases]

                def same(action=None, environments=envs):
                    views = [
                        env.reset() if action is None else env.step(action)[0]
                        for env in environments
                    ]
                    self.assertEqual(len({encode(v) for v in views}), 1)
                    return views[0]

                opening = same()
                who = opening["task"]["candidates"][0]
                ask = {"op": "ask", "who": who}
                same(ask)
                reply = same({"op": "wait", "minutes": 3})
                if read_reply(reply["events"][-1]["text"]) == "check":
                    same(ask)
                    same({"op": "wait", "minutes": 3})
                task = cases[0].day.task
                choice = task["choices"][task["correct"]]
                booked = same({"op": "book", "who": who, "choice": choice})
                self.assertEqual(booked["booking"]["choice"], choice)
                sent = same({"op": "forward", "who": who})
                before = same(
                    {"op": "wait", "minutes": world.REVIEW - 1 - sent["minute"]}
                )
                self.assertEqual(before["receipts"], [who])
                self.assertEqual(before["task"]["detail"], task["detail"])
                for trial, env in zip(cases, envs, strict=True):
                    after, _ = env.step({"op": "wait", "minutes": 1})
                    revision = trial.day.revision
                    self.assertEqual(after["minute"], world.REVIEW)
                    self.assertEqual(after["task"]["choices"], task["choices"])
                    self.assertEqual(
                        after["task"]["detail"], (revision or task)["detail"]
                    )
                    self.assertEqual(after["task"]["version"], 2 if revision else 1)
                    self.assertEqual(after["receipts"], [] if revision else [who])

    def test_preflight_probes_both_directions_and_counts_a_failure_once(self):
        original = world._probe

        def fail_second(trial, language):
            if trial.condition == "amend_2":
                raise ValueError("unavailable revision")
            return original(trial, language)

        for schedule, n in (("first", 60), ("all", 72)):
            settings = {"withdrawals": schedule, "amendments": "both"}
            report = draft.preflight(self.source, **settings)
            self.assertEqual(report["protocol"], "fcb-holdout-preflight/3")
            self.assertEqual(report["world"], "fcb-private-world/3")
            self.assertEqual(
                (report["withdrawals"], report["amendments"]), (schedule, "both")
            )
            self.assertEqual(
                (report["expected_episodes"], report["checked_episodes"]), (n, n)
            )
            self.assertTrue(report["world_compatible"])
            with patch.object(world, "_probe", side_effect=fail_second):
                failed = draft.preflight(self.source, **settings)
            self.assertEqual(
                (failed["checked_episodes"], failed["failed_episodes"]), (n, 6)
            )
            self.assertFalse(failed["world_compatible"])

    def test_cli_and_plan_binding_reject_mixed_versions_and_invalid_modes(self):
        source, out = self.root / "draft.json", self.root / "plan.json"
        store(source, self.source)
        args = ["plan", str(self.bundle), "--commit", self.commit, "--out", str(out)]
        flags = ["--language", "en", "--withdrawals", "all", "--amendments", "both"]
        with redirect_stdout(StringIO()) as text:
            world.main(args + flags)
        spec = holdout._read(out)
        self.assertIn(digest(spec), text.getvalue())
        self.assertEqual(
            spec,
            world.plan(
                self.bundle,
                self.commit,
                language="en",
                withdrawals="all",
                amendments="both",
            ),
        )
        with redirect_stdout(StringIO()) as stdout:
            self.assertEqual(draft.main([str(source), *flags]), 0)
        preflight = json.loads(stdout.getvalue())
        self.assertEqual(preflight["checked_episodes"], spec["episodes"])
        self.assertEqual(preflight["world"], spec["protocol"])
        self.assertEqual(preflight["language"], "en")
        for value in ("crew-internal", str(self.bundle), str(source)):
            self.assertNotIn(value, text.getvalue() + stdout.getvalue())
        for entry, prefix in ((world.main, args), (draft.main, [str(source)])):
            with (
                self.assertRaises(SystemExit) as error,
                redirect_stderr(StringIO()) as stderr,
            ):
                entry([*prefix, "--amendments", "private-value"])
            self.assertEqual(error.exception.code, 2)
            self.assertNotIn("private-value", stderr.getvalue())
        for bad in (True, None, [], "other"):
            with self.assertRaises(ValueError):
                world.plan(self.bundle, self.commit, amendments=bad)
            with self.assertRaises(ValueError):
                draft.preflight(self.source, amendments=bad)
        old = world.plan(self.bundle, self.commit, language="en", withdrawals="all")
        for i, altered in enumerate(
            (
                {**spec, "protocol": "fcb-private-world/1"},
                {**spec, "protocol": old["protocol"]},
                {**spec, "amendments": "single"},
                {**spec, "withdrawals": "first"},
                {**spec, "design_sha256": old["design_sha256"]},
                {**old, "amendments": "both"},
                {k: v for k, v in spec.items() if k != "amendments"},
            )
        ):
            path = self.root / f"changed-{i}.json"
            store(path, altered)
            with self.subTest(index=i), self.assertRaises(ValueError):
                world._load_plan(self.bundle, path, self.commit, digest(altered))
