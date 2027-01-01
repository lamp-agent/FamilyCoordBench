"""Hand-counted Linux and Windows samples for the isolated CPU log checker."""

import gzip
import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools import recount_cpu_calls as cpu

DECISIONS = {
    "instructions": 2,
    "intentions": 2,
    "recovery": 3,
    "contacts": 32,
    "forecast": 6,
}


def pack(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def digest(data):
    return sha256(pack(data)).hexdigest()


def decision(number, labels="ABC", runner=2):
    scores = dict.fromkeys(labels, 0)
    scores.update(A=3, B=runner)
    letter = "B" if runner > 3 else "A"
    return {
        "choice": letter,
        "raw": letter,
        "logits": scores,
        "label_ids": {k: ord(k) for k in labels},
        "mode": "logits",
        "finish_reason": "scored",
        "input_tokens": 10 + number,
        "latency_ms": (number + 1) / 1000,
        "output_tokens": 0,
        "max_tokens": 0,
        "prompt_sha256": f"{number:064x}",
        "rendered_sha256": digest(["template", number]),
        "tokens_sha256": digest(["ids", number]),
    }


def cost(side, decisions, n=1):
    return {
        "calls": 2 * n,
        "decisions": decisions,
        "reused": decisions - 2 * n,
        "input_tokens": 21 * n,
        "output_tokens": 0,
        "latency_us": (3 if side == "Windows" else 9) * n,
    }


def seal(folder, files):
    hashes = {}
    for name, raw in files.items():
        (folder / name).write_bytes(raw)
        hashes[name] = sha256(raw).hexdigest()
    payload = pack({"protocol": "toy", "sha256": hashes})
    (folder / "manifest.json").write_bytes(payload)
    return sha256(payload).hexdigest()


def sample(root, name, plan, meta, side):
    """Two calls per study. Reuse varies across the three interactive schedules."""
    folder = root / side / name
    (folder / "m").mkdir(parents=True)
    config = {**meta, "platform": side, "python": "3.11"}
    files = {"plan.json": pack(plan), "m/metadata.json": pack(config)}
    static = name in ("instructions", "intentions")
    reported = cost(side, DECISIONS[name])
    if static:
        del reported["decisions"], reported["reused"]
    if name == "instructions":
        reported["invalid"] = 0
    results = {"m": {"cost": reported}}
    if name == "contacts":
        results["m"]["all"] = {"asks": 32}
        results = {"policies": results}
    files["results.json"] = pack(results)
    rows = []
    for i in range(2):
        labels = "ABC" if name == "contacts" and i else plan["labels"]
        record = decision(i, labels, 5 if side == "Linux" and not i else 2)
        if side == "Linux":
            record["latency_ms"] = (i + 4) / 1000
        row = {"record": record, "run_sha256": digest([plan, config])}
        if static:
            row["key"] = [i]
            if name == "instructions":
                del row["run_sha256"]
                row["metadata_sha256"] = digest(config)
        else:
            row.update(prompt=digest(i), labels=labels)
        rows.append(pack(row) + b"\n")
    log = "responses.jsonl" if static else "decisions.jsonl"
    files["m/" + log] = b"".join(rows)
    if name == "recovery":
        episodes = [
            {
                "model": "m",
                "spec": [i],
                "calls": [{"prompt": digest(j)} for j in range(i + 1)],
            }
            for i in range(2)
        ]
        files["episodes.jsonl.gz"] = gzip.compress(
            b"".join(pack(e) + b"\n" for e in episodes)
        )
    return seal(folder, files)


def summary(n, decisions):
    return {
        "common": 2 * n,
        "left_only": 0,
        "right_only": 0,
        "choice_changed": n,
        "same_choices": n,
        "full_choice_match": False,
        "tokenization_changed": 0,
        "label_ids_changed": 0,
        "logits_changed": n,
        "max_abs_logit_change": 3,
        "left_cost": cost("Windows", decisions, n),
        "right_cost": cost("Linux", decisions, n),
    }


def matched(n):
    return {
        "same_tokens_and_ids": 2 * n,
        "identical_scores": n,
        "changed_scores": n,
        "changed_winners": n,
        "max_abs_logit_change": 3,
    }


def archives(root):
    studies, diffs, pins = {}, {}, {}
    meta = {"model": "m", "backend": "gguf", "sha256": digest("model"), "n_ctx": 128}
    for name, count in DECISIONS.items():
        labels = {"recovery": "ABCDEF", "intentions": "ABCD", "contacts": "ABCD"}.get(
            name, "ABC"
        )
        plan = {
            "protocol": "toy",
            "models": ["m"],
            "labels": labels,
            "trials": 2,
            "distinct_menus": 2,
            "decisions_per_model": 6,
            "grid": [1],
            "schedule": [[0], [1]],
            "budget": 5,
        }
        pins[name] = digest(plan)
        left, right = [
            sample(root, name, plan, meta, side) for side in ("Windows", "Linux")
        ]
        key = {"prompt_sha256": "0" * 64, "labels": labels}
        model = {
            **summary(1, count),
            "choice_examples": [{**key, "left": "A", "right": "B"}],
            "model_sha256": meta["sha256"],
            "settings_sha256": digest(meta),
            "environment": {
                "platform": {"left": "Windows", "right": "Linux"},
                "python": {"left": "3.11", "right": "3.11"},
            },
            "environment_changed": True,
        }
        studies[name] = {
            "models": {"m": model},
            "totals": summary(1, count),
            "protocol": "toy",
            "plan_sha256": pins[name],
            "left_manifest_sha256": left,
            "right_manifest_sha256": right,
            "identical_manifest": False,
        }
        diff = {
            **key,
            "difference": "winner",
            "left": {"letter": "A", "margin": 1},
            "right": {"letter": "B", "margin": 2},
        }
        diffs[name] = {"m": {**matched(1), "details": [diff]}}
    report = {
        "protocol": "fcb-cpu-comparison/0.24.0-draft.1",
        "calls": {
            "protocol": "fcb-replicates/0.24.0-draft.1",
            "studies": studies,
            "totals": summary(5, 45),
        },
        "differences": diffs,
        "comparable_totals": matched(5),
    }
    return report, pins


class CpuCallTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.report, pins = archives(self.root)
        self.dest = self.root / "summary.json"
        self.dest.write_bytes(pack(self.report))
        self.paths = [
            str(self.root / "Windows"),
            str(self.root / "Linux"),
            str(self.dest),
        ]
        planned = patch.dict(cpu.PLANS, pins, clear=True)
        planned.start()
        self.addCleanup(planned.stop)

    def test_five_schedules_costs_caches_and_all_margins(self):
        with redirect_stdout(io.StringIO()) as out:
            cpu.main(self.paths)
        result = json.loads(out.getvalue())
        self.assertEqual(result["calls"], summary(5, 45))
        self.assertEqual(result["comparable"], matched(5))
        self.assertEqual(result["model_pairs"], 5)
        self.assertNotIn(str(self.root), out.getvalue())
        # The production command must never accept the synthetic plans.
        bad = subprocess.run(
            [sys.executable, "-B", "-I", "-S", cpu.__file__, *self.paths],
            check=False,
            capture_output=True,
            timeout=20,
        )
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn(b"unexpected plan", bad.stderr)
        self.assertNotIn(str(self.root).encode(), bad.stderr)

    def test_input_or_id_differences_are_excluded_from_the_comparable_maximum(self):
        left = {(f"{n:064x}", "ABC"): decision(n) for n in range(7)}
        right = deepcopy(left)
        for n, runner in enumerate((5, 1, 2, 7, 8, 99)):
            row = decision(n, runner=runner)
            if n in (3, 5):
                row["input_tokens"] += 1
            if n in (4, 5):
                row["label_ids"]["A"] = 1
            right[f"{n:064x}", "ABC"] = row
        del right[f"{6:064x}", "ABC"]
        right[f"{6:064x}", "ABCD"] = decision(6, "ABCD")
        counts, aligned = cpu.pair(left, right)
        self.assertEqual(
            (counts["common"], counts["left_only"], counts["right_only"]), (6, 1, 1)
        )
        self.assertEqual(counts["tokenization_changed"], 2)
        self.assertEqual(counts["label_ids_changed"], 2)
        self.assertEqual(counts["choice_changed"], 4)
        self.assertEqual(counts["max_abs_logit_change"], 97)
        self.assertEqual(len(counts["choice_examples"]), 3)
        self.assertEqual(aligned["max_abs_logit_change"], 3)
        self.assertEqual(aligned["same_tokens_and_ids"], 3)
        self.assertEqual(aligned["changed_scores"], 2)
        self.assertEqual(aligned["changed_winners"], 1)
        self.assertEqual(
            [row["difference"] for row in aligned["details"]],
            [
                "winner",
                "tokens",
                "labels",
                "tokens_and_labels",
                "left_only",
                "right_only",
            ],
        )
        self.assertEqual(aligned["details"][3]["right"]["margin"], 96)
        self.assertIsNone(aligned["details"][-1]["left"])

    def test_forged_cost_summary_pair_or_margin_fails(self):
        for path in (
            ("calls", "totals", "choice_changed"),
            ("calls", "studies", "recovery", "totals", "left_cost", "reused"),
            ("calls", "studies", "contacts", "models", "m", "right_cost", "latency_us"),
            ("calls", "studies", "forecast", "models", "m", "common"),
            ("differences", "intentions", "m", "details", 0, "right", "margin"),
            ("differences", "recovery", "m", "changed_scores"),
            ("comparable_totals", "max_abs_logit_change"),
        ):
            data = deepcopy(self.report)
            obj = data
            for field in path[:-1]:
                obj = obj[field]
            obj[path[-1]] += 1
            self.dest.write_bytes(pack(data))
            with self.subTest(path=path), self.assertRaises(ValueError):
                cpu.verify(*self.paths)

    def test_unmatched_or_changed_tokens_cannot_create_a_comparable_maximum(self):
        left = decision(1)
        right = {**left, "tokens_sha256": digest("other")}
        key = left["prompt_sha256"], "ABC"
        counts, details = cpu.pair({key: left}, {key: right})
        self.assertTrue(counts["full_choice_match"])
        self.assertEqual(counts["tokenization_changed"], 1)
        self.assertEqual(details["same_tokens_and_ids"], 0)
        self.assertIsNone(details["max_abs_logit_change"])
        counts, details = cpu.pair({key: left}, {})
        self.assertFalse(counts["full_choice_match"])
        self.assertIsNone(counts["max_abs_logit_change"])
        self.assertEqual(details["details"][0]["difference"], "left_only")

    def test_resealed_records_still_require_valid_binding_and_log_order(self):
        folder = self.root / "Linux" / "recovery"
        originals = (
            (folder / "m/decisions.jsonl").read_bytes().splitlines(keepends=True)
        )
        for bad in (
            originals[::-1],
            originals[:1] * 2,
            originals[:-1],
            [
                pack({**json.loads(originals[0]), "run_sha256": "a" * 64}) + b"\n",
                originals[1],
            ],
        ):
            raw = b"".join(bad)
            (folder / "m/decisions.jsonl").write_bytes(raw)
            data = json.loads((folder / "manifest.json").read_bytes())
            data["sha256"]["m/decisions.jsonl"] = sha256(raw).hexdigest()
            (folder / "manifest.json").write_bytes(pack(data))
            with self.assertRaises(ValueError):
                cpu.Archive(self.root / "Linux", "recovery").index("m")

    def test_ties_strict_types_and_duplicate_keys(self):
        row = decision(1, runner=3)
        row["logits"] = {"B": 3, "A": 3, "C": 0}
        self.assertEqual(cpu.decode(row, "ABC", 128), (11, 2))
        self.assertEqual(cpu.winner(row), {"letter": "A", "margin": 0})
        for field, value in (
            ("raw", "B"),
            ("choice", "B"),
            ("input_tokens", False),
            ("output_tokens", 1),
            ("latency_ms", 0.0005),
            ("logits", {"A": float("nan"), "B": 1, "C": 1}),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                cpu.decode({**row, field: value}, "ABC", 128)
        with self.assertRaises(ValueError):
            cpu.load(b'{"choice":"A","choice":"B"}')
