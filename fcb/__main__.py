"""FamilyCoordBench CLI for local experiments, exports and independent replay."""
from __future__ import annotations
import argparse
import hashlib
from itertools import chain
import json
from pathlib import Path
import platform
import re
import shutil

from . import VERSION
from .adapters import ChatPolicy, StdioPolicy
from .contrasts import paired_events
from .policies import POLICIES
from .report import render
from .statistics import summarize, compare
from .suite import check_grid, encode, evaluate, plan, read_records, review_data, save, schedule, verify_record
from .world import BRANCHES, LENGTHS, SPLITS


def read_json(path):
    return path.read_text(encoding="utf-8")


def policy_id(name):
    if not re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,63}", name):
        raise ValueError("expected a short, simple policy ID")
    return name


def analyse(folder, spec, name, *, replay=True, model=None):
    path = folder / (policy_id(name)+".jsonl.gz")
    rows, examples = [], {}
    for record in read_records(path):
        if replay:
            verify_record(record)
        row = record["summary"]
        if row["policy"] != name:
            raise ValueError("unexpected policy in trace")
        rows.append(row)
        cat = (row["branch"] in ("all_pause", "cancel"), row["passed"])
        if cat not in examples:
            examples[cat] = record
    check_grid(rows, spec)
    result = summarize(rows)
    if model:
        result["model"] = model
    return rows, result, list(examples.values())[:3]


def finalize(folder, policies, *, models=None, verify_only=False):
    models = models or {}
    spec = json.loads(read_json(folder/"plan.json"))
    if not policies or len(policies) != len(set(policies)):
        raise ValueError("empty or duplicate policies")
    schedule(spec)
    tables, examples, contrasts = [], [], []
    primary = None
    for name in policies:
        rows, data, samples = analyse(folder, spec, name, model=models.get(name))
        tables.append(data)
        examples.extend(samples)
        if primary:
            contrasts.append(compare(primary, rows))
        else:
            primary = rows
        print(f'{name:<18} {data["passed_episodes"]}/{data["episodes"]} passed, '
              f'{data["step_accuracy"]:.1%} steps correct, {data["usage"]["input_tokens"]} input tokens',
              flush=True)
    result = dict(policies=tables, paired_deltas=contrasts)
    if verify_only:
        if encode(result) != encode(json.loads(read_json(folder/"results.json"))):
            raise ValueError("summary disagrees with replay")
        if (folder/"report.html").read_bytes() != render(tables, examples).encode("utf8"):
            raise ValueError("HTML disagrees with replay")
        print("Verified all actions, grades, endpoints and paired summaries.")
        return
    save(folder/"results.json", result)
    (folder/"report.html").write_bytes(render(tables, examples).encode("utf8"))
    manifest = dict(version=VERSION, python=platform.python_version(), policies=list(policies),
                    models=models, sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in folder.iterdir() if p.suffix in (".gz", ".json", ".html") and p.name!="manifest.json"})
    save(folder/"manifest.json", manifest)


def validate(folder):
    manifest = json.loads(read_json(folder/"manifest.json"))
    ids = manifest["policies"]
    if not isinstance(ids,list) or not ids or not all(isinstance(i,str) for i in ids):
        raise ValueError("missing policy list")
    if not isinstance(manifest.get("models"), dict) or set(manifest["models"]) - set(ids):
        raise ValueError("invalid model metadata")
    required = {"plan.json", "results.json", "report.html"} | {policy_id(x)+".jsonl.gz" for x in ids}
    if required != set(manifest["sha256"]) or len(ids) != len(set(ids)):
        raise ValueError("missing or inconsistent manifest entries")
    for file, digest in manifest["sha256"].items():
        if hashlib.sha256((folder/file).read_bytes()).hexdigest() != digest:
            raise ValueError(f"checksum mismatch for {file}")
    finalize(folder, ids, models=manifest["models"], verify_only=True)
    return ids


def export_contrasts(folder, output):
    if output.exists():
        raise ValueError("choose a new contrast file")
    names = validate(folder)
    tables = [paired_events(read_records(folder / (name+".jsonl.gz"))) for name in names]
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="ascii", newline="\n") as handle:
        json.dump({"policies": tables}, handle, sort_keys=True, indent=2, allow_nan=False)
        handle.write("\n")
    print(f"Exported focal comparisons for {len(tables)} policies to {output}.")


def merge(folders, output):
    """Pool disjoint policies on one frozen plan without calling the policies again."""
    if output.exists() or len(folders) < 2:
        raise ValueError("supply two or more runs and a fresh output directory")
    sources, models = {}, {}
    spec = None
    for folder in folders:
        names = validate(folder)
        current = json.loads(read_json(folder / "plan.json"))
        if spec is not None and spec != current:
            raise ValueError("cannot merge different plans")
        spec = current
        models.update(json.loads(read_json(folder / "manifest.json"))["models"])
        for name in names:
            if name.casefold() in {k.casefold() for k in sources}:
                raise ValueError("duplicate policy name across runs")
            sources[name] = folder / (name+".jsonl.gz")
    output.mkdir(parents=True, exist_ok=False)
    save(output / "plan.json", spec)
    for trace in sources.values():
        shutil.copyfile(trace, output / trace.name)
    # Keep input order within each group. The first model is the comparison anchor.
    finalize(output, sorted(sources, key=lambda key: key not in models), models=models)


def inspect_household(folder, name, seed, branches, repeat, output):
    """Export selected traces and summarize just those episodes."""
    if output.exists():
        raise ValueError("select a new report path")
    names = validate(folder)
    if name not in names:
        raise ValueError("unknown policy")
    spec = json.loads(read_json(folder / "plan.json"))
    branches = branches or spec["branches"]
    if len(set(branches)) != len(branches) or set(branches) - set(spec["branches"]):
        raise ValueError("branches must be distinct and present in this plan")
    found = {r["summary"]["branch"]: r for r in read_records(folder/(name+".jsonl.gz"))
             if r["seed"] == seed and r["summary"]["repeat"] == repeat}
    if not found:
        raise ValueError("unknown household seed or repeat")
    examples = [found[b] for b in branches]
    table = summarize([r["summary"] for r in examples])
    model = json.loads(read_json(folder / "manifest.json"))["models"].get(name)
    if model:
        table["model"] = model
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as handle:
        handle.write(render([table], examples).encode("utf8"))
    print(f"Exported {len(examples)} trajectories for {name} on seed {seed} to {output}.")


def run(args):
    spec = plan(args.households, args.split, args.days, args.repeats, args.branches, args.start)
    if args.adapter:
        if not args.model or not args.label:
            raise ValueError("adapters require --model and --label")
        if policy_id(args.label) in POLICIES:
            raise ValueError("choose a distinct model label")
        if args.adapter == "chat":
            if not args.endpoint:
                raise ValueError("provide --endpoint for Chat Completions")
            adapter = ChatPolicy(args.endpoint, args.model, timeout=args.timeout)
        else:
            if not args.worker:
                raise ValueError("supply --worker followed by an executable and optional arguments")
            adapter = StdioPolicy(args.worker, timeout=args.timeout)
    elif args.worker or args.endpoint or args.model or args.label:
        raise ValueError("specify --adapter first")
    else:
        adapter = None
    rules = args.rules if args.rules is not None else ([] if adapter else list(POLICIES))
    if len(rules) != len(set(rules)) or (not rules and not adapter):
        raise ValueError("select distinct policies")
    agents = {n: POLICIES[n] for n in rules}
    models = {}
    if adapter is not None:
        agents[args.label] = adapter
        models[args.label] = args.model
    folder = args.out
    folder.mkdir(parents=True, exist_ok=False)
    save(folder/"plan.json", spec)
    try:
        for name, policy in agents.items():
            print(f"Running {name}", flush=True)
            progress = None
            if name in models:
                def progress(i, n, row):
                    print(f"{i}/{n} episodes, {row['violations'].get('adapter_error',0)} transport errors", flush=True)
            evaluate(spec, name, policy, folder, progress=progress)
    finally:
        if adapter is not None:
            adapter.close()
    finalize(folder, list(agents), models=models)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version=VERSION)
    subs = p.add_subparsers(dest="cmd", required=True)
    r = subs.add_parser("run", help="create a new experiment in an unused folder")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--split", choices=SPLITS, default="dev")
    r.add_argument("--days", type=int, choices=LENGTHS, default=30)
    r.add_argument("--households", type=int, default=2)
    r.add_argument("--start", type=int, default=0)
    r.add_argument("--repeats", type=int, default=1)
    r.add_argument("--branches", choices=BRANCHES, nargs="+", default=BRANCHES)
    r.add_argument("--rules", nargs="+", choices=list(POLICIES))
    r.add_argument("--adapter", choices=("stdio", "chat"))
    r.add_argument("--label", help="local name used for model output")
    r.add_argument("--model", help="model identifier recorded in the report")
    r.add_argument("--timeout", type=float, default=120)
    r.add_argument("--endpoint", help="full chat completions URL")
    r.add_argument("--worker", nargs=argparse.REMAINDER, help="trusted local worker command, must be last")
    v = subs.add_parser("verify", help="verify checksums, replay saved actions, and recalculate scores")
    v.add_argument("folder", type=Path)
    c = subs.add_parser("contrasts", help="replay a run and export matched focal decisions")
    c.add_argument("folder", type=Path)
    c.add_argument("--out", type=Path, required=True)
    m = subs.add_parser("merge", help="compare policies from verified runs with identical plans")
    m.add_argument("folders", type=Path, nargs="+")
    m.add_argument("--out", type=Path, required=True)
    i = subs.add_parser("inspect", help="replay a run and view one household across selected branches")
    i.add_argument("folder", type=Path)
    i.add_argument("--seed", type=int, required=True)
    i.add_argument("--policy", required=True)
    i.add_argument("--repeat", type=int, default=0)
    i.add_argument("--branches", nargs="+", choices=BRANCHES)
    i.add_argument("--out", type=Path, required=True)
    b = subs.add_parser("review", help="extract synthetic cases for separate human review")
    b.add_argument("folder", type=Path)
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--limit", type=int, default=12)
    args = p.parse_args()
    try:
        if args.cmd == "run":
            run(args)
        elif args.cmd == "verify":
            validate(args.folder)
        elif args.cmd == "contrasts":
            export_contrasts(args.folder, args.out)
        elif args.cmd == "merge":
            merge(args.folders, args.out)
        elif args.cmd == "inspect":
            inspect_household(args.folder, args.policy, args.seed, args.branches, args.repeat, args.out)
        elif args.cmd == "review":
            names = validate(args.folder)
            records = chain.from_iterable(read_records(args.folder/(name+".jsonl.gz")) for name in names)
            print("Cases prepared:", review_data(records, args.out, args.limit))
    except (OSError, ValueError, KeyError, EOFError, IndexError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
