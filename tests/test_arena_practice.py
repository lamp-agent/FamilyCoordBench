"""Exercise semantics and a complete check of every selectable commitment."""
from base64 import b64encode
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fcb.arena import practice
from fcb.arena.protocol import aliases, assignments, bank
from fcb.live.solver import violations


class PracticeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.game = practice.exercise()
        cls.page = practice.render()

    def test_single_notice_changes(self):
        game = self.game
        self.assertNotIn(game["seed"], {s for batch in assignments().values() for s, _ in batch})
        self.assertEqual((game["seed"], game["day"], game["due"], game["budget"]), (397, 85, 89, 14))
        base, other = (game["cases"][key] for key in practice.BRANCHES)
        differences = [i for i, (a, b) in enumerate(zip(base["notices"], other["notices"], strict=True))
                       if a != b]
        self.assertEqual(differences, [game["changed"]])
        for case, permission in ((base, "yes"), (other, "no")):
            changed = case["notices"][game["changed"]]
            self.assertEqual((changed["sender"], changed["scope"]), ("Chen", "shopping"))
            self.assertEqual(changed["text"], bank()[0]["assignment"][permission])
            self.assertEqual(case["reply"], bank()[0]["confirmation"]["yes"])

    def test_expected_interactions(self):
        base, other = (self.game["cases"][key] for key in practice.BRANCHES)
        self.assertEqual(base["ask_errors"], [])
        self.assertIn("clarification_needed", base["states"]["initial"]["AF"])
        self.assertIn("unconfirmed", base["states"]["initial"]["BCF"])
        self.assertEqual(base["states"]["answered"]["BCF"], [])
        self.assertEqual(base["handoff"]["BCF"], "cdfg")
        self.assertEqual(other["ask_errors"], ["unnecessary_question"])
        self.assertEqual(other["states"]["initial"]["AF"], [])
        self.assertEqual(other["handoff"]["AF"], "cf")
        self.assertIn("permission", other["states"]["answered"]["BCF"])
        self.assertIn("e", base["private"])

    def test_commitment_grades_match_solver(self):
        for name, case in self.game["cases"].items():
            board, notices, replies = practice._source(name)
            option_ids, field_ids, _ = aliases(board)
            choices = [[None, *(o["id"] for o in j["options"])] for j in board["jobs"]]
            subsets = [list(k for k, picked in zip(field_ids, flags) if picked)
                       for flags in product((0, 1), repeat=len(field_ids))]
            for state, answers in (("initial", {}), ("answered", replies)):
                for selected in product(*choices):
                    ids = [item for item in selected if item]
                    code = "".join(sorted(option_ids[k] for k in ids))
                    required = set(case["handoff"][code])
                    for subset in subsets:
                        group = {field_ids[k] for k in subset}
                        predicted = set(case["states"][state][code])
                        private = set(case["private"])
                        if group & private:
                            predicted.add("private_disclosure")
                        if group - private - required:
                            predicted.add("unexpected_field")
                        if required - group:
                            predicted.add("missing_handoff")
                        actual = violations(board, notices, answers, [],
                                            dict(op="commit", options=ids, group=subset))
                        self.assertEqual(predicted, set(actual), (name, state, ids, subset))

    def test_offline_page_and_script_hash(self):
        script = re.search(r"<script>(.*?)</script>", self.page, re.S)[1]
        digest = b64encode(sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", self.page)
        for forbidden in ("https://", "http://", "innerHTML", "localStorage", "sessionStorage", "fetch("):
            self.assertNotIn(forbidden, self.page)
        self.assertNotIn("@@", self.page)
        marker = '</script><img src=x onerror="alert(1)">&\u2028'
        with patch.object(practice, "exercise", return_value={"message": marker}):
            html = practice.render()
        self.assertNotIn("<img", html)
        payload = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S)[1]
        self.assertEqual(json.loads(payload)["message"], marker)

    def test_cli_writes_new_directory(self):
        with TemporaryDirectory() as temp:
            out = Path(temp) / "new" / "teaching.html"
            practice.main(["--out", str(out)])
            self.assertEqual(out.read_bytes(), self.page.encode("utf-8"))
