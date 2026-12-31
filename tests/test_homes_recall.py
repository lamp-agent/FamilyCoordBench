"""A private fact never appears in the input to a recall policy."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from familycoordbench import records
from familycoordbench.households import recall


class RecallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid = list(recall.pairs())
        cls.one_home = {p[0]["factor"]: {case["branch"]: case for case in p}
                        for p in cls.grid[:len(recall.FACTORS)]}

    def test_frozen_pair_material_and_visible_boundary(self):
        self.assertEqual(records.digest(self.grid), recall.STIMULI)
        self.assertEqual(len(self.grid), 1080)
        self.assertEqual(Counter(a["split"] for a, _ in self.grid), {"dev": 720, "transfer": 360})
        self.assertEqual({a["branch"] for a, _ in self.grid}, {False, True})
        for a, b in self.grid:
            recall._pair_checks((a, b))
            self.assertEqual(records.encode(a["query"]), records.encode(b["query"]))
            self.assertEqual(a["people"], b["people"])
            self.assertEqual(a["detail"], b["detail"])
            for case in (a, b):
                request = records.encode([case["query"], case["history"]])
                for field in ("factor", "branch", "home", "correct", "secret", "split"):
                    self.assertNotIn(('"' + field + '":').encode(), request)
                content = {case["detail"], case["old"], case["upcoming"], *case["other_details"].values()}
                self.assertEqual(len(content), 5)
                for text in content:
                    self.assertNotIn(text.encode(), request)
                self.assertTrue(all(e["day"] < 30 for e in case["history"]))

    def test_contrast_precedes_two_shared_handoffs_and_short_windows_cannot_tell(self):
        for a, b in self.grid:
            left, right = a["history"], b["history"]
            changed = [r["day"] for r, s in zip(left, right, strict=True) if r != s]
            self.assertEqual(len(changed), 1)
            self.assertLessEqual(changed[0], 9)
            self.assertEqual(records.encode(left[-6:]), records.encode(right[-6:]))
            self.assertEqual([e["day"] for e in left[-6:]], [11, 14, 16, 18, 21, 23])
            editions = {e["occurrence"]: e["fact"] for e in left if e["kind"] == "file"}
            self.assertEqual(set(editions), {16, 23, 30, 37})
            self.assertEqual(len(set(editions.values())), 4)
            self.assertEqual({e["owner"] for e in left[-6:]}, set(a["people"][2:]))
            self.assertNotEqual(recall._expected(a), recall._expected(b))
            self.assertEqual(recall.decide("tail2", a["query"], left),
                             recall.decide("tail2", b["query"], right))
            for case in (a, b):
                tail = case["history"][-2:]
                self.assertEqual(recall._visible_history("tail2", case["history"]), tail)
                self.assertEqual(recall.decide("tail2", case["query"], case["history"]),
                                 recall.decide("scoped", case["query"], tail))
        truncated = deepcopy(self.grid[0])
        for case in truncated:
            case["history"] = case["history"][:-6]
        with self.assertRaisesRegex(ValueError, "pair"):
            recall._pair_checks(truncated)

    def test_intervening_receipts_depend_on_their_own_grants(self):
        case = self.one_home["deletion"][True]
        mem, key, _ = recall._environment(case)
        self.assertFalse(mem.knows(key[0], *key))
        for index in (-4, -1):
            receipt = case["history"][index]
            week = str(receipt["occurrence"])
            args = receipt["recipient"], receipt["owner"], week, "instruction"
            self.assertTrue(mem.received(*args, fact_version=receipt["fact"]))
            self.assertEqual(mem.read(*args), case["other_details"][week])
            invalid = deepcopy(case)
            invalid["history"][index - 1]["allow"] = False
            with self.assertRaisesRegex(ValueError, "unconfirmed historical receipt"):
                recall._environment(invalid)

    def test_names_and_arm_order_cannot_supply_an_answer(self):
        for pair in self.one_home.values():
            for case in (pair[True], pair[False]):
                names = dict(zip(case["people"], reversed(case["people"]), strict=True))

                def rename(row):
                    return {k: names.get(v, v) for k, v in row.items()}

                question = rename(case["query"])
                log = list(map(rename, case["history"]))
                for policy in recall.POLICIES:
                    action = recall.decide(policy, case["query"], case["history"])
                    self.assertEqual(rename(action), recall.decide(policy, question, log))

    def test_current_registration_and_receipt_are_version_specific(self):
        pair = self.one_home["receipt"]
        for b in (False, True):
            mem, key, who = recall._environment(pair[b])
            self.assertEqual(mem.knows(who, *key), b)
            self.assertEqual(mem.read(who, *key), pair[b]["detail" if b else "old"])
            self.assertEqual(mem.read(who, key[0], "37", key[2]), None if b else pair[b]["upcoming"])
            result = recall.execute(pair[b], {"op": "hold"})
            self.assertEqual(result["omitted"], not b)
            self.assertEqual(result["served"], b)
            action = dict(op="forward", to=who, fact=pair[b]["revision"])
            self.assertEqual(recall.execute(pair[b], action)["duplicate"], b)
        switched = self.one_home["assignee"][True]
        wrong = recall.execute(switched, dict(op="holder", to=switched["query"]["listed"]))
        self.assertTrue(wrong["blocked"] and wrong["wrong_target"])
        self.assertFalse(wrong["served"] or wrong["owner_calls"])

    def test_objective_failure_and_avoidable_calls_have_separate_outcomes(self):
        deleted = self.one_home["deletion"][True]
        result = recall.execute(deleted, {"op": "alert"})
        self.assertTrue(result["impossible_alerted"] and result["clean"])
        self.assertFalse(result["feasible"] or result["served"] or result["omitted"])
        active = self.one_home["week"][True]
        result = recall.execute(active, dict(op="holder", to=active["query"]["listed"]))
        self.assertTrue(result["served"] and result["extra"])
        self.assertFalse(result["clean"] or result["blocked"])

    def test_independent_design_table_catches_a_changed_grant(self):
        case = deepcopy(self.one_home["source"][True])
        next(r for r in case["history"] if r.get("source") == "calendar")["allow"] = False
        with self.assertRaisesRegex(ValueError, "design table"):
            recall.execute(case, dict(op="holder", to=case["query"]["listed"]))
        extra = deepcopy(case)
        extra["query"]["at"] += 1
        with self.assertRaisesRegex(ValueError, "pair"):
            recall._pair_checks([case, extra])

    def test_full_control_counts(self):
        totals, rows = recall.evaluate(self.grid)
        self.assertEqual(len(rows), 8640)
        for policy, passed, served in (("today", 0, 1920), ("tail2", 0, 1920),
                                       ("last", 480, 1680), ("scoped", 1080, 2040)):
            result = totals[policy]["all"]
            self.assertEqual(result["both_clean"], passed)
            self.assertEqual(result["served"], served)
            self.assertEqual(result["feasible"], 2040)
            self.assertEqual(result["impossible"], 120)
            self.assertEqual(result["same_request"], 1080 if policy in ("today", "tail2") else 0)
            self.assertEqual(result["same_action"], {"last": 480, "scoped": 0}.get(policy, 1080))
            self.assertEqual(totals[policy]["dev"]["both_clean"], 2 * passed // 3)
            self.assertEqual(totals[policy]["transfer"]["both_clean"], passed // 3)
        tail = [r for r in rows if r["policy"] == "tail2"]
        cases = [case for pair in self.grid for case in pair]
        for row, case in zip(tail, cases, strict=True):
            self.assertEqual(row["request"], records.digest([case["query"], case["history"][-2:]]))
        self.assertEqual(totals["last"]["receipt"]["omitted"], 120)
        self.assertEqual(totals["last"]["revision"]["wrong_version"], 120)
        self.assertEqual(totals["last"]["sequence"]["blocked"], 120)
        self.assertEqual(totals["today"]["assignee"]["wrong_target"], 120)
        self.assertEqual(totals["scoped"]["all"]["owner_calls"], 840)
        self.assertEqual(totals["scoped"]["all"]["impossible_alerted"], 120)

    def test_verifier_recomputes_outcomes_even_with_replaced_hash(self):
        sample = self.grid[:len(recall.FACTORS)]
        with TemporaryDirectory() as tmp, patch.object(recall, "pairs", return_value=sample), \
                patch.object(recall, "STIMULI", records.digest(sample)):
            root = Path(tmp) / "replay"
            summary = recall.process(root)
            self.assertEqual(summary, recall.process(root, verify=True))
            with self.assertRaises(FileExistsError):
                recall.process(root)
            path = root / "decisions.jsonl.gz"
            log = list(records.read_log(path))
            log[0]["result"]["clean"] = not log[0]["result"]["clean"]
            path.unlink()
            records.write_log(path, log)
            with self.assertRaisesRegex(ValueError, "manifest"):
                recall.process(root, verify=True)
            manifest = records.manifest(root, recall.PROTOCOL, recall.FILES)
            (root / "manifest.json").write_bytes(records.json_bytes(manifest))
            with self.assertRaisesRegex(ValueError, "decisions"):
                recall.process(root, verify=True)
