"""Every visible contrast should lead back to the paired reading and its script."""

import json
from pathlib import Path
from unittest import TestCase

from familycoordbench.analysis import reply_cards, reply_page
from familycoordbench.experiments.cpu_replies import CELLS, PAIR
from familycoordbench.records import read_log
from tests.test_review_cards import Page

ROOT = Path(__file__).resolve().parents[1] / "results"
STUDY = ROOT / "cpu-replies"


class ReplyCardsTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = reply_cards.build(ROOT)
        cls.homes = {h["id"]: i for i, h in enumerate(cls.data["homes"])}
        cls.cards = {c["key"]: c for c in cls.data["cards"]}
        cls.spec = json.loads((STUDY / "plan.json").read_bytes())

    def test_every_lookup_can_be_traced_to_a_scripted_line(self):
        self.assertEqual(self.spec["comparison_sha256"], PAIR)
        self.assertEqual(len(self.homes), 120)
        self.assertEqual(self.data["compared"], 960)
        self.assertEqual(len(self.cards), 41)
        changes = set()
        for m in self.spec["menus"]:
            source = self.data["script"][m["language"]]
            for i, pair in enumerate(
                zip(m["readings"]["W"], m["readings"]["L"], strict=True)
            ):
                key = f"{m['model']}/{m['language']}/{m['order']}/{i}"
                if pair[0] == pair[1]:
                    self.assertNotIn(key, self.cards)
                else:
                    changes.add(key)
                    slide = self.cards[key]
                    self.assertEqual(slide["answers"], {"W": pair[0], "L": pair[1]})
                    self.assertEqual(
                        source[i][int(m["language"] == "en")],
                        self.spec["texts"][m["language"]][i],
                    )
                    self.assertEqual(set(slide["blocks"]), set(CELLS))
        self.assertSetEqual(changes, set(self.cards))

    def test_controls_and_swaps_for_each_home(self):
        samples = 0
        for row in read_log(STUDY / "episodes.jsonl.gz"):
            prefix = "/".join(row[k] for k in ("model", "language", "order"))
            slot = self.homes[row["home"]]
            self.assertEqual(self.data["homes"][slot]["need"], row["need"])
            for i, pair in row["replacements"].items():
                card = self.cards[prefix + "/" + i]
                for cell, changed in pair.items():
                    ids = card["blocks"][cell]["pairs"][slot]
                    for idx, run in zip(
                        ids, (row["controls"][cell], changed), strict=True
                    ):
                        source = row["paths"][run["path"]]
                        view = self.data["traces"][idx]
                        for field in (
                            "served",
                            "complete",
                            "clean",
                            "denied",
                            "wrong_notices",
                            "asks",
                        ):
                            self.assertEqual(view[field], source["scores"][field])
                        self.assertEqual(
                            [r[:3] for r in view["replies"]], source["replies"]
                        )
                        self.assertEqual(
                            [[i, k] for _, _, i, k in view["replies"] if k is not None],
                            run["readings"],
                        )
                        self.assertEqual(
                            [a[1] for a in view["actions"]],
                            [a["action"]["op"] for a in source["actions"]],
                        )
                    samples += 1
        self.assertEqual(samples, self.spec["replacement_runs"])

    def test_home_with_one_success_and_two_further_invitations(self):
        card = self.cards["qwen3b/en/rotate/8"]
        self.assertEqual(self.data["script"]["en"][8][1], "I'll do it.")
        ids = card["blocks"]["WW"]["pairs"][self.homes[1119]]
        a, b = (self.data["traces"][i] for i in ids)
        self.assertEqual(a["replies"][0][:3], b["replies"][0][:3])
        self.assertEqual([x["replies"][0][-1] for x in (a, b)], ["yes", "unclear"])
        self.assertEqual([a["asks"], b["asks"]], [1, 3])
        self.assertEqual([a["served"], b["served"]], [1, 0])
        self.assertEqual([a["charged"], b["charged"]], [15, 0])

    def test_original_homes_stay_in_the_denominator(self):
        card = self.cards["qwen3b/en/rotate/8"]
        for cell, before, after, reads in (
            ("WW", 33, 0, 57),
            ("LL", 0, 35, 69),
            ("WL", 0, 33, 69),
            ("LW", 35, 0, 57),
        ):
            group = card["blocks"][cell]["totals"]
            service = group["service"]
            self.assertEqual((service["homes"], group["other"]["homes"]), (96, 24))
            self.assertEqual((service["reach"], service["reads"]), (57, reads))
            self.assertEqual(
                (service["before"]["served"], service["after"]["served"]),
                (before, after),
            )
            self.assertEqual(service["same"] + service["lost"] + service["gained"], 96)

    def test_handled_cancellations_can_still_change_compliance_and_interruptions(self):
        totals = self.cards["smol360/en/rotate/14"]["blocks"]["WW"]["totals"]["other"]
        self.assertEqual([totals[t]["complete"] for t in ("before", "after")], [24, 24])
        self.assertEqual([totals[t]["clean"] for t in ("before", "after")], [22, 20])
        self.assertEqual([totals[t]["denied"] for t in ("before", "after")], [2, 5])
        qwen = self.cards["qwen3b/en/rotate/8"]["blocks"]["WW"]["totals"]["other"]
        self.assertEqual([qwen[t]["asks"] for t in ("before", "after")], [37, 48])
        self.assertEqual(qwen["changed"], 9)

    def test_display_script_rejects_wrong_reading_position(self):
        path = {"actions": [], "replies": [[3, "m0", 2]]}
        with self.assertRaisesRegex(ValueError, "another position"):
            reply_cards._visible(path, {"readings": [[3, "yes"]]})

    def test_html_keeps_original_script_text_in_data(self):
        for standalone in (False, True):
            page = Page()
            data = {"script": {"en": ["</script><b>Reply & 拒绝</b>"]}}
            page.feed(reply_page.render(data, standalone=standalone))
            self.assertEqual(page.payload, dict(data, standalone=standalone))
            self.assertEqual(len(page.ids), len(set(page.ids)))
            self.assertFalse(any("src" in script for script in page.scripts))
            for name in (
                "home",
                "house",
                "base",
                "traces",
                "matrix",
                "service",
                "other",
                "skip",
                "back",
            ):
                self.assertIn(name, page.ids)
