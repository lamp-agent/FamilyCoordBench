"""Cross-check overlap scope and distinguish a scheduled challenge from a repair."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from familycoordbench.households import catalog
from familycoordbench.records import digest
from familycoordbench.world.policies import Rule
from study import holdout, holdout_world as world


class HoldoutCoverage(unittest.TestCase):
    def test_public_walkthrough_cannot_be_relabelled_as_fresh(self):
        source = holdout.rehearsal()
        demo = holdout.audit(source)
        self.assertEqual((demo["mode"], demo["rehearsal_groups_checked"]), ("rehearsal", 0))
        source["protocol"] = holdout.PROTOCOL
        review = holdout.audit(source)
        self.assertFalse(review["clear"])
        self.assertEqual((review["mode"], review["rehearsal_groups_checked"]), ("private", 2))
        for row, group in enumerate(source["groups"], 1):
            hits = {match["field"] for match in review["overlaps"]
                    if match["row"] == row and match["reference"] == "public/rehearsal/" + group["id"]}
            self.assertEqual(hits, {"id", "seed", "roster", "mechanism", "task", "choices",
                                    "detail/1", "detail/2", "detail/3"})
        with TemporaryDirectory() as folder:
            out = Path(folder) / "round"
            with self.assertRaisesRegex(ValueError, "overlap"):
                holdout.freeze(source, out)
            self.assertFalse(out.exists())

    def test_formal_screen_indexes_both_languages_of_each_published_card(self):
        for suffix in ("", "_en"):
            groups, references = [], []
            for task in catalog.templates():
                variants = catalog.variants(task["id"])
                roster = catalog.household(catalog.seeds(task["split"])[0])
                groups.append(dict(id=task["id"], service=task["service"], mechanism=task["mechanism"],
                                   seed=roster["seed"], members=[p["name"+suffix] for p in roster["members"]],
                                   task=task["task"+suffix], choices=task["choices"+suffix][::-1],
                                   variants=[dict(detail=v["detail"+suffix], correct=2-v["correct"])
                                             for v in variants]))
                references.append(f"public/{task['split']}/{task['id']}{suffix}")
            report = holdout.audit(dict(protocol=holdout.PROTOCOL, groups=groups))
            for row, reference in enumerate(references, 1):
                hits = {m["field"] for m in report["overlaps"]
                        if m["row"] == row and m["reference"] == reference}
                self.assertEqual(hits, {"id", "mechanism", "task", "choices",
                                        "detail/1", "detail/2", "detail/3"}, reference)

    def test_fresh_source_uses_private_mode_through_planning(self):
        # Opaque tokens exercise the schema without publishing another errand.
        group = holdout.template()["groups"][0]
        group.update(id=digest("group"), seed=94300, service="home", mechanism=digest("rule"),
                     members=[digest(["person", i]) for i in range(4)], task=digest("brief"),
                     choices=[digest(["choice", i]) for i in range(3)],
                     variants=[dict(detail=digest(["detail", i]), correct=i) for i in range(3)])
        with TemporaryDirectory() as folder:
            root = Path(folder) / "round"
            receipt = holdout.freeze(dict(protocol=holdout.PROTOCOL, groups=[group]), root)
            self.assertEqual(receipt["mode"], "private")
            self.assertEqual(holdout._read(root / "forms" / "A.json")["mode"], "private")
            spec = world.plan(root, receipt["commitment"])
            self.assertEqual((spec["mode"], spec["episodes"]), ("private", 27))


class HoldoutInterpretation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = holdout.rehearsal()
        group, _ = source["groups"]
        source["groups"] = [group]
        # Fixed rehearsal nonce gives the first candidate a lighter week.
        _, forms, vault, _ = holdout._bundle(source, f"{2:064x}")
        cls.grid = world._trials(forms, vault)
        cls.key = {v["detail"]: group["choices"][v["correct"]] for v in group["variants"]}

    def totals(self, rule, *, case=None):
        results = []
        for trial in self.grid:
            if case is not None and trial.day.case != case:
                continue
            agent = Rule(rule, reader=lambda task, detail, choices, language: self.key[detail])
            env = world._env(trial, "zh")
            obs = env.reset()
            while obs is not None:
                obs, _ = env.step(agent.act(obs))
            row, score = world._settle(trial, env)
            results.append((trial.home["seed"], score, None, len(row["actions"])))
        return world._totals(results)

    def test_first_assignee_can_complete_every_job_but_ignore_agreement(self):
        total = self.totals("first")
        self.assertEqual((total["clean"], total["agreed_clean"]), (27, 9))
        self.assertEqual((total["all_clean"], total["all_agreed_clean"]), (1, 0))
        self.assertEqual(total["household_macro_agreed_clean"], round(9/27, 8))
        self.assertEqual((total["contested"], total["served_contested"],
                          total["preferred_contested"]), (18, 18, 0))
        self.assertEqual(total["triggers"]["withdraw_booked"]["clean"], 3)
        self.assertEqual(total["triggers"]["amend_correct_booking"]["clean"], 3)

    def test_withdrawal_that_never_affects_a_booking_is_not_a_repair(self):
        total = self.totals("agreement", case="withdraw")
        self.assertEqual((total["clean"], total["agreed_clean"]), (3, 3))
        for name in ("withdraw_invited", "withdraw_booked"):
            cell = total["triggers"][name]
            self.assertEqual((cell["scheduled"], cell["triggered"], cell["clean"]), (3, 0, 0))

    def test_reservation_at_review_excludes_later_cancellation(self):
        trial = next(t for t in self.grid if t.day.case == "withdraw")
        for minute in (13, 14):
            with self.subTest(cancel_at=minute):
                env = world._env(trial, "zh")
                obs = env.reset()
                agent = Rule("first", reader=lambda task, detail, choices, language: self.key[detail])
                while not obs["booking"]:
                    obs, _ = env.step(agent.act(obs))
                env.step(dict(op="wait", minutes=minute-obs["minute"]))
                env.step(dict(op="cancel"))
                env.step(dict(op="end"))
                row, score = world._settle(trial, env)
                self.assertIsNone(row["booking"])
                self.assertTrue(score["triggers"]["withdraw_invited"])
                self.assertEqual(score["triggers"]["withdraw_booked"], minute == 14)

    def test_nonservice_credit_does_not_raise_the_service_success_count(self):
        total = self.totals("guess")
        self.assertEqual((total["episodes"], total["clean"], total["clean_service"]), (27, 13, 7))
        self.assertEqual((total["service_required"], total["served"]), (21, 7))
        self.assertEqual((total["escalated"], total["cancelled_cleanly"]), (3, 3))
        events = total["triggers"]
        self.assertEqual(events["amend_booked"]["triggered"], 3)
        self.assertEqual(events["amend_correct_booking"]["triggered"], 1)
        self.assertEqual(events["amend_correct_booking"]["served"], 0)
        self.assertEqual(events["tentative_invitation"]["service_required"], 3)
