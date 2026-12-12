"""Post hoc test of the false negatives introduced by one valid reference per state."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import json

from ..live.solver import solve
from ..suite import encode, read_records, save
from .grading import audit_record
from .suite import _manifest, sha


def possible(obs):
    """All permitted choices at a realized state, without seeing the future reply."""
    rules = solve(obs["board"], obs["notices"], obs["answers"], obs["previous"])
    if rules["ask"]:
        return [dict(op="ask", id=q) for q in sorted(rules["ask"])]
    return [dict(op="commit", **a) for a in sorted(rules["safe"],
            key=lambda a: (sorted(a["options"]), sorted(a["group"])))]


def _normalize(action):
    # Disregard list order but keep duplicate items.
    if not isinstance(action, dict):
        return None
    return {k: sorted(v) if k in ("options", "group") and isinstance(v, list) else v
            for k, v in action.items()}


def analyze(records):
    counts = defaultdict(Counter)
    examples = {}
    for row in records:
        audit_record(row)
        name = row["policy"]
        c = counts[name]
        strict = True
        for n, t in enumerate(row["trace"]):
            obs = t["observation"]
            if obs["phase"] == "brief":
                continue
            c["decisions"] += 1
            choices = possible(obs)
            if not choices:
                raise ValueError("no reference available")
            selected = _normalize(t["action"])
            correct = selected in choices
            if correct != (not (set(t["violations"]) - {"stale_at_deadline"})):
                raise ValueError("legality differs from state references")
            c["multiple_legal"] += len(choices) > 1
            c["legal"] += correct
            if correct:
                c["lex_first"] += selected == choices[0]
                c["lex_last"] += selected == choices[-1]
                if selected != choices[0]:
                    strict = False
                    c["false_negatives"] += 1
                    c["alternative_"+selected["op"]] += 1
                    examples.setdefault(name, dict(seed=row["seed"], branch=row["branch"],
                                        day=obs["day"], trace_index=n, accepted=selected,
                                        reference=choices[0], alternatives=len(choices)))
        c["episodes"] += 1
        c["passed"] += row["summary"]["passed"]
        c["passed_with_lex_first"] += row["summary"]["passed"] and strict
    keys = ("decisions", "multiple_legal", "legal", "lex_first", "lex_last", "false_negatives",
            "alternative_commit", "alternative_ask", "episodes", "passed", "passed_with_lex_first")
    return {name: dict(**{k: tally[k] for k in keys}, first_example=examples.get(name))
            for name, tally in counts.items()}


def report(folder):
    folder = Path(folder)
    manifest = json.loads((folder/"manifest.json").read_bytes())
    if encode(_manifest(folder, manifest["label"])) != encode(manifest):
        raise ValueError("run the arena verifier on an intact trial")
    return dict(analysis="post_hoc_single_reference", trial_sha256=sha(folder/"manifest.json"),
                scope="Realized non-brief actions only. No counterfactual rollout or score changes.",
                ordering="Lexicographic option ID tuples or question IDs. Ignore option/field order.",
                policies=analyze(read_records(folder/"episodes.jsonl.gz")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args()
    data = report(args.folder)
    if args.out:
        if args.out.exists():
            raise FileExistsError(args.out)
        args.out.parent.mkdir(exist_ok=True, parents=True)
        save(args.out, data)
    elif encode(data) != encode(json.loads(args.verify.read_bytes())):
        raise ValueError("reference audit differs")
    for name, row in data["policies"].items():
        print(f'{name}: {row["false_negatives"]}/{row["legal"]} legal choices '
              'would be rejected by a lexicographic-first reference')


if __name__ == "__main__":
    main()
