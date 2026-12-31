"""Verify public projections, assignment invariance and bilingual handoff controls."""
from collections import Counter
from hashlib import sha256
from itertools import permutations
import json
import re
import unittest
from unittest.mock import patch

from familycoordbench.households import catalog as c


def digest(rows):
    return sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


class HouseholdCatalog(unittest.TestCase):
    def test_frozen_rosters_and_public_splits(self):
        homes = [c.household(s) for s in c.seeds()]
        self.assertEqual(digest(homes), "a08937b92ff2dc63734a526b815ff2b4f924d82e0393244a5809a520ea68326c")
        self.assertEqual(c.seeds(), tuple(range(1000, 1120)))
        self.assertTrue(set(c.seeds("dev")).isdisjoint(c.seeds("transfer")))
        shapes = set(h["kind"] for h in homes)
        self.assertEqual(len(shapes), 10)
        for split, n in (("dev", 8), ("transfer", 4)):
            selected = [h for h in homes if h["seed"] in c.seeds(split)]
            self.assertTrue(all(h["split"] == split for h in selected))
            self.assertEqual(Counter(h["kind"] for h in selected), {shape: n for shape in shapes})
        self.assertEqual({len({m["residence"] for m in h["members"]}) for h in homes}, {1, 2, 3})
        for h in homes:
            self.assertEqual(len(h["members"]), 4)
            for field in ("name", "name_en", "id", "role", "role_en"):
                self.assertEqual(len({m[field] for m in h["members"]}), 4)
            for m in h["members"]:
                self.assertIn(m["style"], c.STYLES)
                self.assertIn(m["delay"], (1, 2, 3))
                self.assertIn(m["capacity"], range(2, 6))
                self.assertIn(m["preference"], c.SERVICES)
                a, b = m["awake"]
                x, y = m["busy"]
                self.assertTrue(0 <= a <= x < y <= b <= 1440)

    def test_public_views_are_allowlists_and_edits_are_local(self):
        member = c.household(1000)["members"][0]
        view = c.public_profile(member)
        self.assertEqual(set(view), set("id name name_en role role_en residence preference".split()))
        member.update(awake=[0, 1], busy=[0, 1], delay=99, capacity=0, style="other", hidden="test")
        self.assertEqual(view, c.public_profile(member))
        self.assertNotEqual(c.household(1000)["members"][0]["awake"], member["awake"])
        task = c.task_for(1000, 0)
        visible = c.public_task(task)
        self.assertEqual(set(visible), set(
            "service task task_en remote travel fee resource duration choices choices_en".split()))
        self.assertEqual(visible, c.public_task(dict(task, reason="test", correct=999, hidden="test")))
        visible["choices"][0] = "edited"
        self.assertNotEqual(visible, c.public_task(task))
        task["choices_en"].clear()
        self.assertEqual(len(c.task_for(1000, 0)["choices_en"]), 3)

    def test_tasks_isolate_different_decisions_in_each_service(self):
        tasks = c.templates()
        self.assertEqual(len(tasks), len(c._CARDS))
        self.assertEqual(len(tasks), 25)
        for field in ("id", "task", "task_en", "reason", "reason_en"):
            self.assertEqual(len({t[field] for t in tasks}), 25)
        mechanisms = {"dev": {"quantity", "mark", "time"}, "transfer": {"position", "fallback"}}
        for split in c.SPLITS:
            self.assertEqual(Counter((t["mechanism"], t["service"]) for t in c.templates(split)),
                             {(m, s): 1 for m in mechanisms[split] for s in c.SERVICES})
        for t in tasks:
            self.assertEqual(t["remote"], t["travel"] == 0)
            self.assertGreater(t["duration"], 0)
            self.assertGreaterEqual(t["fee"], 0)
            self.assertIn(t["resource"], ("none", "car", "bike", "desk", "key"))

    def test_private_fact_and_display_order_vary_independently(self):
        cards = [v for t in c.templates() for v in c.variants(t["id"])]
        self.assertEqual(digest(cards), "1f3511965cf7c4da99a9bb8ebd5aebb53e851969bde2aa0c41b6654c4677e29c")
        for t in c.templates():
            rows = c.variants(t["id"])
            self.assertIn(t, rows)
            self.assertEqual({r["correct"] for r in rows}, {0, 1, 2})
            self.assertEqual(len({digest(c.public_task(r)) for r in rows}), 1)
            self.assertEqual(len({digest({k: v for k, v in r.items()
                                         if k not in ("detail", "detail_en", "correct")}) for r in rows}), 1)
            for suffix in ("", "_en"):
                self.assertEqual(len({r["detail" + suffix] for r in rows}), 3)
                self.assertEqual(len(set(t["choices" + suffix])), 3)
            for order in permutations(range(3)):
                for row in rows:
                    permuted = c.reorder(row, order)
                    for key in ("choices", "choices_en"):
                        self.assertEqual(permuted[key], [row[key][i] for i in order])
                        self.assertEqual(permuted[key][permuted["correct"]], row[key][row["correct"]])

    def test_quantities_and_times_agree_with_instructions_in_both_languages(self):
        rates = {"books": (2, 1), "tables": (1, 4), "paper": (1, 10), "frames": (3, 1), "choir": (5, 1)}
        offsets = {"museum": -15, "pottery": -60, "supper": -20, "tickets": 30, "sprinkler": -15}

        def number(text):
            return int(re.search(r"\d+", text).group())

        def clock(text):
            h, m = re.search(r"(\d+):(\d+)", text).groups()
            return int(h) * 60 + int(m)

        for card in c.templates("dev"):
            key = card["id"]
            for row in c.variants(key):
                for suffix in ("", "_en"):
                    expected = row["choices" + suffix][row["correct"]]
                    detail = row["detail" + suffix]
                    if card["mechanism"] == "quantity":
                        n, d = rates[key]
                        self.assertEqual(d * number(expected), n * number(detail))
                    if card["mechanism"] == "time":
                        self.assertEqual(clock(expected), clock(detail) + offsets[key])

    def test_complete_rounds_expose_all_variants_for_both_splits(self):
        for split in c.SPLITS:
            for service in (None, *c.SERVICES):
                pool = {t["id"] for t in c.templates(split) if service in (None, t["service"])}
                n = len(pool)
                # Exercise three full rounds of both broad and filtered selections.
                for seed in c.seeds(split)[:3]:
                    rounds = [[c.task_for(seed, i + j * n, service) for i in range(n)] for j in range(3)]
                    self.assertEqual({t["id"] for t in rounds[0]}, pool)
                    for triple in zip(*rounds, strict=True):
                        self.assertEqual(len({digest(c.public_task(t)) for t in triple}), 1)
                        self.assertEqual({t["correct"] for t in triple}, {0, 1, 2})
                        self.assertEqual({t["split"] for t in triple}, {split})

    def test_assignment_survives_source_reordering(self):
        before = [c.household(s) for s in c.seeds()]
        turns = [c.task_for(s, 0) for s in c.seeds()]
        self.assertEqual(digest(turns), "eddff867a22f0ce19d877e978ee6aacedb7d795d579afb6210fb625f4cf5bec6")
        reordered = {k: (name, en, roles[::-1]) for k, (name, en, roles) in reversed(c._KINDS.items())}
        with patch.multiple(c, _KINDS=reordered, _NAMES=dict(reversed(c._NAMES.items())),
                            _CARDS=c._CARDS[::-1], SERVICES=c.SERVICES[::-1], STYLES=c.STYLES[::-1]):
            self.assertEqual(c._GRID, c._assign())
            self.assertEqual(before, [c.household(s) for s in c.seeds()])
            self.assertEqual(turns, [c.task_for(s, 0) for s in c.seeds()])

    def test_no_unrecognized_splits_or_index_coercions(self):
        for seed in (999, 1120, True, 1000.0, "1000", None):
            with self.assertRaises(ValueError):
                c.household(seed)
        for index in (-1, 0.0, False, "1"):
            with self.assertRaises(ValueError):
                c.task_for(1000, index)
        for factory in (c.seeds, c.templates):
            with self.assertRaises(ValueError):
                factory("private")
        with self.assertRaises(ValueError):
            c.task_for(1000, 0, "other")
        with self.assertRaises(ValueError):
            c.variants("other")
        for order in ((0, 1), (2, 2, 0), (False, 1, 2), (0, 1, 3)):
            with self.assertRaises(ValueError):
                c.reorder(c.templates()[0], order)
