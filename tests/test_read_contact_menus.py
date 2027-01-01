"""Solve hand-written questions and check the public menu archive format."""

from __future__ import annotations

import gzip
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from itertools import permutations
from unittest.mock import patch

from tools import read_contact_menus as reader

PROMPT = """总预算 3，每件都可选早场或晚场，时间含路程。
甲：领取蛋糕。4 分，花费 1，共用汽车，08:00–08:10 或 08:10–08:20。
乙：领取纸箱。2 分，花费 1，共用汽车，08:00–08:10 或 08:10–08:20。
丙：送回读物。3 分，花费 1，共用汽车，08:00–08:10 或 08:10–08:20。
丁的实际答复：都没空。还要联系一人。
A. 甲：只晚场 / 两场均可
B. 乙：都没空 / 只早场
C. 丙：只早场 / 两场均可"""
EARLY = PROMPT.replace("实际答复：都没空", "实际答复：只早场")
ORDERS = tuple(permutations(range(3)))


def _row(number=0, order=(0, 1, 2)):
    lines = PROMPT.replace("领取纸箱", f"领取第{number}个纸箱").splitlines()
    options = [line[3:] for line in lines[-3:]]
    values = (8, 4, 10)
    names = [options[i] for i in order]
    lines[-3:] = [f"{a}. {name}" for a, name in zip("ABC", names, strict=True)]
    return {
        "prompt": [reader.SYSTEM, "\n".join(lines)],
        "utilities": {a: values[i] for a, i in zip("ABC", order, strict=True)},
        "extraneous": {"winner": "ignored", "budget": 0},
    }


def _archive(rows):
    lines = (json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    return io.BytesIO(gzip.compress("".join(lines).encode("utf-8")))


class IndependentMenuTests(unittest.TestCase):
    def test_the_actual_answer_changes_the_winner(self):
        # With nobody else available, A can serve the 3-point errand late
        # or both the 2- and 3-point errands. C can serve 4 or 4+2.
        self.assertEqual(
            reader.scores(reader.SYSTEM, PROMPT), {"A": 8, "B": 4, "C": 10}
        )
        # With an early helper, A always secures 7. C secures 4 or 7.
        self.assertEqual(
            reader.scores(reader.SYSTEM, EARLY), {"A": 14, "B": 8, "C": 11}
        )

    def test_budget_and_priority_come_from_the_text(self):
        for old, new, expected in (
            ("总预算 3", "总预算 1", [6, 4, 8]),
            ("花费 1", "花费 4", [0, 0, 0]),
            ("4 分", "1 分", [8, 3, 5]),
        ):
            with self.subTest(text=new):
                scores = reader.scores(reader.SYSTEM, PROMPT.replace(old, new))
                self.assertEqual(list(scores.values()), expected)

    def test_touching_windows_allow_both_jobs_but_a_minute_of_overlap_does_not(self):
        overlap = EARLY.replace("08:00–08:10", "08:00–08:11")
        self.assertEqual(
            reader.scores(reader.SYSTEM, overlap), {"A": 8, "B": 8, "C": 8}
        )
        no_car = overlap.replace("共用汽车", "无需物品")
        # With no shared car, two different helpers can work at once.
        # A third job would overlap a helper's existing commitment.
        self.assertEqual(
            reader.scores(reader.SYSTEM, no_car), {"A": 14, "B": 11, "C": 14}
        )
        self.assertEqual(
            reader.scores(reader.SYSTEM, EARLY.replace("共用汽车", "无需物品")),
            {"A": 16, "B": 11, "C": 16},
        )

    def test_changing_the_late_window_of_one_job_can_reverse_the_choice(self):
        lines = PROMPT.splitlines()
        lines[5:] = [
            "A. 甲：都没空 / 只早场",
            "B. 乙：都没空 / 只晚场",
            "C. 丙：都没空 / 两场均可",
        ]
        original = {"A": 3, "B": 4, "C": 6}
        self.assertEqual(reader.scores(reader.SYSTEM, "\n".join(lines)), original)
        for index, expected in ((1, {"A": 3, "B": 7, "C": 6}), (2, original)):
            moved = lines.copy()
            moved[index] = lines[index].replace("08:10–08:20", "08:20–08:30")
            self.assertEqual(reader.scores(reader.SYSTEM, "\n".join(moved)), expected)

    def test_reply_order_and_roster_permutations(self):
        self.assertEqual(
            reader.scores(
                reader.SYSTEM, EARLY.replace("只早场 / 两场均可", "两场均可 / 只早场")
            ),
            {"A": 14, "B": 8, "C": 11},
        )
        for order in ORDERS:
            row = _row(order=order)
            self.assertEqual(reader.scores(*row["prompt"]), row["utilities"])

    def test_ambiguous_rows_and_unsupported_conditions_are_errors(self):
        with self.assertRaises(ValueError):
            reader.scores(reader.SYSTEM.replace("等可能", "概率不等"), PROMPT)
        for old, new in (
            ("甲：领取", "戊：领取"),
            ("乙：领取", "甲：领取"),
            ("A. 甲", "A. 丁"),
            ("B. 乙", "C. 甲"),
            ("只晚场 / 两场均可", "只晚场 / 只晚场"),
            ("共用汽车", "共用其他东西"),
            ("都没空。", "有空。"),
            ("08:00", "24:00"),
            ("08:20", "08:60"),
            ("08:00", "08:10"),
            ("08:10–08:20", "07:10–07:20"),
            ("领取蛋糕。4", "领取蛋糕。"),
            ("总预算", "广告\n总预算"),
        ):
            with self.subTest(text=new), self.assertRaises(ValueError):
                reader.scores(reader.SYSTEM, PROMPT.replace(old, new))


class MenuArchiveTests(unittest.TestCase):
    def test_all_permutations_pass_even_with_unrelated_extra_fields(self):
        file = _archive(_row(n, order) for n in range(340) for order in ORDERS)
        expected = {"questions": 2040, "winners": {"A": 680, "B": 680, "C": 680}}
        self.assertEqual(reader.verify(file), expected)

    def test_balanced_letters_with_a_missing_permutation_fail(self):
        file = _archive(
            _row(340 if n == 0 and order == ORDERS[0] else n, order)
            for n in range(340)
            for order in ORDERS
        )
        with self.assertRaisesRegex(ValueError, "six candidate orders"):
            reader.verify(file)

    def test_every_utility_is_required_even_when_the_winner_is_unchanged(self):
        for malformed in (
            {"A": 8.0, "B": 4, "C": 10},
            {"A": 8, "B": 3, "C": 10},
            {"A": 8, "B": 4, "C": 10, "D": 0},
            {"A": 8, "B": 4},
            None,
        ):
            with (
                self.subTest(values=malformed),
                self.assertRaisesRegex(ValueError, "line 1: utilities"),
            ):
                reader.verify(_archive([{**_row(), "utilities": malformed}]))

    def test_repetition_missing_rows_and_unbalanced_winners_fail(self):
        with self.assertRaisesRegex(ValueError, "repeated"):
            reader.verify(_archive([_row(), _row()]))
        with self.assertRaisesRegex(ValueError, "2040"):
            reader.verify(_archive([_row()]))
        with self.assertRaisesRegex(ValueError, "680"):
            reader.verify(_archive(_row(i) for i in range(2040)))
        with self.assertRaisesRegex(ValueError, "too many"):
            reader.verify(_archive(_row(i) for i in range(2041)))

    def test_ties_and_duplicate_json_fields_fail(self):
        tied = EARLY.replace("总预算 3", "总预算 1")
        with self.assertRaisesRegex(ValueError, "one best"):
            reader.verify(
                _archive(
                    [
                        {
                            "prompt": [reader.SYSTEM, tied],
                            "utilities": dict.fromkeys("ABC", 8),
                        }
                    ]
                )
            )
        with self.assertRaisesRegex(ValueError, "duplicate"):
            reader.verify(
                io.BytesIO(gzip.compress(b'{"prompt":false,"prompt":true}\n'))
            )

    def test_cli_reports_failure_and_success(self):
        with (
            patch.object(reader, "verify", side_effect=ValueError("bad data")),
            redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as error,
        ):
            reader.main(["example.gz"])
        self.assertNotEqual(error.exception.code, 0)
        expected = {"questions": 2040, "winners": {"A": 680, "B": 680, "C": 680}}
        with (
            patch.object(reader, "verify", return_value=expected),
            redirect_stdout(io.StringIO()) as printed,
        ):
            reader.main(["example.gz"])
        self.assertEqual(json.loads(printed.getvalue()), expected)
