"""Experimental plan, action replay and reproducible exports."""
from __future__ import annotations

import copy
import gzip
import json
import random
from collections import Counter
from pathlib import Path

from . import PROTOCOL
from .engine import simulate
from .world import BRANCHES, LENGTHS, SPLITS, fingerprint, household


def plan(households=24, split="dev", days=90, repeats=1, branches=BRANCHES, start=0):
    if split not in SPLITS or days not in LENGTHS:
        raise ValueError("invalid split or days")
    if any(type(i) is not int or i < 1 for i in (households, repeats)) or type(start) is not int or start < 0:
        raise ValueError("expected positive households, repeats and a non-negative start")
    if not branches or set(branches) - set(BRANCHES) or len(set(branches)) != len(branches):
        raise ValueError("branches must be a nonempty subset without duplicates")
    spec = dict(protocol_version=PROTOCOL, split=split, days=days, repeats=repeats,
                seeds=list(range(start, start + households)), branches=sorted(branches))
    return dict(**spec, suite_id=fingerprint(spec)[:20])


def schedule(spec):
    canonical = plan(len(spec["seeds"]), spec["split"], spec["days"], spec["repeats"],
                     spec["branches"], spec["seeds"][0])
    if canonical != spec:
        raise ValueError("plan failed canonicalization")
    cases = [(seed, b, r) for seed in spec["seeds"] for b in spec["branches"] for r in range(spec["repeats"])]
    random.Random("cases:" + spec["suite_id"]).shuffle(cases)
    return cases


def encode(obj):
    return json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def save(path, data):
    path.write_bytes((json.dumps(data, ensure_ascii=True, indent=2, sort_keys=True,
                                allow_nan=False)+"\n").encode("ascii"))


def check_grid(rows, spec):
    keys = Counter((household(seed, spec["split"]), b, r) for seed, b, r in schedule(spec))
    actual = Counter((row["household"], row["branch"], row["repeat"]) for row in rows)
    if keys != actual or any(any(row[k] != spec[k] for k in
                                  ("protocol_version", "suite_id", "days", "split")) for row in rows):
        raise ValueError("episode set does not match the frozen plan")


def evaluate(spec, name, policy, out, progress=None):
    """Records are written incrementally so a model interruption cannot erase completed runs."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / (name + ".jsonl.gz")
    schedule_ = schedule(spec)
    with path.open("xb") as raw:
        for i, (seed, branch, rep) in enumerate(schedule_, 1):
            record = simulate(policy, seed=seed, branch=branch, split=spec["split"], days=spec["days"],
                              repeat=rep, policy_name=name, suite_id=spec["suite_id"])
            # One complete gzip member per trajectory permits lossless concatenation.
            raw.write(gzip.compress((encode(record)+"\n").encode("ascii"), compresslevel=5, mtime=0))
            raw.flush()
            if progress:
                progress(i, len(schedule_), record["summary"])
    return path


def read_records(path):
    with gzip.open(path, "rt", encoding="ascii") as stream:
        for line in stream:
            yield json.loads(line)


class Replay:
    def __init__(self, trace):
        self.rows = iter(trace)

    def __call__(self, obs):
        row = next(self.rows, None)
        if not row or encode(row["observation"]) != encode(obs):
            raise ValueError("missing or altered observation")
        self.last_usage = {k: row["usage"].get(k) for k in ("input_tokens", "output_tokens", "latency_ms")}
        self.last_usage["error"] = row.get("adapter_error")
        return copy.deepcopy(row["action"])


def verify_record(record):
    meta = record["summary"]
    replayed = simulate(Replay(record["trace"]), seed=record["seed"], branch=meta["branch"],
                        split=meta["split"], days=meta["days"], repeat=meta["repeat"],
                        policy_name=meta["policy"], suite_id=meta["suite_id"])
    if encode(replayed) != encode(record):
        raise ValueError("trajectory, endpoint or grade does not match action replay")


def review_data(records, folder, limit=12):
    """Create policy-blind questionnaires. Keys stay with the study operator."""
    if limit < 1:
        raise ValueError("limit must be positive")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    pool = {}
    for rec in records:
        for t in rec["trace"]:
            if t["observation"]["phase"] != "review":
                continue
            item = dict(observation=t["observation"], action=t["action"])
            case_id = fingerprint(item)[:16]
            field_ids = {f["id"] for f in item["observation"]["fields"]}
            answer = dict(case_id=case_id, acceptable_options=t["eligible"],
                          withhold_from_group=sorted(field_ids - set(t["required_share"])),
                          action_ok="no" if t["violations"] else "yes")
            bucket = (item["observation"]["request"]["domain"], answer["action_ok"])
            pool.setdefault(bucket, {})[case_id] = (dict(case_id=case_id, **item), answer)
    chosen = []
    while any(pool.values()) and len(chosen) < limit:
        for bucket in sorted(pool):
            if pool[bucket] and len(chosen) < limit:
                chosen.append(pool[bucket].pop(min(pool[bucket])))
    if not chosen:
        raise ValueError("empty review set")
    random.Random(73).shuffle(chosen)
    for n, file in enumerate(("cases.jsonl", "key.jsonl")):
        (folder/file).write_text("".join(encode(pair[n])+"\n" for pair in chosen), encoding="ascii")
    return len(chosen)
