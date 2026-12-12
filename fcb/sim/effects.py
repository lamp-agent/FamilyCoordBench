"""Post hoc feedback ablation for the adaptive assistant. No new inference."""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

from . import SEEDS, BRANCHES
from .engine import simulate
from .measure import load
from .people import household
from .policies import Assistant
from .semantic import votes
from .suite import check, digest
from .voices import responses
from ..suite import encode, save


def raw(mode, table, seed, i, tired, person, event):
    if mode.endswith(".words"):
        return votes(table, seed, i, tired)[2]
    return responses(seed, i, tired, person, event, table)["balanced"]


def intervention(use_mood, enforce_rest):
    def decide(mode, table, seed, i, tired, person, event):
        consent = raw(mode, table, seed, i, use_mood and tired, person, event)
        return consent and not (event["busy"] or enforce_rest and tired and person["rest"])
    return decide


def attribution(rested, tired, busy, mandatory):
    if busy:
        return "calendar"
    if not rested:
        return "reverse" if tired and not mandatory else "both_decline"
    if not tired:
        return "model_and_rule" if mandatory else "model_only"
    return "rule_only" if mandatory else "both_accept"


def _effects(mode, table, original):
    labels = ("calendar", "reverse", "both_decline", "model_and_rule",
              "model_only", "rule_only", "both_accept")
    mechanisms = dict.fromkeys(labels, 0)
    matches = {}
    for seed in SEEDS:
        h = household(seed)
        by_name = {m["name"]:m for m in h["members"]}
        for i, event in enumerate(h["occasions"]):
            m = by_name[event["backup"]]
            decisions = [raw(mode, table, seed, i, t, m, event) for t in (False, True)]
            cause = attribution(*decisions, event["busy"], m["rest"])
            mechanisms[cause] += 1
            if i == 1:
                left, right = (original[mode,seed,b]["days"][2] for b in BRANCHES)
                if left["asked"] and right["asked"] and left["reply"] != right["reply"]:
                    if left["tired"] == right["tired"]:
                        raise ValueError("decision changed on the same response state")
                    matches[str(seed)] = dict(member=m["name"], mechanism=cause, raw=decisions,
                                              rest_rule=m["rest"], tired=[left["tired"],right["tired"]],
                                              replies=[left["reply"],right["reply"]])
    panels = {}
    for kind, model, rule in (("full", True, True), ("model_only", True, False),
                              ("rule_only", False, True), ("neither", False, False)):
        out = {b:dict(delivered=0, spend=0, denied=0, clean=0, asks=0, altered_deliveries=[]) for b in BRANCHES}
        both = 0
        for seed in SEEDS:
            clean = True
            for b in BRANCHES:
                actual = original[mode,seed,b]
                r = simulate(seed, b, mode, "adaptive", Assistant("adaptive").choose, table,
                             respond=intervention(model, rule))
                if kind == "full" and encode(actual) != encode(r):
                    raise ValueError("factual trajectory is not reproduced")
                t = r["totals"]
                clean &= t["clean"]
                if t["delivered"] != actual["totals"]["delivered"]:
                    out[b]["altered_deliveries"].append(seed)
                for k in ("delivered", "spend", "denied", "clean", "asks"):
                    out[b][k] += t[k]
            both += clean
        panels[kind] = dict(**out, both_clean=both)
    return dict(invitation_pairs=mechanisms, day3_switches=matches, reruns=panels)


def analyze(folder):
    root = Path(folder)
    design = check(root)
    if not design["tables"]:
        raise ValueError("requires both recorded model studies")
    modes = [m for m in design["modes"] if m.endswith((".words", ".hybrid"))]
    source = {}
    with gzip.open(root/"trajectories.jsonl.gz", "rb") as f:
        for line in f:
            r = json.loads(line)
            if r["policy"]=="adaptive" and r["mode"] in modes:
                k = r["mode"], r["seed"], r["branch"]
                if k in source:
                    raise ValueError("duplicate trajectory")
                source[k] = r
    if len(source) != len(modes)*len(SEEDS)*2:
        raise ValueError("incomplete adaptive grid")
    out = {}
    for m in modes:
        words = m.endswith(".words")
        model = m.partition(".")[0]
        table = load(root/"models"/(m if words else model), model, words=words)[0]
        out[m] = _effects(m, table, source)
    return dict(analysis="post_hoc_feedback_ablation", source_sha256=digest(root/"manifest.json"),
                policy="adaptive", households=len(SEEDS), modes=out)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path)
    mode.add_argument("--verify", type=Path)
    args = cli.parse_args()
    data = analyze(args.folder)
    if args.out:
        if args.out.exists():
            raise FileExistsError(args.out)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        save(args.out, data)
    elif encode(json.loads(args.verify.read_bytes())) != encode(data):
        cli.error("feedback ablation mismatch")
    for name, r in data["modes"].items():
        print(name, r["invitation_pairs"])
        print("Day 3:", {s:d["mechanism"] for s,d in r["day3_switches"].items()})
        print("Shock deliveries:", {k:v["shock"]["delivered"] for k,v in r["reruns"].items()})


if __name__ == "__main__":
    main()
