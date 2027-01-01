"""Post hoc service overlap for two ways of replacing a single reader.

Match every home, language and menu order before counting. Use the archived
episode-to-path links, then cross-check against cell totals and paired effects.
"""

from __future__ import annotations

from collections import Counter
from itertools import product

from ..experiments import pipeline
from ..world.view import _CASES


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def groups(universe, tasks, replies, combined, rules):
    """Partition by the two single replacements. Never assume additivity."""
    _require(all(x <= universe for x in (tasks, replies, combined, rules)), "unknown service condition")
    partition = {
        "shared": tasks & replies,
        "tasks_only": tasks - replies,
        "replies_only": replies - tasks,
        "neither": universe - (tasks | replies),
    }
    return {
        key: {"cases": len(indices), "combined": len(indices & combined), "rules": len(indices & rules)}
        for key, indices in partition.items()
    }


def _check_effect(cases, combined, baseline, effect):
    # Take the net difference over each home's four trials before counting signs.
    diffs = Counter()
    for index, case in enumerate(cases):
        diffs[case["home"]] += int(index in combined) - int(index in baseline)
    expected = {
        "higher": sum(d > 0 for d in diffs.values()),
        "lower": sum(d < 0 for d in diffs.values()),
        "same": sum(d == 0 for d in diffs.values()),
        "discordant_pairs": len(combined ^ baseline),
        "left_served": len(combined),
        "right_served": len(baseline),
    }
    _require(all(effect[k] == v for k, v in expected.items()), "paired service differs from episode paths")


def recount(episodes, scores, primary):
    roster = {row["home"]: row for row in pipeline.cohort()}
    expected = set(product(roster, pipeline.LANGS, pipeline.SOURCES))
    need = {"cancel": "cancelled", "stand_down": "cancelled", "blocked": "blocked"}
    keys = list(product(pipeline.arms(), pipeline.ORDERS))
    service = [home for home in sorted(roster) if roster[home]["case"] not in need]
    slots = list(product(service, pipeline.LANGS, pipeline.ORDERS))
    cases = [dict(**roster[home], language=lang, order=order) for home, lang, order in slots]
    index = {k: i for i, k in enumerate(slots)}
    _require(len(index) == 384 and len(service) == 96, "unexpected number of service days")
    served = {v: {arm: set() for arm in pipeline.arms()} for v in pipeline.SOURCES}
    for row in episodes:
        home, lang, voice = row["home"], row["language"], row["source"]
        key = (home, lang, voice)
        _require(key in expected, "unexpected or duplicate day")
        expected.remove(key)
        _require(all(row[k] == val for k, val in roster[home].items()), "household or schedule changed")
        _require(row["need"] == need.get(row["case"], "service"), "service eligibility changed")
        _require(len(row["runs"]) == len(keys), "wrong run count")
        for (arm, order), run in zip(keys, row["runs"], strict=True):
            pos = run["path"]
            _require(type(pos) is int and 0 <= pos < len(row["paths"]), "invalid episode path")
            value = row["paths"][pos]["scores"]["served"]
            _require(type(value) is int and value in (0, 1), "nonbinary service outcome")
            if value:
                _require(row["need"] == "service", "unexpected service on a nonservice day")
                served[voice][arm].add(index[home, lang, order])
    _require(not expected, "missing household day")
    universe = set(index.values())
    by_source = {}
    for voice, arms in served.items():
        _require(set(arms) == scores[voice].keys(), "unexpected reader roster")
        _require(
            all(len(indices) == scores[voice][arm]["served"] for arm, indices in arms.items()),
            "served counts differ from episode paths",
        )
        grouped = {}
        for model, effects in primary.items():
            tasks, replies, combined = (arms[f"{model}/{mode}"] for mode in ("tasks", "replies", "both"))
            grouped[model] = groups(universe, tasks, replies, combined, arms["rules"])
            if voice == "script":
                _check_effect(cases, combined, tasks, effects["replies"])
                _check_effect(cases, combined, replies, effects["tasks"])
        by_source[voice] = {
            "served": {arm: sorted(indices) for arm, indices in arms.items()},
            "groups": grouped,
        }
    return {
        "design": "Post hoc. Each served set uses zero-based indices into cases, matched within a reply bank.",
        "schedules": {
            label: {"zh": _CASES[label][0], "en": _CASES[label][1]}
            for label in sorted({r["case"] for r in cases})
        },
        "cases": cases,
        "by_source": by_source,
    }
