"""Tie the offline contact explorer to the displayed prompts and confirmed bookings."""

from __future__ import annotations

import base64
import json
import re
import unittest
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from familycoordbench.analysis import second_cards as cards
from familycoordbench.analysis import second_page as page
from familycoordbench.experiments import contact_panel
from familycoordbench.experiments import second_contact as trial
from familycoordbench.records import digest, encode, json_bytes, store

ROOT = Path(__file__).resolve().parents[1] / "results"


def namespaced(text):
    found = re.search(
        r'<script type="application/json" id="dataset">(.*?)</script>', text
    )
    return json.loads(found.group(1))


class ContactExplorer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec, cls.menus, cls.paths, cls.controls = cards._read(
            ROOT / "second-contact"
        )
        cls.data = cards.build(ROOT)
        cls.homes = cls.data["homes"]

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name)
        self.out = self.temp / "local.html"

    def test_reconstruct_every_question_and_every_reference_letter(self):
        ids = list(cards._presentations(self.homes))
        self.assertEqual((len(self.homes), len(ids), len(set(ids))), (34, 2040, 2040))
        self.assertEqual(self.data["plan"], digest(self.spec))
        self.assertEqual(set(ids), {m["id"] for m in self.menus})
        self.assertEqual(
            {s["kind"] for s in self.data["series"]}, set(cards.REFERENCES)
        )
        for s in self.data["series"]:
            by_id = dict(zip(ids, s["letters"], strict=True))
            choices = [by_id[m["id"]] for m in self.menus]
            self.assertEqual(
                cards.summarize(self.menus, choices), self.controls[s["kind"]]
            )
            self.assertEqual(len(choices), 2040)
            ref = self.controls[s["kind"]]["totals"]["all"]
            self.assertEqual({k: ref[k] for k in s["counts"]}, s["counts"])
        blind = next(s for s in self.data["series"] if s["kind"] == "original_times")[
            "counts"
        ]
        self.assertEqual(
            blind,
            {
                "correct": 1836,
                "perfect_homes": 0,
                "stable": 340,
                "all_orders_correct": 306,
                "timing_correct": 0,
            },
        )

    def test_projections_cannot_spend_too_much_or_invent_work_or_consent(self):
        count = 0
        for h in self.homes:
            self.assertEqual({r["moved"] for r in h["cases"][:8]}, {-1})
            self.assertLess(h["base"], 8)
            for case in h["cases"]:
                self.assertEqual(len(case["options"]), 3)
                for candidate in case["options"]:
                    self.assertEqual(len(candidate["branches"]), 2)
                    for b in candidate["branches"]:
                        count += 1
                        accepted = {
                            h["first"]: case["reply"],
                            candidate["who"]: b["reply"],
                        }
                        self.assertEqual(len({a[0] for a in b["plan"]}), len(b["plan"]))
                        total, cost, assigned = 0, 0, []
                        for job_id, slot, person in b["plan"]:
                            job = case["tasks"][job_id]
                            self.assertNotEqual(person, job["owner"])
                            self.assertTrue(accepted[person] & (1 << slot))
                            start, end = job["slots"][slot]
                            for other, resource, until in assigned:
                                if (
                                    other == person
                                    or resource == job["resource"] != "none"
                                ):
                                    self.assertLessEqual(until, start)
                            assigned.append((person, job["resource"], end))
                            total += job["points"]
                            cost += job["fee"]
                        self.assertEqual((total, cost), (b["points"], b["fee"]))
                        self.assertLessEqual(cost, h["budget"])
        self.assertEqual(count, 2040)

    def test_five_minutes_only_changes_one_winner(self):
        first = self.homes[0]
        self.assertEqual((first["id"], first["delay"]), (1000, 5))
        original = first["cases"][first["base"]]
        changes = {c["moved"]: c for c in first["cases"][8:]}

        def totals(c):
            return [
                sum(b["points"] for b in opt["branches"]) / 2 for opt in c["options"]
            ]

        self.assertEqual(totals(original), [7, 5.5, 6.5])
        self.assertEqual(totals(changes[1]), [7, 5.5, 6.5])
        self.assertEqual(totals(changes[2]), [7, 7, 8])
        branch = changes[2]["options"][2]["branches"][0]
        self.assertEqual((branch["reply"], branch["points"]), (0, 7))
        self.assertEqual(
            branch["plan"], [[0, 1, first["first"]], [2, 1, first["first"]]]
        )
        self.assertEqual(
            changes[2]["tasks"][2]["slots"][1][0], original["tasks"][0]["slots"][1][1]
        )

    def test_uses_only_pinned_public_inputs_and_refuses_inconsistent_ledger(self):
        root = self.temp / "second-contact"
        root.mkdir()
        for name in ("plan.json", "menus.jsonl.gz", "paths.jsonl.gz", "controls.json"):
            (root / name).write_bytes((ROOT / "second-contact" / name).read_bytes())
        plan = root / "plan.json"
        original = plan.read_bytes()
        plan.write_bytes(json_bytes(dict(self.spec, menus=1)))
        with self.assertRaises(ValueError):
            cards.build(self.temp)
        plan.write_bytes(original)
        (root / "controls.json").write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError):
            cards.build(self.temp)
        with self.assertRaises(ValueError):
            cards._series(
                self.menus,
                list(cards._presentations(self.homes)),
                "first_letter",
                ["A"] * 2040,
                self.controls["original_times"],
            )

    def test_prompt_escaping_permissions_and_script_hashes(self):
        malicious = dict(self.data, system="</script><img src=x> &")
        html = page.render(malicious, standalone=True)
        self.assertNotIn(malicious["system"], html)
        self.assertEqual(namespaced(html)["system"], malicious["system"])
        for tag in ("style", "script"):
            code = re.search("<" + tag + ">(.*?)</" + tag + ">", html, re.DOTALL)[1]
            self.assertIn(
                "'sha256-"
                + base64.b64encode(sha256(code.encode()).digest()).decode()
                + "'",
                html,
            )
        for field in (
            "default-src 'none'",
            "form-action 'none'",
            "MIT License",
            "CC BY 4.0",
        ):
            self.assertIn(field, html)
        for token in (
            "unsafe-inline",
            "unsafe-eval",
            "innerHTML",
            "localStorage",
            "sessionStorage",
            "fetch(",
            "WebSocket",
            "XMLHttpRequest",
            "document.cookie",
            "<iframe",
            "<form ",
        ):
            self.assertNotIn(token, html)
        self.assertTrue(namespaced(html)["standalone"])

    def test_answer_order_and_paths_cannot_change_the_page(self):
        answers = self.temp / "team-hidden-private.jsonl"
        score = self.temp / "team-hidden-score.json"
        choices = list(cards.control_choices(self.menus, "most_available"))
        rows = [
            encode({"id": m["id"], "choice": a}) + b"\n"
            for m, a in zip(self.menus, choices, strict=True)
        ]
        answers.write_bytes(b"".join(reversed(rows)))
        store(
            score,
            trial.score_choices(
                self.spec, self.menus, self.paths, self.controls, choices
            ),
        )
        options = {"answers": answers, "score": score}
        with patch.object(contact_panel, "open_runtime", side_effect=AssertionError):
            self.assertEqual(page.process(ROOT, self.out, **options), (34, 2040))
        html = self.out.read_text(encoding="utf-8")
        self.assertNotIn("team-hidden", html)
        payload = namespaced(html)
        self.assertTrue(payload["standalone"])
        self.assertEqual(payload["series"][-1]["kind"], "submission")
        self.assertEqual(
            payload["series"][-1]["letters"], payload["series"][0]["letters"]
        )
        answers.write_bytes(b"".join(rows))
        page.process(ROOT, self.out, verify=True, **options)
        with self.assertRaises(FileExistsError):
            page.process(ROOT, self.out, **options)
        with self.assertRaises(ValueError):
            cards.build(ROOT, score=score)
        score.write_bytes(score.read_bytes() + b" ")
        with self.assertRaises(ValueError):
            page.process(ROOT, self.out, verify=True, **options)
        self.assertEqual(html, self.out.read_text(encoding="utf-8"))

    def test_invalid_answers_leave_no_partial_page_and_no_user_diagnostic(self):
        name = self.temp / "team-hidden.jsonl"
        name.write_bytes(b'{"id":"team-hidden","choice":"C","name":"team-hidden"}\n')
        with (
            redirect_stderr(StringIO()) as log,
            redirect_stdout(log),
            self.assertRaises(SystemExit) as error,
        ):
            page.main(
                ["--root", str(ROOT), "--answers", str(name), "--out", str(self.out)]
            )
        self.assertEqual(error.exception.code, 2)
        self.assertNotIn("team-hidden", log.getvalue())
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
