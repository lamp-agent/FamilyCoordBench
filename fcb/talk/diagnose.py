"""Post hoc checks for identical messages with incompatible targets."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from .protocol import visible
from .suite import process, _pretty
from ..world import fingerprint


def diagnose(rows):
    """A data-dependent upper bound for the per-distinct-input decision protocol."""
    groups = defaultdict(list)
    support = Counter()
    errors = Counter()
    per_round = []
    for turn in (1, 2):
        t = turn-1
        unique = defaultdict(list)
        for row in rows:
            key = fingerprint(visible(row, turn))
            unique[key].append(row)
            a, b, rule = (row["choices"][key][t] for key in ("panel_a", "panel_b", "rule"))
            y = row["target"][t]
            label = "split" if a != b else "supported" if a == y else "shared_but_different"
            support[label] += 1
            errors[label] += rule != y
        limit = 0
        for key, group in sorted(unique.items()):
            counts = Counter(row["target"][t] for row in group)
            limit += max(counts.values())
            if len(counts) > 1:
                groups[turn].append(dict(input_sha256=key, targets=dict(counts),
                                         ids=sorted(r["id"] for r in group)))
        per_round.append(dict(turn=turn, observations=len(rows), distinct_inputs=len(unique),
                              max_target_matches=limit, unavoidable_mismatches=len(rows)-limit,
                              conflicting_inputs=groups[turn]))
    return dict(analysis="post_hoc", source_sha256=fingerprint(rows),
                rounds=per_round, max_target_matches=sum(x["max_target_matches"] for x in per_round),
                total=2*len(rows), rule_by_panel_reading={
                    k: dict(turns=support[k], target_mismatches=errors[k])
                    for k in ("supported", "shared_but_different", "split")})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", type=Path)
    mode.add_argument("--out", type=Path)
    args = cli.parse_args()
    result = diagnose(process(args.folder))
    data = _pretty(result)
    if args.verify:
        if data != args.verify.read_bytes():
            cli.error("different text ambiguity analysis")
    else:
        with args.out.open("xb") as out:
            out.write(data)
    print("Identical-input upper bound", result["max_target_matches"], "/", result["total"])


if __name__ == "__main__":
    main()
