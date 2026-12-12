"""Deterministic synthetic checks. No participant records are used."""
from pathlib import Path
import tempfile
import unittest

from study import review


class ReviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)
        self.path = self.tmp / "cases.jsonl"
        self.rows = [
            {"case_id": f"masked-case-{i}", "observation": {
                "request": {"title": "Prepare dinner </script>"},
                "options": [{"id": "o6"}, {"id": "o7"}], "fields": [{"id": "f1"}]},
             "action": {"op": "ask", "share": []}}
            for i in range(3)
        ]
        review.write_jsonl(self.path, self.rows)
        self.cases = review.read_cases(self.path)
        self.a = self.tmp / "a.jsonl"
        self.b = self.tmp / "b.jsonl"

    def ballots(self, role):
        packets, lookup = review.packet(self.cases, role, "demo")
        ballots = {lookup[p["template"]["review_id"]]: p["template"] for p in packets}
        for i, row in enumerate(self.rows):
            votes = ballots[row["case_id"]]["ratings"]
            votes.update(realism="revise", acceptable_options=["o6", "o7"],
                         withhold_from_group=[], action_ok="no" if i else "yes",
                         burden="reasonable")
        return list(ballots[row["case_id"]] for row in self.rows)

    def test_form_hides_source_keys_and_script_terminators(self):
        forms = self.tmp / "forms"
        review.prepare(self.cases, forms)
        for role in ("A", "B"):
            text = (forms / f"review-{role}.html").read_text(encoding="utf8")
            self.assertNotIn("masked-case-", text)
            self.assertNotIn("dinner </script>", text)
            self.assertNotIn("__PACKET__", text)
        a = set(review.packet(self.cases, "A", "demo")[1])
        b = set(review.packet(self.cases, "B", "demo")[1])
        self.assertFalse(a & b)
        with self.assertRaises(FileExistsError):
            review.prepare(self.cases, forms)

    def test_missing_unknown_and_empty_set_are_distinct(self):
        a, b = self.ballots("A"), self.ballots("B")
        b.pop()
        b[0]["ratings"]["realism"] = "unknown"
        b[0]["ratings"]["action_ok"] = None
        b[1]["ratings"]["acceptable_options"].reverse()
        review.write_jsonl(self.a, a)
        review.write_jsonl(self.b, b)
        r = review.score(self.cases, self.a, self.b, self.tmp / "results")
        self.assertEqual(r["absent_rows"], {"A": 0, "B": 1})
        self.assertEqual(r["cell_counts"]["missing"], 6)
        self.assertEqual(r["cell_counts"]["unknown"], 1)
        self.assertEqual(r["disputed_cells"], 0)
        self.assertEqual(r["pre_adjudication"]["withhold_from_group"]["mean_jaccard"], 1)
        self.assertIsNone(r["pre_adjudication"]["burden"]["kappa"])

    def test_judge_sees_disputed_columns_only_and_agreement_is_frozen(self):
        a, b = self.ballots("A"), self.ballots("B")
        b[1]["ratings"].update(action_ok="yes", acceptable_options=["o6"])
        review.write_jsonl(self.a, a)
        review.write_jsonl(self.b, b)
        out = self.tmp / "results"
        r = review.score(self.cases, self.a, self.b, out)
        self.assertEqual(r["disputed_cells"], 2)
        self.assertEqual(r["cell_counts"]["unresolved"], 2)
        self.assertAlmostEqual(r["pre_adjudication"]["acceptable_options"]["mean_jaccard"], 5/6)
        self.assertAlmostEqual(r["pre_adjudication"]["action_ok"]["kappa"], .4)
        judge = list(review.load_rows(out / "blank-J.jsonl"))
        self.assertEqual(len(judge), 1)
        self.assertEqual(judge[0]["ratings"], {"action_ok": None, "acceptable_options": None})
        judge[0]["ratings"].update(action_ok="yes", acceptable_options="unknown")
        review.write_jsonl(self.tmp / "j.jsonl", judge)
        done = review.score(self.cases, self.a, self.b, self.tmp / "final",
                            judge=self.tmp / "j.jsonl")
        self.assertEqual(done["pre_adjudication"], r["pre_adjudication"])
        self.assertEqual(done["cell_counts"]["adjudicated"], 1)
        self.assertEqual(done["cell_counts"]["unresolved"], 1)

    def test_wrong_mode_or_wrong_reviewer_or_changed_input_rejected(self):
        review.write_jsonl(self.a, self.ballots("A"))
        for role, mode in [("A", "human"), ("B", "demo")]:
            with self.assertRaises(ValueError):
                review.read_ballots(self.a, self.cases, role, mode)
        self.cases[self.rows[0]["case_id"]]["action"] = {"op": "cancel"}
        with self.assertRaises(ValueError):
            review.read_ballots(self.a, self.cases, "A", "demo")

    def test_duplicates_malformed_inputs_and_unsupported_votes_rejected(self):
        review.write_jsonl(self.a, self.ballots("A") * 2)
        with self.assertRaises(ValueError):
            review.read_ballots(self.a, self.cases, "A", "demo")
        for idx, value in enumerate([["missing"], ["o6", "o6"], True, "o6"]):
            ballots = self.ballots("B")
            ballots[0]["ratings"]["acceptable_options"] = value
            bad = self.tmp / f"bad{idx}"
            review.write_jsonl(bad, ballots)
            with self.assertRaises(ValueError):
                review.read_ballots(bad, self.cases, "B", "demo")
        self.path.write_text('{"a":1,"a":2}', encoding="utf-8")
        with self.assertRaises(ValueError):
            list(review.load_rows(self.path))

    def test_incomplete_case_and_hidden_labels_rejected(self):
        for i, rows in enumerate([self.rows * 2, [dict(self.rows[0], policy="leak")],
                                  [dict(self.rows[0], observation={})], []]):
            path = self.tmp / str(i)
            review.write_jsonl(path, rows)
            with self.assertRaises(ValueError):
                review.read_cases(path)

    def test_unrated_template_is_not_measured_agreement(self):
        forms = self.tmp / "forms"
        review.prepare(self.cases, forms, "human")
        stats = review.score(self.cases, forms/"blank-A.jsonl", forms/"blank-B.jsonl",
                             self.tmp/"empty", "human")
        self.assertEqual(stats["cell_counts"]["missing"], 15)
        self.assertEqual(stats["mode"], "human")
        self.assertIn("not verified", stats["provenance"])
        self.assertIsNone(stats["pre_adjudication"]["action_ok"]["agreement"])

    def test_hidden_key_scores_resolved_columns_only(self):
        a, b = self.ballots("A"), self.ballots("B")
        b[1]["ratings"]["action_ok"] = "yes"
        review.write_jsonl(self.a, a)
        review.write_jsonl(self.b, b)
        key = self.tmp / "key.jsonl"
        labels = [dict(case_id=x["case_id"], acceptable_options=["o7","o6"],
                       withhold_from_group=[], action_ok="yes") for x in self.rows]
        review.write_jsonl(key, labels)
        stats = review.score(self.cases, self.a, self.b, self.tmp/"graded", key=key)
        matches = stats["program_comparison"]
        self.assertEqual(matches["action_ok"], dict(agreement=.5, compared=2, mismatches=1, unrated=1))
        self.assertEqual(matches["acceptable_options"]["agreement"], 1)
        partial = self.tmp/"short"
        review.write_jsonl(partial, labels[:-1])
        with self.assertRaises(ValueError):
            review.read_key(partial, self.cases)


if __name__ == "__main__":
    unittest.main()
