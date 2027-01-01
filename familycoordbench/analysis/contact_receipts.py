"""Collect archived inference costs and compare scores on repeated questions.

Supply one JSON line per checkpoint from tools/check_panel_tokens.py.
The offline collector checks the receipts against the original archives.
Latency sums the time recorded for each call. Pairwise overlaps include
the prompts shared by all three studies.
"""

from __future__ import annotations

import argparse
import json
import zlib
from collections import Counter
from hashlib import sha256
from itertools import combinations
from pathlib import Path

from ..experiments.contact_panel import DESIGN
from ..experiments.contacts import MODELS
from ..experiments.decisions import ChoiceLog
from ..records import check, digest, encode, json_bytes, manifest, read_log, store

PROTOCOL = "fcb-contact-receipts/1"
PLANS = {
    "second-contact": "45da0f95aad6f205e75a746839a3159a68bd6e98570be10c1826010d9cec6afb",
    "contact-boundary": "ff0683dc190d16505100aaea3c258a6ad6f08678372697e8210be13f8c1cb672",
    "contact-fees": "f4c1a05bbba67867211bd3c54ef43d95aad87c20539ddd225fcc8e646684615e",
}
FILES = (
    *DESIGN,
    "results.json",
    *(
        f"{alias}/{name}"
        for alias in MODELS
        for name in ("metadata.json", "decisions.jsonl")
    ),
)
COSTS = ("calls", "decisions", "input_tokens", "output_tokens", "latency_us")


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _unique(fields):
    row = dict(fields)
    _require(len(fields) == len(row), "duplicate JSON key")
    return row


def _receipts(source):
    data = {}
    for line in Path(source).read_text(encoding="utf-8-sig").splitlines():
        row = json.loads(line, object_pairs_hook=_unique)
        _require(
            isinstance(row, dict)
            and row.keys() == {"model", "studies"}
            and row["model"] in MODELS
            and row["model"] not in data
            and isinstance(row["studies"], dict)
            and row["studies"].keys() == PLANS.keys(),
            "expected one complete set of contact receipts per model",
        )
        data[row["model"]] = row["studies"]
    _require(data.keys() == set(MODELS), "missing contact vocabulary receipts")
    return data


def _cost(rows):
    """Add exact per-call microseconds before converting to milliseconds."""
    rows = tuple(rows)
    cost = {key: sum(row[key] for row in rows) for key in COSTS}
    cost["latency_ms"] = cost["latency_us"] / 1000
    return cost


def _model(folder, plan, menus, alias, seal, reported, receipt):
    log = ChoiceLog(folder, alias, None, plan=plan, settings=plan["settings"])
    table = {}
    for question, raw in zip(menus, log.lines, strict=True):
        choice = log.choose(question["prompt"], plan["labels"])
        record = json.loads(raw)["record"]
        _require(choice == record["choice"], "decision order changed")
        table[question["id"]] = record
    log.complete()
    _require(
        len(table) == log.counts["calls"] == len(menus)
        and not log.counts["reused"]
        and encode(log.counts) == encode(reported),
        "incomplete logs or inconsistent contact costs",
    )
    names = ("plan.json", alias + "/metadata.json", alias + "/decisions.jsonl")
    meta = log.meta
    # Check the supplied vocabulary evidence. Only the vocabulary run can
    # recompute the actual input token sequence from the rendered question.
    expected = {
        "records": len(table),
        "input_tokens": log.counts["input_tokens"],
        "complete": True,
        "sealed": True,
        "manifest_sha256": sha256(json_bytes(seal)).hexdigest(),
        "model_sha256": meta["sha256"],
        "selected_sha256": {name: seal["sha256"][name] for name in names},
        "template": meta["template"],
        "template_sha256": meta["template_sha256"],
        "add_bos": meta["add_bos"],
        "llama_cpp": meta["version"],
        "label_ids": {
            k: sorted({r["label_ids"][k] for r in table.values()})
            for k in plan["labels"]
        },
    }
    _require(
        encode(receipt) == encode(expected), "vocabulary receipt differs from archive"
    )
    return table, _cost([log.counts])


def _study(folder, name, receipts):
    plan = json.loads((folder / "plan.json").read_bytes())
    _require(
        digest(plan) == PLANS[name] and plan["models"] == list(MODELS),
        "unexpected contact plan",
    )
    check(folder / "plan.json", json_bytes(plan))
    seal = manifest(folder, plan["protocol"], FILES)
    check(folder / "manifest.json", json_bytes(seal))
    menus = list(read_log(folder / "menus.jsonl.gz"))
    _require(
        len(menus) == plan["menus"]
        and digest(menus) == plan["menus_sha256"]
        and all(q["id"] == digest(q["prompt"]) for q in menus),
        "wrong contact questions",
    )
    report = json.loads((folder / "results.json").read_bytes())
    check(folder / "results.json", json_bytes(report))
    _require(
        report["protocol"] == plan["protocol"]
        and report["plan_sha256"] == PLANS[name]
        and report["policies"].keys() == set(MODELS),
        "wrong contact study or model roster",
    )
    costs, inputs = {}, {}
    for alias in MODELS:
        inputs[alias], costs[alias] = _model(
            folder,
            plan,
            menus,
            alias,
            seal,
            report["policies"][alias]["cost"],
            receipts[alias][name],
        )
    check(folder / "manifest.json", json_bytes(seal))
    _require(
        seal == manifest(folder, plan["protocol"], FILES),
        "archive changed during replay",
    )
    return inputs, {
        "plan_sha256": PLANS[name],
        "manifest_sha256": sha256(json_bytes(seal)).hexdigest(),
        "models": costs,
        "totals": _cost(costs.values()),
    }


def _compare(tables, shared):
    """Compare each shared question once, including in the three-study comparison."""
    counts = dict.fromkeys(
        (
            "same_choice",
            "different_choice",
            "tokenization_changed",
            "label_ids_changed",
            "comparable_logits",
            "identical_logits",
            "changed_logits",
        ),
        0,
    )
    changes = []
    maximum = None
    for key in shared:
        rows = [t[key] for t in tables]
        choices = [r["choice"] for r in rows]
        same = len(set(choices)) == 1
        tokens = len({(r["tokens_sha256"], r["input_tokens"]) for r in rows}) == 1
        labels = all(r["label_ids"] == rows[0]["label_ids"] for r in rows)
        counts["same_choice" if same else "different_choice"] += 1
        counts["tokenization_changed"] += int(not tokens)
        counts["label_ids_changed"] += int(not labels)
        gap = None
        if tokens and labels:
            # For three runs the range is the largest absolute pairwise change.
            scores = [[r["logits"][k] for r in rows] for k in "ABC"]
            gap = max(max(values) - min(values) for values in scores)
            counts["comparable_logits"] += 1
            counts["identical_logits" if gap == 0 else "changed_logits"] += 1
            maximum = gap if maximum is None else max(maximum, gap)
        if not same or gap != 0:
            changes.append(
                {
                    "id": key,
                    "choices": choices,
                    "same_tokens": tokens,
                    "same_label_ids": labels,
                    "max_abs_logit_change": gap,
                }
            )
    return dict(**counts, max_abs_logit_change=maximum, differences=changes)


def collect(root, receipts):
    """Summarize all calls and compare shared prompts without pooling overlapping pairs."""
    receipts = _receipts(receipts)
    inputs, studies = {}, {}
    for name in PLANS:
        inputs[name], studies[name] = _study(Path(root) / name, name, receipts)
    # Every model followed the same ordered questions in each sealed study.
    prompts = {name: set(models[MODELS[0]]) for name, models in inputs.items()}
    appearances = Counter(key for ids in prompts.values() for key in ids)
    overlap = []
    for n in (2, 3):
        for names in combinations(PLANS, n):
            shared = sorted(set.intersection(*(prompts[name] for name in names)))
            overlap.append(
                {
                    "studies": list(names),
                    "prompts": len(shared),
                    "ids_sha256": digest(shared),
                    "models": {
                        alias: _compare([inputs[name][alias] for name in names], shared)
                        for alias in MODELS
                    },
                }
            )
    return {
        "protocol": PROTOCOL,
        "studies": studies,
        "models": {
            alias: _cost(study["models"][alias] for study in studies.values())
            for alias in MODELS
        },
        "totals": _cost(study["totals"] for study in studies.values()),
        "distinct_prompts": len(appearances),
        "prompts_by_study_count": {
            str(n): sum(v == n for v in appearances.values()) for n in (1, 2, 3)
        },
        "overlap": overlap,
        "vocabulary": receipts,
    }


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "root", type=Path, help="directory containing all three sealed studies"
    )
    cli.add_argument("receipts", type=Path, help="complete vocabulary-check JSON Lines")
    output = cli.add_mutually_exclusive_group(required=True)
    output.add_argument("--out", type=Path)
    output.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    try:
        if args.out is not None and args.out.exists():
            raise FileExistsError("choose a new output file")
        report = collect(args.root, args.receipts)
        if args.out is not None:
            store(args.out, report)
        else:
            check(args.verify, json_bytes(report))
    except (
        ValueError,
        TypeError,
        LookupError,
        OSError,
        AttributeError,
        EOFError,
        OverflowError,
        RecursionError,
        zlib.error,
    ):
        cli.error(
            "missing or inconsistent contact archive, vocabulary receipts or report"
        )
    print(
        report["totals"]["calls"],
        "calls across",
        report["distinct_prompts"],
        "distinct prompts",
    )


if __name__ == "__main__":
    main()
