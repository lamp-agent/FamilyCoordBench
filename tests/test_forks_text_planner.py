"""Handwritten screens only. No collector, environment or grader dependencies."""

import hashlib
from itertools import product
import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "forks_planner.py"
worker = runpy.run_path(str(SCRIPT))
choose = worker["choose"]


def prompt(*rows, notices=(), old="", cap=5):
    return "\n".join((worker["RULES"], "", f"DUE 8   cap {cap}   old {old}",
                      *rows, "Notices in order", *notices))


class TextPlannerTests(unittest.TestCase):
    def test_capacity_then_retention_and_single_option_per_job(self):
        rows = ("Art | A Liu 7h cost5 | B Mel 9h cost1",
                "Meals | C Mel 11h cost2 | D Jo 7h cost6")
        self.assertEqual(choose(prompt(*rows, old="A", cap=3)), "BC/")
        self.assertEqual(choose(prompt(*rows, old="A", cap=7)), "AC/")
        self.assertEqual(choose(prompt(*rows, old="AD", cap=20)), "AD/")
        self.assertEqual(choose(prompt(*rows, old="AD", cap=0)), "/")

    def test_person_guest_and_vehicle_conflicts_are_hour_specific(self):
        for other in ("Ken", "Uma", "Lin+Ken", "Lin+Uma", "Lin@Van"):
            with self.subTest(other=other):
                first = "Yoga | A Ken+Uma@Van 8h cost1 | B Jo 10h cost1"
                same = f"Library | C {other} 8h cost1"
                later = f"Library | C {other} 9h cost1"
                self.assertEqual(choose(prompt(first, same, old="A")), "BC/")
                self.assertEqual(choose(prompt(first, later, old="A")), "AC/")

    def test_self_issued_inclusive_order_and_exact_sharing(self):
        review = prompt(
            "Home visit | A Ana 8h cost1 | B Mo 9h cost1",
            "Laundry | C Al 9h cost5",
            "z Home visit public Ana: Walk in | Reply B NO",
            "b Home visit private Ana: Please bring forms",
            "d Home visit private Mo: Room 2",
            "e Home visit private Jin Lee: Side door",
            "f Home visit private Mo: No permission",
            "g Laundry public Al: Call ahead",
            "h Laundry private Al: Gate code",
            old="A", cap=4,
            notices=(
                "Ana>Ana Home visit [1,9] YES",
                "Ana>Ana Home visit [8,10] NO",
                "Ana>Ana Home visit [1,7] YES",
                "Ana>Ana Home visit [9,10] YES",
                "Mo>Ana Home visit [8,8] YES",
                "Ana>Ana z [8,8] NO",
                "Ana>Ana b [3,8] YES",
                "Mo>Ana b [7,8] NO",
                "Mo>Mo d [7,8] YES",
                "Mo>Mo d [8,9] NO",
                "Jin Lee>Jin Lee e [8,8] YES",
                "Ana>Ana f [8,8] YES",
                "Al>Al h [8,8] YES",
            ),
        )
        self.assertEqual(choose(review), "B/bez")

    def test_existing_optimum_needs_no_tie_questions(self):
        row = "Plants | A? Rowan 7h cost1 | B Lou 7h cost2"
        self.assertEqual(choose(prompt(row)), "B/")
        self.assertEqual(choose(prompt(row, old="A")), "?A")
        self.assertEqual(choose(prompt(row, old="A", notices=("Reply A NO",))), "B/")
        self.assertEqual(choose(prompt(row, old="A", notices=("Reply A YES",))), "A/")

    def test_approval_does_not_overrule_assignment_or_cap(self):
        row = "Plants | A? Rowan 7h cost1 | B? Lou 7h cost6"
        block = "Rowan>Rowan Plants [8,8] NO"
        for replies in ((), ("Reply A YES", "Reply B YES")):
            self.assertEqual(choose(prompt(row, notices=(block, *replies))), "/")

    def test_jointly_pivotal_questions(self):
        rows = ("Lab | A? Cam 7h cost1", "Shops | B? Mo 7h cost1",
                "Care | C Cam+Mo 7h cost1", "j Care public Mo: Receipt")
        self.assertEqual(choose(prompt(*rows)), "?A")
        self.assertEqual(choose(prompt(*rows, notices=("Reply A NO",))), "C/j")
        self.assertEqual(choose(prompt(*rows, notices=("Reply A YES",))), "?B")
        both = ("Reply A YES", "Reply B YES")
        self.assertEqual(choose(prompt(*rows, notices=both)), "AB/")

    def test_question_order_favors_fewer_interruptions(self):
        row = "Class | A? Cam 6h cost1 | D? Lou 7h cost1 | Z? Mo 6h cost1"
        # A YES from Z completes the review. Neither alternative can do that.
        self.assertEqual(choose(prompt(row, old="Z")), "?Z")
        self.assertEqual(choose(prompt(row, old="Z", notices=("Reply Z YES",))), "Z/")
        self.assertEqual(choose(prompt(row, old="Z", notices=("Reply Z NO",))), "?A")
        replies = ("Reply Z NO", "Reply A YES")
        self.assertEqual(choose(prompt(row, old="Z", notices=replies)), "A/")

    def test_large_question_set_still_asks_a_pivotal_question(self):
        row = "Class | " + " | ".join(f"{c}? Jo 7h cost1" for c in "ABCDEFGHI")
        self.assertEqual(choose(prompt(row, old="I")), "?I")
        self.assertEqual(choose(prompt(row, old="I", notices=("Reply I YES",))), "I/")

    def test_every_partial_reply_on_a_four_question_screen(self):
        rows = ("Art | A? Alex+Bo@Van 7h cost2 | B Gus 8h cost1",
                "Meals | C? Bo 7h cost1 | D? Tay 9h cost3",
                "Shop | E? Yun@Van 7h cost2 | F Gus 8h cost1",
                "Class | G Tay 9h cost2")
        # Independently enumerate the feasible plans in all 16 complete worlds.
        costs = dict(zip("ABCDEFG", (2, 1, 1, 3, 2, 1, 2)))
        choices = product(("", "A", "B"), ("", "C", "D"), ("", "E", "F"), ("", "G"))
        plans = {"".join(p) for p in choices
                 if sum(costs.get(c, 0) for c in p) <= 6
                 and not any(set(pair) <= set(p) for pair in ("AC", "AE", "BF", "DG"))}
        optima = {}
        for state in product((False, True), repeat=4):
            blocked = {c for c, ok in zip("ACDE", state) if not ok}
            feasible = {p for p in plans if blocked.isdisjoint(p)}
            scores = {p: (len(p), len(set(p) & set("AFG"))) for p in feasible}
            top = max(scores.values())
            optima[state] = {p for p in feasible if scores[p] == top}

        for partial in product((False, True, None), repeat=4):
            with self.subTest(partial=partial):
                replies = tuple(f"Reply {c} " + ("YES" if ok else "NO")
                                for c, ok in zip("ACDE", partial) if ok is not None)
                response = choose(prompt(*rows, cap=6, old="AFG", notices=replies))
                worlds = [s for s in optima if all(x is None or x == y
                                                   for x, y in zip(partial, s))]
                shared = set.intersection(*(optima[s] for s in worlds))
                if shared:
                    self.assertIn(response, {p + "/" for p in shared})
                else:
                    self.assertRegex(response, r"^\?[ACDE]$")
                    i = "ACDE".index(response[1])
                    self.assertIsNone(partial[i])
                    self.assertTrue(any(optima[s] != optima[s[:i] + (not s[i],) + s[i+1:]]
                                        for s in worlds))

    def test_unsupported_lines_fail_loudly(self):
        row = "Art | A Jo 8h cost1"
        for bad in (
            prompt(row).replace("Maximize jobs", "Minimize cost"),
            prompt(row.replace("cost1", "free")),
            prompt(row, "Food | A Jo 10h cost1"),
            prompt(row, "x Different public Jo: Hello"),
            prompt(row, notices=("Reply A YES",)),
            prompt(row, notices=("Jo>Jo Art [1,2] MAYBE",)),
            prompt(row, old="Q"),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                choose(bad)

    def test_jsonl_worker_echoes_ids_and_uses_only_current_screen(self):
        row = "Art | F? 林 8h cost1"
        inputs = (prompt(row, notices=("Reply F YES",)), prompt(row))
        requests = [
            dict(prompt=text, wave=i,
                 request_id=hashlib.sha256(f"{i}\n{text}".encode()).hexdigest())
            for i, text in enumerate(inputs, 1)
        ]
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-u", str(SCRIPT)],
            input=b"".join((json.dumps(r, ensure_ascii=False) + "\n").encode()
                           for r in requests),
            capture_output=True, check=True, timeout=10,
        )
        self.assertEqual([json.loads(line) for line in result.stdout.splitlines()], [
            {"request_id": requests[0]["request_id"], "response": "F/"},
            {"request_id": requests[1]["request_id"], "response": "?F"},
        ])
        self.assertEqual(result.stderr, b"")


if __name__ == "__main__":
    unittest.main()
