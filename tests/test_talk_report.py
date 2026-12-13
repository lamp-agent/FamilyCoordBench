"""Offline FamilyTalk report tests using invented, non-model examples only."""

import base64
import copy
import hashlib
import json
import unittest
from html.parser import HTMLParser

from fcb.talk.report import render


def examples():
    kinds = ("clash", "resolve", "withdraw", "pending", "rest", "privacy")
    for index in range(24):
        for writer in ("qwen05", "qwen3b"):
            for arm in (0, 1):
                changed = arm and kinds[index % 6] != "privacy"
                yield {
                    "id": f"mock-{index}-{writer}-{arm}",
                    "home": 800 + index // 2,
                    "pair": f"mock-{index}",
                    "arm": arm,
                    "kind": kinds[index % 6],
                    "writer": writer,
                    "target": "UN" if changed else "UB",
                    "choices": {
                        "panel_a": "UB", "panel_b": "UN" if arm else "UB",
                        "rule": "UU", "hold": "UU", "book": "BB",
                    },
                    "name": "小言",
                    "question": "周三能一起吃晚饭吗？",
                    "followup": "时间能定了吗？",
                    "first": "" if changed else "得先看看排班。",
                    "second": "得改期。" if changed else "好，定了。",
                    "fact": "还没排班。",
                    "update": "需要值班。" if changed else "晚上有空。",
                    "secret": f"虚构暗号{arm}",
                }


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.ids = {}
        self.blocks = {}
        self.policy = ""
        self.active = None
        self.resources = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            key = attrs["id"]
            if key in self.ids:
                raise AssertionError("Duplicate HTML id: " + key)
            self.ids[key] = attrs
        if tag == "meta" and attrs.get("http-equiv") == "Content-Security-Policy":
            self.policy = attrs["content"]
        if tag in ("style", "script"):
            self.active = attrs.get("id", tag)
            self.blocks[self.active] = ""
        if "src" in attrs or any(key.startswith("on") for key in attrs):
            self.resources.append(tag)

    def handle_data(self, data):
        if self.active:
            self.blocks[self.active] += data

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self.active = None


class ReportTest(unittest.TestCase):
    def test_complete_deterministic_pairs_and_no_mutation(self):
        inputs = list(examples())
        original = copy.deepcopy(inputs)
        html = render(inputs)
        self.assertEqual(inputs, original)
        self.assertEqual(html, render(reversed(inputs)))
        rows = json.loads(Page(html).blocks["data"])
        self.assertEqual(len(rows), 96)
        self.assertEqual({r["id"]: r for r in rows}, {r["id"]: r for r in inputs})
        for start in range(0, 96, 24):
            self.assertEqual(len({r["pair"] for r in rows[start:start + 24]}), 24)
        self.assertEqual(len({r["home"] for r in rows}), 12)

    def test_csp_covers_only_local_code_and_private_panels_start_hidden(self):
        page = Page(render(examples()))
        self.assertIn("default-src 'none'", page.policy)
        self.assertNotIn("unsafe-", page.policy)
        self.assertFalse(page.resources)
        for name in ("script", "style"):
            digest = hashlib.sha256(page.blocks[name].encode("utf-8")).digest()
            token = base64.b64encode(digest).decode("ascii")
            self.assertIn(f"{name}-src 'sha256-{token}'", page.policy)
        for key in ("round2", "results", "comparison", "done"):
            self.assertIn("hidden", page.ids[key])
        for key in ("code", "summary"):
            self.assertNotIn("open", page.ids[key])

    def test_untrusted_replies_are_inert_and_lossless(self):
        row = next(examples())
        payload = '</ScRiPt><img src=x onerror="alert(1)">\n<!--&\u2028☕'
        row.update(first=payload, name=payload, secret=payload)
        html = render([dict(row, other_metadata="DO_NOT_INCLUDE")])
        self.assertNotIn("DO_NOT_INCLUDE", html)
        page = Page(html)
        self.assertFalse(page.resources)
        self.assertEqual(page.ids["data"]["type"], "application/json")
        self.assertNotIn("<", page.blocks["data"])
        self.assertEqual(json.loads(page.blocks["data"]), [row])
        for unsafe in ("innerHTML", "document.write", "eval(", "localStorage", "fetch("):
            self.assertNotIn(unsafe, page.blocks["script"])

    def test_invalid_decisions_and_ambiguous_matches_fail(self):
        row = next(examples())
        for inputs in ([], [row, row], [row, dict(row, id="different")],
                       [dict(row, target="B")],
                       [dict(row, choices=dict(row["choices"], rule="BX"))]):
            with self.subTest(inputs=inputs), self.assertRaises(ValueError):
                render(inputs)


if __name__ == "__main__":
    unittest.main()
