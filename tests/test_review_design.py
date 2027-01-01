"""The final tentative day has one cancelled and three confirmed continuations."""

from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path
from unittest import TestCase

from familycoordbench.experiments import review_design as design
from familycoordbench.households.catalog import household
from familycoordbench.records import json_bytes
from familycoordbench.world.agenda import schedule
from familycoordbench.world.environment import HouseholdEnv

PLAN = Path(__file__).resolve().parents[1] / "results" / "review-window" / "plan.json"


class ReviewDesignTests(TestCase):
    def test_plan_keeps_every_public_home_exactly_once(self):
        spec = design.plan()
        self.assertEqual(json_bytes(spec), PLAN.read_bytes())
        rows = spec["selection"]
        self.assertEqual(len(rows), 120)
        self.assertEqual(len({row["home"] for row in rows}), 120)
        self.assertEqual(set(spec["arms"]), set(design.ARMS))
        self.assertEqual(Counter(r["split"] for r in rows), {"dev": 80, "transfer": 40})
        self.assertEqual(spec["target_decisions"], 1920)
        self.assertEqual(spec["history_days"], sum(r["day"] - 1 for r in rows))
        self.assertTrue(all(77 <= r["day"] <= 90 for r in rows))
        self.assertEqual({r["original"] for r in rows}, set(design.BRANCHES))

    def test_prior_days_and_the_original_ending_are_the_published_schedule(self):
        for seed in (1000, 1015, 1063, 1091, 1119):
            prefix, alternatives, original = design.window(seed)
            calendar = schedule(seed, 90)
            self.assertEqual(prefix, calendar[: len(prefix)])
            self.assertEqual(alternatives[original], calendar[len(prefix)])
            self.assertEqual(sum(d.watch for d in prefix[75:]), 1)
            self.assertFalse(any(d.watch for d in calendar[len(prefix) + 1 :]))
            first = alternatives["cancel"]
            for name, day in alternatives.items():
                self.assertEqual(replace(day, case=first.case, task=first.task), first)
                if name != "cancel":
                    self.assertEqual(day.task["correct"], int(name[-1]) - 1)
                    self.assertEqual(day.case, "standby")
                for k, value in first.task.items():
                    if k not in {"detail", "detail_en", "correct"}:
                        self.assertEqual(day.task[k], value)

    def test_identical_questions_and_reply_sequences_until_the_review(self):
        for language in ("zh", "en"):
            for seed in (1000, 1081):
                _, choices, _ = design.window(seed)
                sequences, details = [], []
                for day in choices.values():
                    # Start a fresh one-day instance here to exercise this boundary only.
                    env = HouseholdEnv.from_agenda(
                        household(seed), [replace(day, number=1)], language=language
                    )
                    views = [env.reset()]
                    self.assertIsNone(views[0]["task"]["detail"])
                    obs, _ = env.step({"op": "ask", "who": day.candidates[0]})
                    views.append(obs)
                    obs, _ = env.step({"op": "wait", "minutes": 12})
                    self.assertEqual(obs["minute"], 13)
                    views.append(obs)
                    sequences.append(views)
                    obs, _ = env.step({"op": "wait", "minutes": 1})
                    self.assertTrue(obs["reviewed"])
                    details.append(obs["task"]["detail"])
                self.assertTrue(all(seq == sequences[0] for seq in sequences))
                self.assertIsNone(details[0])
                self.assertEqual(len(set(details)), 4)

    def test_reject_non_tentative_windows_and_edits_to_terms(self):
        _, options, _ = design.window(1000)
        day = options["confirm_1"]
        for changed in (
            replace(day, watch=False),
            replace(day, case="steady"),
            replace(day, asks_close=14),
            replace(day, task={**day.task, "fee": 99}),
            replace(day, revision=asdict(day)),
        ):
            with self.assertRaises(ValueError):
                design.alternatives(changed)
