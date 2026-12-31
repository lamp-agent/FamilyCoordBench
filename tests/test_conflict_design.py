"""The private scheduling conflict must surface only through the first text."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from familycoordbench.experiments import conflict_design as design
from familycoordbench.households.catalog import household
from familycoordbench.records import json_bytes


class CalendarDesign(TestCase):
    def test_grid_and_commitment(self):
        spec = design.plan()
        self.assertEqual((design.ROOT / "plan.json").read_bytes(), json_bytes(spec))
        self.assertEqual(spec["distinct_texts"], {"conflict": 8, "usual": 12})
        self.assertEqual(spec["usual"], {"yes": 95, "check": 25})
        self.assertEqual(spec["styles"], {"brief": 26, "warm": 34, "precise": 32, "cautious": 28})
        self.assertEqual(spec["paths"], 1920)
        self.assertEqual(spec["episodes"], 15360)
        self.assertEqual(spec["observations_per_calendar"], 480)

    def test_only_the_invitees_busy_interval_moves(self):
        example = design.pair(1000, "en")
        target = example["target"]
        ordinary = design.instance(1000, "en", "usual")
        busy = design.instance(1000, "en", "conflict", target)
        self.assertEqual(ordinary.agenda, busy.agenda)
        expected = deepcopy(ordinary.home)
        member = next(m for m in expected["members"] if m["id"] == target)
        member["busy"] = list(ordinary.agenda[0].interval)
        self.assertEqual(busy.home, expected)
        self.assertEqual(ordinary.home, household(1000))
        self.assertNotEqual(ordinary.home, busy.home)
        self.assertEqual(ordinary.reset(), busy.reset())
        self.assertEqual(example["texts"]["conflict"], "I'm busy then. Ask someone else.")

    def test_an_extra_public_cue_is_detected_despite_matching_reply_and_minute(self):
        original = design.instance

        def leaky(seed, language, calendar, target=None):
            env = original(seed, language, calendar, target)
            if calendar == "conflict":
                observe = env.observe

                def with_cue():
                    obs = observe()
                    if obs and any(e["type"] == "reply" for e in obs["events"]):
                        obs["cue"] = "calendar"
                    return obs

                env.observe = with_cue
            return env

        with patch.object(design, "instance", side_effect=leaky):
            with self.assertRaisesRegex(ValueError, "public history"):
                design.pair(1000, "zh")

    def test_no_default_writes_or_unrecognized_conditions(self):
        with self.assertRaisesRegex(ValueError, "volunteer"):
            design.instance(1000, "zh", "conflict")
        with self.assertRaisesRegex(ValueError, "unknown"):
            design.instance(1000, "en", "other")
        with TemporaryDirectory() as directory, patch.object(design, "plan", return_value={"test": 2}):
            with self.assertRaises(FileExistsError):
                design.prepare(Path(directory))
