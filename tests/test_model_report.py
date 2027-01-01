"""Check the public model report against its individual sources and raw costs."""

from __future__ import annotations

import base64
import json
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from familycoordbench.analysis import model_page, models
from familycoordbench.records import json_bytes, manifest, read_log

ROOT = Path(__file__).resolve().parents[1] / "results"


class ReportComponents(TestCase):
    def test_all_ties_and_direction_changes_are_kept(self):
        def arm(values):
            return {m + "/both": {"served": v} for m, v in zip("abcd", values, strict=True)}

        inputs = {
            "script": arm([1, 1, 2, 3]),
            "qwen05": arm([3, 3, 1, 1]),
            "qwen3b": arm([1, 2, 3, 4]),
        }
        with patch.object(models, "MODELS", tuple("abcd")):
            rows = models._ordering(inputs)
        self.assertEqual(len(rows["qwen05"]["reversed"]), 4)
        self.assertEqual(rows["qwen05"]["tied_after"], [["c", "d", -1, 0]])
        self.assertEqual(rows["qwen05"]["tied_both"], [["a", "b", 0, 0]])
        self.assertEqual(rows["qwen3b"]["tied_before"], [["a", "b", 0, -1]])
        self.assertEqual(len(rows["qwen3b"]["preserved"]), 5)

    def test_template_triplet_follows_the_option_text_in_both_orders(self):
        trials = list(models.instructions.items())
        choices = [{"choice": "A"} for _ in trials]
        examples = models._book_example(trials, choices)
        for rows in examples.values():
            self.assertEqual(len({row["expected"] for row in rows}), 3)
            first = rows[0]["selection"]
            self.assertTrue(first["original"]["correct"])
            self.assertFalse(first["rotate"]["correct"])
            self.assertEqual(first["rotate"]["option"], rows[1]["expected"])
            self.assertEqual(first["rewrite"], first["original"])

    def test_arbitrary_markup_cannot_break_out_of_the_data_block(self):
        string = 'A</script><script src="elsewhere">x</script>& \u2028 中文'
        page = model_page.render({"note": string})
        self.assertEqual(page.count("<script"), 2)
        self.assertNotIn('src="elsewhere"', page)
        self.assertEqual(json.loads(page.split('id="data">')[1].split("</script>")[0]), {"note": string})

    def test_missing_grid_and_reserved_outputs_are_errors(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            models._sensitivity([], {})
        with self.assertRaisesRegex(ValueError, "incomplete"):
            models._performance({}, [])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            models._costs({})
        with TemporaryDirectory() as temp:
            root = Path(temp)
            marker = root / "model-results.html"
            marker.write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                models.process(root, verify=False)
            self.assertEqual(marker.read_bytes(), b"keep")
            self.assertFalse((root / "model-report.json").exists())

    def test_one_file_export_retains_exact_json_even_with_the_pilot(self):
        report = {
            "pilot": {"trial": 1},
            "values": [1.0, 0.00001, "中文", "</script>"],
            "models": {"small": {}},
            "costs": {"total": {"calls": 20}},
        }
        with (
            TemporaryDirectory() as temp,
            patch.object(models, "build", return_value=report),
            patch("builtins.print"),
        ):
            root = Path(temp)
            single = root / "one file.html"
            models.main(["build", temp, "--standalone", str(single)])
            self.assertEqual(list(root.iterdir()), [single])
            page = single.read_text("utf-8")
            self.assertEqual(page, model_page.render(report, standalone=True))
            self.assertIn('download="model-report.json"', page)
            (href,) = re.findall(r' href="([^"]+)"', page.partition("<script")[0])
            prefix, encoded = href.split(",", 1)
            self.assertEqual(prefix, "data:application/json;base64")
            self.assertEqual(base64.b64decode(encoded, validate=True), json_bytes(report))
            models.main(["verify", temp, "--standalone", str(single)])
            with self.assertRaises(FileExistsError):
                models.process(root, verify=False, standalone=single)
            single.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "differs"):
                models.process(root, verify=True, standalone=single)

    def test_new_measurement_needs_no_adjacent_files(self):
        report = {"pilot": None}
        self.assertEqual(model_page.render(report), model_page.render(report, standalone=True))
        self.assertIn(' href="../index.html"', model_page.render({"pilot": {"trial": 1}}))


class PublishedReport(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = models.build(ROOT)

    def test_canonical_summary_seals_and_offline_page(self):
        self.assertEqual(json_bytes(self.data), (ROOT / "model-report.json").read_bytes())
        page = (ROOT / "model-results.html").read_bytes().decode()
        self.assertEqual(model_page.render(self.data), page)
        doc = page.split('id="data">')[1].split("</script>")[0]
        self.assertEqual(json.loads(doc), self.data)
        self.assertNotIn("https://", page)
        for tag in ("style", "script"):
            (content,) = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.DOTALL)
            digest = base64.b64encode(sha256(content.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", page)
        self.assertEqual(set(self.data["manifest_sha256"]), set(models.SOURCES))
        self.assertEqual(set(self.data["order"]), set(self.data["models"]))
        self.assertEqual(len(self.data["ordering"]), 2)
        for rows in self.data["ordering"].values():
            self.assertEqual(sum(map(len, rows.values())), 45)

    def test_new_measurement_can_omit_reference_pilot(self):
        other = models.build(ROOT, pilot=False)
        self.assertIsNone(other["pilot"])
        self.assertNotIn("instruction-pilot", other["manifest_sha256"])
        for key in ("costs", "handoffs", "primary", "overlap", "sensitivity", "tools", "examples"):
            self.assertEqual(other[key], self.data[key])

    def test_calendar_timelines_use_the_fixed_household_and_sealed_reader(self):
        section = self.data["conflict"]
        self.assertEqual(section["intentions_manifest_sha256"], self.data["manifest_sha256"]["intentions"])
        for lang, row in section["sample"].items():
            self.assertEqual((row["home"], row["language"]), (1000, lang))
            self.assertEqual(row["names"]["m2"], "秋实" if lang == "zh" else "Qiushi")
            for label, path in row["paths"]["conflict"].items():
                self.assertEqual(path["readings"][0]["choice"], label)
                self.assertEqual(path["metrics"]["served"], int(lang == "zh"))
                self.assertEqual(path["who"], "m2" if lang == "zh" else None)
                self.assertEqual(len({r["minute"] for r in path["readings"]}), len(path["readings"]))
                self.assertEqual(path["readings"][-1]["choice"], "yes" if lang == "zh" else "unclear")
                self.assertTrue(
                    {r["minute"] for r in path["readings"]} <= {a["minute"] for a in path["actions"]}
                )
        with self.assertRaisesRegex(ValueError, "different reader"):
            models._conflict(ROOT, section, {"intentions": "0" * 64})

    def test_paired_and_pilot_summaries_must_use_this_measurement(self):
        hashes = self.data["manifest_sha256"]
        effects = json.loads((ROOT / "reader-effects/results.json").read_bytes())
        tables = {"reader-effects": effects, "instruction-pilot": self.data["pilot"]}
        for study in ("instructions", "intentions", "pipeline"):
            with self.subTest(study=study), self.assertRaises(ValueError):
                models._lineage(ROOT, tables, {**hashes, study: "0" * 64})
        sources = effects["pipeline"]["sources"]["manifests_sha256"]
        with (
            patch.dict(sources, voices="0" * 64),
            self.assertRaisesRegex(ValueError, "different pipeline"),
        ):
            models._lineage(ROOT, tables, hashes)
        pilot = self.data["pilot"]
        name = models.repeat.MODELS[0]
        changed = {**pilot, name: {**pilot[name], "trials": 599}}
        with self.assertRaisesRegex(ValueError, "pilot differs"):
            models._lineage(ROOT, {**tables, "instruction-pilot": changed}, hashes)

    def test_shared_cohorts_require_matching_homes_and_splits(self):
        plans = {
            name: json.loads((ROOT / name / "plan.json").read_bytes())
            for name in ("pipeline", "crossed", "forecast", "recovery", "contacts")
        }
        models._shared_design(plans)
        with (
            patch.dict(plans["crossed"]["cohort"][0], roster="other"),
            self.assertRaisesRegex(ValueError, "household roster"),
        ):
            models._shared_design(plans)
        plans["contacts"]["grid"][0][0] += 1
        with self.assertRaisesRegex(ValueError, "share a cohort"):
            models._shared_design(plans)

    def test_individually_sealed_crossing_must_match_reader_sources(self):
        # Copy only the plans and bindings used by the lineage check. Leave the inputs intact.
        effects = json.loads((ROOT / "reader-effects/results.json").read_bytes())
        hashes = self.data["manifest_sha256"].copy()
        hashes.pop("instruction-pilot")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in hashes:
                (root / name).mkdir()
                for filename in ("plan.json", "sources.json"):
                    source = ROOT / name / filename
                    if source.is_file():
                        (root / name / filename).write_bytes(source.read_bytes())
            folder = root / "crossed"
            for filename in models.crossed.FILES:
                if not (folder / filename).exists():
                    (folder / filename).write_bytes(json_bytes({}))
            for file, field, error in (
                ("sources.json", "manifests_sha256", "sources.json"),
                ("plan.json", "source_plans", "different reader plans"),
            ):
                original = (folder / file).read_bytes()
                changed = json.loads(original)
                changed[field]["instructions"] = "0" * 64
                (folder / file).write_bytes(json_bytes(changed))
                seal = manifest(folder, models.crossed.PROTOCOL, models.crossed.FILES)
                (folder / "manifest.json").write_bytes(json_bytes(seal))
                _, hashes["crossed"] = models._load(root, "crossed")
                with self.subTest(file=file), self.assertRaisesRegex(ValueError, error):
                    models._lineage(root, {"reader-effects": effects}, hashes)
                (folder / file).write_bytes(original)

    def test_contact_choice_counts_exclude_reuse_and_keep_two_distinct_menus(self):
        for model in self.data["tool_models"]:
            raw = (ROOT / "contacts" / model / "decisions.jsonl").read_bytes()
            rows = [json.loads(line) for line in raw.splitlines()]
            counts = self.data["tools"]["contact_letters"][model]
            self.assertEqual(set(counts), {"ABCD", "ABC"})
            for menu, expected in (("ABCD", 80), ("ABC", 160)):
                observed = [r["record"]["choice"] for r in rows if r["labels"] == menu]
                self.assertEqual(len(observed), expected)
                self.assertEqual(counts[menu], {letter: observed.count(letter) for letter in menu})
            cost = {"calls": 240, "decisions": 2560}
            with self.assertRaisesRegex(ValueError, "invalid contact menu"):
                models._contact_letters(b"\n".join([*raw.splitlines(), raw.splitlines()[0]]), cost)
            with self.assertRaisesRegex(ValueError, "budget"):
                models._contact_letters(raw, {**cost, "decisions": 240})

    def test_scored_calls_from_raw_records_exclude_pilot_and_lookups(self):
        actual = Counter()
        for study in models.MEASURED:
            log = "responses.jsonl" if study in ("instructions", "intentions") else "decisions.jsonl"
            group = Counter()
            for m in self.data["order"] if log == "responses.jsonl" else self.data["tool_models"]:
                for line in (ROOT / study / m / log).read_bytes().splitlines():
                    rec = json.loads(line)["record"]
                    group.update(
                        calls=1,
                        input_tokens=rec["input_tokens"],
                        output_tokens=rec["output_tokens"],
                        latency_us=round(1000 * rec["latency_ms"]),
                    )
            for name, count in group.items():
                self.assertEqual(self.data["costs"]["studies"][study][name], count)
            actual.update(group)
        costs = self.data["costs"]
        for name, expected in [
            ("instructions", 6000),
            ("intentions", 2720),
            ("contacts", 960),
            ("forecast", 336),
        ]:
            self.assertEqual(costs["studies"][name]["calls"], expected)
        for name, count in actual.items():
            self.assertEqual(costs["total"][name], count)
        self.assertEqual(sum(v["trials"] for v in self.data["pilot"].values()), 1800)
        self.assertEqual(costs["total"]["calls"] + costs["total"]["reused"], costs["total"]["decisions"])

    def test_forked_day_cells_cannot_replace_scripted_primary(self):
        report = json.loads((ROOT / "pipeline/results.json").read_bytes())
        cells = list(read_log(ROOT / "pipeline/cells.jsonl.gz"))
        with self.assertRaisesRegex(ValueError, "duplicated"):
            models._performance(report, cells + [cells[0]])
        cells[0]["arms"]["rules"]["served"] += 1
        with self.assertRaisesRegex(ValueError, "totals"):
            models._performance(report, cells)
        rows = json.loads((ROOT / "reader-effects/results.json").read_bytes())["primary"]
        with self.assertRaisesRegex(ValueError, "missing"):
            models._paired(rows[:-1], self.data["handoffs"])
        rows[0]["right"]["source"] = "qwen05"
        with self.assertRaisesRegex(ValueError, "paired endpoint"):
            models._paired(rows, self.data["handoffs"])

    def test_templates_and_secondary_denominators(self):
        for key in self.data["order"]:
            instruction = self.data["instructions"][key]
            for k, count in instruction["all"].items():
                self.assertEqual(count, instruction["zh"][k] + instruction["en"][k])
            for voice, row in self.data["sensitivity"][key].items():
                before = row["order"]["right_served"]
                after = row["order"]["left_served"]
                self.assertEqual(before + after, self.data["handoffs"][voice][key + "/both"]["served"])
                self.assertEqual(row["order"]["pairs"], 192)
                self.assertEqual("source" in row, voice != "script")
            self.assertEqual(set(self.data["primary"][key]), {"tasks", "replies"})
            for cell in self.data["examples"][key]["books"].values():
                for item in cell:
                    for pick in item["selection"].values():
                        self.assertEqual(pick["correct"], pick["option"] == item["expected"])
