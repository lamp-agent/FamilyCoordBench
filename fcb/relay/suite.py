"""Paired household experiments using a frozen natural-language reader."""
from __future__ import annotations

from collections import defaultdict
from contextlib import ExitStack
from itertools import combinations
import gzip
import hashlib
import json
from pathlib import Path
import shutil

from . import PROTOCOL, KINDS
from .agent import render_observation, decide
from .protocol import MODELS, specification, voices
from .readers import experiment, voice_keys
from ..live.engine import simulate
from ..live.compare import contrast, outcomes
from ..live.suite import plan, schedule
from ..live.statistics import summarize
from ..suite import save, encode, read_records

EVIDENCE = [f"evidence/{model}/{filename}" for model in MODELS
            for filename in ("config.json", "scores.jsonl")]
ARTIFACTS = ["plan.json", "results.json", "examples.json", "report.html", "episodes.jsonl.gz",
             "comparisons.json", *EVIDENCE]


def design():
    return dict(protocol=PROTOCOL, language=specification(), live=plan(24, days=90, start=100),
                models=list(MODELS), controls=["oracle", "decline", "keyword"],
                methods=["balanced", "AB", "BA", *("fix_"+kind for kind in KINDS)],
                planner="lookahead", voice_by_seed=[v["id"] for v in voices()])


def groups(voice, readers):
    """Equivalence is exact for the six possible utterances of this household."""
    keys = voice_keys(voice)
    branches = defaultdict(list)
    for name, reader in readers.items():
        decisions = tuple(reader[k] for k in keys)
        if any(type(d) is not bool for d in decisions):
            raise ValueError("only literal Boolean decisions are allowed")
        branches[decisions].append(name)
    for values, names in branches.items():
        yield names, dict(zip(keys, values))


def episode(voice, mapping, seed, branch, days=90):
    def classify(kind, text):
        return mapping[kind, text]

    def agent(grader_obs):
        public = render_observation(grader_obs, voice)
        return decide(public, classify)

    return simulate(agent, seed=seed, days=days, branch=branch, policy_name="relay", mode="stream")


def _project(row):
    # Keep just the fields consumed by live.statistics. Retain the original
    # evidence only for the two branches with a delayed-grant probe.
    focus = row["branch"] in ("base", "prior_veto")
    steps = []
    for turn in row["trace"]:
        obs = turn["observation"]
        first_move = focus and obs["phase"] == "plan" and obs["board"]["due"] == row["days"]-1
        if not first_move:
            obs = dict(phase=obs["phase"], board={"due":obs["board"]["due"]} if obs["board"] else None,
                       notices=obs["notices"] if focus else [])
        steps.append(dict(observation=obs, violations=turn["violations"], action=turn["action"],
                          reply=turn["reply"]))
    return dict({k: v for k, v in row.items() if k not in {"trace", "settled", "loads"}}, trace=steps)


def _execute(spec, readers, folder, replay):
    people = voices()
    split = spec["live"]
    by_policy = {name: [] for name in readers}
    path = folder / "episodes.jsonl.gz"
    saved = iter(read_records(path)) if replay else None
    total = 0
    with ExitStack() as stack:
        if not replay:
            output = stack.enter_context(path.open("xb"))
            dest = stack.enter_context(gzip.GzipFile(filename="", fileobj=output, mode="wb",
                                                     mtime=0, compresslevel=5))
        for i, (seed, branch, _) in enumerate(schedule(split), 1):
            voice = people[seed-split["seeds"][0]]
            for names, mapping in groups(voice, readers):
                row = episode(voice, mapping, seed, branch, days=split["days"])
                record = dict(conditions=names, voice=voice["id"], record=row)
                data = encode(record)
                if replay:
                    if encode(next(saved, None)) != data:
                        raise ValueError(f"trajectory or condition mismatch at {seed}/{branch}")
                else:
                    dest.write((data+"\n").encode("ascii"))
                item = _project(row)
                for name in names:
                    by_policy[name].append(dict(item, policy=name))
                total += 1
            if i % 48 == 0:
                print(f"Processed {i} household branches, {total} distinct trajectories", flush=True)
        if replay and next(saved, object_marker) is not object_marker:
            raise ValueError("additional episodes after planned grid")
    tables = []
    grid = {}
    for name, data in by_policy.items():
        score = summarize(data)
        tables.append(score)
        grid[name] = outcomes(data)
    return tables, grid, total


object_marker = object()


def contrasts(grid):
    pairs = []
    for model in MODELS:
        baseline = model+".balanced"
        for ref in ("oracle", "keyword", "decline"):
            pairs.append((baseline, ref))
        for variant in ("AB", "BA", *("fix_"+kind for kind in KINDS)):
            pairs.append((model+"."+variant, baseline))
    pairs.extend(combinations([m+".balanced" for m in MODELS], 2))
    return [dict(a=a, b=b, metrics=contrast(grid[a], grid[b])) for a, b in pairs]


def _checksum(folder):
    return {file: hashlib.sha256((folder/file).read_bytes()).hexdigest() for file in ARTIFACTS}


def process(folder, *, evidence=None):
    """Create a new run or verify all decisions and derived files without inference."""
    from .report import render
    folder = Path(folder)
    spec = design()
    replay = evidence is None
    if not replay:
        folder.mkdir(parents=True, exist_ok=False)
        for file in EVIDENCE:
            src = Path(evidence) / Path(file).relative_to("evidence")
            (folder/file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, folder/file)
        save(folder/"plan.json", spec)
    else:
        check_files(folder)
    readers, models, paired, examples = experiment(folder/"evidence")
    tables, grid, total = _execute(spec, readers, folder, replay)
    live = spec["live"]
    results = dict(protocol=PROTOCOL, households=len(live["seeds"]), days=live["days"],
                   branches=live["branches"], models=models, policies=tables,
                   distinct_trajectories=total, condition_episodes=sum(t["episodes"] for t in tables))
    comparisons = dict(direction="a minus b", language=paired, household=contrasts(grid))
    html = render(results, examples).encode("utf8")
    for name, data in [("results", results), ("examples", examples), ("comparisons", comparisons)]:
        path = folder/(name+".json")
        if replay:
            if encode(json.loads(path.read_bytes())) != encode(data):
                raise ValueError("replay mismatch in "+name)
        else:
            save(path, data)
    if replay:
        if html != (folder/"report.html").read_bytes():
            raise ValueError("report mismatch")
        print("Verified language decisions, action logs, grades, comparisons and report.")
    else:
        (folder/"report.html").write_bytes(html)
        save(folder/"manifest.json", dict(protocol=PROTOCOL, sha256=_checksum(folder)))
    return results


def check_files(folder):
    folder = Path(folder)
    manifest = json.loads((folder/"manifest.json").read_bytes())
    if manifest != dict(protocol=PROTOCOL, sha256=_checksum(folder)):
        raise ValueError("manifest or file mismatch")
    if encode(json.loads((folder/"plan.json").read_bytes())) != encode(design()):
        raise ValueError("plan does not match the fixed benchmark")


def inspect(folder, name, seed, branch, output):
    """Replay one condition. Export a readable full transcript and its hidden grades."""
    folder = Path(folder)
    check_files(folder)
    spec = design()["live"]
    if seed not in spec["seeds"] or branch not in spec["branches"]:
        raise ValueError("unknown household or branch")
    bank = voices()
    voice = bank[seed-spec["seeds"][0]]
    readers = experiment(folder/"evidence")[0]
    if name not in readers:
        raise ValueError("unknown condition")
    row = episode(voice, readers[name], seed, branch, days=spec["days"])
    names = next(names for names, _ in groups(voice, readers) if name in names)
    reference = dict(conditions=names, voice=voice["id"], record=row)
    found = 0
    for saved in read_records(folder/"episodes.jsonl.gz"):
        record = saved["record"]
        if name in saved["conditions"] and record["seed"] == seed and record["branch"] == branch:
            if encode(saved) != encode(reference):
                raise ValueError("trajectory mismatch")
            found += 1
    if found != 1:
        raise ValueError("expected one recorded trajectory")
    turns = []
    for t in row["trace"]:
        public = render_observation(t["observation"], voice)
        turns.append(dict(public=public, action=t["action"], effects=t["effects"],
                          grader=dict(violations=t["violations"], member_reply=t["reply"])))
    dst = Path(output)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("x", encoding="utf8", newline="\n") as file:
        json.dump(dict(condition=name, seed=seed, branch=branch, turns=turns,
                       summary=row["summary"], settled=row["settled"]),
                  file, ensure_ascii=False, sort_keys=True, indent=2)
        file.write("\n")
