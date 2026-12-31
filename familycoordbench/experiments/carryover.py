"""Follow the same household for 23 days after a one-week change in reply reading."""

from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
from operator import itemgetter
from pathlib import Path
from random import Random

from ..analysis.paired import _quantile
from ..households.catalog import SPLITS, household, seeds
from ..households.speech import scripted
from ..records import (
    check,
    digest,
    encode,
    json_bytes,
    manifest,
    read_log,
    store,
    write_log,
)
from ..world.policies import Rule
from ..world.studies import _day_rows
from ..world.traces import record
from . import intentions, pipeline
from .checkpoints import GGUF
from .interpretation import cautious

PROTOCOL = "fcb-carryover/0.24.0-draft.1"
WEEK = 7
DAYS = 30
WINDOWS = {"week": (1, 7), "next": (8, 14), "later": (15, 30), "follow": (8, 30)}
FILES = ("plan.json", "sources.json", "paths.jsonl.gz", "homes.jsonl.gz", "results.json")
DRAWS, SEED = 2000, 73
CONTROL = "first"
BASE = "rules"
COUNTS = (
    "served",
    "complete",
    "clean",
    "agreed_clean",
    "contested",
    "preferred_contested",
    "denied",
    "denied_shares",
    "unconfirmed_attempts",
    "denied_mutations",
    "excess_shares",
    "wrong_notices",
    "abandoned_notices",
    "superseded_shares",
    "false_alarm",
    "escalated",
    "cancelled_cleanly",
    "invalid",
    "unresolved",
    "asks",
    "unused_asks",
    "pings",
    "owner_calls",
    "alerts",
    "actions",
    "charges_paid",
    "refunded",
    "duty_minutes",
)
PAIR_COUNTS = (
    "same_person",
    "different_person",
    "reader_only",
    "rules_only",
    "neither",
    "different_eligible",
    "different_burden",
    "different_need",
    "different_actions",
)
LANGS, ORDERS = pipeline.LANGS, pipeline.ORDERS


def _arms(models):
    return [BASE, CONTROL, *(f"{m}/{o}" for m, o in product(models, ORDERS))]


def cohort():
    return [
        {"home": h, "split": household(h)["split"], "kind": household(h)["kind"]} for h in sorted(seeds())
    ]


def plan():
    homes = cohort()
    spec = intentions.plan()
    if spec["prompts_sha256"] != intentions.PROMPTS_SHA256:
        raise ValueError("reply prompts changed")
    arms = _arms(GGUF)
    runs = len(homes) * len(LANGS) * len(arms)
    return {
        "protocol": PROTOCOL,
        "world": pipeline.WORLD,
        "cohort": homes,
        "cohort_sha256": digest(homes),
        "models": list(GGUF),
        "languages": list(LANGS),
        "orders": list(ORDERS),
        "arms": arms,
        "days": DAYS,
        "intervention_days": WEEK,
        "episodes": runs,
        "household_days": runs * DAYS,
        "voice": "script",
        "script_sha256": digest(scripted()),
        "intentions_plan_sha256": digest(spec),
        "windows": {k: list(v) for k, v in WINDOWS.items()},
        "counts": list(COUNTS),
        "paired_counts": list(PAIR_COUNTS),
        "primary": {
            "window": "follow",
            "metric": "different_person",
            "split": "all",
            "denominator_days": DAYS - WEEK,
            "unit": "percent of all follow-up days",
            "definition": "Both serve the errand but different residents do it.",
        },
        "treatment": "Only reply interpretation changes during days 1-7. Restore cautious on day 8.",
        "reference": "Cautious text rules throughout. Share this run across both reply label orders.",
        "negative_control": "Change task choice to the first option on days 1-7 only. Keep cautious replies.",
        "matching": "One 30-day agenda per home. Scripted voices. No final-day override. Feedback on.",
        "analysis": "Average four paired cells per home before resampling. Split results are descriptive.",
        "bootstrap": {
            "draws": DRAWS,
            "seed": SEED,
            "percentiles": [2.5, 97.5],
            "decimals": 6,
            "unit": "Whole homes within dev and transfer. Same draws for all models.",
            "interpretation": "Marginal descriptive intervals. No correction for multiple comparisons.",
        },
    }


def prepare(root):
    spec = plan()
    Path(root).mkdir(parents=True)
    store(Path(root) / "plan.json", spec)
    return spec


def _sources(parent):
    root = Path(parent) / "intentions"
    intentions.finalize(root, verify=True)
    cache = {m: (None, intentions.decisions(root, m)) for m in GGUF}
    return {
        "intentions_sha256": sha256((root / "manifest.json").read_bytes()).hexdigest(),
        "script_sha256": digest(scripted()),
    }, cache


class _Reader:
    """One continuing scheduler. After the switch, also check every action against a fresh one."""

    def __init__(self, arm, language, cache):
        self.arm = arm
        model, _, order = arm.partition("/")
        if arm in (BASE, CONTROL):
            name, order = BASE, ORDERS[0]
        else:
            name = model + "/replies"
        self.rule, self.readings = pipeline._policy(name, order, language, cache)
        if arm == CONTROL:

            def first(title, detail, options, lang):
                self.readings["choices"].append(0)
                return options[0]

            self.rule.reader = first
        self._readers = pipeline._policy(BASE, ORDERS[0], language, {})[0]
        self.shadow = None
        self.switched = None

    def act(self, obs):
        day = obs["day"]
        if day > WEEK and self.shadow is None:
            if day != WEEK + 1 or obs["minute"] != 0:
                raise ValueError("missing day-eight opening")
            self.switched = digest(self.readings)
            self.rule.reader, self.rule.interpret = self._readers.reader, self._readers.interpret
            self.shadow = Rule("cautious", interpret=cautious)
        action = self.rule.act(obs)
        if self.shadow is not None and action != self.shadow.act(obs):
            raise ValueError("post-switch action depends on a prior reader")
        return action

    def finish(self):
        if self.switched != digest(self.readings):
            raise ValueError("week-one reader still active or switch absent")
        return self.readings


class _Together:
    """An arm can reuse a path only if it independently takes every action on that path."""

    def __init__(self, pending, language, cache):
        self.active = {k: _Reader(k, language, cache) for k in pending}

    def act(self, obs):
        chosen = None
        for name, agent in list(self.active.items()):
            action = agent.act(obs)
            if chosen is None:
                chosen = action
            elif chosen != action:
                del self.active[name]
        return chosen


def _project(env):
    """Keep independent settlements and each member's booking and contact burden."""
    result = []
    for row, ledger in zip(_day_rows(env), env._ledger, strict=True):
        contacts = ledger["contact_load"]
        approved = row["duty_minutes"] if row["approved"] else 0
        counts = {key: row["charged" if key == "charges_paid" else key] for key in COUNTS}
        if len(contacts) != 4 or set(contacts) != set(ledger["burden"]):
            raise ValueError("incomplete household burden")
        result.append(
            {
                "day": row["day"],
                "case": row["case"],
                "need": row["need"],
                "who": row["who"],
                "eligible": ledger["eligible"],
                "burden": ledger["burden"],
                "contacts": contacts,
                "accepted_minutes": approved,
                "counts": counts,
            }
        )
    if [d["day"] for d in result] != list(range(1, DAYS + 1)):
        raise ValueError("incomplete month")
    return result


def episode(family, language, models, cache, bank):
    pending = dict.fromkeys(_arms(models))
    paths, runs = [], {}
    opening = None
    while pending:
        group = _Together(pending, language, cache)
        trace, env = record(family["home"], DAYS, group, language=language, bank=bank)
        first = trace["turns"][0]["first"]
        if opening is not None and opening != first:
            raise ValueError("unmatched household opening")
        opening = first
        for arm, reader in group.active.items():
            runs[arm] = {"path": len(paths), "readings": reader.finish()}
            del pending[arm]
        paths.append({"trace": trace, "days": _project(env)})
    return dict(**family, language=language, paths=paths, runs=runs)


def _paired_day(left, right, lturn, rturn):
    if (left["day"], left["case"]) != (right["day"], right["case"]):
        raise ValueError("day or scheduled event differs across arms")
    lserved, rserved = (bool(x["counts"]["served"]) for x in (left, right))
    if (lserved and not left["who"]) or (rserved and not right["who"]):
        raise ValueError("a served errand must have a resident")
    return {
        "same_person": int(lserved and rserved and left["who"] == right["who"]),
        "different_person": int(lserved and rserved and left["who"] != right["who"]),
        "reader_only": int(lserved and not rserved),
        "rules_only": int(rserved and not lserved),
        "neither": int(not (lserved or rserved)),
        "different_eligible": int(left["eligible"] != right["eligible"]),
        "different_burden": int(left["burden"] != right["burden"]),
        "different_need": int(left["need"] != right["need"]),
        "different_actions": int(lturn["actions"] != rturn["actions"]),
    }


def _counts(day):
    return dict(
        day["counts"],
        days=1,
        accepted_minutes=day["accepted_minutes"],
        **{"need_" + key: int(day["need"] == key) for key in ("service", "cancelled", "blocked", "capacity")},
    )


def _count_member(days, person, field):
    if field == "contacts":
        return sum(d["contacts"][person] for d in days)
    return sum(d["accepted_minutes"] for d in days if d["who"] == person)


def _window(left, right, start, end):
    span = slice(start - 1, end)
    a, b = left["days"][span], right["days"][span]
    pair, reader, rules = Counter(), Counter(), Counter()
    if len(a) != end + 1 - start:
        raise ValueError("incomplete paired window")
    for x, y, t, u in zip(a, b, left["trace"]["turns"][span], right["trace"]["turns"][span], strict=True):
        reader.update(_counts(x))
        rules.update(_counts(y))
        pair.update(_paired_day(x, y, t, u))
    members = {
        who: {
            field: [_count_member(days, who, field) for days in (a, b)]
            for field in ("contacts", "accepted_minutes")
        }
        for who in sorted(a[0]["contacts"])
    }
    return {"reader": reader, "rules": rules, "pair": pair, "members": members}


def _side_totals(windows):
    result = {k: Counter() for k in ("reader", "rules", "pair")}
    for w in windows:
        for key, counts in result.items():
            counts.update(w[key])
    n = result["reader"]["days"]
    p = result["pair"]
    both = p["same_person"] + p["different_person"]
    if (
        n != result["rules"]["days"]
        or both + p["reader_only"] + p["rules_only"] + p["neither"] != n
        or both + p["reader_only"] != result["reader"]["served"]
        or both + p["rules_only"] != result["rules"]["served"]
    ):
        raise ValueError("paired service cells do not reconcile")
    return result


def _control(row, path, ref):
    actual, expected = (row["runs"][arm]["readings"] for arm in (CONTROL, BASE))
    if (
        actual["replies"] != expected["replies"]
        or len(actual["choices"]) != len(expected["choices"])
        or any(i != 0 for i in actual["choices"])
    ):
        raise ValueError("option-only control did not isolate task choice")
    fields = ("contacts", "eligible", "who", "accepted_minutes", "burden")
    for a, b in zip(path["days"][:WEEK], ref["days"][:WEEK], strict=True):
        if any(a[k] != b[k] for k in fields):
            raise ValueError("option-only control changed the first week's staffing")
    if (
        path["days"][WEEK:] != ref["days"][WEEK:]
        or path["trace"]["turns"][WEEK:] != ref["trace"]["turns"][WEEK:]
    ):
        raise ValueError("option-only control changed a follow-up day")


def _cells(rows, model):
    for row in rows:
        ref = row["paths"][row["runs"][BASE]["path"]]
        for order in [None] if model == CONTROL else ORDERS:
            name = model if order is None else f"{model}/{order}"
            path = row["paths"][row["runs"][name]["path"]]
            if model == CONTROL:
                _control(row, path, ref)
            windows = {key: _window(path, ref, *span) for key, span in WINDOWS.items()}
            yield {"language": row["language"], "order": order, "windows": windows}


def _estimates(families, model):
    return {
        window: _side_totals(cell["windows"][window] for row in families for cell in row["cells"][model])
        for window in WINDOWS
    }


def _draws(homes):
    random = Random(SEED)
    strata = [[i for i, h in enumerate(homes) if h["split"] == s] for s in SPLITS]
    if sum(map(len, strata)) != len(homes) or not homes:
        raise ValueError("unknown or missing household stratum")
    return [
        itemgetter(*(i for block in strata for i in random.choices(block, k=len(block))))
        for _ in range(DRAWS)
    ]


def _primary(rows, model, draws):
    n = len(rows)
    if n < 2:
        raise ValueError("at least two homes required for intervals")
    per_home = []
    for h in rows:
        block = h["cells"][model]
        if {(x["language"], x["order"]) for x in block} != set(product(LANGS, ORDERS)) or len(block) != 4:
            raise ValueError("missing or duplicated language/order cell")
        per_home.append(sum(c["windows"]["follow"]["pair"]["different_person"] for c in block))
    total = n * len(LANGS) * len(ORDERS) * (DAYS - WEEK)
    values = sorted(100 * sum(choose(per_home)) / total for choose in draws)
    return {
        "days": total,
        "different_person": sum(per_home),
        "homes": n,
        "any_difference": sum(x > 0 for x in per_home),
        "percent": round(100 * sum(per_home) / total, 6),
        "interval": [round(_quantile(values, q), 6) for q in (0.025, 0.975)],
    }


def _summary(homes, models, audited_paths):
    draws = _draws(homes)
    groups = {s: [r for r in homes if r["split"] == s] for s in SPLITS}
    totals = {m: _estimates(homes, m) for m in [CONTROL, *models]}
    change = totals[CONTROL]["week"]["pair"]
    if not (change["reader_only"] + change["rules_only"]):
        raise ValueError("option-only control never affected first-week service")
    return {
        "protocol": PROTOCOL,
        "homes": len(homes),
        "episodes": len(homes) * len(LANGS) * len(_arms(models)),
        "audited_paths": audited_paths,
        "primary": {m: _primary(homes, m, draws) for m in models},
        "totals": totals,
        "by_split": {s: {m: _estimates(rows, m) for m in [CONTROL, *models]} for s, rows in groups.items()},
    }


def _table(path, rows, verify):
    if not verify:
        write_log(path, rows)
        return
    for expected, actual in zip(rows, read_log(path, limit=4 * 1024 * 1024), strict=True):
        if encode(expected) != encode(actual):
            raise ValueError(f"{path.name} differs from replay")


def _study(folder, families, models, cache, *, verify):
    bank = scripted()
    homes, audited = [], 0

    def generate():
        nonlocal audited
        for family in families:
            rows = []
            for language in LANGS:
                row = episode(family, language, models, cache, bank)
                audited += len(row["paths"])
                rows.append(row)
                yield row
            homes.append(dict(**family, cells={m: list(_cells(rows, m)) for m in [CONTROL, *models]}))

    _table(folder / "paths.jsonl.gz", generate(), verify)
    _table(folder / "homes.jsonl.gz", homes, verify)
    return _summary(homes, models, audited)


def finalize(root, *, verify, sources=None):
    root = Path(root)
    spec = plan()
    check(root / "plan.json", json_bytes(spec))
    if verify:
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, FILES)))
    elif (root / "manifest.json").exists():
        raise ValueError("sealed experiment")
    binding, cache = _sources(sources if sources is not None else root.parent)
    if verify:
        check(root / "sources.json", json_bytes(binding))
    else:
        store(root / "sources.json", binding)
    data = _study(root, spec["cohort"], spec["models"], cache, verify=verify)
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
    parser.add_argument(
        "--sources", type=Path, help="parent of intentions/ (default: parent of the new study)"
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            if args.sources is not None:
                parser.error("prepare does not read measured decisions")
            data = prepare(args.root)
            print(data["episodes"], "episodes,", data["household_days"], "simulated days")
        else:
            data = finalize(args.root, verify=args.command == "verify", sources=args.sources)
            print(data["episodes"], "episodes,", data["audited_paths"], "audited paths")
    except (ValueError, OSError, KeyError, TypeError, EOFError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
