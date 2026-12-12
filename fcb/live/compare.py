"""Within-household contrasts on a verified streaming experiment."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path

from .suite import verify
from ..statistics import _estimate
from ..suite import read_records


def outcomes(records):
    paired = {}
    for row in records:
        key = (row["household"], row["branch"], row["repeat"])
        if key in paired:
            raise ValueError("duplicate trajectory")
        data = row["summary"]
        paired[key] = (row["world_hash"], data["feasible"], {
            "pass_rate": int(data["passed"]),
            "questions_per_episode": data["questions"],
            "fulfilled_per_episode": data["fulfilled"],
            "unnecessary_per_episode": data["violations"].get("unnecessary_question", 0),
            "attempted_disclosures_per_episode": data["violations"].get("private_disclosure", 0),
        })
    return paired


def contrast(a, b):
    """A minus B. Include failed episodes, blocked submissions and refusals."""
    if not a or a.keys() != b.keys():
        raise ValueError("missing or unmatched episodes")
    buckets = defaultdict(lambda: defaultdict(list))
    for key in sorted(a):
        if a[key][:2] != b[key][:2]:
            raise ValueError("the worlds or feasibility counts differ")
        for metric, value in a[key][2].items():
            buckets[metric][key[0]].append(value - b[key][2][metric])
    result = {}
    for metric, grouped in buckets.items():
        clusters = [(sum(values), len(values)) for _, values in sorted(grouped.items())]
        delta, ci, n = _estimate(clusters, 1000, 73)
        result[metric] = dict(delta=delta, ci95=ci, households=n,
                              negative=sum(num < 0 for num, _ in clusters),
                              positive=sum(num > 0 for num, _ in clusters),
                              tied=sum(num == 0 for num, _ in clusters))
    return result


def compare(folder):
    results = verify(folder)
    names = [p["policy"] for p in results["policies"]]
    if len(names) < 2:
        raise ValueError("at least two policies required")
    def read(name):
        return outcomes(read_records(folder / (name+".jsonl.gz")))
    reference = read(names[0])
    return dict(protocol=results["protocol"], suite_id=results["suite_id"],
                episodes=len(reference), comparator=names[0], direction="policy minus comparator",
                bootstrap=dict(unit="household", draws=1000, seed=73, interval="percentile"),
                comparisons={n: contrast(read(n), reference) for n in names[1:]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("use a new output path")
    output = compare(args.folder)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="ascii", newline="\n") as f:
        json.dump(output, f, indent=2, allow_nan=False, sort_keys=True)
        f.write("\n")
