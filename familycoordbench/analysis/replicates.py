"""Compare verified local decision archives without running any model."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import zlib

from ..experiments import contacts, forecast, instructions, intentions, recovery
from ..records import check, digest, encode, json_bytes, store

PROTOCOL = "fcb-replicates/0.24.0-draft.1"
DEFAULT = ("instructions", "intentions")
STUDIES = dict(instructions=instructions, intentions=intentions, recovery=recovery,
               contacts=contacts, forecast=forecast)
ENVIRONMENT = ("python", "platform")
COUNTS = ("common", "left_only", "right_only", "tokenization_changed", "label_ids_changed",
          "logits_changed", "choice_changed")
COSTS = ("calls", "decisions", "reused", "input_tokens", "output_tokens", "latency_us")


def _read(folder, hashes, name):
    # The caller supplies an expected file name. Never follow a path from a manifest.
    payload = (folder / name).read_bytes()
    if sha256(payload).hexdigest() != hashes[name]:
        raise ValueError(f"{name} changed after verification")
    return payload


def _verified(folder, study):
    raw = (folder / "manifest.json").read_bytes()
    report = STUDIES[study].finalize(folder, verify=True)
    check(folder / "manifest.json", raw)
    hashes = json.loads(raw)["sha256"]
    plan = _read(folder, hashes, "plan.json")
    models = report["policies"] if study == "contacts" else report
    return plan, hashes, sha256(raw).hexdigest(), models


def _index(payload, labels, cost):
    """One entry per scored call. A reused decision adds no observation to the comparison."""
    table = {}
    counts = Counter()
    for line in payload.splitlines():
        row = json.loads(line)
        record = row["record"]
        menu = row["labels"] if labels is None else labels
        key = record["prompt_sha256"], menu
        if key in table:
            raise ValueError("duplicate prompt and menu in a single checkpoint")
        if (set(menu) != set(record["label_ids"]) or set(menu) != set(record["logits"])
                or record["choice"] not in tuple(menu)):
            raise ValueError("inconsistent decision menu")
        table[key] = record
        counts.update(calls=1, input_tokens=record["input_tokens"], output_tokens=record["output_tokens"],
                      latency_us=round(1000 * record["latency_ms"]))
    counts["reused"] = cost.get("reused", 0)
    counts["decisions"] = counts["calls"] + counts["reused"]
    reported = {"reused": 0, "decisions": cost["calls"], **cost}
    if not table or any(counts[k] != reported.get(k) for k in COSTS):
        raise ValueError("reported costs disagree with decision log")
    return table, dict(counts)


def _coverage(counts):
    counts["same_choices"] = counts["common"] - counts["choice_changed"]
    counts["full_choice_match"] = bool(counts["common"]) and not (
        counts["left_only"] or counts["right_only"] or counts["choice_changed"]
    )
    return counts


def _differences(left, right):
    common = left.keys() & right.keys()
    counts = dict.fromkeys(COUNTS, 0)
    counts.update(common=len(common), left_only=len(left)-len(common), right_only=len(right)-len(common))
    maximum = None
    examples = []
    for key in sorted(common):
        a, b = left[key], right[key]
        counts["tokenization_changed"] += (a["tokens_sha256"] != b["tokens_sha256"]
                                           or a["input_tokens"] != b["input_tokens"])
        counts["label_ids_changed"] += a["label_ids"] != b["label_ids"]
        counts["logits_changed"] += a["logits"] != b["logits"]
        if a["choice"] != b["choice"]:
            counts["choice_changed"] += 1
            if len(examples) < 3:
                examples.append(dict(prompt_sha256=key[0], labels=key[1], left=a["choice"], right=b["choice"]))
        gap = max(abs(a["logits"][c] - b["logits"][c]) for c in key[1])
        maximum = gap if maximum is None else max(maximum, gap)
    return dict(_coverage(counts), max_abs_logit_change=maximum, choice_examples=examples)


def _totals(rows):
    totals = {k: sum(r[k] for r in rows) for k in COUNTS}
    maxima = [r["max_abs_logit_change"] for r in rows if r["max_abs_logit_change"] is not None]
    totals["max_abs_logit_change"] = max(maxima, default=None)
    for side in ("left_cost", "right_cost"):
        totals[side] = {k: sum(r[side][k] for r in rows) for k in COSTS}
    return _coverage(totals)


def _study(left, right, name):
    module = STUDIES[name]
    plan, left_files, left_sha, first = _verified(left, name)
    other, right_files, right_sha, second = _verified(right, name)
    if plan != other:
        raise ValueError(f"{name} requires identical plans")
    static = name in DEFAULT
    aliases = module.GGUF if static else module.MODELS
    if json.loads(plan)["models"] != list(aliases):
        raise ValueError(f"{name} unexpected model panel")
    log = "responses.jsonl" if static else "decisions.jsonl"
    labels = module.LABELS if static else None
    models = {}
    for alias in aliases:
        meta_file, log_file = alias + "/metadata.json", alias + "/" + log
        a = json.loads(_read(left, left_files, meta_file))
        b = json.loads(_read(right, right_files, meta_file))
        environment = {k: dict(left=a.pop(k), right=b.pop(k)) for k in ENVIRONMENT}
        if a["model"] != alias or encode(a) != encode(b):
            raise ValueError(f"{name}/{alias} model, template, runtime or budget differs")
        one, cost_a = _index(_read(left, left_files, log_file), labels, first[alias]["cost"])
        two, cost_b = _index(_read(right, right_files, log_file), labels, second[alias]["cost"])
        models[alias] = dict(_differences(one, two), left_cost=cost_a, right_cost=cost_b,
                             model_sha256=a["sha256"], settings_sha256=digest(a), environment=environment,
                             environment_changed=any(v["left"] != v["right"] for v in environment.values()))
    return dict(protocol=module.PROTOCOL, plan_sha256=sha256(plan).hexdigest(),
                left_manifest_sha256=left_sha, right_manifest_sha256=right_sha,
                identical_manifest=left_sha == right_sha, models=models, totals=_totals(models.values()))


def compare(left, right, *, studies=None):
    selected = DEFAULT if studies is None else tuple(studies)
    if not selected or not set(selected) <= STUDIES.keys() or len(set(selected)) != len(selected):
        raise ValueError("choose one or more distinct supported studies")
    reports = {name: _study(Path(left) / name, Path(right) / name, name)
               for name in STUDIES if name in selected}
    return dict(protocol=PROTOCOL, studies=reports, totals=_totals([r["totals"] for r in reports.values()]),
                unit="One scored call per study, checkpoint, role-message digest and ordered label menu.",
                provenance="Archive agreement alone cannot establish independent execution.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    parser.add_argument("--study", choices=tuple(STUDIES), action="append", help="repeat to select studies")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--out", type=Path, help="write a new comparison report")
    output.add_argument("--verify", type=Path, help="recompute and check an existing comparison report")
    args = parser.parse_args(argv)
    try:
        report = compare(args.left, args.right, studies=args.study)
        if args.out is not None:
            store(args.out, report)
        elif args.verify is not None:
            check(args.verify, json_bytes(report))
        else:
            print(json_bytes(report).decode("utf-8"), end="")
            return
        t = report["totals"]
        print(t["common"], "common,", t["left_only"], "left only,", t["right_only"], "right only,",
              t["choice_changed"], "changed choices among common calls")
        gap = t["max_abs_logit_change"]
        print(f"tokenization_changed={t['tokenization_changed']}",
              f"label_ids_changed={t['label_ids_changed']}", f"logits_changed={t['logits_changed']}",
              f"max_abs_logit_change={gap if gap is not None else 'n/a'}")
    except (ValueError, OSError, TypeError, KeyError, IndexError, RuntimeError, EOFError, zlib.error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
