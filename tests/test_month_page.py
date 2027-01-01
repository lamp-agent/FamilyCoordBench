"""The paired month is portable, linked to its study and never runs a model."""

from __future__ import annotations

import base64
import json
import re
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from familycoordbench.analysis import month_page as page

ROOT = Path(__file__).resolve().parents[1] / "results"


def embedded(html):
    return json.loads(html.split('id="archive">', 1)[1].split("</script>", 1)[0])


class MonthPage(TestCase):
    def test_data_cannot_close_the_archive_or_load_content(self):
        payload = {"text": "<img src=x></script><script src='/private'>&你好\u2028"}
        html = page.render(payload, standalone=True)
        self.assertEqual(embedded(html)["text"], payload["text"])
        self.assertTrue(embedded(html)["standalone"])

        class Elements(HTMLParser):
            def handle_starttag(self, tag, attrs):
                tags.append((tag, dict(attrs)))

        tags = []
        Elements().feed(html)
        self.assertEqual(
            [a for name, a in tags if name == "script"], [{"type": "application/json", "id": "archive"}, {}]
        )
        self.assertFalse(any("src" in attrs for _, attrs in tags))
        self.assertEqual(html.count("<script"), 2)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)
        self.assertNotIn("fetch(", html)
        self.assertNotIn("localStorage", html)
        self.assertNotIn("eval(", html)

    def test_content_policy_and_keyboard_navigation(self):
        html = page.render({})
        self.assertIn("default-src 'none'", html)
        for tag in ("script", "style"):
            raw = re.search(f"<{tag}>(.*?)</{tag}>", html, re.DOTALL)[1]
            signature = base64.b64encode(sha256(raw.encode()).digest()).decode("ascii")
            self.assertIn(f"{tag}-src 'sha256-{signature}'", html)
        for word in ("ArrowRight", "ArrowLeft", "aria-live", "aria-pressed", "data-window", "<progress"):
            self.assertIn(word, html)

    def test_new_outputs_and_exact_verification(self):
        with (
            TemporaryDirectory() as tmp,
            patch("familycoordbench.analysis.month_data.build", return_value={"homes": [1000]}) as source,
        ):
            path = Path(tmp) / "two calendars.html"
            self.assertEqual(page.process("runs/input", path, standalone=True), 1)
            source.assert_called_once_with(Path("runs/input"))
            with self.assertRaises(FileExistsError):
                page.process("runs/input", path)
            self.assertEqual(page.process("runs/input", path, verify=True, standalone=True), 1)
            with self.assertRaisesRegex(ValueError, "differs"):
                page.process("runs/input", path, verify=True, standalone=False)
            path.write_bytes(path.read_bytes() + b"changed")
            with self.assertRaisesRegex(ValueError, "differs"):
                page.process("runs/input", path, verify=True, standalone=True)

    def test_published_calendar_has_all_homes_and_the_declared_primary_endpoints(self):
        html = (ROOT / "month.html").read_text(encoding="utf-8")
        data = embedded(html)
        study = ROOT / "carryover"
        plan = json.loads((study / "plan.json").read_bytes())
        report = json.loads((study / "results.json").read_bytes())
        self.assertFalse(data["standalone"])
        self.assertEqual(data["models"], plan["models"])
        self.assertEqual(data["arms"], plan["arms"])
        self.assertEqual(data["windows"], plan["windows"])
        self.assertEqual(data["primary"], report["primary"])
        self.assertEqual(data["totals"], report["totals"])
        self.assertEqual(data["by_split"], report["by_split"])
        self.assertEqual(len(data["homes"]), 120)
        self.assertEqual([h["home"] for h in data["homes"]], [h["home"] for h in plan["cohort"]])
        for home in data["homes"]:
            for language in plan["languages"]:
                runs = home["runs"][language]
                self.assertEqual(set(runs), set(plan["arms"]))
                for run in runs.values():
                    self.assertEqual(len(data["paths"][run["path"]]), 30)
