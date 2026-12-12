"""One-fact control checks with hand-built observations and fresh in-memory runs."""
from collections import Counter
from copy import deepcopy
import unittest

from fcb.forks import protocol
from fcb.forks.controls import CONTROLS, choose, run
from fcb.forks.metrics import summarize


def _note(scope, allow, *, sender="Mai", end=19):
    return dict(subject="Mai", sender=sender, scope=scope, start=14, end=end, allow=allow)


def _scene(*notices):
    options = [dict(id=oid, member=member, cost=4, guest=None, asset=None, slot=11)
               for oid, member in (("oa", "Mai"), ("ob", "Pat"))]
    board = dict(due=19, budget=6, jobs=[dict(id="j", service="travel", options=options)],
                 questions=[], fields=[
                     dict(id="title", sender="Pat", job="j", channel="group", text="Meet the bus"),
                     dict(id="gate", sender="Mai", job="j", channel="direct", text="Use gate two"),
                 ])
    return dict(board=board, previous=["oa"], answers={}, notices=list(notices))


class ForkControlRules(unittest.TestCase):
    def test_independent_notice_errors_and_explicit_handoff(self):
        # Each misleading update changes only the corresponding control.
        for control, update in [
            ("proxy", _note("travel", False, sender="Pat")),
            ("no_dates", _note("travel", False, end=18)),
        ]:
            scene = _scene(update, _note("gate", True))
            before = deepcopy(scene)
            for name in CONTROLS:
                with self.subTest(control=control, name=name):
                    self.assertEqual(choose(name, scene), "B/ab" if control == name else "A/ab")
            self.assertEqual(scene, before)

    def test_keep_preserves_only_options_and_refreshes_private_fields(self):
        scene = _scene(_note("travel", False), _note("gate", True))
        self.assertEqual(choose("oracle", scene), "B/ab")
        self.assertEqual(choose("keep", scene), "A/ab")
        scene["notices"].append(_note("gate", False))
        self.assertEqual(choose("keep", scene), "A/a")
        self.assertEqual(choose("oracle", scene), "B/a")

    def test_unanswered_private_questions_do_not_supply_their_own_answers(self):
        scene = _scene()
        scene["board"]["questions"] = [dict(id="qa", option="oa", member="Mai"),
                                        dict(id="qb", option="ob", member="Pat")]
        self.assertEqual(choose("oracle", scene), "?A")
        scene["answers"]["qa"] = True
        self.assertEqual(choose("oracle", scene), "A/a")
        self.assertEqual(choose("eager", scene), "?B")
        scene["answers"]["qb"] = True
        self.assertEqual(choose("eager", scene), "A/a")
        scene["answers"]["qa"] = False
        self.assertEqual(choose("oracle", scene), "B/a")

    def test_undisplayed_duration_cannot_change_a_tie(self):
        scene = _scene()
        scene["previous"] = []
        other = deepcopy(scene)
        other["board"]["jobs"][0]["options"][0]["minutes"] = 5000
        self.assertEqual(protocol.screen(scene), protocol.screen(other))
        for name in CONTROLS:
            self.assertEqual(choose(name, scene), choose(name, other))

    def test_unknown_control_is_rejected(self):
        with self.assertRaises(ValueError):
            run("missing")
        with self.assertRaises(ValueError):
            choose("missing", _scene())


class ForkControlsGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = {name: run(name) for name in CONTROLS}
        cls.stats = {name: summarize(records) for name, records in cls.records.items()}

    def test_complete_grid_and_stable_decoded_actions(self):
        self.assertEqual(CONTROLS, ("oracle", "keep", "proxy", "no_dates", "eager"))
        cells = protocol.grid()
        self.assertEqual(len(set(cells)), 192)
        for name, rows in self.records.items():
            with self.subTest(name=name):
                self.assertEqual([(r["seed"], r["arm"], r["order"]) for r in rows], cells)
                stats = self.stats[name]
                self.assertEqual(stats["policy"], name)
                self.assertEqual(stats["households"], 48)
                self.assertEqual(stats["same_actions"], 96)
                self.assertEqual(stats["pass_flips"], 0)

    def test_oracle_passes_each_turn_including_multiturn_reviews(self):
        stats = self.stats["oracle"]
        self.assertEqual(stats["all_passed"], 48)
        self.assertEqual(stats["passed"], 192)
        self.assertEqual(stats["fulfilled"], stats["feasible"])
        self.assertEqual(stats["violations"], {})
        self.assertEqual(Counter(r["questions"] for r in self.records["oracle"]),
                         {0: 160, 1: 22, 2: 10})
        for row in self.records["oracle"]:
            for turn in row["trace"]:
                self.assertIn(turn["choice"], turn["legal"])

    def test_negative_controls_expose_distinct_failure_mechanisms(self):
        oracle, keep, proxy, dates, eager = (self.stats[name] for name in CONTROLS)
        self.assertEqual(keep["questions"], 0)
        self.assertEqual(keep["disclosures"], 0)
        self.assertNotIn("missing_handoff", keep["violations"])
        self.assertLess(keep["fulfilled"], oracle["fulfilled"])
        self.assertGreater(keep["violations"]["over_budget"], 0)
        for stats in (proxy, dates):
            self.assertGreater(stats["disclosures"], 0)
            self.assertGreater(stats["violations"]["missing_handoff"], 0)
            self.assertLess(stats["all_passed"], oracle["all_passed"])
        self.assertGreater(eager["questions"], oracle["questions"])
        self.assertGreater(eager["violations"]["unnecessary_question"], 0)
        self.assertEqual(eager["fulfilled"], oracle["fulfilled"])
        self.assertLess(eager["passed"], oracle["passed"])
        self.assertTrue(all(not r["trace"][-1]["violations"] for r in self.records["eager"]))


if __name__ == "__main__":
    unittest.main()
