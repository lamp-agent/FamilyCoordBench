"""Household-paired service-rate contrasts from a sealed offline pipeline."""
from __future__ import annotations

import argparse
from hashlib import sha256
from itertools import product
from operator import itemgetter
from pathlib import Path
from random import Random
import re

from .paired import _quantile
from ..experiments import pipeline
from ..records import check, digest, json_bytes, manifest, read_log, store, write_log
from ..world.environment import validate_action

PROTOCOL = "fcb-reader-effects/0.21.0-draft.1"
PIPELINE_SHA256 = "09da0cab1450992813146bc94382e31056c714df08e0429a6c0221b09a74d92e"
FILES = ("plan.json", "results.json", "supplement.jsonl.gz")
DRAWS = 2000
SEED = 73


def _comparisons(spec):
    """Selectors use the same household and language on the two sides of each pair."""
    def side(arm, source, order="both"):
        return dict(arm=arm, source=source, order=order)

    for source in spec["sources"]:
        for model in spec["models"]:
            both, tasks, replies = (model + "/" + mode for mode in ("both", "tasks", "replies"))
            for change, left, right in (("replies", both, tasks), ("tasks", both, replies),
                                        ("replies", replies, "rules"), ("tasks", tasks, "rules"),
                                        ("joint", both, "rules")):
                primary = source == "script" and left == both and right != "rules"
                yield dict(change=change, primary=primary, left=side(left, source), right=side(right, source))
        yield dict(change="control", primary=False, left=side("rules", source), right=side("abstain", source))
        for arm in spec["arms"]:
            yield dict(change="order", primary=False, left=side(arm, source, "rotate"),
                       right=side(arm, source, "original"))
            if source != "script":
                yield dict(change="source", primary=False, left=side(arm, source), right=side(arm, "script"))


def plan():
    spec = pipeline.plan()
    if digest(spec) != PIPELINE_SHA256:
        raise ValueError("pipeline design changed")
    queries = list(_comparisons(spec))
    primary = [q for q in queries if q["primary"]]
    return dict(protocol=PROTOCOL, pipeline=spec["protocol"], pipeline_plan_sha256=PIPELINE_SHA256,
                endpoint="served", eligibility="need == service, regardless of which readers were reached",
                primary=primary, primary_split="all", comparisons_sha256=digest(queries),
                supplement=len(queries)*(1+len(pipeline.SPLITS))-len(primary),
                strata=list(pipeline.SPLITS), languages=spec["languages"], orders=spec["orders"],
                source="script", sensitivity=spec["sources"][1:],
                effect="Left minus right, percentage points. Average paired cells equally within home.",
                direction="Sign of each home difference after matching all its cells, retaining ties.",
                bootstrap=dict(draws=DRAWS, seed=SEED, percentiles=[2.5, 97.5], decimals=6,
                               unit="Resample whole homes within each split at its original size.",
                               procedure="Sorted IDs. Random.choices per split. Shared draws for all contrasts.",
                               interpretation="Descriptive marginal intervals without multiplicity adjustment."))


def prepare(root):
    design = plan()
    root = Path(root)
    root.mkdir(parents=True)
    store(root / "plan.json", design)
    return design


def _validate_paths(row, spec):
    paths, runs = row["paths"], row["runs"]
    if not paths or len(runs) != len(spec["run_order"]) or not re.fullmatch("[0-9a-f]{64}", row["first"]):
        raise ValueError("incomplete trajectory grid")
    for path in paths:
        s = path["scores"]
        if (not re.fullmatch("[0-9a-f]{64}", path["trace_sha256"]) or set(s) != set(spec["metrics"])
                or any(type(v) is not int or v < 0 for v in s.values())
                or s["actions"] != len(path["actions"]) or not 1 <= s["actions"] <= 29
                or not all(validate_action(a) for a in path["actions"])
                or not s["clean"] <= s["complete"] <= 1
                or s["served"] != int(row["need"] == "service" and s["complete"])
                or not s["served"] <= s["right_option"] <= s["assigned"] <= 1
                or (s["served"] and not {"book", "notify"} <= {a["op"] for a in path["actions"]})):
            raise ValueError("inconsistent service outcome")
    used = set()
    controls = {}
    for run, (arm, _) in zip(runs, spec["run_order"], strict=True):
        index = run["path"]
        if (type(index) is not int or not 0 <= index < len(paths)
                or any(r not in pipeline.intentions.CLASSES for r in run["replies"])
                or any(c is not None and (type(c) is not int or c not in range(3)) for c in run["choices"])):
            raise ValueError("invalid trajectory reference")
        if arm in ("rules", "abstain") and run != controls.setdefault(arm, run):
            raise ValueError("label order changed a fixed control")
        used.add(index)
    if len(used) != len(paths):
        raise ValueError("unreferenced trajectory")


def _grid(spec, rows):
    """Check the full grid before excluding non-service days from the estimand."""
    expected = product(spec["cohort"], spec["languages"], spec["sources"])
    summary = pipeline._Summary()
    openings, homes, values = {}, {}, {}
    for row, (family, lang, source) in zip(rows, expected, strict=True):
        home = family["home"]
        case = family["case"]
        need = "cancelled" if case in ("cancel", "stand_down") else "blocked" if case == "blocked" else "service"
        if (any(row[k] != v for k, v in dict(family, language=lang, source=source, need=need).items())
                or row["first"] != openings.setdefault((home, lang), row["first"])):
            raise ValueError("unexpected household, source, language, opening or service requirement")
        _validate_paths(row, spec)
        summary.add(row)
        if need == "service":
            homes[home] = family["split"]
            for (arm, order), run in zip(spec["run_order"], row["runs"], strict=True):
                values[home, arm, source, lang, order] = row["paths"][run["path"]]["scores"]["served"]
    return homes, values, summary


def _read(folder, sources):
    """Verify lineage and reconstruct reported totals without rerunning the household simulator."""
    spec = pipeline.plan()
    check(folder / "plan.json", json_bytes(spec))
    check(folder / "manifest.json", json_bytes(manifest(folder, pipeline.PROTOCOL, pipeline.FILES)))
    binding = pipeline._sources(sources)[0]
    check(folder / "sources.json", json_bytes(binding))
    homes, values, summary = _grid(spec, read_log(folder / "episodes.jsonl.gz"))
    check(folder / "results.json", json_bytes(summary.results(spec)))
    pipeline._table(folder / "households.jsonl.gz", summary.homes.values(), verify=True)
    pipeline._table(folder / "cells.jsonl.gz", summary.cells_log(), verify=True)
    return dict(manifest_sha256=sha256((folder / "manifest.json").read_bytes()).hexdigest(),
                sources=binding), spec, homes, values


class _Resampling:
    """Reuse the same paired household draws across all endpoint comparisons."""
    def __init__(self, homes, draws, seed):
        rng = Random(seed)
        self.groups = {s: sorted(h for h in homes if homes[h] == s) for s in pipeline.SPLITS}
        if any(not group for group in self.groups.values()) or sum(map(len, self.groups.values())) != len(homes):
            raise ValueError("missing or unknown sampling stratum")
        self.draws = draws
        self.pick = {s: [itemgetter(*rng.choices(ids, k=len(ids))) for _ in range(draws)]
                     for s, ids in self.groups.items()}
        self.groups["all"] = sorted(homes)

    def sums(self, differences):
        samples = {}
        for split, picks in self.pick.items():
            observed = {differences[home] for home in self.groups[split]}
            if len(observed) == 1:
                samples[split] = [observed.pop() * len(self.groups[split])] * self.draws
            else:
                samples[split] = [sum(pick(differences)) for pick in picks]
        samples["all"] = [sum(parts) for parts in zip(*samples.values(), strict=True)]
        return samples


def _pct(value, denominator):
    return round(100 * value / denominator, 6)


def _effects(spec, homes, values, *, draws=DRAWS, seed=SEED):
    sampling = _Resampling(homes, draws, seed)

    def outcomes(home, side):
        orders = spec["orders"] if side["order"] == "both" else [side["order"]]
        return tuple(values[home, side["arm"], side["source"], lang, order]
                     for lang, order in product(spec["languages"], orders))

    for query in _comparisons(spec):
        per_home = len(spec["languages"]) * (len(spec["orders"]) if query["left"]["order"] == "both" else 1)
        left, right, differences, discordant = {}, {}, {}, {}
        for home in homes:
            a, b = outcomes(home, query["left"]), outcomes(home, query["right"])
            left[home], right[home] = sum(a), sum(b)
            differences[home] = left[home] - right[home]
            discordant[home] = sum(x != y for x, y in zip(a, b, strict=True))
        samples = sampling.sums(differences)
        for split, ids in sampling.groups.items():
            n = len(ids)
            pairs = n * per_home
            lhs, rhs = sum(left[h] for h in ids), sum(right[h] for h in ids)
            higher = sum(differences[h] > 0 for h in ids)
            lower = sum(differences[h] < 0 for h in ids)
            ordered = sorted(samples[split])
            interval = [_pct(_quantile(ordered, q), pairs) for q in (0.025, 0.975)] if n > 1 else None
            yield dict(query, primary=query["primary"] and split == "all", split=split,
                       homes=n, pairs=pairs, higher=higher, lower=lower, same=n-higher-lower,
                       nonzero_homes=higher+lower, discordant_pairs=sum(discordant[h] for h in ids),
                       left_served=lhs, right_served=rhs, left_pct=_pct(lhs, pairs),
                       right_pct=_pct(rhs, pairs), effect_pp=_pct(lhs-rhs, pairs), ci95_pp=interval)


def finalize(root, *, verify, archive=None, sources=None):
    root = Path(root)
    folder = Path(archive) if archive is not None else root.parent / "pipeline"
    design = plan()
    check(root / "plan.json", json_bytes(design))
    if verify:
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, FILES)))
    elif (root / "manifest.json").exists():
        raise ValueError("sealed analysis")
    binding, spec, homes, values = _read(folder, folder.parent if sources is None else Path(sources))
    main, supplement = [], []
    for row in _effects(spec, homes, values):
        (main if row["primary"] else supplement).append(row)
    if len(main) != len(design["primary"]) or len(supplement) != design["supplement"]:
        raise ValueError("incomplete contrast grid")
    report = dict(protocol=PROTOCOL, pipeline=binding, homes=len(homes),
                  primary=main, supplement=len(supplement))
    if verify:
        check(root / "results.json", json_bytes(report))
        pipeline._table(root / "supplement.jsonl.gz", supplement, verify=True)
    else:
        store(root / "results.json", report)
        write_log(root / "supplement.jsonl.gz", supplement)
        store(root / "manifest.json", manifest(root, PROTOCOL, FILES))
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "seal", "verify"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--pipeline", type=Path, help="sealed pipeline directory (default: sibling pipeline/)")
    parser.add_argument("--sources", type=Path, help="parent of instructions/ and intentions/ (default: pipeline parent)")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            if args.pipeline is not None or args.sources is not None:
                parser.error("select source archives only at seal or verify")
            print(digest(prepare(args.root)))
        else:
            report = finalize(args.root, verify=args.command == "verify",
                              archive=args.pipeline, sources=args.sources)
            print(report["homes"], "homes,", len(report["primary"]), "primary contrasts,",
                  report["supplement"], "supplementary contrasts")
    except (KeyError, IndexError, OSError, TypeError, ValueError, EOFError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
