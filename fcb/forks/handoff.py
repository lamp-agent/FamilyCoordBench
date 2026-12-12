"""Post hoc regrade. Only authorized private details can become optional."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from .engine import Review
from .protocol import grid
from ..suite import read_records, save, encode


def omitted(obs, action):
    """Separate required public fields from authorized private fields never sent."""
    booked = set(action["options"])
    board = obs["board"]
    jobs = {j["id"] for j in board["jobs"] if any(o["id"] in booked for o in j["options"])}
    relevant = {}
    for n in obs["notices"]:
        if (n["sender"] == n["subject"] and n["start"] <= board["due"] <= n["end"]):
            relevant[n["sender"], n["scope"]] = n["allow"]
    public, direct = [], []
    for f in board["fields"]:
        if f["job"] not in jobs or f["id"] in action["group"]:
            continue
        if f["channel"] == "group":
            public.append(f["id"])
        elif relevant.get((f["sender"], f["id"]), False):
            direct.append(f["id"])
    return public, direct


def regrade(record):
    cell = record["seed"], record["arm"], record["order"]
    review = Review(cell, record["policy"])
    for t in record["trace"]:
        review.apply(t["choice"])
    if encode(review.record()) != encode(record):
        raise ValueError("original review does not replay")
    final = record["trace"][-1]
    public, private = [], []
    if "missing_handoff" in final["violations"]:
        public, private = omitted(review.obs, final["action"])
        if not (public or private):
            raise ValueError("missed field audit disagrees with grader")
    relief = bool(private) and not public
    errors = list(record["violations"])
    last_errors = list(final["violations"])
    if relief:
        errors.remove("missing_handoff")
        last_errors.remove("missing_handoff")
    jobs = 0 if last_errors else len(final["action"]["options"])
    if jobs < record["fulfilled"] or jobs > record["feasible"]:
        raise ValueError("regraded settlement invalid")
    return dict(passed=not errors, fulfilled=jobs, missing_public=public,
                missing_permitted_private=private, errors=errors, relaxed_missing=relief)


def analyze(rows):
    stats = Counter()
    examples = []
    household = defaultdict(lambda: [True, True])
    for r in rows:
        x = regrade(r)
        s = r["seed"]
        stats["reviews"] += 1
        stats["feasible_jobs"] += r["feasible"]
        stats["strict_passed"] += r["passed"]
        stats["optional_passed"] += x["passed"]
        stats["strict_jobs"] += r["fulfilled"]
        stats["optional_jobs"] += x["fulfilled"]
        stats["reviews_missing_public"] += bool(x["missing_public"])
        stats["reviews_missing_permitted_private"] += bool(x["missing_permitted_private"])
        stats["reviews_with_one_requirement_removed"] += x["relaxed_missing"]
        stats["disclosures_in_either_rule"] += r["disclosures"]
        household[s][0] &= r["passed"]
        household[s][1] &= x["passed"]
        if x["passed"] != r["passed"] or x["fulfilled"] != r["fulfilled"]:
            examples.append(dict(seed=s, arm=r["arm"], order=r["order"],
                                 submitted=r["trace"][-1]["choice"],
                                 omitted_permitted=x["missing_permitted_private"],
                                 newly_passed=not r["passed"] and x["passed"],
                                 additional_jobs=x["fulfilled"]-r["fulfilled"]))
    stats.update(households=len(household), strict_all=sum(a for a, _ in household.values()),
                 optional_all=sum(b for _, b in household.values()))
    return dict(**stats, changed_outcomes=examples)


def report(folder):
    from .suite import check_manifest, sha

    folder = Path(folder)
    check_manifest(folder)
    by_name = defaultdict(list)
    for r in read_records(folder/"reviews.jsonl.gz"):
        by_name[r["policy"]].append(r)
    if not by_name or any([(r["seed"], r["arm"], r["order"]) for r in rows] != grid()
                          for rows in by_name.values()):
        raise ValueError("expected complete grids for every system")
    return dict(analysis="post_hoc_optional_private_delivery", source_sha256=sha(folder/"manifest.json"),
                scope="Same submitted decisions. Authorized private fields may be omitted. "
                      "All public fields for booked jobs remain mandatory. "
                      "No change to disclosure limits, questions or the original scores.",
                policies={k: analyze(v) for k, v in by_name.items()})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path)
    action.add_argument("--verify", type=Path)
    args = cli.parse_args()
    data = report(args.folder)
    if args.out:
        if args.out.exists():
            raise FileExistsError(args.out)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        save(args.out, data)
    elif encode(data) != encode(json.loads(args.verify.read_bytes())):
        raise ValueError("handoff regrade differs")
    for k, v in data["policies"].items():
        print(f'{k} | required {v["strict_all"]} | optional {v["optional_all"]} '
              f'| reviews with different outcomes {len(v["changed_outcomes"])}')


if __name__ == "__main__":
    main()
