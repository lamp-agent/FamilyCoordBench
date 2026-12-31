"""Frozen longitudinal, counterfactual and wording studies."""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path

from ..analysis.paired import rate_contrast, holm
from ..households.catalog import seeds
from ..records import (check, create, digest, encode, json_bytes, manifest,
                       read_log, store, write_log)
from .agenda import CASES, HORIZONS
from .agreements import outcomes
from .environment import PROTOCOL
from .policies import Rule
from .traces import record, replay


# Every day receives a zero or one for each end state. Contacts, charges and
# attempted violations are counts. Comparisons below are registered with the grid.
STUDIES = {
    "horizon": {
        "arms": ["cautious", "agreement", "immediate", "reactive", "first", "no_clarify",
                 "no_repair", "insistent", "insistent_static", "always_relay", "guess", "silent"],
        "tests": [
            ["agreement", "cautious", "agreed_clean"],
            ["cautious", "first", "priority_gap"],
            ["cautious", "immediate", "superseded_shares"],
            ["cautious", "no_clarify", "served"],
            ["cautious", "guess", "clean"],
            ["insistent", "insistent_static", "complete"],
        ],
        "question": "How do prior actions alter the following weeks of service and workload?",
    },
    "matched": {
        "arms": ["cautious", "immediate", "reactive", "no_repair", "always_relay"],
        "tests": [
            ["cautious", "reactive", "complete"],
            ["cautious", "reactive", "unused_asks"],
            ["cautious", "no_repair", "complete"],
            ["cautious", "always_relay", "owner_calls"],
            ["cautious", "immediate", "superseded_shares"],
        ],
        "question": "What changes when only the morning intervention changes?",
    },
    "history": {
        "arms": ["cautious", "forgetful"],
        "tests": [
            ["cautious", "forgetful", "owner_calls"],
            ["cautious", "forgetful", "clean"],
        ],
        "question": "Can the assistant act on a single historical grant without an avoidable call?",
    },
    "language": {
        "arms": [b+"_"+r for b in ("script", "qwen05", "qwen3b") for r in ("strict", "loose")],
        "tests": [
            [s+"_strict", s+"_loose", metric]
            for s in ("script", "qwen05", "qwen3b") for metric in ("complete", "denied")
        ],
        "question": "How does wording change a fixed scheduler with two text readers?",
    },
}
FILES = ("plan.json", "episodes.jsonl.gz", "results.json", "comparisons.json",
         "members.jsonl.gz", "household-means.jsonl.gz")
PRIMARY = ("complete", "clean", "agreed_clean", "served", "denied", "owner_calls", "asks",
           "priority_gap", "superseded_shares", "unused_asks", "excess_shares", "denied_shares",
           "unresolved_calls", "wrong_notices", "abandoned_notices")
EXCLUDE = {"who", "case", "day", "need", "agreement"}


def design(study):
    if study not in STUDIES:
        raise ValueError("unknown study")
    for seed in seeds():
        if study == "horizon":
            cases = [(90, None, "zh")]
        elif study == "matched":
            cases = [(1, c, "zh") for c in CASES]
        elif study == "history":
            cases = [(days, grant, "zh") for days, grant in
                     product((7, 30, 90), ("history_yes", "history_no"))]
        else:
            cases = [(7, None, lang) for lang in ("zh", "en")]
        for days, final, language in cases:
            for arm in STUDIES[study]["arms"]:
                yield dict(home=seed, days=days, last=final, language=language, arm=arm)


def voices(study, folder=None):
    if study != "language":
        return {}
    from ..experiments.voices import finalize, read, SPEAKERS
    path = Path(folder) if folder else Path(__file__).resolve().parents[2] / "results" / "member-voices"
    finalize(path, verify=True)
    return {s: read(path, s)[0] for s in SPEAKERS}


def agent_for(spec, banks):
    arm = spec["arm"]
    if arm.endswith(("_strict", "_loose")):
        from ..experiments.interpretation import cautious, permissive
        writer, reader = arm.split("_")
        return Rule(interpret=cautious if reader == "strict" else permissive), banks.get(writer), True
    if arm == "insistent_static":
        return Rule("insistent"), None, False
    return Rule(arm), None, True


def plan(study, banks):
    grid = list(design(study))
    return dict(protocol=PROTOCOL, study=study, **STUDIES[study], homes=len(seeds()),
                episodes=len(grid), household_days=sum(s["days"] for s in grid),
                grid_sha256=digest(grid), voices_sha256=digest(banks),
                sampling="All public dev and transfer households. Each split analyzed separately.",
                analysis="Paired household means. Days are nested within a case. "
                         "The history study uses the final day only. Holm within study and split.",
                bootstrap=dict(draws=2000, seed=73, percentiles=[2.5, 97.5]))


def _total(rows):
    total = Counter()
    for row in rows:
        total.update({k:v for k,v in row.items() if k not in EXCLUDE})
        total["days"] += 1
        total["need_"+row["need"]] += 1
    return total


def _burden(spec, env):
    loads = {m: dict(contacts=0, booked_minutes=0, accepted_minutes=0, bookings=0)
             for m in env.residents}
    for d in env._ledger:
        for person, count in d["contact_load"].items():
            loads[person]["contacts"] += count
        if d["booking"]:
            b = d["booking"]
            member = loads[b["who"]]
            member["bookings"] += 1
            member["booked_minutes"] += b["end"]-b["start"]
            if b["who"] in d["approved"]:
                member["accepted_minutes"] += b["end"]-b["start"]
    return dict(spec=spec, members=loads)


def _day_rows(env):
    return [dict(a, **b) for a, b in zip(env.outcomes, outcomes(env), strict=True)]


def _r(value):
    # Preserve tiny but nonzero tail probabilities, including all-win splits.
    if isinstance(value, float):
        return float(format(value, ".12g"))
    if isinstance(value, dict):
        return {k:_r(v) for k,v in value.items()}
    if isinstance(value, list):
        return [_r(v) for v in value]
    return value


class Summary:
    def __init__(self, study):
        self.study = study
        self.totals = defaultdict(Counter)
        self.rows, self.members = [], []
        self.history = {}

    def add(self, spec, data, env):
        study = self.study
        seed, arm = spec["home"], spec["arm"]
        split = env.home["split"]
        days = _day_rows(env)
        # Score the notice's target day, not 89 copies of a shared prefix.
        if study == "history":
            key = seed, arm, spec["days"]
            # All day-one decisions must match, and every later observation
            # and prior outcome up to the final morning must be identical.
            turns = data["turns"]
            identical = digest([turns[0]["actions"], turns[0]["settled"], turns[1:-1], turns[-1]["first"]])
            if spec["last"] == "history_yes":
                self.history[key] = identical
            elif self.history.pop(key) != identical:
                raise ValueError("prior experience differs beyond the historical permission")
            days = days[-1:]
        totals = _total(days)
        prefix = f"{split}/{arm}"
        self.totals[prefix].update(totals)
        self.totals[prefix]["episodes"] += 1
        if study == "history":
            self.totals[f"{prefix}/{spec['days']}/{spec['last']}"].update(totals)
        if study == "language":
            self.totals[f"{prefix}/{spec['language']}"].update(totals)
        if study == "horizon":
            for n in HORIZONS:
                self.totals[f"{prefix}/first-{n}"].update(_total(days[:n]))
        if study in ("matched", "horizon"):
            for day in days:
                self.totals[f"{prefix}/case-{day['case']}"].update(_total([day]))
        if study == "horizon":
            for day in days:
                self.totals[f"{prefix}/agreement-{day['agreement']}"].update(_total([day]))
        case = f"{spec['days']}-{spec['last']}-{spec['language']}"
        means = {k:totals[k]/len(days) for k in PRIMARY}
        self.rows.append(dict(home=seed, split=split, arm=arm, case=case, **means))
        self.members.append(_burden(spec, env))

    def results(self):
        if self.history:
            raise ValueError("missing historical counterpart")
        return {key:dict(counter) for key,counter in sorted(self.totals.items())}

    def comparisons(self):
        tests = STUDIES[self.study]["tests"]
        out = {}
        for split in ("dev", "transfer"):
            days = {"horizon": 90, "language": 7}.get(self.study, 1)
            rows = [rate_contrast(self.rows, a, b, metric, days, split=split)
                    for a,b,metric in tests]
            adjusted = holm([r["sign_p"] for r in rows])
            out[split] = [dict(row, holm_p=p) for row, p in zip(rows, adjusted, strict=True)]
        return _r(out)


def _generate(study, banks, summary):
    for index, spec in enumerate(design(study), 1):
        agent, bank, feedback = agent_for(spec, banks)
        data, env = record(spec["home"], spec["days"], agent, last=spec["last"],
                           language=spec["language"], bank=bank, feedback=feedback)
        summary.add(spec, data, env)
        if index % 100 == 0:
            print(study, "episode", index, flush=True)
        yield dict(arm=spec["arm"], record=data)


def _verify(study, banks, summary, source):
    for spec, log in zip(design(study), source, strict=True):
        agent, bank, feedback = agent_for(spec, banks)
        data = log["record"]
        if (set(log) != {"arm", "record"} or log["arm"] != spec["arm"] or
                any(data[k] != spec[k] for k in ("home", "days", "last", "language"))
                or data["feedback"] is not feedback):
            raise ValueError("wrong study case or policy")
        env = replay(data, agent=agent, bank=bank)
        summary.add(spec, data, env)


def process(root, *, study=None, verify=False, voice_root=None):
    root = Path(root)
    if verify:
        requested = study
        study = json.loads((root/"plan.json").read_bytes())["study"]
        if study not in STUDIES or (requested and study != requested):
            raise ValueError("wrong study")
        check(root/"manifest.json", json_bytes(manifest(root, PROTOCOL, FILES)))
        emit = check
    else:
        if study not in STUDIES:
            raise ValueError("expected a study")
        root.mkdir(parents=True)
        emit = create
    banks = voices(study, voice_root)
    meta = plan(study, banks)
    emit(root/"plan.json", json_bytes(meta))
    experiment = Summary(study)
    log = root/"episodes.jsonl.gz"
    people = root/"members.jsonl.gz"
    means = root/"household-means.jsonl.gz"
    if verify:
        _verify(study, banks, experiment, read_log(log))
        for actual, expected in zip(read_log(people), experiment.members, strict=True):
            if encode(actual) != encode(expected):
                raise ValueError("workload record differs from replay")
        for actual, expected in zip(read_log(means), experiment.rows, strict=True):
            if encode(actual) != encode(expected):
                raise ValueError("household means differ from replay")
    else:
        write_log(log, _generate(study, banks, experiment))
        write_log(people, experiment.members)
        write_log(means, experiment.rows)
    emit(root/"results.json", json_bytes(experiment.results()))
    emit(root/"comparisons.json", json_bytes(experiment.comparisons()))
    if not verify:
        store(root/"manifest.json", manifest(root, PROTOCOL, FILES))
    return meta
