"""Keep every compared checkpoint, pairing and denominator in both languages."""

import json
import re
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from familycoordbench.analysis import paired_outcomes, portability, replicates
from familycoordbench.analysis import portability_tables as tables
from familycoordbench.analysis.models import MEASURED, MODELS
from familycoordbench.experiments.recovery import MODELS as ACTORS

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "results/cpu-comparison/comparison.json"


def synthetic_calls(left, right):
    def cost(n):
        return dict(
            dict.fromkeys(replicates.COSTS, 0), calls=n, decisions=n, input_tokens=n
        )

    counts = replicates._differences(left, right)
    counts.update(left_cost=cost(len(left)), right_cost=cost(len(right)))
    return counts, portability._changes(left, right, counts)


class SummaryChecks(TestCase):
    """Use Windows self-pairs and synthetic calls, independent of a second run."""

    @classmethod
    def setUpClass(cls):
        def record(score=1, tokens="old", ids=(1, 2)):
            return {
                "choice": "A" if score >= 0 else "B",
                "logits": {"A": score, "B": 0},
                "label_ids": dict(zip("AB", ids, strict=True)),
                "tokens_sha256": tokens,
                "input_tokens": 1,
            }

        cls.one = {("a", "AB"): record()}
        left = {(k, "AB"): record() for k in "abcdef"}
        right = {
            ("a", "AB"): record(),
            ("b", "AB"): record(-1),
            ("c", "AB"): record(-100, tokens="new"),
            ("d", "AB"): record(ids=(3, 4)),
            ("e", "AB"): record(10, tokens="new", ids=(3, 4)),
            ("g", "AB"): record(),
            ("h", "AB"): record(),
        }
        counts, changes = synthetic_calls(left, right)
        studies, drift = {}, {}
        for study in MEASURED:
            roster = MODELS if study in replicates.DEFAULT else ACTORS
            models = {m: deepcopy(counts) for m in roster}
            studies[study] = {
                "models": models,
                "totals": replicates._totals(models.values()),
            }
            drift[study] = {m: deepcopy(changes) for m in roster}
        root = ROOT / "results"
        cls.report = {
            "calls": {
                "studies": studies,
                "totals": replicates._totals([s["totals"] for s in studies.values()]),
            },
            "differences": drift,
            "comparable_totals": {
                "same_tokens_and_ids": 64,
                "identical_scores": 32,
                "changed_scores": 32,
                "changed_winners": 32,
                "max_abs_logit_change": 2,
            },
            "outcomes": paired_outcomes.compare(root, root),
            "evidence": None,
        }

    def test_partial_overlap_different_sizes_and_disjoint_menus(self):
        # The maximum across all calls is 101. Only 2 survives the token and ID checks.
        self.assertEqual(self.report["calls"]["totals"]["max_abs_logit_change"], 101)
        tables.validate(self.report)
        item = self.one["a", "AB"]
        for right in (
            self.one,
            {("a", "BA"): item},
            {("a", "AB"): dict(item, tokens_sha256="different")},
        ):
            tables._validate_changes(*synthetic_calls(self.one, right))

    def test_reject_inconsistent_subsets_exceptions_and_combined_totals(self):
        for mutate in (
            lambda row: row.update(changed_winners=0),
            lambda row: row.update(changed_scores=0, identical_scores=2),
            lambda row: row.update(identical_scores=2),
            lambda row: row.update(max_abs_logit_change=0),
            lambda row: row["details"].pop(),
            lambda row: row["details"][0]["right"].update(letter="A"),
            lambda row: row["details"][1].update(difference="labels"),
        ):
            report = deepcopy(self.report)
            mutate(report["differences"]["contacts"]["qwen05"])
            with self.assertRaisesRegex(ValueError, "winner|comparable"):
                tables.render(report)
        for key in self.report["comparable_totals"]:
            report = deepcopy(self.report)
            report["comparable_totals"][key] += 1
            with self.assertRaisesRegex(ValueError, "combined comparable"):
                tables.render(report)

    def test_weighted_changes_and_fixed_forecast_ceilings(self):
        report = deepcopy(self.report)
        loss = report["outcomes"]["contacts"]["qwen05"]["regret"]
        loss.update(left=1280, right=1400)
        with self.assertRaisesRegex(ValueError, "contacts"):
            tables.validate(report)
        loss.update(higher=1, same=19)
        tables.validate(report)
        forecast = report["outcomes"]["forecast"]["qwen05"]
        credit, gap = forecast["clean_credit"], forecast["clean_gap"]
        credit.update(left=9000, right=9001)
        gap.update(left=1000, right=999, lower=1, same=1439)
        with self.assertRaisesRegex(ValueError, "forecast"):
            tables.validate(report)
        credit.update(higher=1, same=1439)
        tables.validate(report)
        for mutation in ({"right": 998}, {"higher": 1, "lower": 2, "same": 1437}):
            with self.assertRaisesRegex(ValueError, "credit and gap"):
                tables._validate_forecast(
                    dict(forecast, clean_gap=dict(gap, **mutation))
                )


class RepeatedMeasurements(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = DATA.read_bytes()
        cls.report = json.loads(cls.raw)

    def test_all_32_call_groups_and_68_paired_endpoints(self):
        got = self.report
        self.assertEqual(set(got["outcomes"]), {*MEASURED, "pipeline"})
        numbers = {
            "instructions": (50, 1),
            "intentions": (48, 1),
            "pipeline": (384, 1),
            "recovery": (20, 1),
            "forecast": (1440, 10),
            "contacts": (20, 64),
        }
        count = 0
        for key, panel in got["outcomes"].items():
            units, weight = numbers[key]
            expected = (
                set(ACTORS)
                if key in ("contacts", "recovery", "forecast")
                else set(MODELS)
            )
            self.assertEqual(set(panel), expected)
            for values in panel.values():
                for name, row in values.items():
                    count += 1
                    self.assertIn(name, tables.ENDPOINTS)
                    self.assertEqual(
                        (row["units"], row["weight"], row["total"]),
                        (units, weight, units * weight),
                    )
                    self.assertEqual(row["higher"] + row["lower"] + row["same"], units)
                    self.assertEqual(
                        row["higher_is_better"],
                        int(name != "regret" and not name.endswith("_gap")),
                    )
                    if weight == 1:
                        self.assertEqual(
                            row["right"] - row["left"], row["higher"] - row["lower"]
                        )
        self.assertEqual(count, 68)
        self.assertEqual(sum(len(panel) for panel in got["differences"].values()), 32)

    def test_comparable_subset_and_exceptions(self):
        report = self.report
        calls = report["calls"]["totals"]
        totals = report["comparable_totals"]
        self.assertEqual(
            totals["identical_scores"] + totals["changed_scores"],
            totals["same_tokens_and_ids"],
        )
        self.assertLessEqual(totals["changed_winners"], totals["changed_scores"])
        self.assertLessEqual(totals["same_tokens_and_ids"], calls["common"])
        for side in ("left", "right"):
            self.assertEqual(
                calls[side + "_cost"]["calls"], calls["common"] + calls[side + "_only"]
            )
            self.assertEqual(calls[side + "_cost"]["output_tokens"], 0)
        items = [
            i
            for panel in report["differences"].values()
            for v in panel.values()
            for i in v["details"]
        ]
        self.assertEqual(sum(i["right"] is None for i in items), calls["left_only"])
        self.assertEqual(sum(i["left"] is None for i in items), calls["right_only"])
        flips = [
            i
            for i in items
            if i["left"] and i["right"] and i["left"]["letter"] != i["right"]["letter"]
        ]
        self.assertEqual(len(flips), calls["choice_changed"])
        self.assertTrue(
            all(i[side]["margin"] >= 0 for i in flips for side in ("left", "right"))
        )

    def test_only_menu_cache_hits_count_as_reused_calls(self):
        page = tables.render(self.report)
        for study in ("Instructions", "Replies"):
            lines = [r for r in page.splitlines() if r.startswith("| " + study + " |")]
            self.assertEqual(lines[1].split("|")[3].strip(), "—")
        self.assertIn("272 calls cover 288 slots", page)

    def test_dropped_models_or_metrics_and_changed_units_block_export(self):
        def remove_metric(report):
            for item in report["outcomes"]["forecast"].values():
                del item["clean_gap"]

        for mutation in (
            lambda r: r["differences"]["instructions"].pop("qwen05"),
            lambda r: r["calls"]["studies"]["recovery"]["models"].pop("smol360"),
            lambda r: r["outcomes"]["pipeline"].pop("qwen3_4"),
            lambda r: r["outcomes"]["contacts"]["qwen05"]["regret"].update(weight=1),
            lambda r: r["outcomes"]["recovery"]["qwen05"]["both_clean_rotate"].update(
                total=40
            ),
            lambda r: r["calls"]["totals"].update(common=0),
            remove_metric,
        ):
            report = deepcopy(self.report)
            mutation(report)
            with self.assertRaises(ValueError):
                tables.render(report)

    def test_both_languages_use_the_same_measurements(self):
        self.assertIsNotNone(self.report["evidence"])
        tables.process(ROOT / "docs", self.report, verify=True)
        rows = []
        for file in tables.NAMES:
            page = (ROOT / "docs" / file).read_text("utf8")
            self.assertIn(sha256(self.raw).hexdigest(), page)
            self.assertEqual(len(re.findall(r"^### ", page, flags=re.MULTILINE)), 6)
            cells = [
                re.findall(r"[\d.,/+-]+", r)
                for r in page.splitlines()
                if r.startswith("| ") and re.search(r"\d", r)
            ]
            self.assertEqual(len(cells), 6 + 6 + 33 + 68)
            rows.append(cells)
        self.assertEqual(rows[0], rows[1])

    def test_export_for_another_team_omits_reference_environment_labels(self):
        report = deepcopy(self.report)
        report["evidence"] = None
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            tables.process(folder, report, verify=False)
            tables.process(folder, report, verify=True)
            self.assertNotIn("Windows", (folder / tables.NAMES[0]).read_text("utf8"))
            with self.assertRaises(FileExistsError):
                tables.process(folder, report, verify=False)
            (folder / tables.NAMES[1]).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                tables.process(folder, report, verify=True)
