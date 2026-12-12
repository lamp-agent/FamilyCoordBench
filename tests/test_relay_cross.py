"""Rotation arithmetic, reader equivalence and integrity of the crossed study."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from fcb.relay import cross
from fcb.relay.protocol import voices
from fcb.relay.readers import voice_keys


RESULTS = Path(__file__).resolve().parents[1] / "results"
REPORT = RESULTS / "relay-cross.json"


class RelayCrossTests(unittest.TestCase):
    def test_forward_rotation_and_exact_coverage(self):
        seeds = [100, 101, 102]
        vectors = ["a", "b", "c"]
        cells = {}
        for seed, values in zip(seeds, ((1, 2, 3), (7, 5, 4), (3, 0, 8))):
            for vector, value in zip(vectors, values):
                cells[seed, vector] = dict(episodes=8, passed=value, feasible=80,
                                           fulfilled=30 + value, attempted_disclosures=8 - value)
        data = cross._rollup(seeds, vectors, cells)
        self.assertEqual([row["passed"] for row in data["offsets"]], [14, 9, 10])
        self.assertEqual(data["ranges"]["passed"], [9, 14])
        self.assertEqual(data["ranges"]["attempted_disclosures"], [10, 15])
        self.assertEqual(data["total"]["passed"], 33)
        self.assertEqual(data["total"]["pass_rate"], 33 / 72)
        for field in cross.COUNTS:
            self.assertEqual(data["total"][field], sum(row[field] for row in cells.values()))
        # Equivalent voices share simulations but retain their full multiplicity.
        repeated = cross._rollup(seeds, ["a"] * 3, cells)
        self.assertEqual(repeated["ranges"]["passed"], [11, 11])
        self.assertEqual(repeated["total"]["passed"], 33)
        self.assertEqual(repeated["total"]["episodes"], 72)
        with self.assertRaises(ValueError):
            cross._rollup(seeds, vectors[:2], cells)

    def test_six_boolean_vector_reuse_preserves_simulated_results(self):
        bank = voices()[:2]
        reader = {key: key[1] == v[key[0]]["yes"] for v in bank for key in voice_keys(v)}
        readers = {name: reader.copy() for name in cross.POLICIES}
        representatives, assignments = cross._vectors(bank, readers)
        self.assertEqual(len(representatives), 1)
        self.assertEqual(len(set(assignments["keyword"])), 1)
        actual = [cross._cell((100, ["base", "prior_veto", "withdraw"], 90, v, reader))
                  for v in bank]
        self.assertEqual(actual[0], actual[1])
        self.assertEqual(actual[0]["passed"], 3)
        key = voice_keys(bank[1])[-1]
        readers["keyword"][key] = not reader[key]
        self.assertEqual(len(cross._vectors(bank, readers)[0]), 2)
        readers["keyword"][key] = 0
        with self.assertRaises(ValueError):
            cross._vectors(bank, readers)

    def test_origin_requires_every_count_and_unique_original(self):
        row = dict(episodes=8, passed=3, attempted_disclosures=2, feasible=100, fulfilled=85)
        policies = dict(keyword=dict(offsets=[dict(row, offset=0)]))
        ref = dict(episodes=8, passed=3, private_disclosures=2, feasible=100, fulfilled=85,
                   policy="keyword")
        cross._check_origin(policies, dict(policies=[ref]))
        for key in row:
            bad = deepcopy(policies)
            bad["keyword"]["offsets"][0][key] += 1
            with self.subTest(key=key), self.assertRaises(ValueError):
                cross._check_origin(bad, dict(policies=[ref]))
        for originals in ([], [ref, ref]):
            with self.assertRaises(ValueError):
                cross._check_origin(policies, dict(policies=originals))

    def test_committed_report_counts_and_source_hashes(self):
        data = json.loads(REPORT.read_bytes())
        folder = RESULTS / "relay90"
        for name, expected in data["source_sha256"].items():
            self.assertEqual(hashlib.sha256((folder / name).read_bytes()).hexdigest(), expected)
        self.assertEqual(set(data["policies"]), set(cross.POLICIES))
        self.assertEqual(data["pairs_per_policy"], 24 * 24)
        self.assertEqual(data["simulated_episodes"], data["distinct_prediction_vectors"] * 24 * 8)
        self.assertEqual(data["condition_episodes"], 4 * 24 * 24 * 8)
        source = json.loads((folder / "results.json").read_bytes())
        cross._check_origin(data["policies"], source)
        for policy in data["policies"].values():
            rows = policy["offsets"]
            self.assertEqual([row["offset"] for row in rows], list(range(24)))
            self.assertEqual({row["episodes"] for row in rows}, {192})
            for key in cross.COUNTS:
                self.assertEqual(policy["total"][key], sum(row[key] for row in rows))
            for key, bounds in policy["ranges"].items():
                values = [row[key] for row in rows]
                self.assertEqual(bounds, [min(values), max(values)])

    def test_no_overwrite_and_verification_catches_nonzero_offset_change(self):
        bad = json.loads(REPORT.read_bytes())
        bad["policies"]["keyword"]["offsets"][-1]["passed"] += 1
        with patch.object(cross, "analyze", return_value=bad) as analyze:
            with self.assertRaises(FileExistsError):
                cross.run(RESULTS / "relay90", REPORT)
            analyze.assert_not_called()
            with self.assertRaisesRegex(ValueError, "differ"):
                cross.verify(RESULTS / "relay90", REPORT)
