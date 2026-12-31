"""Controlled and fresh text for the service choice baseline."""
import ast
from collections import Counter
from itertools import permutations
from pathlib import Path
import unittest

from familycoordbench.households import reader
from familycoordbench.households.catalog import templates, variants


class HouseholdReader(unittest.TestCase):
    def test_reader_has_no_dependency_on_catalog_or_grader(self):
        source = Path(reader.__file__).read_text(encoding="utf8")
        imports = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ImportFrom):
                imports.add(node.module)
            elif isinstance(node, ast.Import):
                imports.update(name.name for name in node.names)
        self.assertLessEqual(imports, {"re", "__future__", "unicodedata"})
        for card in templates():
            for row in variants(card["id"]):
                for key in ("task", "task_en", "detail", "detail_en"):
                    self.assertNotIn(row[key], source)

    def test_visible_detail_and_placebo_across_every_permutation(self):
        passed = Counter()
        for definition in templates():
            for v in variants(definition["id"]):
                for lang, suffix in (("zh", ""), ("en", "_en")):
                    task, labels = v["task"+suffix], v["choices"+suffix]
                    for order in permutations(labels):
                        menu = list(order)
                        with self.subTest(task=task, option_order=order, answer=v["correct"]):
                            found = reader.choose(task, v["detail"+suffix], menu, lang)
                            self.assertEqual(found, labels[v["correct"]])
                            self.assertEqual(menu, list(order))
                            self.assertIsNone(reader.choose(task, "", menu, lang))
                            self.assertIsNone(reader.choose(task, v["reason"+suffix], menu, lang))
                            passed[v["mechanism"], lang] += 1
        self.assertEqual(len(passed), 10)
        self.assertEqual(set(passed.values()), {90})

    def test_fresh_nouns_rates_times_and_conditions(self):
        examples = (
            ("zh", "准备口粮", "七人，每人三份。", ["四份", "十四份", "二十一份"], "二十一份"),
            ("en", "Reserve just enough seats.", "27 guests, six seats per table.",
             ["3 tables", "4 tables", "5 tables"], "5 tables"),
            ("zh", "给画室借画板", "借来四排，每排需要六块。", ["6 块", "24 块", "32 块"], "24 块"),
            ("en", "Pick a banner.", "They marked it with a white lantern.",
             ["RED LANTERN", "White lantern", "Blue candle"], "White lantern"),
            ("zh", "拿我们的瓶子", "瓶口画着一只黄色的猫。", ["黑猫", "黄猫", "黄狗"], "黄猫"),
            ("en", "Set an alarm.", "Train arrives at 00:05. Set the alarm forty-five minutes earlier.",
             ["23:20", "00:50", "00:05"], "23:20"),
            ("zh", "确认班车发车时间", "早上 08:10 开门，四十分钟后发车。", ["08:10", "08:50", "07:30"], "08:50"),
            ("en", "Buy juice.", "Buy peach if available, otherwise cherry. Peach is out of stock.",
             ["Cherry", "Apple", "Peach"], "Cherry"),
            ("zh", "订花篮", "首选红菊，缺货就换风铃草。红菊还有。", ["风铃草", "红菊", "兰花"], "红菊"),
            ("en", "Choose a room.", "From left to right are amber, cobalt and jade. Pick the one right of cobalt.",
             ["Cobalt", "Jade", "Amber"], "Jade"),
            ("zh", "选同排的柜子", "从右到左依次是松、梅、竹。选梅左边。", ["梅", "竹", "松"], "竹"),
            ("zh", "取回保温盒", "从下往上编号，在第六层的下两层。", ["第三层", "第五层", "第四层"], "第四层"),
        )
        for lang, task, detail, labels, expected in examples:
            for order in permutations(labels):
                with self.subTest(task=task, order=order):
                    self.assertEqual(reader.choose(task, detail, list(order), lang), expected)

    def test_no_action_on_insufficient_or_conflicting_evidence(self):
        for lang, text, options in (
            ("zh", "不清楚是不是蓝猫。", ["蓝猫", "白猫", "黑猫"]),
            ("zh", "没说要求几份。", ["3 份", "6 份", "9 份"]),
            ("zh", "红花和白花都有。", ["红花", "白花", "黄花"]),
            ("zh", "首选白花，缺货就换红花。", ["红花", "白花", "黄花"]),
            ("zh", "从左到右依次是甲和乙。选乙右边。", ["甲", "乙", "丙"]),
            ("en", "If staffed, buy coffee, otherwise tea. I have no update.", ["Coffee", "Tea", "Soda"]),
            ("en", "Set an alarm at 06:20 or 07:20, ten minutes earlier.", ["06:10", "07:10", "08:10"]),
            ("en", "No blue cats.", ["Blue cats", "Grey cats", "Birds"]),
            ("en", "Two per person.", ["4 cups", "8 cups", "10 cups"]),
            ("en", "Choose between numbers 5 and 9.", ["Room 6", "Room 7", "Room 8"]),
        ):
            with self.subTest(detail=text):
                self.assertIsNone(reader.choose("Task", text, options, lang))
        for detail in (None, [], {}, "", " \t"):
            self.assertIsNone(reader.choose("Task", detail, ["A", "B", "C"]))
        for options in (None, [], "ABC", ["a", None, "c"], ["A", "B", "a"]):
            self.assertIsNone(reader.choose("Label", "marked B", options, "en"))
