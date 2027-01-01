"""Follow a price change from the offline activity to the original appointments."""

from __future__ import annotations

import base64
import json
import re
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.analysis import fee_page as page
from familycoordbench.analysis import fee_view as view
from familycoordbench.experiments import contact_panel
from familycoordbench.records import encode

ROOT = Path(__file__).resolve().parents[1] / "results"


def embedded(html):
    (source,) = re.findall(
        r'<script type="application/json" id="dataset">(.*?)</script>', html
    )
    return json.loads(source)


class FeePageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = view.build(ROOT)

    def test_offline_page_matches_the_public_records(self):
        html = page.render(self.data)
        self.assertEqual(html.encode(), (ROOT / "contact-fees.html").read_bytes())
        data = embedded(html)
        self.assertFalse(data["standalone"])
        self.assertEqual(data["plan"], view.PLAN)
        self.assertNotIn("submission", [s["kind"] for s in data["series"]])
        self.assertEqual(len({h["id"] for h in data["homes"]}), 12)
        self.assertEqual(len({h["source"] for h in data["homes"]}), 20)
        self.assertEqual(data["questions"], 1800)
        for tag, kind in [("style", "style"), ("script", "script")]:
            (body,) = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.DOTALL)
            token = base64.b64encode(sha256(body.encode()).digest()).decode()
            self.assertIn(f"{kind}-src 'sha256-{token}'", html)
        for marker in ("MIT License", "CC BY 4.0", "default-src 'none'"):
            self.assertIn(marker, html)
        for marker in (
            "fetch(",
            "innerHTML",
            "localStorage",
            "sessionStorage",
            "<form ",
        ):
            self.assertNotIn(marker, html)

    def test_price_example_changes_leader_then_moving_the_appointment_removes_the_effect(
        self,
    ):
        home = self.data["homes"][0]
        self.assertEqual((home["source"], home["budget"]), ("c2b44a04", 16))
        base, charged, other = home["cases"][:3]
        moved = home["cases"][-3:]
        self.assertEqual([q["job"] for q in (base, charged, other)], [0, 1, 2])

        def points(case):
            return [
                sum(b["points"] for b in opt["branches"]) / 2 for opt in case["options"]
            ]

        self.assertEqual(points(base), [2, 3, 3.5])
        self.assertEqual(points(charged), [2, 3, 2])
        self.assertEqual(points(other), [2, 3, 3.5])
        self.assertEqual(
            [points(c) for c in moved], [[2, 4, 3.5], [2, 4, 2], [2, 4, 3.5]]
        )
        costs = [
            sum(charged["tasks"][j]["fee"] for j, _, _ in branch["plan"])
            for branch in base["options"][2]["branches"]
        ]
        self.assertIn(17, costs)
        self.assertEqual(home["edit"]["shift_minutes"], 12)

    def test_private_review_has_exactly_one_extra_record_and_no_local_identifiers(self):
        _, menus, _, _ = view._read(ROOT / "contact-fees", plan=view.PLAN)
        with TemporaryDirectory() as folder:
            base = Path(folder)
            answers, out = base / "participant-a", base / "activity.html"
            answers.write_bytes(
                b"".join(
                    encode({"id": m["id"], "choice": "C"}) + b"\n"
                    for m in reversed(menus)
                )
            )
            with patch.object(
                contact_panel, "open_runtime", side_effect=AssertionError
            ):
                self.assertEqual(page.process(ROOT, out, answers=answers), (12, 1800))
            html = out.read_text("utf-8")
            self.assertNotIn(answers.name, html)
            self.assertNotIn(str(base), html)
            private = embedded(html)
            self.assertTrue(private["standalone"])
            submission = private["series"].pop()
            self.assertEqual(submission["kind"], "submission")
            self.assertEqual(submission["letters"], "C" * 1800)
            self.assertEqual(private, embedded(page.render(self.data, standalone=True)))
            with self.assertRaises(FileExistsError):
                page.process(ROOT, out)
            with self.assertRaises(ValueError):
                page.process(ROOT, out, verify=True, standalone=True)


if __name__ == "__main__":
    unittest.main()
