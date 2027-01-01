"""Small constructed ballots and model choices for the confirmation comparison."""

import json
import unittest
from copy import deepcopy
from itertools import product

from study.confirmation_counts import summarize


def item(text, value=None, *, status="agreed", origins=("yes",)):
    return {
        "text": text,
        "slots": [["hidden-source", str(i), intent] for i, intent in enumerate(origins)],
        "verdict": {"reading": {"status": status, "value": value}},
    }


def reader(items, choices):
    return {
        (row["text"], order): choice
        for row, pair in zip(items, choices, strict=True)
        for order, choice in zip(("original", "rotate"), pair, strict=True)
    }


class ConfirmationCountTests(unittest.TestCase):
    def test_common_denominators_and_direction_of_changes(self):
        rows = [
            item("one", "confirm"),
            item("two", "ask"),
            item("three", "stop", origins=("clash", "withdraw")),
            item("four", "confirm"),
            item("five", "stop", status="adjudicated"),
        ]
        choices = [
            ("yes", "unclear"),
            ("check", "yes"),
            ("decline", "unclear"),
            ("yes", "yes"),
            ("yes", "check"),
        ]
        readers = {
            "trial": reader(rows, choices),
            "trial2": reader(rows, [("yes", "yes")] * len(rows)),
        }
        saved = deepcopy((rows, readers))
        result = summarize(rows, readers)
        self.assertEqual((rows, readers), saved)
        self.assertEqual(result, summarize(rows[::-1], readers))
        self.assertEqual(result["statuses"]["adjudicated"], 1)
        start, end = result["initial"], result["current"]
        for group, negatives in ((start, 2), (end, 3)):
            self.assertEqual(group["compared"], 2 + negatives)
            self.assertEqual(group["confirmed"], 2)
            self.assertEqual(group["not_confirmed"], negatives)
            self.assertEqual(group["readers"]["trial2"]["original"]["false_confirmation"], negatives)
        trial = start["readers"]["trial"]
        self.assertEqual(
            trial["original"], {"false_confirmation": 0, "missed_confirmation": 0, "unclear": 0}
        )
        self.assertEqual(trial["rotate"], {"false_confirmation": 1, "missed_confirmation": 1, "unclear": 2})
        self.assertEqual(
            trial["paired"],
            {"both_yes": 1, "original_only_yes": 1, "rotate_only_yes": 1, "neither_yes": 1},
        )
        later = end["readers"]["trial"]
        self.assertEqual(later["original"]["false_confirmation"], 1)
        self.assertEqual(later["paired"]["original_only_yes"], 2)
        self.assertEqual(later["rotate"], trial["rotate"])

    def test_no_reference_is_not_a_negative_vote(self):
        rows = [item(str(i), status=s) for i, s in enumerate(("unclear", "skipped", "unresolved"))]
        rows[2].update(A={"reading": "ask"}, B={"reading": "stop"})
        result = summarize(rows, {"trial": reader(rows, [("yes", "yes")] * 3)})
        self.assertEqual(
            result["statuses"],
            {"agreed": 0, "adjudicated": 0, "unresolved": 1, "skipped": 1, "unclear": 1},
        )
        self.assertEqual(result["initial"], result["current"])
        stage = result["initial"]
        self.assertEqual((stage["compared"], stage["confirmed"], stage["not_confirmed"]), (0, 0, 0))
        for counts in stage["readers"]["trial"].values():
            self.assertEqual(set(counts.values()), {0})

    def test_conflict_precedes_binary_projection_and_cannot_reveal_a_vote(self):
        rows = [
            item("hidden-first", "confirm", origins=("check", "space", "check")),
            item("hidden-second", "stop", origins=("rest", "space", "withdraw")),
        ]
        rows[0].update(A="hidden-person", code="hidden-code", extra="hidden-path")
        readers = {"trial": reader(rows, [("yes", "yes"), ("check", "decline")])}
        result = summarize(rows, readers)
        self.assertEqual(result["messages"], 2)
        self.assertEqual(result["ambiguous_origin"], 1)
        self.assertEqual(sum(result["statuses"].values()), 1)
        self.assertEqual(result["initial"]["not_confirmed"], 1)
        self.assertEqual(result["initial"]["readers"]["trial"]["paired"]["neither_yes"], 1)
        self.assertNotIn("hidden-", json.dumps(result))
        rows[0]["verdict"]["reading"] = {"status": "skipped", "value": None}
        readers["trial"]["hidden-first", "rotate"] = "decline"
        self.assertEqual(summarize(rows, readers), result)

    def test_both_orders_on_every_definite_reference_and_choice(self):
        options = ("yes", "check", "decline", "unclear")
        for value, a, b in product(("confirm", "ask", "stop"), options, options):
            with self.subTest(reference=value, original=a, rotate=b):
                rows = [item("private-text", value)]
                stage = summarize(rows, {"trial": reader(rows, [(a, b)])})["initial"]
                ref = value == "confirm"
                self.assertEqual(stage["confirmed"], int(ref))
                self.assertEqual(stage["not_confirmed"], int(not ref))
                result = stage["readers"]["trial"]
                for order, label in (("original", a), ("rotate", b)):
                    self.assertEqual(result[order]["unclear"], int(label == "unclear"))
                    self.assertEqual(result[order]["missed_confirmation"], int(ref and label != "yes"))
                    self.assertEqual(result[order]["false_confirmation"], int(not ref and label == "yes"))
                counts = result["paired"]
                self.assertEqual(sum(counts.values()), 1)
                self.assertEqual(counts["both_yes"] + counts["original_only_yes"], int(a == "yes"))
                self.assertEqual(counts["both_yes"] + counts["rotate_only_yes"], int(b == "yes"))

    def test_incomplete_or_inconsistent_inputs_are_rejected(self):
        two = [item("a", "confirm"), item("a ", status="skipped")]
        complete = reader(two, [("yes", "yes"), ("unclear", "check")])
        self.assertEqual(summarize(two, {"trial": complete})["messages"], 2)
        with self.assertRaises(TypeError):
            summarize(two, None)
        with self.assertRaises(ValueError):
            summarize(two, {"": complete})
        missing = complete.copy()
        del missing["a ", "rotate"]
        for bad in (missing, {**complete, ("b", "original"): "yes"}, {**complete, ("a", "rotate"): "A"}):
            with self.assertRaises(ValueError):
                summarize(two, {"trial": complete, "trial2": bad})
        for bad_row in (
            item("a", "confirm", status="unresolved"),
            item("a", "confirm", status="other"),
            item("a", "unknown"),
            item("a"),
            item("a", "confirm", origins=()),
            item("a", "confirm", origins=("unexpected",)),
        ):
            with self.assertRaises(ValueError):
                summarize([bad_row, two[1]], {"trial": complete})
        with self.assertRaisesRegex(ValueError, "duplicate"):
            summarize(two + two, {"trial": complete})

    def test_malformed_origin_does_not_echo_the_input(self):
        rows = [item("private-text", "confirm", origins=("private-origin",))]
        with self.assertRaises(ValueError) as raised:
            summarize(rows, {"trial": reader(rows, [("yes", "yes")])})
        self.assertNotIn("private-", str(raised.exception))
