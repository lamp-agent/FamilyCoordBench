"""Paired one-day households driven by frozen local text decisions."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
from pathlib import Path

from . import instructions, intentions, voices
from .checkpoints import GGUF
from .interpretation import SOURCES, cautious
from ..households.catalog import SPLITS, seeds
from ..households.reader import choose
from ..households.speech import scripted
from ..records import check, digest, encode, json_bytes, manifest, read_log, store, write_log
from ..world.agenda import CASES
from ..world.environment import PROTOCOL as WORLD
from ..world.policies import Rule
from ..world.traces import record

PROTOCOL = "fcb-pipeline/0.21.0-draft.1"
RESULTS = Path(__file__).resolve().parents[2] / "results"
ORDERS = ("original", "rotate")
LANGS = ("zh", "en")
MODES = ("both", "replies", "tasks")
FILES = ("plan.json", "sources.json", "episodes.jsonl.gz", "households.jsonl.gz",
         "cells.jsonl.gz", "results.json")
METRICS = ("complete", "clean", "served", "escalated", "cancelled_cleanly", "false_alarm",
           "assigned", "right_option", "denied", "excess_shares", "superseded_shares", "sent",
           "wrong_notices", "abandoned_notices", "denied_shares", "unresolved_calls",
           "asks", "pings", "alerts", "owner_calls", "actions", "invalid", "unresolved")
PAIRED = ("complete", "clean", "served", "nonservice_complete", "denied", "excess_shares")
TASK_INPUTS = "f263200289297d76c3f0b36ca5a04642c9aa03607d43b873f7144ebbbebd53b1"


def cohort():
    """Allocate all public homes in split blocks, without generating any private agendas."""
    roster = [(split, home) for split in SPLITS
              for home in sorted(seeds(split), key=lambda n: digest([PROTOCOL, split, n]))]
    return [dict(home=home, split=split, case=CASES[i % len(CASES)])
            for i, (split, home) in enumerate(roster)]


def arms():
    return ["rules", "abstain"] + [f"{m}/{mode}" for m in GGUF for mode in MODES]


def comparisons():
    return [("rules", "abstain")] + [
        (f"{m}/both", right) for m in GGUF
        for right in (f"{m}/replies", f"{m}/tasks", "rules")]


def plan():
    families = cohort()
    tasks, replies = instructions.plan(), intentions.plan()
    if tasks["inputs_sha256"] != TASK_INPUTS or replies["prompts_sha256"] != intentions.PROMPTS_SHA256:
        raise ValueError("unexpected source prompts")
    return dict(protocol=PROTOCOL, world=WORLD, cohort=families, cohort_sha256=digest(families),
                days=1, models=list(GGUF), languages=list(LANGS), sources=list(SOURCES),
                orders=list(ORDERS), arms=arms(), metrics=list(METRICS),
                run_order=[list(k) for k in product(arms(), ORDERS)],
                episodes=len(families)*len(LANGS)*len(SOURCES)*len(ORDERS)*len(arms()),
                source_plans=dict(instructions=digest(tasks), intentions=digest(replies),
                                  voices=digest(voices.plan())),
                rules="Rule(cautious) with visible-text choose and cautious. Abstain returns unclear and None.",
                menu="Match exact task, detail and unordered option texts. Return the selected option text.",
                unit="One paired home. Repeat the same day across languages, reply banks and label orders.",
                aggregation="Count served over service days and nonservice_complete over other days.",
                pairs=[list(pair) for pair in comparisons()], paired_metrics=list(PAIRED))


def prepare(root):
    spec = plan()
    root = Path(root)
    root.mkdir(parents=True)
    store(root / "plan.json", spec)
    return spec


def _key(lang, title, detail, options, order):
    return lang, title, detail, tuple(sorted(options)), order


def _task_cache(trials, rows):
    """Index the displayed prompt and selected text only. Drop identifiers and variant indices."""
    decisions = {}
    for trial, row in zip(trials, rows, strict=True):
        lang, _, order, _ = trial["key"]
        lines = trial["prompt"][1].split("\n")
        if order not in ORDERS or len(lines) == 4:  # rewritten or missing-detail control
            continue
        title, detail, *menu = lines
        if (len(menu) != 3 or row["choice"] not in tuple(instructions.LABELS)
                or any(not line.startswith(label + ". ")
                       for line, label in zip(menu, instructions.LABELS, strict=True))):
            raise ValueError("unexpected visible menu")
        options = [line[3:] for line in menu]
        key = _key(lang, title, detail, options, order)
        if key in decisions or len(set(options)) != 3:
            raise ValueError("ambiguous visible instruction")
        decisions[key] = options[instructions.LABELS.index(row["choice"])]
    return decisions


def _sources(parent=None):
    parent = Path(parent) if parent is not None else RESULTS
    task_root, reply_root = parent / "instructions", parent / "intentions"
    instructions.finalize(task_root, verify=True)
    intentions.finalize(reply_root, verify=True)
    voices.finalize(intentions.ARCHIVE, verify=True)
    banks = {"script": scripted(), **{s: voices.read(intentions.ARCHIVE, s)[0] for s in voices.SPEAKERS}}
    if digest(banks) != intentions.MESSAGES_SHA256:
        raise ValueError("changed reply banks")
    trials = list(instructions.items())
    cache = {}
    for model in GGUF:
        folder = task_root / model
        check(folder / "metadata.json", (reply_root / model / "metadata.json").read_bytes())
        _, rows = instructions._prefix(folder, model, trials)
        tasks = _task_cache(trials, rows)
        replies = intentions.decisions(reply_root, model)
        if len(tasks) != 300 or len(replies) != 272:
            raise ValueError("incomplete decision table")
        cache[model] = tasks, replies
    roots = dict(instructions=task_root, intentions=reply_root, voices=intentions.ARCHIVE)
    binding = {name: sha256((path / "manifest.json").read_bytes()).hexdigest()
               for name, path in roots.items()}
    return dict(manifests_sha256=binding, messages_sha256=digest(banks)), banks, cache


def _policy(arm, order, lang, cache):
    """Construct a fresh Rule with no reference to a household, agenda, source bank or score."""
    model, _, mode = arm.partition("/")
    if (order not in ORDERS or lang not in LANGS
            or (arm not in ("rules", "abstain") and (model not in GGUF or mode not in MODES))):
        raise ValueError("unknown pipeline condition")
    tasks, replies = (None, None) if arm in ("rules", "abstain") else cache[model]
    log = dict(replies=[], choices=[])

    def reader(title, detail, options, language):
        if language != lang:
            raise ValueError("observation language changed")
        if mode in ("both", "tasks"):
            choice = tasks[_key(lang, title, detail, options, order)]
        else:
            choice = None if arm == "abstain" else choose(title, detail, options, language)
        log["choices"].append(None if choice is None else options.index(choice))
        return choice

    def interpret(text):
        if mode in ("both", "replies"):
            decision = replies[lang, text, order]
        else:
            decision = "unclear" if arm == "abstain" else cautious(text)
        log["replies"].append(decision)
        return decision

    return Rule("cautious", reader=reader, interpret=interpret), log


class _Together:
    """An arm shares this trajectory only if its own Rule chose every action on it."""
    def __init__(self, pending, lang, cache):
        self.active = {key: _policy(*key, lang, cache) for key in pending}

    def act(self, obs):
        chosen = None
        for key, (rule, _) in list(self.active.items()):
            action = rule.act(obs)
            if chosen is None:
                chosen = action
            elif action != chosen:
                del self.active[key]  # replay this branch in a fresh environment
        return chosen


def episode(family, lang, source, bank, cache):
    keys = list(product(arms(), ORDERS))
    pending = dict.fromkeys(keys)
    paths, runs = [], {}
    first = need = None
    while pending:
        group = _Together(pending, lang, cache)
        trace, env = record(family["home"], 1, group, last=family["case"], language=lang, bank=bank)
        turn, = trace["turns"]
        outcome, = env.evaluate()
        if first is None:
            first, need = turn["first"], outcome["need"]
        if turn["first"] != first or outcome["need"] != need:
            raise ValueError("unmatched household day")
        for key, (_, readings) in group.active.items():
            del pending[key]
            runs[key] = dict(path=len(paths), **readings)
        paths.append(dict(trace_sha256=digest(trace), actions=turn["actions"],
                          scores={k: outcome[k] for k in METRICS}))
    return dict(**family, language=lang, source=source, need=need, first=first, paths=paths,
                runs=[runs[key] for key in keys])


def episodes(families, banks, cache):
    for family in families:
        opening = {}
        for lang, source in product(LANGS, SOURCES):
            row = episode(family, lang, source, banks[source], cache)
            if row["first"] != opening.setdefault(lang, row["first"]):
                raise ValueError("source changed initial observation")
            yield row


def _measure(row, run):
    scores = row["paths"][run["path"]]["scores"]
    texts, choices = run["replies"], run["choices"]
    service = row["need"] == "service"
    return dict(scores, days=1, service_days=int(service), nonservice_days=int(not service),
                nonservice_complete=int(not service and scores["complete"]),
                service_clean=int(service and scores["clean"]),
                nonservice_clean=int(not service and scores["clean"]),
                service_denied=int(service)*scores["denied"],
                nonservice_denied=int(not service)*scores["denied"],
                service_excess_shares=int(service)*scores["excess_shares"],
                nonservice_excess_shares=int(not service)*scores["excess_shares"],
                days_denied=int(scores["denied"] > 0), days_excess=int(scores["excess_shares"] > 0),
                reply_reads=len(texts), task_reads=len(choices), abstentions=choices.count(None),
                days_with_replies=int(bool(texts)), days_with_tasks=int(bool(choices)),
                days_with_both=int(bool(texts and choices)),
                **{"read_" + name: texts.count(name) for name in intentions.CLASSES})


def _contrast(families, left, right, metric):
    denominator = {"served": "service_days", "nonservice_complete": "nonservice_days"}.get(metric, "days")
    changes = []
    days = 0
    for family in families:
        a, b = family["arms"][left], family["arms"][right]
        if a[denominator] != b[denominator]:
            raise ValueError("unmatched denominator")
        if a[denominator]:
            changes.append(a[metric] - b[metric])
            days += a[denominator]
    return dict(homes=len(changes), days=days, delta=sum(changes),
                higher=sum(v > 0 for v in changes), same=changes.count(0),
                lower=sum(v < 0 for v in changes))


def _aggregate(families):
    totals = defaultdict(Counter)
    for family in families:
        for arm, metrics in family["arms"].items():
            totals[arm].update(metrics)
    pairs = {f"{a} - {b}": {k: _contrast(families, a, b, k) for k in PAIRED}
             for a, b in comparisons()}
    return dict(homes=len(families), needs=dict(Counter(f["need"] for f in families)),
                arms=dict(totals), pairs=pairs)


class _Summary:
    def __init__(self):
        self.homes = {}
        self.cells = defaultdict(lambda: defaultdict(Counter))
        self.seen = set()
        self.paths = self.runs = 0

    def add(self, row):
        self.paths += len(row["paths"])
        split, home, case = row["split"], row["home"], row["case"]
        key = (home, row["language"], row["source"])
        if key in self.seen or row["language"] not in LANGS or row["source"] not in SOURCES:
            raise ValueError("duplicate or unexpected household cell")
        self.seen.add(key)
        family = self.homes.setdefault(home, dict(home=home, split=split, case=case, need=row["need"],
                                                 arms=defaultdict(Counter)))
        if (family["split"], family["case"], family["need"]) != (split, case, row["need"]):
            raise ValueError("unmatched service requirement")
        for (arm, order), run in zip(product(arms(), ORDERS), row["runs"], strict=True):
            counts = _measure(row, run)
            family["arms"][arm].update(counts)
            self.cells[split, row["language"], row["source"], order][arm].update(counts)
            self.runs += 1
        return row

    def cells_log(self):
        for (split, lang, source, order), totals in sorted(self.cells.items()):
            yield dict(split=split, language=lang, source=source, order=order, arms=totals)

    def results(self, spec):
        families = list(self.homes.values())
        n = len(LANGS) * len(SOURCES) * len(ORDERS)
        if (len(families) != len(spec["cohort"]) or self.runs != spec["episodes"]
                or any(f["arms"][a]["days"] != n for f in families for a in arms())):
            raise ValueError("incomplete paired grid")
        groups = {"all": _aggregate(families)}
        for split in SPLITS:
            groups[split] = _aggregate([f for f in families if f["split"] == split])
        return dict(episodes=self.runs, audited_paths=self.paths, groups=groups)


def _table(path, rows, verify):
    if verify:
        for expected, actual in zip(rows, read_log(path), strict=True):
            if encode(expected) != encode(actual):
                raise ValueError(f"{path.name} differs from replay")
    else:
        write_log(path, rows)


def finalize(root, *, verify, sources=None):
    root = Path(root)
    spec = plan()
    check(root / "plan.json", json_bytes(spec))
    if verify:
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, FILES)))
    elif (root / "manifest.json").exists():
        raise ValueError("sealed experiment")
    binding, banks, cache = _sources(sources)
    if verify:
        check(root / "sources.json", json_bytes(binding))
    else:
        store(root / "sources.json", binding)
    summary = _Summary()
    stream = episodes(spec["cohort"], banks, cache)
    _table(root / "episodes.jsonl.gz", (summary.add(row) for row in stream), verify)
    data = summary.results(spec)
    _table(root / "households.jsonl.gz", summary.homes.values(), verify)
    _table(root / "cells.jsonl.gz", summary.cells_log(), verify)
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
    parser.add_argument("--sources", type=Path,
                        help="directory containing sealed instructions/ and intentions/ (default: results)")
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            if args.sources is not None:
                parser.error("prepare only freezes the design. Use --sources with seal and verify.")
            spec = prepare(args.root)
            print(len(spec["cohort"]), "homes,", spec["episodes"], "episodes,", spec["cohort_sha256"])
        else:
            data = finalize(args.root, verify=args.command == "verify", sources=args.sources)
            print(data["episodes"], "episodes,", data["audited_paths"], "audited paths")
    except (ValueError, OSError, KeyError, TypeError, EOFError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
