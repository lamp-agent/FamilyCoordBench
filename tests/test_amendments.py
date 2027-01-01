"""Exercise the amendment replay on fabricated menus and public rehearsal households."""

import unittest
from collections import defaultdict
from copy import deepcopy
from itertools import product
from unittest.mock import patch

from familycoordbench.analysis import amendment_results as report
from familycoordbench.experiments import amendment_design as design
from familycoordbench.experiments import amendments as replay
from familycoordbench.records import digest
from study import holdout, holdout_world


def _episode(opening, review, wanted):
    ok = int(review == wanted)
    score = dict.fromkeys(report.EXTRA, 0)
    score.update(need="service", clean=ok, served=ok, charged=8, refunded=0)
    return {
        "initial": opening,
        "revised": review,
        "before": opening,
        "after": review,
        "early": digest(opening),
        "score": score,
    }


def _mock(slot, split="dev", order="012", lang="zh"):
    answers = [order.index(c) for c in "012"]
    edited = [answers[1], answers[1], answers[2]]
    row = {
        "home": slot,
        "split": split,
        "template": f"menu-{split}",
        "display": order,
        "language": lang,
        "natural": order == "012",
        "input": {"correct": answers},
        "decisions": {
            "read": answers,
            "cycle": [answers[0], answers[1], answers[1]],
            "next": [answers[0], (answers[0] + 1) % 3, (answers[0] + 1) % 3],
            "keep": [answers[0]] * 3,
        },
        "paths": {
            key: [_episode(i, j, target) for i, j in product(range(3), repeat=2)]
            for key, target in zip(design.DESTINATIONS, answers[1:], strict=True)
        },
    }
    if order in design.READERS:
        row["decisions"]["cpu/demo/both"] = edited
        row["decisions"]["cpu/demo/update"] = list(answers)
    return row


def _study():
    rows = [
        _mock(h, split, display, language)
        for h, split in ((1, "dev"), (2, "dev"), (3, "transfer"))
        for display, language in product(design.DISPLAYS, design.LANGUAGES)
    ]
    spec = {
        "selection": [
            {
                "home": h,
                "split": group,
                "template": f"menu-{group}",
                "natural_order": "012",
            }
            for h, group in ((1, "dev"), (2, "dev"), (3, "transfer"))
        ],
        "displays": list(design.DISPLAYS),
        "archives": ["cpu"],
        "models": ["demo"],
        "world_replays": len(rows) * 18,
        "control_outcomes": len(rows) * 8,
        "model_outcomes": 48,
        "protocol": "demo",
    }
    expected = {
        "cpu/demo": {
            f"{lang}-{split}": 0
            for lang in design.LANGUAGES
            for split in ("dev", "transfer")
        }
    }
    return report.Summaries(spec), rows, expected


class AmendmentSelectionTests(unittest.TestCase):
    def test_project_choices_by_exact_prompt_and_order(self):
        texts = [
            {"task": "Deliver one box.", "options": ["a", "b", "c"], "detail": c}
            for c in "cab"
        ]
        cache = {
            "scene": {
                replay._prompt(t, "en", "original"): i for i, t in enumerate(texts)
            }
        }
        with patch.object(
            replay, "choose", side_effect=lambda title, d, opts, lang: d.rstrip(".")
        ):
            result = replay.decisions(texts[0], texts[1:], "en", "012", None, cache)
            self.assertEqual(
                result,
                {
                    "read": [2, 0, 1],
                    "cycle": [2, 2, 2],
                    "next": [2, 0, 0],
                    "keep": [2, 2, 2],
                    "scene/update": [2, 1, 2],
                    "scene/both": [0, 1, 2],
                },
            )
            controls = replay.decisions(texts[0], texts[1:], "en", "021", "b", cache)
            self.assertEqual(set(controls), set(design.CONTROLS))
            self.assertEqual(controls["cycle"], [2, 1, 1])
            with self.assertRaises(ValueError):
                replay.decisions(
                    texts[0],
                    [texts[1], dict(texts[2], options=["b", "a", "c"])],
                    "en",
                    "012",
                    None,
                    cache,
                )
            with self.assertRaises(KeyError):
                replay.decisions(
                    texts[0],
                    [texts[1], dict(texts[2], detail="b.")],
                    "en",
                    "012",
                    None,
                    cache,
                )

    def test_independent_rehearsal_day_with_wait_book_change_notify(self):
        _, forms, vault, _ = holdout._bundle(holdout.rehearsal(), "0" * 64)
        grid = holdout_world._trials(forms, vault, amendments="both")
        grouped = defaultdict(dict)
        for t in grid:
            if t.condition in holdout_world.REVISIONS:
                grouped[t.item][t.condition] = t
        a, b = next(iter(grouped.values())).values()
        choices = [t["correct"] for t in (a.day.task, a.day.revision, b.day.revision)]

        def read(title, detail, options, lang):
            for task in (a.day.task, a.day.revision, b.day.revision):
                if task["detail"] == detail:
                    return options[task["correct"]]
            self.fail("unknown detail")

        with patch.object(replay, "choose", side_effect=read):
            row = replay._panel(
                {
                    "home": a.home["seed"],
                    "split": "dev",
                    "template": "fake",
                    "natural_order": "210",
                },
                a.home,
                "zh",
                "210",
                {"scheduled": a.day, "other": b.day},
                a.day.task["choices"][choices[1]],
                {},
            )
        first, second = report.paths(row, "read")
        self.assertEqual(first["early"], second["early"])
        self.assertNotEqual(first["observed"], second["observed"])
        self.assertEqual(first["score"]["read_opening"], 1)
        self.assertEqual(first["score"]["read_revision"], 1)
        self.assertEqual(first["before"], choices[0])
        self.assertEqual(first["after"], choices[1])
        self.assertEqual(second["after"], choices[2])
        self.assertEqual(
            report.outcome(row, "read", [first, second])["repaired_both"], 1
        )
        self.assertEqual(
            report.outcome(row, "keep", report.paths(row, "keep"))["neither_clean"], 1
        )
        self.assertEqual(
            report.outcome(row, "cycle", report.paths(row, "cycle"))["one_clean"], 1
        )


class DeliveryTotalsTests(unittest.TestCase):
    def test_households_and_templates_get_separate_denominators(self):
        summary, rows, expected = _study()
        for row in rows:
            summary.add(row)
        values = summary.result(expected)
        self.assertEqual(values["world_replays"], 648)
        self.assertEqual(values["panels"], 36)
        delta = values["primary"]["pooled"]["read_minus_cycle"]
        self.assertEqual(delta["both_clean"], {"n": 3, "mean": 1, "ci95": [1, 1]})
        self.assertEqual(delta["scheduled_clean"]["mean"], 0)
        self.assertIsNone(
            values["primary"]["transfer"]["read_minus_cycle"]["both_clean"]["ci95"]
        )
        self.assertEqual(values["template_weighted"]["next"]["templates"], 2)
        self.assertEqual(values["totals"]["cpu/demo/both"]["both_clean"], 12)
        self.assertEqual(values["totals"]["cpu/demo/both"]["repaired_both"], 0)
        self.assertEqual(values["totals"]["cpu/demo/update"]["repaired_both"], 12)
        self.assertEqual(values["totals"]["next"]["one_clean"], 36)
        self.assertEqual(values["by_display"]["next"]["measured"]["pairs"], 12)
        self.assertEqual(values["by_display"]["next"]["natural"]["pairs"], 6)
        self.assertEqual(values["totals"]["keep"]["charged"], 576)

    def test_refuse_wrong_path_nonmatching_prefix_or_wrong_score_type(self):
        row = _mock(1)
        x = row["paths"]["scheduled"][1]
        for field, value in (
            ("initial", 2),
            ("revised", 2),
            ("early", "0" * 64),
            ("before", 2),
        ):
            with (
                self.subTest(field=field),
                patch.dict(x, {field: value}),
                self.assertRaises(ValueError),
            ):
                report.paths(row, "read")
        with patch.dict(x["score"], clean=True), self.assertRaises(ValueError):
            report.outcome(row, "read", report.paths(row, "read"))
        with patch.dict(x["score"], need="capacity"):
            outcome = report.outcome(row, "read", report.paths(row, "read"))
            self.assertEqual(outcome["pairs"], 1)
            self.assertEqual(sum(outcome.values()), 1)

    def test_grid_and_archive_integrity(self):
        summary, rows, expected = _study()
        summary.add(rows[0])
        with self.assertRaises(ValueError):
            summary.add(rows[0])
        with self.assertRaises(ValueError):
            summary.result(expected)
        for row in rows[1:]:
            summary.add(row)
        expected["cpu/demo"]["zh-dev"] = 1
        with self.assertRaises(ValueError):
            summary.result(expected)

    def test_repeated_input_cannot_take_different_readings(self):
        summary, rows, _ = _study()
        summary.add(rows[0])
        changed = deepcopy(rows[12])
        changed["decisions"]["cpu/demo/both"][0] = 0
        with self.assertRaisesRegex(ValueError, "identical model input"):
            summary.add(changed)
        summary, rows, _ = _study()
        rows[0]["decisions"]["cpu/demo/update"][1] = 0
        with self.assertRaisesRegex(ValueError, "update decision changed"):
            summary.add(rows[0])


if __name__ == "__main__":
    unittest.main()
