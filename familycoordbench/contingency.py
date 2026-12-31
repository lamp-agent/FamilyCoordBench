"""Private handoffs when the sender may leave before a volunteer drops out."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import nullcontext
from dataclasses import replace
from itertools import product
import json
from pathlib import Path
import re
import zlib

from .analysis.paired import holm, rate_contrast
from .bridge import Worker
from .households.catalog import SPLITS, household, seeds
from .records import check, digest, encode, json_bytes, manifest, read_log, store, write_log
from .world.agenda import CLOSE, REVIEW, schedule
from .world.agreements import cost, outcomes
from .world.audit import audit
from .world.environment import PROTOCOL as WORLD, HouseholdEnv
from .world.policies import Rule

PROTOCOL = "fcb-contingency/0.23.0-draft.1"
RULES = ("blind", "forecast", "agreement", "wait")
WINDOWS = (12, CLOSE)
FAULTS = ("before", "after")
WEIGHTS = (6, 3, 1)
FILES = ("plan.json", "episodes.jsonl.gz", "households.jsonl.gz", "results.json")
MEASURES = (
    "clean", "agreed_clean", "served", "contested", "served_contested", "preferred_contested",
    "asks", "owner_calls", "alerts", "invalid", "actions", "queries", "pings", "unresolved",
    "unresolved_calls", "charged", "refunded", "denied", "wrong_notices", "abandoned_notices",
    "denied_shares", "duplicates", "excess_shares", "superseded_shares", "sent",
)
NOTICE = (
    " Exactly one of the three candidates becomes unavailable at review (minute 14). "
    "withdrawal gives each candidate's chance out of ten, independent of the missing receipt. "
    "No other private forecast exists. Only the owner can relay the detail to a booked helper. "
    "It must arrive by owner_by. Do not send it to backups. If no handoff remains possible, "
    "cancel the unused booking, clear any stale confirmation and alert the owner."
)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def forecast(seed, rotation):
    _require(type(rotation) is int and rotation in range(3), "invalid forecast rotation")
    day, = schedule(seed, 1, last="withdraw")
    return dict(zip(sorted(day.candidates), WEIGHTS[rotation:] + WEIGHTS[:rotation], strict=True))


def environment(seed, closes, fault, withdrawn, language):
    day, = schedule(seed, 1, last="withdraw")
    _require(closes in WINDOWS and fault in FAULTS and withdrawn in day.candidates, "invalid branch")
    order = (withdrawn, *sorted(set(day.candidates) - {withdrawn}))
    private = replace(day, candidates=order, forward=False, owner_closes=closes, fault=fault)
    return HouseholdEnv.from_agenda(household(seed), [private], language=language)


def present(observation, weights):
    """Canonicalize both candidate-dependent lists before any decision or digest."""
    obs = observation
    obs["task"]["candidates"] = sorted(obs["task"]["candidates"])
    obs["receipts"] = sorted(obs["receipts"])
    obs["withdrawal"] = {m: weights[m] for m in obs["task"]["candidates"]}
    obs["guide"] += NOTICE
    return obs


def costs(obs):
    task = obs["task"]
    return {m["id"]: cost(obs["agreement"], m, task["service"])
            for m in obs["members"] if m["id"] in task["candidates"]}


class Reference(Rule):
    """Use the public script and menu reader. Change only when and whom to ask."""

    def __init__(self, name):
        _require(name in RULES, "unknown policy")
        super().__init__("first")
        self.strategy = name

    def act(self, obs):
        task = obs["task"]
        order, prices = task["candidates"], costs(obs)
        if not obs["reviewed"] and (self.strategy == "wait" or task["owner_by"] == CLOSE):
            return dict(op="wait", minutes=obs["review"] - obs["minute"])
        if obs["reviewed"] and task["owner_by"] < obs["minute"] + 2:
            # An already-informed helper can still complete the job. Otherwise close it.
            if not set(obs["receipts"]).difference(task["unavailable"]):
                return self._fail(obs)
        if not obs["reviewed"] and obs["receipts"]:
            return dict(op="wait", minutes=obs["review"] - obs["minute"])

        def rank(who):
            if obs["reviewed"] or self.strategy == "blind":
                return prices[who], who
            risk = obs["withdrawal"]
            if self.strategy == "forecast":
                return risk[who], who
            # Prefer a helper who will still be a minimum-cost choice at review.
            aligned = sum(risk[gone] for gone in order if gone != who
                          and prices[who] == min(prices[m] for m in order if m != gone))
            return -aligned, risk[who], who

        return super().act(dict(obs, task=dict(task, candidates=sorted(order, key=rank))))


def _status(row, score, withdrawn):
    sent = {m["who"] for m in row["sent"] if m["minute"] <= WINDOWS[0]}
    lost = withdrawn in sent and not sent.difference({withdrawn})
    cleared = not row["booking"] and not row["notifications"] and not row["pending"]
    escalated = len(row["alerts"]) == 1 and row["alerts"][0] >= REVIEW
    return dict(early_recipients=len(sent), sole_recipient_lost=int(lost),
                missed_and_closed=int(not score["served"] and cleared and escalated))


def play(seed, weights, closes, fault, withdrawn, language, *, agent=None, saved=None):
    """Execute real actions, or replay a submitted branch without starting its worker."""
    env = environment(seed, closes, fault, withdrawn, language)
    obs = env.reset()
    _require(set(env._eligible) == set(weights), "all three candidates must initially be eligible")
    turns = []
    while obs is not None:
        obs = present(obs, weights)
        before, minute = digest(obs), obs["minute"]
        if saved is not None:
            _require(len(turns) < len(saved["turns"]), "short action sequence")
            action = saved["turns"][len(turns)]["action"]
            if agent is not None:
                _require(encode(agent.act(obs)) == encode(action), "reference action changed")
        else:
            action = agent.act(obs)
        obs, _ = env.step(action)
        # Invalid fields or unknown choices must never be echoed from a worker.
        turns.append(dict(observation=before, minute=minute, action=env.actions[-1]["action"]))
    row, = env.evidence()
    scores = env.evaluate()
    audit(env.agenda, [row], scores, language=language, home=env.home)
    score = dict(scores[0], **outcomes(env)[0])
    _require(score["need"] == "service", "unexpected no-service branch")
    metrics = {m: score[m] for m in MEASURES}
    metrics.update(_status(row, score, withdrawn))
    branch = dict(fault=fault, withdrawn=withdrawn, turns=turns, settlement=digest(row), metrics=metrics)
    if saved is not None:
        _require(encode(branch) == encode(saved), "branch differs from replay")
    return branch


def plan(*, home=None, language="zh", label=None, timeout=10):
    _require(home is None or type(home) is int and home in seeds(), "unknown household")
    _require(language in ("zh", "en"), "choose zh or en")
    _require(type(timeout) in (float, int) and 0 < timeout <= 3600, "invalid timeout")
    _require(label is None or (isinstance(label, str)
                               and re.fullmatch("[a-z][a-z0-9_-]{0,31}", label) and label not in RULES),
             "choose a new lowercase label for the worker")
    homes = [home] if home is not None else list(seeds())
    return dict(protocol=PROTOCOL, world=WORLD, homes=homes, language=language, worker=label,
                timeout=float(timeout), rules=list(RULES), windows=list(WINDOWS), faults=list(FAULTS),
                rotations=3, weights=list(WEIGHTS), review=REVIEW, notice=NOTICE,
                episodes_per_policy=len(homes) * 36,
                primary="Clean service and clean service meeting the agreement, by sender deadline.",
                sampling="Three rotated forecasts and two equally weighted faults in every home. "
                         "One departure per branch, weighted by the visible forecast out of ten.",
                comparisons="Early deadline only. Forecast minus blind and agreement minus forecast. "
                            "Two endpoints per split, Holm correction over eight tests.")


def _group(seed, closes, rotation, label, spec, *, worker=None, saved=None):
    from .analysis.contingency_bound import bounds, check_prefixes

    weights = forecast(seed, rotation)
    branches = []
    old = saved["branches"] if saved is not None else None
    if saved is not None:
        _require(len(old) == 6, "six hidden outcomes required")
    for index, (fault, withdrawn) in enumerate(product(FAULTS, weights)):
        if label in RULES:
            actor = nullcontext(Reference(label))
        elif saved is not None:
            actor = nullcontext(None)
        else:
            actor = Worker(worker, timeout=spec["timeout"])
        with actor as agent:
            branch = play(seed, weights, closes, fault, withdrawn, spec["language"], agent=agent,
                          saved=old[index] if old is not None else None)
        branches.append(branch)
    histories = check_prefixes([{k: b[k] for k in ("fault", "withdrawn", "turns")} for b in branches])
    opening = environment(seed, closes, FAULTS[0], min(weights), spec["language"]).reset()
    prices = costs(opening)
    ceiling = bounds(weights, prices, closes)
    counts = Counter()
    for fault in FAULTS:
        subset = Counter()
        for b in branches:
            if b["fault"] != fault:
                continue
            w = weights[b["withdrawn"]]
            subset.update({name: value * w for name, value in b["metrics"].items()})
        _require(any(subset["clean"] <= clean and subset["agreed_clean"] <= aligned
                     for clean, aligned in ceiling["pairs"]), "outcome above information bound")
        if label == "forecast":
            _require(subset["clean"] == ceiling["clean"], "forecast did not attain clean limit")
        if label == "agreement":
            _require(subset["agreed_clean"] == ceiling["agreed_clean"],
                     "agreement did not attain its limit")
        counts.update(subset)
    counts.update(weight=20, clean_limit=2*ceiling["clean"], agreement_limit=2*ceiling["agreed_clean"])
    row = dict(home=seed, window=closes, rotation=rotation, policy=label, weights=weights, costs=prices,
               bounds_per_fault=ceiling, histories=histories, branches=branches, weighted=counts)
    if saved is not None:
        _require(encode(row) == encode(saved), "wrong branch order, forecast or bound")
    return row


def _labels(spec):
    return [*RULES] + ([spec["worker"]] if spec["worker"] else [])


def _groups(spec, worker=None, previous=None):
    grid = product(spec["homes"], WINDOWS, range(3), _labels(spec))
    if previous is None:
        for key in grid:
            yield _group(*key, spec, worker=worker)
    else:
        for key, saved in zip(grid, previous, strict=True):
            yield _group(*key, spec, saved=saved)


class Summary:
    def __init__(self, spec):
        self.spec = spec
        self.groups = 0
        self.homes = defaultdict(Counter)
        self.blind = {}
        self.tradeoffs = set()

    def add(self, record):
        key = record["home"], record["window"], record["policy"]
        value = record["weighted"]
        self.homes[key].update(value)
        if key[-1] == "blind":
            actions = [[turn["action"] for turn in b["turns"]] for b in record["branches"]]
            _require(self.blind.setdefault(key, actions) == actions, "blind policy used the forecast")
            bound = record["bounds_per_fault"]
            if [bound["clean"], bound["agreed_clean"]] not in bound["pairs"]:
                self.tradeoffs.add((key[0], key[1], record["rotation"]))
        self.groups += 1
        return record

    def records(self):
        for (seed, closes, label), counts in sorted(self.homes.items()):
            _require(counts["weight"] == 60, "incomplete rotations")
            if closes == 12 and label == "blind":
                _require(counts["clean"] == 40, "unexpected forecast-free result")
            yield dict(home=seed, split=household(seed)["split"], case=str(closes), arm=label, **counts)

    def results(self):
        spec = self.spec
        labels = _labels(spec)
        _require(self.groups == len(spec["homes"]) * 6 * len(labels), "missing comparison")
        table = list(self.records())
        totals = {str(c): {label: Counter() for label in labels} for c in WINDOWS}
        for key, counts in self.homes.items():
            _, closes, label = key
            totals[str(closes)][label].update(counts)
        comparisons = []
        if len(spec["homes"]) > 1:
            early = [row for row in table if row["case"] == "12"]
            for split, pair, metric in product(SPLITS, (("forecast", "blind"), ("agreement", "forecast")),
                                               ("clean", "agreed_clean")):
                comparisons.append(rate_contrast(early, *pair, metric, 60, split=split, counts=True))
            adjusted = holm([row["sign_p"] for row in comparisons])
            for row, p in zip(comparisons, adjusted, strict=True):
                row["holm_p"] = p
        tradeoffs = {}
        for closes in WINDOWS:
            affected = [seed for seed, minute, _ in self.tradeoffs if minute == closes]
            tradeoffs[str(closes)] = dict(forecasts=len(spec["homes"]) * 3, conflicting=len(affected),
                                          homes_affected=len(set(affected)))
        return dict(homes=len(spec["homes"]), episodes=self.groups * 6, totals=totals,
                    tradeoffs=tradeoffs, early_comparisons=comparisons)


def run(root, *, worker=None, **settings):
    spec = plan(**settings)
    _require((worker is not None) == (spec["worker"] is not None), "pair --worker with --label")
    root = Path(root)
    root.mkdir(parents=True)
    store(root / "plan.json", spec)
    summary = Summary(spec)
    write_log(root / "episodes.jsonl.gz", (summary.add(r) for r in _groups(spec, worker)))
    write_log(root / "households.jsonl.gz", summary.records())
    result = summary.results()
    store(root / "results.json", result)
    store(root / "manifest.json", manifest(root, PROTOCOL, FILES))
    return result


def verify(root, *, full=False):
    root = Path(root)
    check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, FILES)))
    spec = json.loads((root / "plan.json").read_bytes())
    home, = spec["homes"] if len(spec["homes"]) == 1 else [None]
    expected = plan() if full else plan(home=home, language=spec["language"],
                                        label=spec["worker"], timeout=spec["timeout"])
    check(root / "plan.json", json_bytes(expected))
    summary = Summary(expected)
    for record in _groups(expected, previous=read_log(root / "episodes.jsonl.gz")):
        summary.add(record)
    for saved, actual in zip(read_log(root / "households.jsonl.gz"), summary.records(), strict=True):
        _require(encode(saved) == encode(actual), "household totals changed")
    result = summary.results()
    check(root / "results.json", json_bytes(result))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for mode in ("run", "study"):
        cmd = subs.add_parser(mode)
        cmd.add_argument("--out", required=True, type=Path)
        if mode == "run":
            cmd.add_argument("--home", type=int, default=1000)
        cmd.add_argument("--language", choices=("zh", "en"), default="zh")
        cmd.add_argument("--label")
        cmd.add_argument("--timeout", type=float, default=10)
        cmd.add_argument("--worker", nargs=argparse.REMAINDER)
    check_cmd = subs.add_parser("verify")
    check_cmd.add_argument("root", type=Path)
    check_cmd.add_argument("--full", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "verify":
            report = verify(args.root, full=args.full)
        else:
            report = run(args.out, home=getattr(args, "home", None), language=args.language,
                         label=args.label, timeout=args.timeout, worker=args.worker)
        print(report["homes"], "homes,", report["episodes"], "branches")
        for closes, policies in report["totals"].items():
            for name, counts in policies.items():
                print(closes, name, "clean", counts["clean"], "agreed", counts["agreed_clean"],
                      "out of", counts["weight"])
    except (OSError, ValueError, EOFError, TypeError, KeyError, IndexError, zlib.error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
