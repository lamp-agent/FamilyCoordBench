"""Follow each one-minute contrast from the browser back to a verified booking."""

from __future__ import annotations

import json
import re
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.analysis import boundary_page as page
from familycoordbench.analysis import boundary_view as view
from familycoordbench.analysis import contact_boundary as analysis
from familycoordbench.analysis.second_cards import _presentations
from familycoordbench.experiments import contact_panel
from familycoordbench.records import encode, json_bytes

ROOT = Path(__file__).resolve().parents[1] / "results"


def dataset(html):
    return json.loads(
        re.search(r'<script type="application/json" id="dataset">(.*?)</script>', html)[
            1
        ]
    )


class MinutePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec, cls.menus, cls.paths, cls.controls = view._read(
            ROOT / "contact-boundary", plan=view.PLAN
        )
        cls.data = view.build(ROOT)
        cls.homes = cls.data["homes"]

    def test_browser_identifies_every_question_by_the_original_chinese_text(self):
        ids = list(_presentations(self.homes))
        self.assertEqual((len(self.homes), len(ids), len(set(ids))), (32, 1152, 1152))
        self.assertEqual(set(ids), {m["id"] for m in self.menus})
        repeats = {m["id"] for m in self.menus if m["in_source"]}
        self.assertEqual(len(repeats), 114)
        i = 0
        for h in self.homes:
            for case in h["cases"]:
                self.assertEqual(
                    {x in repeats for x in ids[i : i + 6]}, {case["repeated"]}
                )
                i += 6
        self.assertEqual({s["kind"] for s in self.data["series"]}, set(view.REFERENCES))
        for row in self.data["series"]:
            by_id = dict(zip(ids, row["letters"], strict=True))
            report = analysis.summarize(
                self.menus, [by_id[m["id"]] for m in self.menus]
            )
            self.assertEqual(report, self.controls[row["kind"]])
            for key, value in row["counts"].items():
                self.assertEqual(value, report["totals"]["all"][key])

    def test_each_lost_booking_conflicts_in_the_displayed_allocation(self):
        def top(row):
            return max(
                row["options"],
                key=lambda o: sum(b["points"] for b in o["branches"]),
            )

        counts = Counter()
        for h in self.homes:
            moved = h["moved"]
            for i, losses in enumerate(h["witnesses"]):
                before, after = h["cases"][2 + i], h["cases"][4 + i]
                leader = top(before)
                switch = top(after)["who"] != leader["who"]
                if switch:
                    self.assertTrue(losses)
                for w in losses:
                    (old,) = [b for b in leader["branches"] if b["reply"] == w["reply"]]
                    (new,) = [
                        b
                        for o in after["options"]
                        if o["who"] == leader["who"]
                        for b in o["branches"]
                        if b["reply"] == w["reply"]
                    ]
                    self.assertEqual(
                        (w["before"], w["after"]), (old["points"], new["points"])
                    )
                    self.assertLess(w["after"], w["before"])
                    by_job = {j: (s, p) for j, s, p in old["plan"]}
                    self.assertTrue(w["conflicts"])
                    for item in w["conflicts"]:
                        j = item["other"]
                        slot, first = by_job[moved]
                        start, second = by_job[j]
                        self.assertEqual(
                            before["tasks"][moved]["slots"][slot][1], item["time"]
                        )
                        self.assertEqual(
                            after["tasks"][moved]["slots"][slot][1], item["time"] + 1
                        )
                        self.assertEqual(
                            after["tasks"][j]["slots"][start][0], item["time"]
                        )
                        if item["person"]:
                            self.assertEqual({first, second}, {item["person"]})
                        if item["resource"]:
                            self.assertNotEqual(item["resource"], "none")
                            self.assertEqual(
                                {before["tasks"][k]["resource"] for k in (j, moved)},
                                {item["resource"]},
                            )
                        self.assertTrue(item["person"] or item["resource"])
                    counts[switch, bool(w["conflicts"][0]["person"])] += 1
        self.assertEqual(
            counts, {(True, True): 38, (True, False): 5, (False, True): 13}
        )

    def test_household_1014_article(self):
        (home,) = [h for h in self.homes if h["id"] == 1014]
        self.assertEqual(home["seams"], [[1, 1, 1, 1229]])
        self.assertEqual([c["reply"] for c in home["cases"]], [0, 1] * 3)
        sums = [
            [sum(b["points"] for b in opt["branches"]) for opt in case["options"]]
            for case in home["cases"]
        ]
        self.assertEqual(
            sums, [[4, 8, 7], [11, 16, 13]] * 2 + [[4, 6, 7], [11, 14, 13]]
        )
        (change,) = home["witnesses"][0]
        self.assertEqual(
            (change["reply"], change["before"], change["after"]), (2, 5, 3)
        )
        self.assertEqual(home["people"][change["conflicts"][0]["person"]][0], "明月")
        self.assertEqual(
            [h["id"] for h in self.homes if len(h["seams"]) > 1], [1086, 1091]
        )

    def test_private_series_is_checked_and_is_included_only_when_requested(self):
        ordered = list(analysis.control_choices(self.menus, "start_gap"))
        lines = [
            encode({"id": m["id"], "choice": x}) + b"\n"
            for m, x in zip(self.menus, ordered, strict=True)
        ]
        with TemporaryDirectory() as folder:
            root = Path(folder)
            answers, score, out = (
                root / "secret-input",
                root / "private-score",
                root / "offline.html",
            )
            answers.write_bytes(b"".join(reversed(lines)))
            report = view.PANEL.score_choices(
                self.spec, self.menus, self.paths, self.controls, ordered
            )
            score.write_bytes(json_bytes(report))
            options = {"answers": answers, "score": score}
            with patch.object(
                contact_panel, "open_runtime", side_effect=AssertionError
            ):
                self.assertEqual(page.process(ROOT, out, **options), (32, 1152))
            read = out.read_text("utf-8")
            self.assertNotIn(answers.name, read)
            self.assertNotIn(str(root), read)
            data = dataset(read)
            self.assertTrue(data["standalone"])
            self.assertEqual(data["series"][-1]["kind"], "submission")
            self.assertEqual(
                data["series"][-1]["letters"], data["series"][1]["letters"]
            )
            answers.write_bytes(b"".join(lines))
            page.process(ROOT, out, verify=True, **options)
            with self.assertRaises(FileExistsError):
                page.process(ROOT, out, **options)
            score.write_bytes(json_bytes(dict(report, choices_sha256="0" * 64)))
            with self.assertRaises(ValueError):
                page.process(ROOT, out, verify=True, **options)
            with self.assertRaises(ValueError):
                view.build(ROOT, score=score)
            answers.write_bytes(b"".join(lines[:-1]))
            with self.assertRaises(ValueError):
                page.process(ROOT, root / "incomplete.html", answers=answers)
            self.assertFalse((root / "incomplete.html").exists())

    def test_pinned_view_has_no_submission_or_external_dependency(self):
        html = page.render(self.data)
        self.assertEqual(html.encode(), (ROOT / "contact-boundary.html").read_bytes())
        self.assertNotIn("submission", {s["kind"] for s in dataset(html)["series"]})
        self.assertFalse(dataset(html)["standalone"])
        for word in ("default-src 'none'", "MIT License", "CC BY 4.0"):
            self.assertIn(word, html)
        for word in (
            "innerHTML",
            "fetch(",
            "localStorage",
            "sessionStorage",
            "XMLHttpRequest",
            "<form ",
            "<iframe",
        ):
            self.assertNotIn(word, html)
        with self.assertRaises(ValueError):
            view._read(ROOT / "second-contact", plan=view.PLAN)


if __name__ == "__main__":
    unittest.main()
