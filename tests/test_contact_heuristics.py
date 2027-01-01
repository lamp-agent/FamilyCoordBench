"""Recount the public contact diagnostics and independently solve every fee edit."""

from __future__ import annotations

import json
import unittest
from collections import Counter, defaultdict
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import mock_open, patch

from familycoordbench.analysis import contact_heuristics as h
from familycoordbench.records import digest, json_bytes, read_log
from tools.read_contact_menus import _job, scores

ROOT = Path(__file__).resolve().parents[1] / "results" / "contact-boundary"


class ContactHeuristicsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.menus = list(read_log(ROOT / "menus.jsonl.gz"))
        with patch.object(h.trial, "_score", wraps=h.trial._score) as replay:
            cls.data = h.report(ROOT)
            cls.replays = replay.call_count
        cls.rules = h.rules(cls.data["chosen_configurations"])

    def test_frozen_results_include_unseen_patterns_and_replay_paths(self):
        self.assertEqual(self.data["source_protocol"], "fcb-contact-boundary/1")
        self.assertEqual(
            self.data["source_plan_sha256"],
            "ff0683dc190d16505100aaea3c258a6ad6f08678372697e8210be13f8c1cb672",
        )
        self.assertEqual(self.replays, 5)
        self.assertIn("full earlier panel", self.data["legacy_posthoc"])
        expected = {
            "coarse": (25, 15, 10, 4, 1050, 49248),
            "pair_penalty": (18, 8, 10, 7, 1020, 49152),
            "greedy": (24, 12, 12, 6, 1068, 49440),
            "single_pair_control": (8, 3, 5, 3, 882, 48216),
            "legacy_posthoc": (28, 14, 14, 11, 1128, 49704),
        }
        self.assertEqual(set(self.rules), set(expected))
        subsets = ("all", "dev", "transfer", "transfer_distinct")
        for name, counts in expected.items():
            totals = self.data["results"][name]["totals"]
            all_ = totals["all"]
            self.assertEqual([totals[s]["homes"] for s in subsets], [32, 15, 17, 11])
            self.assertEqual(
                (
                    *(totals[s]["perfect_homes"] for s in subsets),
                    all_["correct"],
                    all_["points"],
                ),
                counts,
                name,
            )
            self.assertEqual(all_["decisions"], 1152)
            self.assertEqual(all_["tables_correct"], 6 * counts[0])
            self.assertEqual(all_["points"] + all_["regret"], 49872)

    def test_selection_uses_just_one_order_in_development_and_breaks_ties(self):
        dev = [r for r in self.menus if r["split"] == "dev" and r["order"] == "ABC"]
        configs, grid = h.select(
            [*reversed(dev), {"split": "transfer"}, {"split": "dev", "order": "BCA"}]
        )
        self.assertEqual(grid, self.data["dev_grid"])
        self.assertEqual(
            configs,
            {
                "greedy": ["greedy", False, "second", "early"],
                "pair_penalty": ["pair", True, "all", "max"],
                "single_pair_control": ["pair", False, 0, "sum"],
            },
        )
        # The pair penalties 'max' and 'unique' tie. The first one wins.
        self.assertEqual(
            [(r["perfect"], r["correct"]) for r in grid["pair_penalty"][-2:]],
            [(8, 79), (8, 79)],
        )
        for broken in (dev[1:], [*dev, dev[0]]):
            with self.assertRaises(ValueError):
                h.select(broken)
        with self.assertRaises(ValueError):
            h.rules({**configs, "greedy": ["greedy", False, "second", "invalid"]})

    def test_visible_text_predictions_are_invariant_to_option_and_reply_order(self):
        for name, choose in self.rules.items():
            people = defaultdict(set)
            answers = []
            for row in self.menus:
                message = row["prompt"][1]
                letter = choose(message)
                answers.append(letter)
                people[row["home"], row["phase"], row["reply"]].add(
                    row["people"][letter]
                )
                if row["order"] == "ABC":
                    lines = message.splitlines()
                    for i in range(5, 8):
                        prefix, replies = lines[i].split("：")
                        lines[i] = (
                            prefix + "：" + " / ".join(replies.split(" / ")[::-1])
                        )
                    self.assertEqual(choose("\n".join(lines)), letter)
            self.assertEqual(len(people), 192)
            self.assertTrue(all(len(v) == 1 for v in people.values()))
            self.assertEqual(
                digest(answers), self.data["results"][name]["choices_sha256"]
            )
            with self.assertRaises(ValueError):
                choose(message.splitlines()[0])

    def test_independent_chinese_solver_reconstructs_all_56_fee_edits(self):
        # Only the displayed lines and the source household labels enter this calculation.
        changed = defaultdict(list)
        for row in self.menus:
            if row["order"] != "ABC":
                continue
            system, message = row["prompt"]
            lines = message.splitlines()
            budget = int(lines[0].split("，")[0].split()[-1])
            if not budget:
                continue
            base = scores(system, message)
            for i in range(1, 4):
                if _job(lines[i]).fee:
                    continue
                copy = lines.copy()
                copy[i] = copy[i].replace("花费 0，", "花费 1，")
                new = scores(system, "\n".join(copy))
                old = max(base, key=base.get)
                best = [k for k in new if new[k] == max(new.values())]
                changed[row["home"], i].append(
                    {
                        "phase": row["phase"],
                        "reply": row["reply"],
                        "before": {row["people"][k]: v for k, v in base.items()},
                        "after": {row["people"][k]: v for k, v in new.items()},
                        "original": row["people"][old],
                        "edited": row["people"][best[0]] if len(best) == 1 else None,
                    }
                )
        probe = self.data["fee_probe"]
        self.assertEqual(probe["zero_budget_homes"], [1008, 1053, 1066, 1087])
        self.assertEqual(
            (len(changed), probe["trials"], probe["positive_budget_homes"]),
            (56, 56, 28),
        )
        self.assertEqual(
            probe["dispositions"],
            {"tied": 30, "single": 6, "unchanged": 11, "multiple": 9},
        )
        self.assertEqual(
            Counter(s["status"] for s in probe["screen"]), probe["dispositions"]
        )
        self.assertEqual({(s["home"], s["job"]) for s in probe["screen"]}, set(changed))
        selected = {(s["home"], s["job"]): s for s in probe["selected"]}
        self.assertEqual(
            set(selected),
            {(1014, 1), (1026, 3), (1088, 1), (1091, 2), (1108, 2), (1112, 2)},
        )
        for record in probe["screen"]:
            key = record["home"], record["job"]
            cells = changed[key]
            self.assertEqual(len(cells), 6)
            ties = sum(c["edited"] is None for c in cells)
            switches = sum(
                c["edited"] is not None and c["edited"] != c["original"] for c in cells
            )
            self.assertEqual((ties, switches), (record["ties"], record["switches"]))
            self.assertEqual(key in selected, (ties, switches) == (0, 1))
            if key in selected:
                item = selected[key]
                self.assertEqual(
                    (item["phase"], item["reply"]), ("overlap", "unavailable")
                )
                self.assertCountEqual(cells, item["cells"])
                fees = item["fees"].copy()
                fees[key[1] - 1] += 1
                self.assertEqual(item["fees_after"], fees)
                self.assertLessEqual(max(fees), item["budget"])

    def test_no_fee_blind_rule_can_answer_both_versions(self):
        probe = self.data["fee_probe"]
        self.assertEqual(probe["switched_pairs"], 36)
        self.assertEqual(set(probe["correct_on_switched_pairs"]), set(self.rules))
        for name, result in probe["correct_on_switched_pairs"].items():
            after = 6 if name == "legacy_posthoc" else 0
            self.assertEqual(
                result, {"pairs": 36, "before": 36 - after, "after": after, "both": 0}
            )

    def test_changed_plan_questions_or_calendar_records_fail_before_scoring(self):
        plan = json.loads((ROOT / "plan.json").read_bytes())
        with (
            patch.object(
                Path, "read_bytes", return_value=json_bytes({**plan, "menus": 1151})
            ),
            self.assertRaisesRegex(ValueError, "frozen"),
        ):
            h.report(ROOT)
        with (
            patch.object(h, "read_log", side_effect=[self.menus[:-1], []]),
            self.assertRaisesRegex(ValueError, "questions"),
        ):
            h.report(ROOT)
        with (
            patch.object(h, "read_log", side_effect=[self.menus, [{"points": 0}]]),
            self.assertRaisesRegex(ValueError, "paths"),
        ):
            h.report(ROOT)

    def test_cli_uses_new_output_and_verifies_canonical_bytes(self):
        raw = json_bytes(self.data)
        with (
            patch.object(h, "report", return_value=self.data),
            redirect_stdout(StringIO()),
            redirect_stderr(StringIO()),
        ):
            with patch.object(Path, "open", mock_open()) as handle:
                h.main([str(ROOT), "--out", "report.json"])
                handle.assert_called_once_with("xb")
                handle().write.assert_called_once_with(raw)
            with patch.object(Path, "read_bytes", side_effect=[raw, raw + b" "]):
                h.main([str(ROOT), "--verify", "report.json"])
                with self.assertRaises(SystemExit) as invalid:
                    h.main([str(ROOT), "--verify", "report.json"])
                self.assertEqual(invalid.exception.code, 2)
