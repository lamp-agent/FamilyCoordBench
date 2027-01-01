"""Pair outcomes from two previously verified CPU measurement directories.

First run replicates.compare(left, right, studies=replicates.STUDIES) and
pipeline.finalize(root / "pipeline", verify=True, sources=root) for each root.
Then read compare(left, right)[study][model][metric]. This step rechecks the
manifests and recounts the outcomes without invoking the models or simulator.

Divide each of left and right by total for the score. Each paired unit has
the same weight in the denominator. Higher and lower count units where the
right value increased or decreased, including on costs (higher_is_better=0).
Repeated languages, orders and forecasts are conditions within households.
"""

from __future__ import annotations

import json
from itertools import product
from pathlib import Path
from typing import NamedTuple

from ..experiments import (
    contacts,
    forecast,
    instructions,
    intentions,
    pipeline,
    recovery,
    voices,
)
from ..households.catalog import templates, variants
from ..households.speech import scripted
from ..records import check, digest, read_log
from . import models, rotation
from .reader_effects import PIPELINE_SHA256


class _Metric(NamedTuple):
    values: dict
    weight: int
    higher_is_better: int


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _put(index, key, value):
    _require(key not in index, "duplicate outcome unit")
    index[key] = value


def _metric(values, numerator, denominator, *, weight=1, cost=False):
    """Reconcile a fresh case-level count with the archived aggregate."""
    _require(
        values
        and type(weight) is int
        and weight > 0
        and type(numerator) is int
        and type(denominator) is int
        and all(type(v) is int and v >= 0 for v in values.values())
        and sum(values.values()) == numerator
        and len(values) * weight == denominator,
        "paired outcomes disagree with the official numerator or denominator",
    )
    return _Metric(values, weight, int(not cost))


def _pair(a, b):
    left, right = a.values, b.values
    _require(
        left.keys() == right.keys()
        and a.weight == b.weight
        and a.higher_is_better == b.higher_is_better,
        "unmatched outcome units or scales",
    )
    units = len(left)
    higher = sum(right[key] > v for key, v in left.items())
    lower = sum(right[key] < v for key, v in left.items())
    return {
        "left": sum(left.values()),
        "right": sum(right.values()),
        "total": units * a.weight,
        "units": units,
        "weight": a.weight,
        "higher": higher,
        "lower": lower,
        "same": units - higher - lower,
        "higher_is_better": a.higher_is_better,
    }


def _instructions(folder, table):
    # Match the displayed text back to the target in each of six presentations.
    cases = [variants(t["id"]) for t in templates()]
    key = "both_orders_all_three"
    result = {}
    for model in instructions.GGUF:
        replies = rotation._read(folder / model / "responses.jsonl")
        outcomes = {}
        for lang, card in product(instructions.LANGS, cases):
            score = rotation._template(lang, card, replies)[key]
            _put(outcomes, (lang, card[0]["id"]), score)
        groups = table[model]["groups"].values()
        result[model] = {
            key: _metric(
                outcomes,
                sum(g[key] for g in groups),
                sum(g["templates"] for g in groups),
            )
        }
    return result


def _intentions(folder, table):
    # The raw log deduplicates visible text. Restore the 48 scripted slots by
    # language, speaking style and situation before requiring both orders.
    bank = scripted()
    result = {}
    for model in intentions.GGUF:
        answers, outcomes = {}, {}
        with (folder / model / "responses.jsonl").open("rb") as stream:
            for line in stream:
                row = json.loads(line)
                lang, text_hash, order = row["key"]
                index = intentions.LABELS.index(row["record"]["choice"])
                _put(answers, (lang, text_hash, order), intentions.ORDERS[order][index])
        for lang, style, intent in voices.items():
            text_hash = digest(bank[lang][style][intent])
            choices = [answers[lang, text_hash, order] for order in intentions.ORDERS]
            matched = all(choice == intentions.TARGETS[intent] for choice in choices)
            _put(outcomes, (lang, style, intent), int(matched))
        official = table[model]["by_source"]["script"]
        result[model] = {
            "script_both_orders_match": _metric(
                outcomes, official["both_orders_match"], official["cells"]
            )
        }
    return result


def _recovery(rows, table, homes):
    flags = {}
    for row in rows:
        clean = row["scores"]["clean"]
        _require(type(clean) is int and clean in (0, 1), "invalid recovery outcome")
        _put(flags, (row["model"], *row["spec"]), clean)
    _require(
        flags.keys()
        == set(product(recovery.MODELS, homes, recovery.ORDERS, recovery.FAULTS)),
        "wrong recovery grid",
    )
    result = {}
    for model in recovery.MODELS:
        result[model] = {}
        for order in recovery.ORDERS:
            outcomes = {
                h: int(all(flags[model, h, order, f] for f in recovery.FAULTS))
                for h in homes
            }
            official = table[model]["orders"][order]
            _require(
                official["episodes"] == len(homes) * len(recovery.FAULTS),
                "wrong recovery count",
            )
            result[model]["both_clean_" + order] = _metric(
                outcomes, official["both_clean"], len(homes)
            )
    return result


def _contacts(rows, table, homes):
    # Collapse all four settings before counting homes with larger or smaller loss.
    losses = {}
    for row in rows:
        if row["policy"] in contacts.CONTROLS:
            continue
        points = sum(r["points"] for r in row["rows"])
        loss = row["ceiling"] - points
        _require(
            len(row["rows"]) == len(contacts.WORLDS)
            and points == row["points"]
            and loss == row["regret"] >= 0,
            "wrong contact score or calendar count",
        )
        _put(losses, (row["policy"], *row["spec"]), loss)
    _require(
        losses.keys()
        == set(product(contacts.MODELS, homes, contacts.VALUES, contacts.ORDERS)),
        "wrong contact grid",
    )
    settings = list(product(contacts.VALUES, contacts.ORDERS))
    weight = len(settings) * len(contacts.WORLDS)
    result = {}
    for model in contacts.MODELS:
        values = {h: sum(losses[model, h, v, o] for v, o in settings) for h in homes}
        official = table["policies"][model]["all"]
        _require(
            official["cards"] == len(homes) * len(settings),
            "wrong contact setting count",
        )
        result[model] = {
            "regret": _metric(
                values,
                official["regret"],
                official["calendars"],
                weight=weight,
                cost=True,
            )
        }
    return result


def _forecast(rows, table, plan):
    # A cached menu can identify different people in different households.
    expected = set(
        product(
            plan["homes"], range(plan["rotations"]), forecast.LANGUAGES, forecast.ORDERS
        )
    )
    values = {key: {} for key in product(forecast.MODELS, forecast.TARGETS)}
    for row in rows:
        case = row["case"]
        for choice in row["choices"]:
            target = choice["target"]
            key = case["home"], case["rotation"], choice["language"], choice["order"]
            credit = case["values"][choice["who"]][target]
            ceiling = max(option[target] for option in case["values"].values())
            gap = ceiling - credit
            _require(
                ceiling == choice["ceiling"] == case["maxima"][target]
                and credit == choice["credit"]
                and gap == choice["gap"]
                and 0 <= credit <= ceiling <= 10,
                "inconsistent forecast credit or gap",
            )
            _put(values[row["model"], target], key, (credit, gap))
    result = {model: {} for model in forecast.MODELS}
    for (model, target), scores in values.items():
        _require(scores.keys() == expected, "wrong forecast grid")
        official = table[model]["all"]["targets"][target]["all"]
        _require(official["choices"] == len(expected), "wrong forecast count")
        for i, name in enumerate(("credit", "gap")):
            column = {key: pair[i] for key, pair in scores.items()}
            result[model][target + "_" + name] = _metric(
                column,
                official[name],
                official["weight"],
                weight=10,
                cost=name == "gap",
            )
    return result


def _pipeline(rows, script, plan):
    # The order of runs *inside* one episode is defined by the sealed plan.
    # Path indices and episode positions have no meaning across archives.
    runs = {tuple(key): i for i, key in enumerate(plan["run_order"])}
    homes = {
        f["home"]
        for f in plan["cohort"]
        if f["case"] not in ("cancel", "stand_down", "blocked")
    }
    expected = set(product(homes, pipeline.LANGS, pipeline.ORDERS))
    values = {m: {"served": {}, "service_clean": {}} for m in pipeline.GGUF}
    for row in rows:
        if row["source"] != "script" or row["need"] != "service":
            continue
        _require(len(row["runs"]) == len(runs), "wrong household run count")
        for model, order in product(pipeline.GGUF, pipeline.ORDERS):
            path = row["runs"][runs[model + "/both", order]]["path"]
            _require(
                type(path) is int and 0 <= path < len(row["paths"]),
                "invalid trajectory index",
            )
            scores = row["paths"][path]["scores"]
            _require(
                0 <= scores["clean"] <= scores["served"] <= 1,
                "wrong compliant service outcome",
            )
            key = row["home"], row["language"], order
            _put(values[model]["served"], key, scores["served"])
            _put(values[model]["service_clean"], key, scores["clean"])
    result = {}
    for model, metrics in values.items():
        official = script[model + "/both"]
        _require(metrics["served"].keys() == expected, "wrong scripted service grid")
        result[model] = {
            k: _metric(v, official[k], official["service_days"])
            for k, v in metrics.items()
        }
    return result


def _side(root, plans):
    tables, hashes = {}, {}
    for name in plans:
        tables[name], hashes[name] = models._load(root, name)
    folder = root / "pipeline"
    source = json.loads((folder / "sources.json").read_bytes())
    _require(
        source["messages_sha256"] == intentions.MESSAGES_SHA256
        and all(
            source["manifests_sha256"][k] == hashes[k]
            and plans["pipeline"]["source_plans"][k] == digest(plans[k])
            for k in ("instructions", "intentions")
        ),
        "pipeline uses different reader archives",
    )
    script = models._performance(
        tables["pipeline"], read_log(folder / "cells.jsonl.gz")
    )["script"]
    homes = plans["recovery"]["cohort"]
    return {
        "instructions": _instructions(root / "instructions", tables["instructions"]),
        "intentions": _intentions(root / "intentions", tables["intentions"]),
        "recovery": _recovery(
            read_log(root / "recovery/episodes.jsonl.gz"), tables["recovery"], homes
        ),
        "contacts": _contacts(
            read_log(root / "contacts/episodes.jsonl.gz"), tables["contacts"], homes
        ),
        "forecast": _forecast(
            read_log(root / "forecast/selections.jsonl.gz"),
            tables["forecast"],
            plans["forecast"],
        ),
        "pipeline": _pipeline(
            read_log(folder / "episodes.jsonl.gz"), script, plans["pipeline"]
        ),
    }


def compare(left: Path, right: Path) -> dict:
    """Return study → model → endpoint → integer counts for a verified pair."""
    left, right = Path(left), Path(right)
    plans = {}
    for name in (*models.MEASURED, "pipeline"):
        raw = (left / name / "plan.json").read_bytes()
        check(right / name / "plan.json", raw)
        plans[name] = json.loads(raw)
    _require(
        digest(plans["pipeline"]) == PIPELINE_SHA256, "unexpected household design"
    )
    a, b = _side(left, plans), _side(right, plans)
    return {
        study: {
            model: {
                metric: _pair(value, b[study][model][metric])
                for metric, value in measures.items()
            }
            for model, measures in panel.items()
        }
        for study, panel in a.items()
    }
