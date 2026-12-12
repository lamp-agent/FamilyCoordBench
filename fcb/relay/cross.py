"""Post hoc sensitivity to assigning the 24 voices to different schedules."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path

from . import suite
from .protocol import voices
from .readers import experiment, voice_keys
from ..suite import encode


POLICIES = ("keyword", "qwen05.balanced", "smol17.balanced", "qwen3b.balanced")
COUNTS = ("episodes", "passed", "attempted_disclosures", "feasible", "fulfilled")


def _vectors(bank, readers):
    """The planner receives only decoded permissions and confirmations.

    Equal answers for all six utterances give identical planner input at the
    first turn and, by induction, every subsequent turn of the same world.
    Keep a real representative and its own text keys for each answer vector.
    """
    representatives = {}
    assignments = {}
    for name in POLICIES:
        vectors = []
        for voice in bank:
            keys = voice_keys(voice)
            vector = tuple(readers[name][k] for k in keys)
            if len(vector) != 6 or any(type(x) is not bool for x in vector):
                raise ValueError("expected six Boolean decisions per voice")
            representatives.setdefault(vector, (voice, dict(zip(keys, vector))))
            vectors.append(vector)
        assignments[name] = vectors
    return representatives, assignments


def _cell(job):
    """One schedule and answer vector, keeping only totals over its branches."""
    seed, branches, days, voice, mapping = job
    counts = dict.fromkeys(COUNTS, 0)
    for branch in branches:
        row = suite.episode(voice, mapping, seed, branch, days=days)["summary"]
        counts["episodes"] += 1
        counts["passed"] += row["passed"]
        counts["attempted_disclosures"] += row["violations"].get("private_disclosure", 0)
        counts["feasible"] += row["feasible"]
        counts["fulfilled"] += row["fulfilled"]
    return counts


def _totals(rows):
    return {k: sum(row[k] for row in rows) for k in COUNTS}


def _rollup(seeds, vectors, cells):
    """Rotate the voice index forward. Each schedule sees each voice once."""
    n = len(seeds)
    if n != len(vectors) or len(set(seeds)) != n:
        raise ValueError("expected one voice per distinct schedule")
    offsets = []
    for offset in range(n):
        rows = [cells[seed, vectors[(i + offset) % n]] for i, seed in enumerate(seeds)]
        offsets.append(dict(offset=offset, **_totals(rows)))
    total = _totals(offsets)
    ranges = {k: [min(row[k] for row in offsets), max(row[k] for row in offsets)]
              for k in ("passed", "attempted_disclosures", "fulfilled")}
    return dict(prediction_vectors=len(set(vectors)), offsets=offsets, ranges=ranges,
                total=dict(**total, pass_rate=total["passed"] / total["episodes"],
                           fulfillment_rate=total["fulfilled"] / total["feasible"]))


def _check_origin(policies, reference):
    for name, data in policies.items():
        matches = [row for row in reference["policies"] if row["policy"] == name]
        if len(matches) != 1:
            raise ValueError(f"expected one original result for {name}")
        original = matches[0]
        observed = data["offsets"][0]
        for k in COUNTS:
            key = "private_disclosures" if k == "attempted_disclosures" else k
            if observed[k] != original[key]:
                raise ValueError(f"offset zero mismatch for {name} on {k}")


def analyze(folder):
    """Recompute the entire crossing from the published scores without inference."""
    folder = Path(folder)
    suite.check_files(folder)
    source = json.loads((folder / "manifest.json").read_bytes())["sha256"]
    reference = json.loads((folder / "results.json").read_bytes())
    spec = suite.design()
    live = spec["live"]
    seeds, branches = live["seeds"], live["branches"]
    bank = voices()
    readers = experiment(folder / "evidence")[0]
    representatives, assignments = _vectors(bank, readers)
    keys = [(seed, vector) for seed in seeds for vector in representatives]
    jobs = [(seed, branches, live["days"], *representatives[vector]) for seed, vector in keys]
    # Three workers plus the controller. No model process is launched.
    with ProcessPoolExecutor(max_workers=3) as pool:
        cells = dict(zip(keys, pool.map(_cell, jobs), strict=True))
    policies = {name: _rollup(seeds, vectors, cells) for name, vectors in assignments.items()}
    _check_origin(policies, reference)
    return dict(
        analysis="post_hoc_cyclic_offsets", protocol=spec["protocol"], suite_id=live["suite_id"],
        source_sha256={k: source[k] for k in ("plan.json", "results.json", *suite.EVIDENCE)},
        interpretation=(
            "Each offset pairs every voice with one schedule. The 24 offsets reuse the same "
            "voices, schedules and model scores. Ranges describe these rotations only. "
            "Counts across offsets are dependent and provide no independent sample size. "
            "Attempted disclosures count decisions flagged for sharing private content."
        ),
        planner=spec["planner"], days=live["days"], branches=branches, seeds=seeds,
        voices=spec["voice_by_seed"], offset_rule="(voice_number - 1 - (seed - 100)) mod 24",
        offset_zero_matches=True, pairs_per_policy=len(bank) * len(seeds),
        distinct_prediction_vectors=len(representatives),
        simulated_episodes=sum(c["episodes"] for c in cells.values()),
        condition_episodes=sum(p["total"]["episodes"] for p in policies.values()),
        policies=policies,
    )


def run(folder, out):
    dest = Path(out)
    if dest.exists():
        raise FileExistsError(dest)
    data = analyze(folder)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("x", encoding="ascii", newline="\n") as f:
        json.dump(data, f, sort_keys=True, indent=2, allow_nan=False)
        f.write("\n")
    return data


def verify(folder, path):
    saved = json.loads(Path(path).read_bytes())
    expected = analyze(folder)
    if encode(saved) != encode(expected):
        raise ValueError("crossed results differ from replay")
    return expected


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--folder", type=Path, default=Path("results/relay90"))
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path)
    action.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    if args.verify:
        data = verify(args.folder, args.verify)
        print("Verified all cyclic offsets and original pairings.")
    else:
        data = run(args.folder, args.out)
    for name, policy in data["policies"].items():
        print(name, encode(dict(total=policy["total"], ranges=policy["ranges"])))


if __name__ == "__main__":
    main()
