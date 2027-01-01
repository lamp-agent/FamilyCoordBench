"""Check paired review navigation from archived state to a visible choice."""

from __future__ import annotations

import json
from copy import deepcopy
from html.parser import HTMLParser
from pathlib import Path
from unittest import TestCase

from familycoordbench.analysis import review_cards, review_page
from familycoordbench.experiments.review_design import ARMS, BRANCHES
from familycoordbench.experiments.review_window import episode
from familycoordbench.records import read_log

ROOT = Path(__file__).resolve().parents[1] / "results"


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.scripts = []
        self.payload = None
        self.reading = False

    def handle_starttag(self, tag, attrs):
        args = dict(attrs)
        if "id" in args:
            self.ids.append(args["id"])
        if tag == "script":
            self.scripts.append(args)
            self.reading = args.get("id") == "dataset"

    def handle_endtag(self, tag):
        if tag == "script":
            self.reading = False

    def handle_data(self, text):
        if self.reading:
            self.payload = json.loads(text)


class ReviewCardsTests(TestCase):
    @classmethod
    def setUpClass(cls):
        folder = ROOT / "review-window"
        cls.spec = json.loads((folder / "plan.json").read_bytes())
        cls.sample = next(read_log(folder / "episodes.jsonl.gz"))
        cls.row = cls.spec["selection"][0]
        histories = json.loads((ROOT / "history-forecasts.json").read_bytes())
        source = next(
            item
            for item in histories["households"]
            if item["home"] == cls.sample["home"] and item["language"] == "zh"
        )
        cls.events = {e["day"]: e for e in source["events"]}

    def test_replay_one_history_including_observations_and_actions(self):
        result = episode(self.row)
        self.assertEqual(json.loads(json.dumps(result)), self.sample)
        self.assertEqual(
            review_cards._card(result, self.events),
            review_cards._card(self.sample, self.events),
        )
        for arm in ARMS:
            self.assertEqual(
                len(
                    {cell[arm]["before_review"] for cell in result["branches"].values()}
                ),
                1,
            )
        with self.assertRaisesRegex(ValueError, "wrong household"):
            episode(dict(self.row, day=self.row["day"] - 1))

    def test_slots_remain_aligned_with_reordered_options_and_people(self):
        card = review_cards._card(self.sample, self.events)
        self.assertEqual(card["original"], BRANCHES.index(self.sample["original"]))
        self.assertLess(card["previous"][0], card["day"])
        self.assertIn(card["owner"], card["people"])
        for i, label in enumerate(BRANCHES):
            for j, policy in enumerate(ARMS):
                row = self.sample["branches"][label][policy]
                view = card["traces"][card["cells"][i][j]]
                self.assertEqual(len(view["steps"]), len(row["actions"]))
                self.assertEqual(len(view["replies"]), len(row["visible_replies"]))
                for key in (
                    "need",
                    "asks",
                    "unused_asks",
                    "served",
                    "charged",
                    "wrong_notices",
                ):
                    self.assertEqual(view[key], row["score"][key])
                self.assertEqual(
                    row["target"], card["options"][i - 1][0] if i else None
                )
                if row["booking"]:
                    self.assertEqual(
                        card["options"][view["picked"]][0], row["booking"]["choice"]
                    )
                else:
                    self.assertEqual(view["picked"], -1)

    def test_reply_variants_and_wait_duration_remain_traceable(self):
        card = review_cards._card(self.sample, self.events)
        captions = review_cards._captions([card])
        self.assertTrue(captions)
        for trace in card["traces"]:
            for _, _, reply in trace["replies"]:
                self.assertTrue(captions[reply].isascii())
            for _, action, _, _, duration in trace["steps"]:
                if action == "wait":
                    self.assertGreater(duration, 0)
                else:
                    self.assertIsNone(duration)
        card["traces"][0]["replies"].append([0, "m0", "different phrase"])
        with self.assertRaisesRegex(ValueError, "missing English reply"):
            review_cards._captions([card])

    def test_reject_stale_forecast_and_misleading_trace(self):
        changed = deepcopy(self.events)
        changed[self.sample["day"]]["confirmed_choice"] = "invalid"
        with self.assertRaisesRegex(ValueError, "original review"):
            review_cards._card(self.sample, changed)
        stale = deepcopy(self.sample)
        stale["history"]["previous_outcome"] = stale["history"]["forecast"]["status"]
        with self.assertRaisesRegex(ValueError, "prior public decisions"):
            review_cards._card(stale, self.events)
        for key, value, message in (
            ("actions", -1, "action count"),
            ("who", "unexpected", "booking owner"),
        ):
            item = deepcopy(self.sample)
            item["branches"]["cancel"]["ask"]["score"][key] = value
            with self.assertRaisesRegex(ValueError, message):
                review_cards._card(item, self.events)
        item = deepcopy(self.sample)
        item["branches"]["confirm_1"]["ask"]["target"] = None
        with self.assertRaisesRegex(ValueError, "confirmed option"):
            review_cards._card(item, self.events)

    def test_no_remote_scripts_or_duplicate_targets(self):
        data = {"homes": [{"text": "</script><b>&中文"}]}
        for standalone in (False, True):
            page = Page()
            page.feed(review_page.render(data, standalone=standalone))
            self.assertEqual(len(page.ids), len(set(page.ids)))
            self.assertEqual(len(page.scripts), 2)
            self.assertFalse(any("src" in script for script in page.scripts))
            self.assertEqual(page.payload, dict(data, standalone=standalone))
            for key in (
                "skip",
                "decide",
                "early",
                "late",
                "outcomes",
                "limits",
                "status",
            ):
                self.assertIn(key, page.ids)
