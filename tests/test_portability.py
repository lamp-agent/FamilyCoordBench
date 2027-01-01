"""Distinguish unequal scores, tokens, choices, exposure and actual household outcomes."""

import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from familycoordbench.analysis import portability as cpu
from familycoordbench.analysis import replicates
from familycoordbench.records import json_bytes

ROOT = Path(__file__).resolve().parents[1] / "results"


def record(a=1.0, b=0.0, tokens="sequence", ids=(4, 5)):
    return {
        "choice": "A" if a >= b else "B",
        "logits": {"A": a, "B": b},
        "tokens_sha256": tokens,
        "input_tokens": 8,
        "label_ids": dict(zip("AB", ids, strict=True)),
    }


class MatchedScores(TestCase):
    def test_same_choice_is_not_score_equality(self):
        a = {("p", "AB"): record(0.0, 0.0), ("q", "AB"): record()}
        b = {("q", "AB"): record(2.0), ("p", "AB"): record(0.0, 0.0)}
        result = cpu._changes(a, b, replicates._differences(a, b))
        self.assertEqual(result["same_tokens_and_ids"], 2)
        self.assertEqual(result["changed_scores"], 1)
        self.assertEqual(result["identical_scores"], 1)
        self.assertEqual(result["changed_winners"], 0)
        self.assertEqual(result["max_abs_logit_change"], 1.0)
        self.assertEqual(result["details"], [])

    def test_every_flip_keeps_its_margins(self):
        a = {(str(i), "AB"): record(1.0, 1.0) for i in range(7)}
        b = {k: record(1.0, 1.25) for k in a}
        counts = replicates._differences(a, b)
        self.assertEqual(len(counts["choice_examples"]), 3)
        result = cpu._changes(a, b, counts)
        self.assertEqual(result["changed_winners"], len(a))
        self.assertEqual(len(result["details"]), len(a))
        for item in result["details"]:
            self.assertEqual(item["left"], {"letter": "A", "margin": 0.0})
            self.assertEqual(item["right"], {"letter": "B", "margin": 0.25})
        with self.assertRaises(ValueError):
            cpu._changes(a, b, dict(counts, choice_changed=1))

    def test_exclude_token_or_candidate_id_changes_from_comparable_scores(self):
        a = {(k, "AB"): record() for k in "abcd"}
        b = {
            ("a", "AB"): record(-50, 15, tokens="new"),
            ("b", "AB"): record(100, 0, ids=(10, 12)),
            ("c", "AB"): record(1000, 0, tokens="new", ids=(10, 12)),
            ("d", "AB"): record(0.75, 0),
        }
        result = cpu._changes(a, b, replicates._differences(a, b))
        self.assertEqual(result["same_tokens_and_ids"], 1)
        self.assertEqual(result["changed_winners"], 0)
        self.assertEqual(result["max_abs_logit_change"], 0.25)
        self.assertEqual(
            [r["difference"] for r in result["details"]],
            ["tokens", "labels", "tokens_and_labels"],
        )

    def test_followup_menus_can_be_disjoint(self):
        a = {("p", "AB"): record()}
        b = {("p", "BA"): record()}
        out = cpu._changes(a, b, replicates._differences(a, b))
        self.assertIsNone(out["max_abs_logit_change"])
        self.assertEqual(out["same_tokens_and_ids"], 0)
        x, y = out["details"]
        self.assertEqual((x["right"], y["left"]), (None, None))
        self.assertEqual(
            (x["difference"], y["difference"]), ("left_only", "right_only")
        )


class Provenance(TestCase):
    def test_run_requires_a_uniform_stack_even_without_evidence(self):
        a = ("Linux", "3.12.16", 6, "0.3.19")
        self.assertEqual(cpu._single_environment({a}), a)
        for values in (set(), {a, ("Windows", "3.12.10", 6, "0.3.19")}):
            with self.assertRaisesRegex(ValueError, "single recorded"):
                cpu._single_environment(values)

    def test_architecture_libraries_and_package_versions_are_required(self):
        for system in ("Linux", "Windows"):
            raw = (ROOT / "cpu-comparison" / (system.lower() + ".json")).read_bytes()
            source = cpu._stack(raw, system)
            for field in (
                "machine",
                "thread_limits",
                "features",
                "native_sha256",
                "packages",
            ):
                with (
                    self.subTest(system=system, field=field),
                    self.assertRaises(ValueError),
                ):
                    cpu._stack(
                        json_bytes({k: v for k, v in source.items() if k != field}),
                        system,
                    )
            for field, value in (
                ("machine", "other"),
                ("native_sha256", dict(source["native_sha256"], llama="missing")),
                (
                    "packages",
                    {k: v for k, v in source["packages"].items() if k != "numpy"},
                ),
                ("features", source["features"] * 2),
                ("thread_limits", {"OMP_NUM_THREADS": -1, "OPENBLAS_NUM_THREADS": 1}),
            ):
                with (
                    self.subTest(system=system, field=field),
                    self.assertRaises(ValueError),
                ):
                    cpu._stack(json_bytes({**source, field: value}), system)

    def test_environment_must_match_the_whole_panel(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            record = (ROOT / "cpu-comparison/linux.json").read_bytes()
            (d / "linux.json").write_bytes(record)
            (d / "linux-tokens.json").write_bytes(json_bytes({"m": {}}))
            correct = ("Linux", json.loads(record)["python"], 6, "0.3.19")
            valid = cpu._evidence(d, "right", {"m": {}}, {correct})
            self.assertEqual(valid["stack_sha256"], sha256(record).hexdigest())
            for other in (
                ("Windows", "3.12.10", 6, "0.3.19"),
                ("Linux", correct[1], 4, "0.3.19"),
                ("Linux", "3.11.1", 6, "0.3.19"),
            ):
                with self.assertRaises(ValueError):
                    cpu._evidence(d, "right", {"m": {}}, {correct, other})
            with self.assertRaises(ValueError):
                cpu._evidence(d, "right", {"m": {"missing": False}}, {correct})

    def test_instruction_inputs_bind_template_and_selected_files(self):
        folder = ROOT / "instructions"
        manifest = (folder / "manifest.json").read_bytes()
        table = json.loads((folder / "results.json").read_bytes())
        name = "smol360"
        study = {
            "left_manifest_sha256": sha256(manifest).hexdigest(),
            "models": {
                name: {
                    "left_cost": {"reused": 0, "decisions": 600, **table[name]["cost"]}
                }
            },
        }
        rows, receipt, env = cpu._inputs(ROOT, "instructions", study, name, "left")
        self.assertEqual(len(rows), 600)
        self.assertEqual(receipt["records"], 600)
        self.assertEqual(receipt["manifest_sha256"], study["left_manifest_sha256"])
        self.assertEqual(
            receipt["input_tokens"], sum(c["input_tokens"] for c in rows.values())
        )
        self.assertEqual(
            set(receipt["selected_sha256"]),
            {"plan.json", "smol360/metadata.json", "smol360/responses.jsonl"},
        )
        self.assertEqual(
            receipt["label_ids"],
            {x: sorted({c["label_ids"][x] for c in rows.values()}) for x in "ABC"},
        )
        self.assertEqual(env[2], 6)
        with self.assertRaisesRegex(ValueError, "changed"):
            cpu._inputs(
                ROOT,
                "instructions",
                {**study, "left_manifest_sha256": "a" * 64},
                name,
                "left",
            )

    def test_cli_refuses_changed_report_and_existing_output(self):
        out = {
            "calls": {
                "totals": {
                    "common": 1,
                    "choice_changed": 0,
                    "left_only": 0,
                    "right_only": 0,
                }
            },
            "comparable_totals": {},
        }
        with (
            TemporaryDirectory() as tmp,
            patch.object(cpu, "compare", return_value=out),
            patch("sys.stderr"),
            patch("sys.stdout"),
        ):
            p = Path(tmp) / "pair.json"
            cpu.main(["first", "second", "--out", str(p)])
            cpu.main(["first", "second", "--verify", str(p)])
            with self.assertRaises(SystemExit):
                cpu.main(["first", "second", "--out", str(p)])
            p.write_bytes(b"{}")
            with self.assertRaises(SystemExit):
                cpu.main(["first", "second", "--verify", str(p)])
