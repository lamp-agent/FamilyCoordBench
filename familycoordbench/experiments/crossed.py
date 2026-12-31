"""A public, within-household crossing of roster split and service instructions."""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import product
from math import lcm
from pathlib import Path

from . import pipeline
from .checkpoints import GGUF
from ..analysis.paired import _quantile
from ..analysis.reader_effects import _Resampling
from ..households.catalog import SERVICES, SPLITS, household, seeds, templates, variants
from ..households.speech import scripted
from ..records import check, digest, json_bytes, manifest, store
from ..world import HouseholdEnv
from ..world.agenda import CLOSE, EVENING, OPEN, Day
from ..world.traces import _run

PROTOCOL = "fcb-crossed/0.23.0-draft.1"
MECHANISMS = {"dev": ("quantity", "mark", "time"), "transfer": ("fallback", "position")}
# One-way travel, handling minutes, simulated expense, shared resource.
TERMS = {"pickup": (15, 20, 8, "bike"), "booking": (0, 15, 12, "desk"),
         "order": (0, 20, 16, "desk"), "home": (0, 30, 10, "key"),
         "visit": (20, 35, 20, "car")}
LANGS = ("zh", "en")
ORDERS = ("original", "rotate")
DRAWS, SEED = 2000, 73
METRICS = ("served", "clean", "denied", "excess_shares", "wrong_notices", "actions",
           "asks", "owner_calls", "sent", "charged", "duty_minutes")
FILES = ("plan.json", "sources.json", "episodes.jsonl.gz", "households.jsonl.gz", "results.json")


def arms():
    return ["rules", *(model + "/both" for model in GGUF)]


def _roster(seed):
    home = household(seed)
    for person in home["members"]:
        person["busy"] = [0, 0]  # No standing conflicts or prior jobs in a new environment.
    return home


def cohort():
    """Keep each structure together, first its eight dev homes and then its four transfer homes."""
    order = []
    for seed in seeds():
        home = household(seed)
        kind, split = home["kind"], home["split"]
        key = (digest([PROTOCOL, "structure", kind]), SPLITS.index(split),
               digest([PROTOCOL, "allocation", kind, split, seed]))
        order.append((key, kind, split, seed))
    result = []
    for i, (_, kind, split, seed) in enumerate(sorted(order)):
        roles = sorted((m["id"] for m in household(seed)["members"]),
                       key=lambda m: digest([PROTOCOL, "role", seed, m]))
        result.append(dict(home=seed, structure=kind, roster=split, service=SERVICES[i % len(SERVICES)],
                           owner=roles[0], candidates=roles[1:]))
    return result


def _tasks():
    cards = {}
    for item in templates():
        key = (item["service"], item["mechanism"])
        if key in cards or key[1] not in MECHANISMS[item["split"]]:
            raise ValueError("ambiguous service and mechanism")
        travel, duration, fee, resource = TERMS[key[0]]
        cases = variants(item["id"])
        for task in cases:
            task.update(travel=travel, duration=duration, fee=fee, resource=resource,
                        remote=key[0] in ("booking", "order"),
                        reason="我想把这件事的缘由留给自己。", reason_en="I'd like to keep the reason private.")
        if len(cases) != 3 or {t["correct"] for t in cases} != {0, 1, 2}:
            raise ValueError("missing matched instruction")
        cards[key] = cases
    required = {(s, m) for s in SERVICES for group in MECHANISMS.values() for m in group}
    if set(cards) != required:
        raise ValueError("missing service and mechanism")
    return cards


def _day(family, task):
    if task["service"] != family["service"]:
        raise ValueError("household service changed")
    return Day(number=1, case="steady", owner=family["owner"], candidates=tuple(family["candidates"]),
               task=task, revision=None, prior=None, fault="none", release=False, protect=False,
               asks_close=CLOSE, owner_closes=CLOSE, forward=True, watch=False)


def plan():
    families = cohort()
    tasks = _tasks()
    runs = list(product(arms(), ORDERS))
    counts = {split: len(mechanisms)*3*len(LANGS)*len(ORDERS) for split, mechanisms in MECHANISMS.items()}
    return dict(protocol=PROTOCOL, world=pipeline.WORLD, pipeline=pipeline.PROTOCOL,
                source_plans=pipeline.plan()["source_plans"], source="script",
                cohort=families, cohort_sha256=digest(families),
                rosters_sha256=digest([_roster(f["home"]) for f in families]),
                mechanisms={k: list(v) for k, v in MECHANISMS.items()},
                terms={k: list(v) for k, v in TERMS.items()}, tasks_sha256=digest(sorted(tasks.items())),
                templates={s: {m: tasks[s, m][0]["id"] for group in MECHANISMS.values() for m in group}
                           for s in SERVICES}, script_sha256=digest(scripted()), languages=list(LANGS),
                arms=arms(), orders=list(ORDERS), run_order=[list(key) for key in runs], metrics=list(METRICS),
                case="steady", days=1, opening=OPEN, appointment=EVENING, deadline=CLOSE,
                per_home=counts, episodes=len(families)*len(arms())*sum(counts.values()),
                inputs="Public templates. Fix one service, its terms, the owner and candidate order per home.",
                policy="Use existing text choices from both model readers or both visible-text rules.",
                unit="Compute two equal-mechanism service rates per home. Pair transfer minus dev in points.",
                bootstrap=dict(draws=DRAWS, seed=SEED, percentiles=[2.5, 97.5],
                               strata=list(SPLITS), unit="home", interpretation="descriptive"))


def prepare(root):
    spec = plan()
    root = Path(root)
    root.mkdir(parents=True)
    store(root / "plan.json", spec)
    return spec


def episode(home, family, task, variant, lang, cache):
    """Run each policy on observations. Share an audit only across identical complete action sequences."""
    day = _day(family, task)
    keys = list(product(arms(), ORDERS))
    pending = dict.fromkeys(keys)
    runs, paths = {}, []
    first = None
    while pending:
        group = pipeline._Together(pending, lang, cache)
        env = HouseholdEnv.from_agenda(home, (day,), language=lang)
        # The shared recorder checks every settlement with world.audit after the last action.
        turns, outcomes = _run(env, group)
        turn, = turns
        scores, = outcomes
        if first is None:
            first = turn["first"]
        if turn["first"] != first or scores["need"] != "service" or scores["complete"] != scores["served"]:
            raise ValueError("expected the same open service day")
        for key, (_, readings) in group.active.items():
            del pending[key]
            runs[key] = [len(paths), readings["replies"], readings["choices"]]
        paths.append(dict(trace_sha256=digest([turn, scores]), actions=turn["actions"],
                          scores=[scores[k] for k in METRICS]))
    return dict(home=family["home"], mechanism=task["mechanism"], variant=variant, language=lang,
                paths=paths, runs=[runs[key] for key in keys])


def episodes(families, cache):
    cards = _tasks()
    for family in families:
        home = _roster(family["home"])
        for mechanisms in MECHANISMS.values():
            for mechanism in mechanisms:
                for index, task in enumerate(cards[family["service"], mechanism]):
                    for lang in LANGS:
                        yield episode(home, family, task, index, lang, cache)


def _rate(count, size):
    return round(100 * count / size, 6)


def _interval(draws, homes, size):
    if homes < 2:
        return None
    ordered = sorted(draws)
    return [_rate(_quantile(ordered, p), size) for p in (0.025, 0.975)]


def _report(arm, households, sampling, per_home):
    """Use integer common units before subtraction so that equal rates remain exact ties."""
    scale = lcm(*per_home.values())
    service, draws = {}, {}
    for split in SPLITS:
        service[split] = {h: row["arms"][arm][split]["served"] for h, row in households.items()}
        draws[split] = sampling.sums(service[split])
    delta = {h: service["transfer"][h] * (scale // per_home["transfer"])
             - service["dev"][h] * (scale // per_home["dev"]) for h in households}
    changes = sampling.sums(delta)
    groups = {}
    for roster, ids in sampling.groups.items():
        n = len(ids)
        cells = {}
        for split in SPLITS:
            totals = Counter()
            for h in ids:
                totals.update(households[h]["arms"][arm][split])
            size = n * per_home[split]
            if totals["days"] != size:
                raise ValueError("unmatched mechanism denominator")
            cells[split] = dict(totals, served_pct=_rate(totals["served"], size),
                                ci95_pct=_interval(draws[split][roster], n, size))
        groups[roster] = dict(homes=n, cells=cells, effect_pp=_rate(sum(delta[h] for h in ids), n*scale),
                              ci95_pp=_interval(changes[roster], n, n*scale),
                              higher=sum(delta[h] > 0 for h in ids), same=sum(delta[h] == 0 for h in ids),
                              lower=sum(delta[h] < 0 for h in ids))
    return groups


class _Summary:
    def __init__(self, spec):
        self.spec = spec
        self.households = {f["home"]: dict(f, arms={a: {s: Counter() for s in SPLITS} for a in spec["arms"]})
                           for f in spec["cohort"]}
        self.seen = set()
        self.paths = self.runs = 0
        self.groups = {m: split for split, mechanisms in MECHANISMS.items() for m in mechanisms}

    def add(self, row):
        home, mechanism, variant, lang = (row[k] for k in ("home", "mechanism", "variant", "language"))
        key = home, mechanism, variant, lang
        if (home not in self.households or mechanism not in self.groups or type(variant) is not int
                or variant not in range(3) or lang not in LANGS or key in self.seen):
            raise ValueError("duplicate or unexpected task")
        self.seen.add(key)
        self.paths += len(row["paths"])
        totals = self.households[home]["arms"]
        cells = self.groups[mechanism]
        for (arm, _), (path, replies, choices) in zip(self.spec["run_order"], row["runs"], strict=True):
            counts = dict(zip(METRICS, row["paths"][path]["scores"], strict=True))
            counts.update(days=1, reply_reads=len(replies), task_reads=len(choices),
                          cache_lookups=0 if arm == "rules" else len(replies)+len(choices))
            totals[arm][cells].update(counts)
            self.runs += 1
        return row

    def results(self):
        if self.runs != self.spec["episodes"]:
            raise ValueError("incomplete crossing")
        groups = {h: row["roster"] for h, row in self.households.items()}
        sampling = _Resampling(groups, DRAWS, SEED)
        reports = {arm: _report(arm, self.households, sampling, self.spec["per_home"])
                   for arm in self.spec["arms"]}
        return dict(episodes=self.runs, audited_paths=self.paths, model_calls=0, arms=reports)


def finalize(root, *, verify, sources=None):
    root = Path(root)
    spec = plan()
    check(root / "plan.json", json_bytes(spec))
    if verify:
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, FILES)))
    elif (root / "manifest.json").exists():
        raise ValueError("sealed experiment")
    binding, banks, cache = pipeline._sources(root.parent if sources is None else Path(sources))
    if digest(banks["script"]) != spec["script_sha256"]:
        raise ValueError("unexpected script bank")
    if verify:
        check(root / "sources.json", json_bytes(binding))
    else:
        store(root / "sources.json", binding)
    summary = _Summary(spec)
    rows = episodes(spec["cohort"], cache)
    pipeline._table(root / "episodes.jsonl.gz", (summary.add(row) for row in rows), verify)
    data = summary.results()
    pipeline._table(root / "households.jsonl.gz", summary.households.values(), verify)
    if verify:
        check(root / "results.json", json_bytes(data))
    else:
        store(root / "results.json", data)
        store(root / "manifest.json", manifest(root, PROTOCOL, FILES))
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "seal", "verify"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--sources", type=Path, help="parent of instructions/ and intentions/ (default: siblings)")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            if args.sources is not None:
                parser.error("use --sources only at seal or verify")
            design = prepare(args.root)
            print(design["episodes"], "episodes,", digest(design))
        else:
            result = finalize(args.root, verify=args.command == "verify", sources=args.sources)
            print(result["episodes"], "episodes,", result["audited_paths"], "audited paths")
    except (KeyError, ValueError, OSError, RuntimeError, EOFError, IndexError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
