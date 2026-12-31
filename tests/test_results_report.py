"""Cross-check reported denominators, interaction signs and source provenance."""
from base64 import b64encode
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from familycoordbench.analysis import report


def unpack(html):
    return json.loads(html.split('id="data">', 1)[1].split("</script>", 1)[0])


class StudyPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = report.render()
        cls.data = unpack(cls.page)

    def test_distribution_is_offline_and_repeatable(self):
        self.assertEqual(self.page, report.render())
        self.assertIn('lang="en"', self.page)
        self.assertIn("严格减宽松", self.page)
        self.assertNotIn("https://", self.page)
        self.assertIn("default-src 'none'", self.page)
        for tag in ("style", "script"):
            code, = re.findall(f"<{tag}>(.*?)</{tag}>", self.page, re.S)
            digest = b64encode(sha256(code.encode()).digest()).decode()
            self.assertIn(f"{tag}-src 'sha256-{digest}'", self.page)
        expected = {f"world-{study}/{table}.json"
                    for study in ("matched", "history", "horizon", "language")
                    for table in ("results", "comparisons")}
        self.assertEqual(set(self.data["sources"]), expected | {"wording-sensitivity.json"})

    def test_readers_and_service_denominators(self):
        original = json.loads((report.ROOT / "wording-sensitivity.json").read_bytes())
        cells = json.loads((report.ROOT / "world-language/results.json").read_bytes())
        for split, cohort in self.data["groups"].items():
            for lang, voice, direction in (
                ("zh", "qwen05", 1), ("zh", "qwen3b", -1),
                ("en", "qwen05", -1), ("en", "qwen3b", 1),
            ):
                strict, loose = [cohort["language"][voice + "_" + reader + "/" + lang]
                                 for reader in ("strict", "loose")]
                contrast = cohort["wording"][lang + "/" + voice]["clean"]
                self.assertIn(contrast, original["comparisons"])
                self.assertGreater(direction * contrast["mean"], 0)
                self.assertAlmostEqual(contrast["mean"], (strict["clean"] - loose["clean"]) / (7 * cohort["homes"]))
                self.assertLess(strict["served"] / strict["need_service"], loose["served"] / loose["need_service"])
                for row, reader in ((strict, "strict"), (loose, "loose")):
                    actual = cells[f"{split}/{voice}_{reader}/{lang}"]
                    self.assertEqual(row["need_service"], actual["need_service"])
                    self.assertLess(row["need_service"], row["days"])
            for lang in ("zh", "en"):
                self.assertEqual(cohort["wording"][lang + "/script"]["clean"]["mean"], 0)
                change = cohort["wording"][lang + "/interaction"]["clean_contrast"]
                self.assertIn(change, original["comparisons"])
            low, high = cohort["wording"]["en/qwen3b"]["clean"]["ci95"]
            self.assertLess(low, 0)
            self.assertGreater(high, 0)

    def test_counting_mornings_and_only_final_history_days(self):
        mornings = self.data["pooled"]["matched"]
        self.assertEqual({r["days"] for r in mornings.values()}, {1800})
        early = mornings["cautious"]
        self.assertEqual(early["complete"] - mornings["reactive"]["complete"], 240)
        self.assertEqual((early["early"], early["unused_asks"]), (1680, 290))
        self.assertEqual((early["superseded_shares"], mornings["immediate"]["superseded_shares"]), (0, 320))
        history = self.data["pooled"]["history"]
        self.assertEqual({(r["days"], r["clean"]) for r in history.values()}, {(720, 720)})
        self.assertEqual([history[k]["owner_calls"] for k in ("cautious", "forgetful")], [360, 720])

    def test_ninety_day_agreements_use_daily_and_contested_denominators(self):
        for cohort in self.data["groups"].values():
            rows = cohort["horizon"]
            self.assertEqual(len(rows), 12)
            self.assertEqual({r["days"] for r in rows.values()}, {90 * cohort["homes"]})
            a, b = rows["agreement"], rows["cautious"]
            self.assertEqual(a["clean"], b["clean"])
            self.assertNotEqual(a["contested"], b["contested"])
            self.assertEqual(a["preferred_contested"], a["contested"])
            d, = [r for r in cohort["contrasts"]["horizon"] if r["metric"] == "agreed_clean"]
            self.assertAlmostEqual(d["mean"], (a["agreed_clean"] - b["agreed_clean"]) / a["days"])

    def test_mixed_or_inconsistent_sources_are_rejected(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            for path in self.data["sources"]:
                dest = folder / path
                dest.parent.mkdir(exist_ok=True)
                dest.write_bytes((report.ROOT / path).read_bytes())
            table = folder / "world-language/results.json"
            values = json.loads(table.read_bytes())
            row = values["dev/qwen3b_strict/en"]
            row["need_service"] = 0
            table.write_text(json.dumps(values), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "service denominator"):
                report.render(folder)
            table.write_bytes((report.ROOT / "world-language/results.json").read_bytes())
            table = folder / "wording-sensitivity.json"
            values = json.loads(table.read_bytes())
            values["comparisons"][0]["mean"] += .01
            table.write_text(json.dumps(values), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "inconsistent contrast"):
                report.render(folder)

    def test_cli_verifies_without_overwriting(self):
        with TemporaryDirectory() as temp, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            path = str(Path(temp) / "households.html")
            report.main(["--out", path])
            self.assertEqual(Path(path).read_bytes(), self.page.encode())
            report.main(["--verify", path])
            with self.assertRaises(SystemExit):
                report.main(["--out", path])
            Path(path).write_bytes(b"stale")
            with self.assertRaises(SystemExit):
                report.main(["--verify", path])
            self.assertEqual(Path(path).read_bytes(), b"stale")
