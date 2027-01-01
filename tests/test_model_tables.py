"""Check the bilingual study appendix against the two published summaries."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from familycoordbench.analysis import tables

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


class NumericAppendix(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = (RESULTS / "model-report.json").read_bytes()
        cls.trajectory = (RESULTS / "carryover/results.json").read_bytes()
        cls.models = json.loads(cls.report)
        cls.month = json.loads(cls.trajectory)

    def test_both_languages_have_the_same_measurements(self):
        first, second = [(ROOT / "docs" / p).read_text("utf8") for p in tables.NAMES]
        for zh, doc in enumerate((first, second)):
            self.assertEqual(doc, tables.render(self.models, self.month, zh=bool(zh)))
            self.assertIn(sha256(self.report).hexdigest(), doc)
            self.assertIn(sha256(self.trajectory).hexdigest(), doc)
            self.assertEqual(len(re.findall(r"^## \d+\.", doc, re.MULTILINE)), 10)
            self.assertNotRegex(doc, r"\b(?:nan|NaN|None|inf|undefined)\b")

        def data_rows(doc):
            rows = []
            for block in doc.split("\n\n"):
                lines = block.splitlines()
                if not block.startswith("|"):
                    continue
                count = lines[0].count("|")
                self.assertTrue(all(line.count("|") == count for line in lines))
                for row in lines[2:]:
                    rows.append([c.strip() for c in row.split("|")[2:-1] if re.search(r"\d", c)])
            return rows

        self.assertEqual(data_rows(first), data_rows(second))

    def test_costs_include_only_the_studies_each_checkpoint_performed(self):
        doc = tables.render(self.models, self.month)
        table = doc.split("| Checkpoint | Studies | Calls | Menu reuse | Input tokens | Minutes |")[1]
        rows = [line.split("|")[2:-1] for line in table.split("\n\n")[0].strip().splitlines()[1:]]
        self.assertEqual(len(rows), 10)
        self.assertEqual(sorted(int(r[0]) for r in rows), [2] * 6 + [5] * 4)
        self.assertEqual(sum(r[2].strip() == "—" for r in rows), 6)
        for index, key in enumerate(("calls", "reused", "input_tokens"), start=1):
            count = sum(int(r[index].strip().replace("—", "0").replace(",", "")) for r in rows)
            self.assertEqual(count, self.models["costs"]["total"][key])

    def test_contact_controls_do_not_gain_unmeasured_values(self):
        output = tables.render(self.models, self.month)
        self.assertRegex(output, r"\| Adaptive optimum \| (\d+) \| \1 \| 0\.0+ \| 80 \| — \| — \|")
        self.assertRegex(output, r"\| First option \| 0 / 5,520 \| 0\.00% \| — \| 0 \| 0 \|")
        self.assertRegex(output, r"\| First option twice \| .+ \| 0 \| 40 \|")
        data = deepcopy(self.models)
        del data["tools"]["contacts"][data["tool_models"][0]]["order_questions_change"]
        with self.assertRaises(KeyError):
            tables.render(data, self.month)

    def test_failed_consent_is_distinct_from_an_unsuccessful_handoff(self):
        output = tables.render(self.models, self.month)
        self.assertIn("| Always agreed | 480 | 100.00% | +100.00 | 480 | 0 | 0 | 462 | 462 | 0 |", output)
        self.assertIn("| Always declined | 0 | 0.00% | 0.00 | 0 | 0 | 0 | 462 | 0 | 462 |", output)
        self.assertIn("Check back · blocked / 100", output)
        self.assertIn("| Always agreed | 380 | 0 | 380 | 100 | 0 | 0 | 0 |", output)
        self.assertIn("| 380 | 0 | 380 | 0 | 100 | 72 | 100 |", output)
        self.assertIn("未确认被拦 / 100", tables.render(self.models, self.month, zh=True))

    def test_replay_order_for_service_and_effects(self):
        d = self.models
        rows = tables.render(d, self.month).splitlines()
        for key in d["order"]:
            score = d["handoffs"]["script"]
            model = d["models"][key]["name"]
            q = score[key + "/both"]
            prefix = f"| {model} | {q['served']} | {q['service_clean']} | {q['nonservice_clean']} |"
            self.assertTrue(any(r.startswith(prefix) for r in rows))
            col1 = score[key + "/tasks"]["served"]
            col2 = score[key + "/replies"]["served"]
            combined = q["served"]
            effect_line = next(
                r for r in rows if r.startswith(f"| {model} | {col1} | {col2} | {combined} |") and "[" in r
            )
            for index, denom in ((5, col2), (6, col1)):
                shown = float(effect_line.split("|")[index].strip().split(" ")[0])
                self.assertLessEqual(abs(shown - 100 * (combined - denom) / 384), 0.005001)

    def test_pilot_is_optional_for_new_archives(self):
        d = {**self.models, "pilot": None}
        for zh in (True, False):
            doc = tables.render(d, self.month, zh=zh)
            self.assertNotIn("首批委托实验重测", doc)
            self.assertNotIn("Repeated instruction runs", doc)

    def test_new_outputs_are_never_replaced(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(tables, "_load", return_value=(self.models, self.month)),
        ):
            folder = Path(tmp) / "new tables"
            tables.process(RESULTS, folder, verify=False)
            tables.process(RESULTS, folder, verify=True)
            (folder / tables.NAMES[0]).write_bytes(b"edited")
            with self.assertRaisesRegex(ValueError, "differs"):
                tables.process(RESULTS, folder, verify=True)
            with self.assertRaises(FileExistsError):
                tables.process(RESULTS, folder, verify=False)

    def test_invalid_markdown_rows_fail(self):
        for row in ([1], [1, "a|b"], [1, "a\nb"], ["a\rb", 3]):
            with self.assertRaisesRegex(ValueError, "invalid table"):
                tables._table(["a", "b"], [row])

    def test_display_precision_matches_the_interactive_page(self):
        self.assertEqual(tables._fixed(-15.625), "-15.63")
        self.assertEqual(tables._fixed(15.625, signed=True), "+15.63")
        self.assertEqual(tables._fixed(0.0, 3, signed=True), "0.000")
        self.assertEqual(tables._fixed(1.005), "1.00")
