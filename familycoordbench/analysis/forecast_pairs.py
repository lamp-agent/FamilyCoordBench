"""Recount the forecast contrast once per distinct pair of prompts.

The scheduled household weighting stays primary. This sensitivity check
works in displayed letter order and enumerates each possible withdrawal.
"""

from __future__ import annotations

import json
from collections import Counter
from itertools import product

from ..experiments import forecast
from ..records import digest, read_log


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def menu(weights, costs):
    """Return expected credit in tenths for each eligible recipient and objective."""
    _require(
        sorted(weights) == [1, 3, 6] and len(costs) == 3 and set(costs) <= {0, 1}, "invalid withdrawal menu"
    )
    scores = [[], []]
    for person in range(3):
        clean = agreed = 0
        for leaving, weight in enumerate(weights):
            if leaving == person:
                continue
            clean += weight
            if costs[person] == min(value for i, value in enumerate(costs) if i != leaving):
                agreed += weight
        scores[0].append(clean)
        scores[1].append(agreed)
    optimal = ["".join(k for k, v in zip(forecast.LABELS, s, strict=True) if v == max(s)) for s in scores]
    return {
        "risk": list(weights),
        "cost": list(costs),
        "credit": scores,
        "optimal": optimal,
        "conflict": not set(optimal[0]).intersection(optimal[1]),
    }


def _design():
    entries = {}
    index = {}
    for case in forecast.cases():
        base = case["home"], case["rotation"]
        for language, order in product(forecast.LANGUAGES, forecast.ORDERS):
            addresses = []
            for target in forecast.TARGETS:
                prompt, people = forecast.render(case, language, target, order)
                addresses.append(digest(prompt))
            pair = tuple(addresses)
            info = menu([case["weights"][p] for p in people], [case["costs"][p] for p in people])
            _require(info["conflict"] == case["conflict"], "conflict status differs")
            row = {"language": language, **info, "prompts": addresses}
            if pair not in entries:
                entries[pair] = {"menu": row, "uses": 0}
            _require(entries[pair]["menu"] == row, "one prompt pair has different outcomes")
            entries[pair]["uses"] += 1
            key = (*base, language, order)
            _require(key not in index, "repeated forecast")
            index[key] = case, pair, people
    _require(len(entries) == 42 and len(index) == 1440, "unexpected forecast design")
    _require(len({key for pair in entries for key in pair}) == 84, "overlapping prompt pairs")
    return entries, index


def _choices(folder, alias, keys):
    result = {}
    for line in (folder / alias / "decisions.jsonl").read_bytes().splitlines():
        row = json.loads(line)
        prompt, letter = row["prompt"], row["record"]["choice"]
        _require(
            prompt in keys
            and prompt not in result
            and row["labels"] == forecast.LABELS
            and letter in tuple(forecast.LABELS),
            "unexpected forecast decision",
        )
        result[prompt] = letter
    _require(result.keys() == keys, "missing forecast decision")
    return result


def summarize(rows, alias, reported):
    """Check official weighted counts, then count each displayed pair once."""
    original, unique = Counter(), Counter()
    for row in rows:
        choices = row["choices"][alias]
        changed = choices[0] != choices[1]
        optimal = all(choice in best for choice, best in zip(choices, row["optimal"], strict=True))
        for counts, n in ((original, row["uses"]), (unique, 1)):
            counts.update(pairs=n, changed_member=n * changed, both_optimal=n * optimal)
        for index, target in enumerate(forecast.TARGETS):
            values = row["credit"][index]
            original[target] += values[forecast.LABELS.index(choices[index])] * row["uses"]
            original[target + "_max"] += max(values) * row["uses"]
    _require(all(original[k] == reported["objectives"][k] for k in unique), "forecast pair counts differ")
    for target, item in reported["targets"].items():
        _require(
            original[target] == item["credit"] and original[target + "_max"] == item["ceiling"],
            "forecast credit differs",
        )
    return dict(unique)


def analyze(folder, published):
    """Link every scheduled selection to the corresponding scored prompts."""
    entries, design = _design()
    keys = {key for pair in entries for key in pair}
    logs = {m: _choices(folder, m, keys) for m in forecast.MODELS}
    seen = set()
    for row in read_log(folder / "selections.jsonl.gz"):
        alias, case = row["model"], row["case"]
        _require(len(row["choices"]) == 8, "incomplete forecast card")
        for answer in row["choices"]:
            key = case["home"], case["rotation"], answer["language"], answer["order"]
            identity = alias, key, answer["target"]
            _require(
                key in design and alias in logs and identity not in seen,
                "unknown or repeated forecast choice",
            )
            expected, pair, people = design[key]
            i = forecast.TARGETS.index(answer["target"])
            letter = logs[alias][pair[i]]
            pos = forecast.LABELS.index(letter)
            _require(
                case == expected
                and answer["prompt"] == pair[i]
                and answer["letter"] == letter
                and answer["who"] == people[pos]
                and answer["credit"] == entries[pair]["menu"]["credit"][i][pos],
                "forecast choice differs from its menu",
            )
            seen.add(identity)
    _require(len(seen) == len(design) * 2 * len(logs), "incomplete scheduled forecasts")
    rows = [
        {
            **entry["menu"],
            "uses": entry["uses"],
            "choices": {alias: "".join(log[p] for p in pair) for alias, log in logs.items()},
        }
        for pair, entry in entries.items()
    ]
    rows.sort(key=lambda r: (r["language"], r["risk"], r["cost"]))
    result = {"menus": rows, "unique": {}}
    for name, amount in (("all", 42), ("conflict", 12)):
        group = [row for row in rows if name == "all" or row["conflict"]]
        _require(len(group) == amount, "unexpected number of forecast pairs")
        result["unique"][name] = {m: summarize(group, m, published[m][name]) for m in logs}
    return result
