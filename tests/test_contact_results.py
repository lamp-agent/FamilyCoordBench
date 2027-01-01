"""Compare the standalone counter to the study on synthetic model decisions."""

from __future__ import annotations

import gzip
import json
import shutil
import subprocess
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from familycoordbench.analysis import contact_boundary, contact_fees, second_contact
from familycoordbench.experiments.runtime import prompt_sha256, render_prompt
from familycoordbench.records import digest, encode
from tools import check_contact_results as check

PUBLIC = Path(__file__).resolve().parents[1] / "results" / "second-contact"
BOUNDARY = PUBLIC.parent / "contact-boundary"
FEES = PUBLIC.parent / "contact-fees"
SCRIPT = Path(check.__file__).resolve()


def synthetic(menu, model, index, binding):
    """Oracle, constant letter, constant person, and mixed synthetic decisions."""
    if model == "smol360":
        letter = max("ABC", key=menu["utilities"].get)
    elif model == "qwen05":
        letter = "A"
    elif model == "qwen15":
        letter = min("ABC", key=menu["people"].get)
    else:
        letter = "CAB"[(index // 7) % 3]
    first = 49 if model == "smol360" else 32
    prompt = menu["prompt"]
    record = {
        "choice": letter,
        "raw": letter,
        "mode": "logits",
        "finish_reason": "scored",
        "input_tokens": 128 + index % 17,
        "output_tokens": 0,
        "max_tokens": 0,
        "latency_ms": (index + 1) / 1000,
        "label_ids": {"A": first, "B": first + 1, "C": first + 2},
        "logits": {k: 0 if model == "qwen05" or letter == k else -1.5 for k in "CBA"},
        "prompt_sha256": prompt_sha256(*prompt),
        "rendered_sha256": sha256(
            render_prompt(*prompt, "chatml").encode()
        ).hexdigest(),
        "tokens_sha256": digest(["synthetic", index]),
    }
    return {
        "labels": "ABC",
        "prompt": menu["id"],
        "record": record,
        "run_sha256": binding,
    }


def fixture(root, study):
    for name in ("plan.json", "menus.jsonl.gz"):
        shutil.copyfile(study / name, root / name)
    plan = json.loads((root / "plan.json").read_bytes())
    with gzip.open(root / "menus.jsonl.gz", "rb") as source:
        menus = [json.loads(line) for line in source]
    analysis = {PUBLIC: second_contact, BOUNDARY: contact_boundary, FEES: contact_fees}[
        study
    ]
    size = len(menus)
    policies = {}
    for model in plan["models"]:
        folder = root / model
        folder.mkdir()
        meta = {
            "model": model,
            "sha256": check.WEIGHTS[model],
            "backend": "gguf",
            "template": "chatml",
            "runtime": "llama-cpp-python",
            "version": "0.3.19",
            "device": "cpu",
            "add_bos": False,
            "n_batch": 512,
            **plan["settings"],
        }
        (folder / "metadata.json").write_bytes(encode(meta))
        binding = digest([plan, meta])
        choices = []
        with (folder / "decisions.jsonl").open("wb") as log:
            for index, menu in enumerate(menus):
                row = synthetic(menu, model, index, binding)
                log.write(encode(row) + b"\n")
                choices.append(row["record"]["choice"])
        result = analysis.summarize(menus, choices)
        result["cost"] = {
            "calls": size,
            "decisions": size,
            "input_tokens": sum(128 + i % 17 for i in range(size)),
            "output_tokens": 0,
            "latency_us": sum(range(1, size + 1)),
        }
        policies[model] = result
    report = {
        "protocol": plan["protocol"],
        "plan_sha256": digest(plan),
        "policies": policies,
    }
    (root / "results.json").write_bytes(encode(report))
    return menus, plan


class SyntheticStudy(unittest.TestCase):
    study = PUBLIC

    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.menus, cls.plan = fixture(cls.root, cls.study)
        cls.results = cls.root / "results.json"
        cls.log = cls.root / "smol360" / "decisions.jsonl"

    def replace(self, path, content):
        self.addCleanup(path.write_bytes, path.read_bytes())
        path.write_bytes(content)

    def cli(self, *extra):
        return subprocess.run(
            [sys.executable, "-B", "-I", "-S", str(SCRIPT), str(self.root), *extra],
            capture_output=True,
            check=False,
            timeout=60,
        )


class ContactResultsTests(SyntheticStudy):
    def test_isolated_cli_matches_all_synthetic_policies(self):
        outcome = self.cli()
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        report = json.loads(outcome.stdout)
        self.assertEqual(set(report), {"smol360", "qwen05", "qwen15", "qwen3b"})
        self.assertEqual(
            report["smol360"],
            {
                "homes": 34,
                "perfect_homes": 34,
                "correct": 2040,
                "stable": 340,
                "switch_both_correct": 408,
                "stay_both_correct": 408,
                "timing_correct": 204,
                "regret": 0,
                "points": 4 * sum(max(row["utilities"].values()) for row in self.menus),
            },
        )
        self.assertEqual(report["qwen05"]["correct"], 680)
        self.assertEqual(report["qwen05"]["stable"], 0)
        self.assertEqual(report["qwen15"]["stable"], 340)
        self.assertEqual(report["qwen15"]["switch_both_correct"], 0)
        self.assertNotIn(str(self.root).encode(), outcome.stdout)

    def test_decoding_validates_ties_bindings_and_measurements(self):
        menu = self.menus[0]
        args = ("test", menu, check.prompt_hashes(menu), b'{"A":32,"B":33,"C":34}')
        row = synthetic(menu, "qwen05", 1, "test")
        self.assertEqual(check.decode(row, *args), ("A", 129, 2))
        for field, value in (
            ("prompt", "wrong"),
            ("labels", "CBA"),
            ("run_sha256", "other"),
            ("choice", "B"),
            ("raw", "C"),
            ("logits", {"A": 1, "B": 2, "C": 0}),
            ("logits", {"A": True, "B": 0, "C": 0}),
            ("logits", {"A": float("inf"), "B": 0, "C": 0}),
            ("label_ids", {"A": 32, "B": 32, "C": 34}),
            ("output_tokens", 1),
            ("max_tokens", False),
            ("input_tokens", True),
            ("input_tokens", 1024),
            ("latency_ms", -1),
            ("latency_ms", 0.0001),
            ("prompt_sha256", "a" * 64),
            ("rendered_sha256", "b" * 64),
            ("tokens_sha256", ""),
            ("unexpected", "extra field"),
        ):
            changed = synthetic(menu, "qwen05", 1, "test")
            (changed if field in changed else changed["record"])[field] = value
            with self.subTest(field=field), self.assertRaises(check.Mismatch):
                check.decode(changed, *args)

    def test_metadata_must_match_the_frozen_runtime_before_reading_records(self):
        path = self.log.parent / "metadata.json"
        original = json.loads(path.read_bytes())
        for key, value in (
            ("version", "0.3.18"),
            ("device", "gpu"),
            ("add_bos", 0),
            ("n_ctx", 1024.0),
            ("threads", 7),
            ("sha256", "a" * 64),
        ):
            self.replace(path, encode({**original, key: value}))
            with (
                self.subTest(key=key),
                self.assertRaisesRegex(check.Mismatch, "settings"),
            ):
                check.decisions(self.log.parent, "smol360", self.plan, [], [])

    def test_missing_extra_reordered_and_cross_model_records(self):
        lines = self.log.read_bytes().splitlines(keepends=True)
        other = self.root / "qwen05" / self.log.name
        hashes = [check.prompt_hashes(m) for m in self.menus]
        for bad in (
            lines[:-1],
            lines + lines[:1],
            [lines[1], lines[0], *lines[2:]],
            other.read_bytes().splitlines(keepends=True),
        ):
            self.replace(self.log, b"".join(bad))
            with self.assertRaises(check.Mismatch):
                check.decisions(
                    self.log.parent, "smol360", self.plan, self.menus, hashes
                )

    def test_every_report_level_and_numeric_types_are_checked(self):
        original = self.results.read_bytes()
        for path in (
            ("cost", "latency_us"),
            ("cost", "input_tokens"),
            ("households", 0, "correct"),
            ("households", 5, "perfect_homes"),
            ("totals", "dev", "stable"),
            ("totals", "transfer", "timing_correct"),
            ("totals", "all", "switch_both_correct"),
            ("totals", "all", "regret"),
        ):
            report = json.loads(original)
            target = report["policies"]["smol360"]
            for key in path[:-1]:
                target = target[key]
            key = path[-1]
            target[key] = True if key == "perfect_homes" else target[key] + 1
            self.replace(self.results, encode(report))
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(check.Mismatch, path[0]),
            ):
                check.verify(self.root)

    def test_no_unplanned_model_and_no_missing_policy(self):
        report = json.loads(self.results.read_bytes())
        policies = report["policies"]
        policies["unplanned"] = policies.pop("qwen3b")
        self.replace(self.results, encode(report))
        with self.assertRaisesRegex(check.Mismatch, "model list"):
            check.verify(self.root)
        del policies["unplanned"]
        self.replace(self.results, encode(report))
        with self.assertRaisesRegex(check.Mismatch, "model list"):
            check.verify(self.root)

    def test_changed_menu_and_duplicate_keys_fail(self):
        with self.assertRaises(check.Mismatch):
            check.parse(b'{"raw":"A","raw":"B"}')
        path = self.root / "menus.jsonl.gz"
        lines = gzip.decompress(path.read_bytes()).splitlines(keepends=True)
        lines[0], lines[1] = lines[1], lines[0]
        self.replace(path, gzip.compress(b"".join(lines)))
        with self.assertRaisesRegex(check.Mismatch, "changed menus"):
            check.verify(self.root)

    def test_cli_failure_does_not_echo_input_or_paths(self):
        self.replace(self.log, b'{"sensitive-example": 1}\n')
        outcome = self.cli()
        self.assertNotEqual(outcome.returncode, 0)
        self.assertFalse(outcome.stdout)
        self.assertNotIn(b"sensitive-example", outcome.stderr)
        self.assertNotIn(str(self.root).encode(), outcome.stderr)
        self.assertNotIn(b"Traceback", outcome.stderr)


class BoundaryResultsTests(SyntheticStudy):
    study = BOUNDARY

    def test_source_comparison_joins_identical_prompts_in_different_log_orders(self):
        source = self.root / "original"
        source.mkdir()
        original, _ = fixture(source, PUBLIC)
        outcome = self.cli("--source", str(source))
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        report = json.loads(outcome.stdout)
        self.assertEqual(
            report["smol360"]["source_overlap"],
            {
                "prompts": 114,
                "same_choice": 114,
                "different_choice": 0,
            },
        )
        # The synthetic fourth policy depends on presentation position.
        old = {m["id"]: "CAB"[(i // 7) % 3] for i, m in enumerate(original)}
        differs = sum(
            old[m["id"]] != "CAB"[(i // 7) % 3]
            for i, m in enumerate(self.menus)
            if m["id"] in old
        )
        self.assertGreater(differs, 0)
        self.assertEqual(
            report["qwen3b"]["source_overlap"]["different_choice"], differs
        )

    def test_every_published_control_matches_by_household_and_group(self):
        controls = json.loads((self.study / "controls.json").read_bytes())
        for policy, expected in controls.items():
            with self.subTest(policy=policy):
                letters = contact_boundary.control_choices(self.menus, policy)
                homes, totals = check.boundary_recount(self.menus, letters)
                self.assertEqual(encode(homes), encode(expected["households"]))
                self.assertEqual(encode(totals), encode(expected["totals"]))

    def test_isolated_cli_recognizes_the_boundary_plan_without_a_folder_name(self):
        outcome = self.cli()
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        report = json.loads(outcome.stdout)
        self.assertEqual(
            report["smol360"],
            {
                "homes": 32,
                "perfect_homes": 32,
                "tables": 192,
                "tables_correct": 192,
                "four_correct": 192,
                "correct": 1152,
                "stable": 192,
                "gap_stay_correct": 384,
                "minute_stay_correct": 192,
                "minute_switch_correct": 192,
                "answer_stay_correct": 318,
                "answer_switch_correct": 258,
                "regret": 0,
                "points": 49872,
            },
        )
        self.assertEqual(report["qwen05"]["correct"], 384)
        self.assertEqual(report["qwen05"]["stable"], 0)
        self.assertEqual(report["qwen15"]["stable"], 192)
        self.assertEqual(report["qwen15"]["minute_switch_correct"], 0)

    def test_missed_gap_breaks_one_six_cell_table_but_preserves_the_quartet(self):
        choices = [max("ABC", key=m["utilities"].get) for m in self.menus]
        i = next(i for i, m in enumerate(self.menus) if m["phase"] == "gap")
        choices[i] = "B" if choices[i] == "A" else "A"
        homes, totals = check.boundary_recount(self.menus, choices)
        self.assertEqual(len(homes), 32)
        counts = totals["all"]
        self.assertEqual(counts["tables_correct"], 191)
        self.assertEqual(counts["four_correct"], 192)
        self.assertEqual(counts["gap_stay_correct"], 383)
        self.assertEqual(counts["gap_stay_changed"], 1)
        self.assertEqual(counts["minute_switch_correct"], 192)
        self.assertEqual(counts["minute_stay_correct"], 192)
        self.assertEqual(counts["perfect_homes"], 31)
        self.assertEqual(
            counts["answer_stay_correct"] + counts["answer_switch_correct"], 575
        )

    def test_repeated_prompts_and_payoff_subgroups_have_separate_denominators(self):
        choices = ["A"] * len(self.menus)
        homes, totals = check.boundary_recount(self.menus, choices)
        self.assertEqual(totals["all"]["repeated_decisions"], 114)
        self.assertEqual(totals["all"]["additional_decisions"], 1038)
        self.assertEqual(totals["no_repeated_prompt"]["repeated_decisions"], 0)
        self.assertEqual(totals["no_repeated_prompt"]["additional_decisions"], 540)
        self.assertEqual(totals["transfer_distinct"]["tables"], 66)
        self.assertEqual(totals["dev"]["tables"], 90)
        self.assertEqual(totals["transfer"]["tables"], 102)
        self.assertEqual(totals["all"]["letter_B"], 0)
        self.assertTrue(all("letter_B" not in row for row in homes))
        self.assertEqual(sum("repeated_decisions" not in row for row in homes), 15)

    def test_boundaries_reject_changed_pair_counts_subgroups_and_cost(self):
        original = self.results.read_bytes()
        for path in (
            ("households", 7, "tables_correct"),
            ("households", 12, "gap_stay_changed"),
            ("totals", "transfer", "minute_stay_pairs"),
            ("totals", "dev", "answer_switch_correct"),
            ("totals", "transfer_distinct", "points"),
            ("totals", "no_repeated_prompt", "repeated_decisions"),
            ("cost", "calls"),
        ):
            report = json.loads(original)
            target = report["policies"]["smol360"]
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] += 1
            self.replace(self.results, encode(report))
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(check.Mismatch, path[0]),
            ):
                check.verify(self.root)

    def test_pinned_plan_binding_and_decision_order_are_mandatory(self):
        lines = self.log.read_bytes().splitlines(keepends=True)
        self.replace(self.log, b"".join([lines[1], lines[0], *lines[2:]]))
        with self.assertRaisesRegex(check.Mismatch, "decision order"):
            check.verify(self.root)
        wrong = json.loads(self.results.read_bytes())
        wrong["plan_sha256"] = check.PLAN
        self.replace(self.results, encode(wrong))
        with self.assertRaisesRegex(check.Mismatch, "wrong study"):
            check.verify(self.root)
        self.replace(self.root / "plan.json", encode({**self.plan, "menus": 2040}))
        with self.assertRaisesRegex(check.Mismatch, "unexpected study plan"):
            check.verify(self.root)


class FeeResultsTests(SyntheticStudy):
    study = FEES

    def test_fifteen_cells_and_twenty_five_pairs_per_order(self):
        outcome = self.cli()
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        report = json.loads(outcome.stdout)
        oracle = report["smol360"]
        self.assertEqual(oracle["tables_correct"], 120)
        self.assertEqual(oracle["fees_correct"], 600)
        self.assertEqual(oracle["perfect_sources"], 20)
        self.assertEqual(oracle["perfect_homes"], 12)
        for axis, switch, stay in (
            ("fee", 384, 816),
            ("start", 204, 516),
            ("end", 204, 516),
            ("move", 204, 156),
        ):
            self.assertEqual(oracle[f"{axis}_switch_correct"], switch)
            self.assertEqual(oracle[f"{axis}_stay_correct"], stay)
        self.assertEqual(oracle["per_home"]["all"]["balanced"], 1.0)
        self.assertEqual(oracle["per_home"]["all"]["complete"], 1.0)
        self.assertEqual(oracle["points"], 53400)
        self.assertEqual(report["qwen05"]["correct"], 600)
        self.assertEqual(report["qwen05"]["stable"], 0)
        self.assertEqual(report["qwen05"]["per_home"]["all"]["balanced"], 1 / 6)
        self.assertEqual(report["qwen15"]["stable"], 300)
        self.assertEqual(report["qwen15"]["fee_switch_correct"], 0)
        self.assertEqual(report["qwen15"]["per_home"]["all"]["complete"], 0.0)

    def test_single_errors_in_a_small_and_large_home_have_different_weights(self):
        for home, expected in ((1080, 71 / 72), (1078, 287 / 288)):
            choices = [max("ABC", key=q["utilities"].get) for q in self.menus]
            i = next(
                i
                for i, q in enumerate(self.menus)
                if q["home"] == home
                and q["phase"] == "base"
                and q["timing"] == "original"
            )
            choices[i] = "B" if choices[i] == "A" else "A"
            houses, totals = check.fee_recount(self.menus, choices)
            self.assertEqual(totals["all"]["tables_correct"], 119)
            self.assertEqual(totals["all"]["original_triples_correct"], 119)
            self.assertEqual(totals["all"]["shifted_triples_correct"], 120)
            self.assertEqual(totals["all"]["fees_correct"], 600)
            self.assertEqual(totals["all"]["perfect_homes"], 11)
            means = check.fee_means(houses)
            self.assertEqual(means["all"]["complete"], expected)
            self.assertNotEqual(means["all"]["complete"], 119 / 120)
            self.assertEqual(means["all"]["both_prices"], 1.0)
            if home == 1080:
                # One wrong base breaks both fee pairs, both endpoint stays
                # and the translation switch in this six-table household.
                loss = (1 / 18 + 1 / 42 + 1 / 24 + 1 / 24 + 1 / 12) / 8
                self.assertAlmostEqual(means["all"]["balanced"], 1 - loss / 12)
                self.assertAlmostEqual(means["dev"]["balanced"], 1 - loss / 7)
                self.assertEqual(means["transfer"]["balanced"], 1.0)

    def test_translation_error_breaks_only_the_corresponding_fee_and_move_pairs(self):
        choices = [max("ABC", key=q["utilities"].get) for q in self.menus]
        i = next(
            i
            for i, q in enumerate(self.menus)
            if q["timing"] == "shifted" and q["phase"] == "change"
        )
        choices[i] = "B" if choices[i] == "A" else "A"
        _, totals = check.fee_recount(self.menus, choices)
        stats = totals["all"]
        self.assertEqual(stats["fees_correct"], 599)
        self.assertEqual(stats["shifted_triples_correct"], 119)
        self.assertEqual(stats["move_stay_changed"], 1)
        self.assertEqual(stats["fee_stay_changed"], 1)
        for key in check.FEE_RATES:
            missed = stats[key + "_pairs"] - stats[key + "_correct"]
            self.assertEqual(missed, int(key in ("fee_stay", "move_stay")))

    def test_every_published_control_matches_all_fields_and_means(self):
        controls = json.loads((self.study / "controls.json").read_bytes())
        for policy, expected in controls.items():
            with self.subTest(policy=policy):
                choices = contact_fees.control_choices(self.menus, policy)
                homes, totals = check.fee_recount(self.menus, choices)
                self.assertEqual(encode(homes), encode(expected["households"]))
                self.assertEqual(encode(totals), encode(expected["totals"]))
                self.assertEqual(
                    encode(check.fee_means(homes)), encode(expected["per_home"])
                )
                if policy != "conditional":
                    self.assertEqual(totals["all"]["tables_correct"], 0)

    def test_all_report_components_reject_individual_corruption(self):
        original = json.loads(self.results.read_bytes())["policies"]["smol360"]
        hashes = [check.prompt_hashes(m) for m in self.menus]
        choices, cost = check.decisions(
            self.log.parent, "smol360", self.plan, self.menus, hashes
        )
        homes, totals = check.fee_recount(self.menus, choices)
        expected = {
            "households": homes,
            "totals": totals,
            "per_home": check.fee_means(homes),
            "cost": cost,
        }
        check.compare_policy("smol360", original, expected)
        for key in ("households", "totals", "per_home", "cost"):
            main = original[key]
            if key == "households":
                rows = main
            elif key == "cost":
                rows = [main]
            else:
                rows = list(main.values())
            for row in rows:
                for field, value in row.items():
                    with self.subTest(key=key, field=field):
                        row[field] = "other" if isinstance(value, str) else value + 1
                        with self.assertRaisesRegex(check.Mismatch, key):
                            check.compare_policy("smol360", original, expected)
                        row[field] = value

    def test_reject_pooled_rate_stored_as_household_mean(self):
        report = json.loads(self.results.read_bytes())
        model = report["policies"]["qwen05"]
        totals = model["totals"]["all"]
        pooled = sum(totals[k + "_correct"] for k in check.FEE_RATES) / 3000
        self.assertNotEqual(model["per_home"]["all"]["balanced"], pooled)
        model["per_home"]["all"]["balanced"] = pooled
        self.replace(self.results, encode(report))
        with self.assertRaisesRegex(check.Mismatch, "per_home"):
            check.verify(self.root)

    def test_fee_repetitions_compare_independent_choices_by_prompt(self):
        source = self.root / "original"
        source.mkdir()
        fixture(source, PUBLIC)
        outcome = self.cli("--source", str(source))
        self.assertEqual(outcome.returncode, 0, outcome.stderr)
        output = json.loads(outcome.stdout)
        self.assertEqual(
            output["qwen05"]["source_overlap"],
            {
                "prompts": 120,
                "same_choice": 120,
                "different_choice": 0,
            },
        )
        self.assertGreater(output["qwen3b"]["source_overlap"]["different_choice"], 0)
        self.replace(source / "smol360" / "decisions.jsonl", b"")
        with self.assertRaisesRegex(check.Mismatch, "missing"):
            check.verify(self.root, source)
