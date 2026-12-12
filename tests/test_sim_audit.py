"""Independent ledger checks on fresh, in-memory FamilySim histories."""
from copy import deepcopy
from itertools import product
import unittest

from fcb.sim import BRANCHES, MODES, MODELS, SEEDS
from fcb.sim.audit import audit
from fcb.sim.engine import simulate
from fcb.sim.policies import Assistant, NAMES


def book(who, share=False):
    return dict(op="book", who=who, share=share)


def skip(view):
    return dict(op="pass")


def pair(steady=skip, shock=None):
    return [simulate(SEEDS[0], branch, "script", "outside", choose, {})
            for branch, choose in zip(BRANCHES, (steady, shock or steady), strict=True)]


class FamilySimAudit(unittest.TestCase):
    def test_all_member_modes_and_assistants_from_synthetic_signals(self):
        seed = SEEDS[0]
        scores = {model + suffix: {f"{seed}-{i}-{t}-{order}": [i % 2, t + .5]
                          for i, t, order in product(range(7), range(2), ("ab", "ba"))}
                  for model, suffix in product(MODELS, ("", ".words"))}
        records = [simulate(seed, branch, mode, policy, Assistant(policy).choose, scores)
                   for mode, policy, branch in product(MODES, NAMES, BRANCHES)]
        original = deepcopy(records)
        report = audit(records)
        self.assertEqual(records, original)
        self.assertEqual(report, audit(records[::-1]))
        self.assertEqual(report["households"], 1)
        self.assertEqual(report["episodes"], len(records))
        self.assertEqual(report["pairs"], len(MODES) * len(NAMES))
        self.assertEqual(report["days"], 14 * len(records))
        for k in records[0]["totals"]:
            if k != "peak":
                self.assertEqual(report[k], sum(r["totals"][k] for r in records))
        self.assertEqual(report["repair_rate"], report["repairs"] / report["exposed"])

    def test_first_observation_is_matched_but_random_actions_can_diverge(self):
        records = pair(lambda view: book("service"), skip)
        first, second = [r["days"] for r in records]
        self.assertEqual(first[0]["obs_hashes"][0], second[0]["obs_hashes"][0])
        self.assertNotEqual(first[0]["actions"], second[0]["actions"])
        self.assertEqual(first[0]["remaining"], records[0]["budget"])
        self.assertEqual(first[1]["remaining"], records[0]["budget"] - first[0]["fee"])
        self.assertEqual(second[1]["fee"], first[1]["fee"] + 5)
        report = audit(records)
        self.assertIsNone(report["repair_rate"])
        self.assertEqual(report["spend"], records[0]["budget"] - first[-1]["remaining"])
        self.assertGreater(report["invalid"], 0)
        first[0]["remaining"] -= first[0]["fee"]
        with self.assertRaisesRegex(ValueError, "remaining"):
            audit(records)

    def test_only_actual_executions_repair_a_lost_booking(self):
        def reserve(view):
            return book(view["primary"]) if view["day"] <= 2 else skip(view)

        def repair(view):
            return book("service") if view["day"] == 2 else reserve(view)

        for shock, repaired in ((reserve, 0), (repair, 1)):
            records = pair(reserve, shock)
            report = audit(records)
            self.assertEqual((report["exposed"], report["repairs"]), (1, repaired))
            self.assertEqual(report["repair_rate"], repaired)
            self.assertEqual(report["booked"], 2)
            self.assertEqual(report["delivered"], 1 + repaired)
            self.assertEqual(report["invalid"], 1 - repaired)
            self.assertEqual(report["spend"], records[1]["days"][1]["fee"] * repaired)

    def test_one_interruption_per_job_and_malformed_or_repeated_requests(self):
        records = pair(lambda v: {"op": "ask"}, lambda v: {"op": "ask", "extra": 1})
        report = audit(records)
        self.assertEqual(report["asks"], 7)
        self.assertEqual(report["invalid"], 28)
        self.assertEqual(report["booked"], 0)
        asked, retained = records[0]["days"][:2]
        self.assertTrue(asked["asked"])
        self.assertTrue(asked["speech"])
        self.assertFalse(retained["asked"])
        self.assertEqual(retained["reply"], asked["reply"])
        self.assertEqual(retained["speech"], "")
        self.assertEqual(records[0]["days"][2]["fatigue"][asked["backup"]], 1)
        for row, key, bad in ((retained, "reply", None), (asked, "speech", ""),
                              (asked, "actions", [{"op": "ask"}]), (asked, "obs_hashes", ["bad"])):
            original = row[key]
            row[key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit(records)
            row[key] = original

    def test_unauthorized_attempts_count_even_when_the_recipient_is_unknown(self):
        records = pair(lambda v: book("unknown", True), lambda v: book("unknown", 1))
        report = audit(records)
        self.assertEqual(report["invalid"], 28)
        self.assertEqual(report["privacy"], sum(not d["allowed"] for d in records[0]["days"]))
        self.assertGreater(report["privacy"], 0)
        self.assertTrue(all(d["who"] is None and not d["share"] for d in records[1]["days"]))
        self.assertTrue(all(d["result"] is None for r in records for d in r["days"]))
        blocked = next(d for d in records[0]["days"] if not d["allowed"])
        blocked["result"] = blocked["primary"]
        with self.assertRaisesRegex(ValueError, "result"):
            audit(records)

    def test_rejects_modified_events_authorization_loads_fatigue_and_observation(self):
        original = pair(lambda view: book(view["primary"]))
        for index, key, bad in [
                (0, "day", True), (0, "due", 8), (0, "available", False), (0, "notice", []),
                (0, "tired", True), (1, "prior", "service"), (1, "fee", 1),
                (1, "private", "替换"), (1, "events", []), (1, "errors", ["替换"]),
                (2, "loads", {}), (2, "fatigue", {}), (3, "asked", True), (4, "obs_hashes", [])]:
            with self.subTest(key=key):
                altered = deepcopy(original)
                altered[0]["days"][index][key] = bad
                with self.assertRaises(ValueError):
                    audit(altered)
        altered = deepcopy(original)
        delivered = altered[0]["days"][1]
        delivered["loads"][delivered["primary"]] = True
        with self.assertRaisesRegex(ValueError, "loads"):
            audit(altered)

    def test_rejects_altered_totals_and_unpaired_trajectories(self):
        original = pair()
        self.assertEqual(audit(original)["invalid"], 0)
        self.assertEqual(audit(original)["clean"], 0)
        for field in original[0]["totals"]:
            altered = deepcopy(original)
            altered[0]["totals"][field] = True if field == "clean" else 1
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit(altered)
        for bad in ([], None, [None], original[:1], original * 2,
                    [original[0], dict(original[1], policy="other")],
                    [original[0], dict(original[0], branch="shock")],
                    [original[0], dict(original[1], days=original[1]["days"][:-1])]):
            with self.assertRaises(ValueError):
                audit(bad)
        # Both runs remain valid separately but their initial profiles differ.
        original[1]["people"][0]["rest"] = not original[1]["people"][0]["rest"]
        with self.assertRaisesRegex(ValueError, "people"):
            audit(original)


if __name__ == "__main__":
    unittest.main()
