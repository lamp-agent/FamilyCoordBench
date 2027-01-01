"""A single exported study page must carry its attribution without adjacent files."""

from html.parser import HTMLParser
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from familycoordbench.analysis import model_page, month_page, notice, recovery_demo


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, value):
        self.parts.append(value)


class StandaloneLicense(TestCase):
    def test_notice_matches_the_distributed_mit_license(self):
        license_text = (Path(__file__).resolve().parents[1] / "LICENSE").read_text("utf8")
        self.assertEqual(notice.MIT, license_text)
        doc = Text()
        doc.feed(notice.notice())
        text = "".join(doc.parts)
        self.assertIn("FamilyCoordBench contributors", text)
        self.assertIn("github.com/lamp-agent/FamilyCoordBench", text)
        self.assertIn("creativecommons.org/licenses/by/4.0/", text)
        for p in license_text.strip().split("\n\n"):
            self.assertIn(p, text)

    def test_three_viewers_each_keep_the_notice_in_the_export(self):
        with patch.object(recovery_demo, "collect", return_value={}):
            for page in (model_page.render({"pilot": True}, standalone=True),
                         model_page.render({"pilot": None}),
                         month_page.render({}, standalone=True), recovery_demo.render(standalone=True)):
                self.assertEqual(page.count(notice.notice()), 1)
                self.assertNotIn("https://", page)
                self.assertNotIn("http://", page)
