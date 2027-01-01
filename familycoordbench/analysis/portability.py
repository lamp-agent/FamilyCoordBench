"""Pair a complete five-study rerun and check what changed for the households.

Costs include every call on each side. Only a matched prompt with equal input
tokens and equal candidate IDs contributes to the comparable score difference.
A case remains in the outcome comparison if later menus diverge.
"""

from __future__ import annotations

import argparse
import json
import re
import zlib
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from ..experiments import pipeline
from ..records import check, json_bytes, store
from . import paired_outcomes, portability_tables, replicates

PROTOCOL = "fcb-cpu-comparison/0.24.0-draft.1"


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _choice(record):
    if record is None:
        return None
    best = sorted(record["logits"].values(), reverse=True)
    return {
        "letter": record["choice"],
        "margin": best[0] - best[1] if len(best) > 1 else None,
    }


def _changes(a, b, counts):
    """Retain every changed choice, token discrepancy and unpaired menu."""
    details = []
    comparable = identical = changed = 0
    maximum = None
    for key in sorted(a.keys() | b.keys()):
        prompt, menu = key
        left, right = a.get(key), b.get(key)
        if left is None or right is None:
            status = "right_only" if left is None else "left_only"
        else:
            same_tokens = (left["tokens_sha256"], left["input_tokens"]) == (
                right["tokens_sha256"],
                right["input_tokens"],
            )
            same_labels = left["label_ids"] == right["label_ids"]
            flipped = left["choice"] != right["choice"]
            if same_tokens and same_labels:
                comparable += 1
                gap = max(abs(left["logits"][c] - right["logits"][c]) for c in menu)
                maximum = gap if maximum is None else max(maximum, gap)
                identical += int(gap == 0)
                changed += int(flipped)
                if not flipped:
                    continue
                status = "winner"
            else:
                status = (
                    "tokens"
                    if same_labels
                    else "labels"
                    if same_tokens
                    else "tokens_and_labels"
                )
        details.append(
            {
                "prompt_sha256": prompt,
                "labels": menu,
                "difference": status,
                "left": _choice(left),
                "right": _choice(right),
            }
        )
    common = [x for x in details if x["left"] and x["right"]]
    _require(
        len(a) == counts["common"] + counts["left_only"]
        and len(b) == counts["common"] + counts["right_only"]
        and len(details) - len(common) == counts["left_only"] + counts["right_only"]
        and sum(x["left"]["letter"] != x["right"]["letter"] for x in common)
        == counts["choice_changed"]
        and sum("tokens" in x["difference"] for x in common)
        == counts["tokenization_changed"]
        and sum("labels" in x["difference"] for x in common)
        == counts["label_ids_changed"],
        "call coverage or changed choices disagree",
    )
    return {
        "same_tokens_and_ids": comparable,
        "identical_scores": identical,
        "changed_scores": comparable - identical,
        "changed_winners": changed,
        "max_abs_logit_change": maximum,
        "details": details,
    }


def _inputs(root, name, study, alias, side):
    return _archive_inputs(
        root,
        name,
        alias,
        study[side + "_manifest_sha256"],
        study["models"][alias][side + "_cost"],
    )


def _archive_inputs(root, name, alias, expected, cost):
    folder = root / name
    raw = (folder / "manifest.json").read_bytes()
    _require(
        sha256(raw).hexdigest() == expected, "measurement changed during comparison"
    )
    files = json.loads(raw)["sha256"]
    static = name in replicates.DEFAULT
    log = "responses.jsonl" if static else "decisions.jsonl"
    labels = replicates.STUDIES[name].LABELS if static else None
    names = ("plan.json", alias + "/metadata.json", alias + "/" + log)
    meta = json.loads(replicates._read(folder, files, names[1]))
    choices = replicates._read(folder, files, names[2])
    rows, _ = replicates._index(choices, labels, cost)
    ids = defaultdict(set)
    for decision in rows.values():
        for letter, token in decision["label_ids"].items():
            ids[letter].add(token)
    # Rebuild the fields recorded by tools/check_tokenization.py. Only the
    # vocabulary run itself can check actual GGUF tokens against the prompts.
    receipt = {
        "records": len(rows),
        "input_tokens": cost["input_tokens"],
        "complete": True,
        "sealed": True,
        "manifest_sha256": expected,
        "model_sha256": meta["sha256"],
        "selected_sha256": {n: files[n] for n in names},
        "template": meta["template"],
        "template_sha256": meta["template_sha256"],
        "add_bos": meta["add_bos"],
        "llama_cpp": meta["version"],
        "label_ids": {k: sorted(v) for k, v in ids.items()},
    }
    return (
        rows,
        receipt,
        (meta["platform"], meta["python"], meta["threads"], meta["version"]),
    )


def _single_environment(environments):
    _require(
        len(environments) == 1, "each run must use a single recorded CPU environment"
    )
    return next(iter(environments))


def _stack(raw, system):
    """Validate the shape of the reference receipt without loading any binaries."""
    stack = json.loads(raw)
    fields = {
        "protocol",
        "platform",
        "machine",
        "python",
        "features",
        "native_sha256",
        "packages",
        "thread_limits",
    }
    libraries = {"llama", "ggml", "ggml-base", "ggml-cpu"}
    dependencies = {
        "llama-cpp-python",
        "numpy",
        "typing-extensions",
        "diskcache",
        "jinja2",
        "markupsafe",
    }
    architecture = {"Windows": "AMD64", "Linux": "x86_64"}
    _require(
        isinstance(stack, dict)
        and stack.keys() == fields
        and raw == json_bytes(stack)
        and stack["protocol"] == "fcb-cpu-stack/1"
        and stack["platform"] == system
        and stack["machine"] == architecture[system],
        "incomplete or inconsistent CPU stack",
    )
    native, packages = stack["native_sha256"], stack["packages"]
    limits, features = stack["thread_limits"], stack["features"]
    _require(
        isinstance(native, dict)
        and native.keys() == libraries
        and all(re.fullmatch("[0-9a-f]{64}", h) for h in native.values())
        and isinstance(packages, dict)
        and packages.keys() == dependencies
        and all(isinstance(v, str) and v.strip() for v in packages.values())
        and isinstance(limits, dict)
        and limits.keys() == {"OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"}
        and all(
            v in (None, "other") or (type(v) is int and 0 < v < 100000)
            for v in limits.values()
        )
        and isinstance(features, list)
        and features
        and all(isinstance(s, str) and s for s in features)
        and features == sorted(set(features)),
        "incomplete CPU libraries, versions, thread limits or feature flags",
    )
    return stack


def _evidence(folder, side, expected, environments):
    """Bind installation snapshots and vocabulary receipts to the published pair."""
    system = {"left": "Windows", "right": "Linux"}[side]
    stack_path = folder / (system.lower() + ".json")
    receipt_path = folder / (system.lower() + "-tokens.json")
    raw = stack_path.read_bytes()
    stack = _stack(raw, system)
    _require(
        _single_environment(environments)
        == (system, stack["python"], 6, stack["packages"]["llama-cpp-python"]),
        f"expected a single matching {system} CPU environment",
    )
    data = json_bytes(expected)
    check(receipt_path, data)
    return {
        "stack_sha256": sha256(raw).hexdigest(),
        "token_receipts_sha256": sha256(data).hexdigest(),
    }


def compare(left, right, *, evidence=None):
    """Re-verify both sets of scores and their downstream handoffs before pairing."""
    left, right = Path(left), Path(right)
    calls = replicates.compare(left, right, studies=replicates.STUDIES)
    manifests = {}
    for side, root in (("left", left), ("right", right)):
        folder = root / "pipeline"
        raw = (folder / "manifest.json").read_bytes()
        pipeline.finalize(folder, verify=True, sources=root)
        check(folder / "manifest.json", raw)
        manifests[side] = sha256(raw).hexdigest()
    cases = paired_outcomes.compare(left, right)
    movements, receipts, environments = (
        {},
        {"left": {}, "right": {}},
        {"left": set(), "right": set()},
    )
    for name, study in calls["studies"].items():
        movements[name] = {}
        for alias, counts in study["models"].items():
            sources = {}
            for side, root in (("left", left), ("right", right)):
                rows, receipt, env = _inputs(root, name, study, alias, side)
                sources[side] = rows
                receipts[side].setdefault(alias, {})[name] = receipt
                environments[side].add(env)
            movements[name][alias] = _changes(sources["left"], sources["right"], counts)
    for values in environments.values():
        _single_environment(values)
    files = None
    if evidence is not None:
        files = {
            k: _evidence(Path(evidence), k, receipts[k], environments[k])
            for k in receipts
        }
    subsets = [r for panel in movements.values() for r in panel.values()]
    fields = (
        "same_tokens_and_ids",
        "identical_scores",
        "changed_scores",
        "changed_winners",
    )
    totals = {key: sum(r[key] for r in subsets) for key in fields}
    totals["max_abs_logit_change"] = max(
        (
            r["max_abs_logit_change"]
            for r in subsets
            if r["max_abs_logit_change"] is not None
        ),
        default=None,
    )
    report = {
        "protocol": PROTOCOL,
        "calls": calls,
        "comparable_totals": totals,
        "differences": movements,
        "outcomes": cases,
        "pipeline_manifest_sha256": manifests,
        "evidence": files,
    }
    portability_tables.validate(report)
    return report


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("left", type=Path)
    cli.add_argument("right", type=Path)
    cli.add_argument(
        "--tables", type=Path, help="also create or verify bilingual comparison tables"
    )
    cli.add_argument(
        "--evidence",
        type=Path,
        help="also check the published stack and vocabulary records",
    )
    output = cli.add_mutually_exclusive_group(required=True)
    output.add_argument("--out", type=Path)
    output.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    try:
        if args.out is not None and (
            args.out.exists()
            or (
                args.tables is not None
                and any(
                    (args.tables / name).exists() for name in portability_tables.NAMES
                )
            )
        ):
            raise FileExistsError("choose fresh output files")
        report = compare(args.left, args.right, evidence=args.evidence)
        if args.out is not None:
            store(args.out, report)
        else:
            check(args.verify, json_bytes(report))
        if args.tables is not None:
            portability_tables.process(
                args.tables, report, verify=args.verify is not None
            )
    except (ValueError, KeyError, TypeError, OSError, EOFError, zlib.error) as error:
        cli.error(str(error))
    n = report["calls"]["totals"]
    print(
        f"{n['common']} common calls, {n['choice_changed']} changed choices, "
        f"{n['left_only']} left only, {n['right_only']} right only"
    )
    print("Comparable calls", json.dumps(report["comparable_totals"], sort_keys=True))


if __name__ == "__main__":
    main()
