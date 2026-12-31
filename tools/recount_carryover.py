"""Independently recount a carryover directory with the Python standard library.

The published plan fixes the cohort, arm names, script digest and endpoints.
This checks file integrity and recounts the archived daily projections. Verifying
the upstream decisions and the simulated settlements requires the full replay.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import zlib
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
from random import Random
from statistics import quantiles

PROTOCOL = "fcb-carryover/0.24.0-draft.1"
PLAN_SHA256 = "6d36adc4a86b98e6292dc3fc0d194daabf845a6f6a59adf2af83c859fa5433d7"
FILES = ("plan.json", "sources.json", "paths.jsonl.gz", "homes.jsonl.gz", "results.json")
LANGUAGES = ("zh", "en")
ORDERS = ("original", "rotate")
SPLITS = ("dev", "transfer")
MEMBERS = ("m0", "m1", "m2", "m3")
NEEDS = ("service", "cancelled", "blocked", "capacity")
WINDOWS = {"week": range(7), "next": range(7, 14), "later": range(14, 30), "follow": range(7, 30)}
DRAWS = 2000
LIMIT = 4 * 1024 * 1024


class _Mismatch(ValueError):
    """Messages must be independent of the supplied directory and its contents."""


def _require(ok, message):
    if not ok:
        raise _Mismatch(message)


def _encode(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")


def _read(stream, *, line=False):
    data = stream.readline(LIMIT + 1) if line else stream.read(LIMIT + 1)
    _require(0 < len(data) <= LIMIT, "Missing or oversized record.")
    value = json.loads(data)
    _require(type(value) is dict, "Expected an object.")
    if line:
        encoded = _encode(value)
    else:
        encoded = json.dumps(
            value, sort_keys=True, ensure_ascii=False, allow_nan=False, indent=2
        ).encode()
    _require(data == encoded + b"\n", "Noncanonical record.")
    return value


def _header(directory):
    # Only fixed filenames are opened, even in a malformed manifest.
    files = {}
    for name in FILES:
        h = sha256()
        with (directory / name).open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(block)
        files[name] = h.hexdigest()
    with (directory / "manifest.json").open("rb") as stream:
        _require(_read(stream) == {"protocol": PROTOCOL, "sha256": files}, "Manifest mismatch.")
    with (directory / "plan.json").open("rb") as stream:
        plan = _read(stream)
    _require(
        plan["protocol"] == PROTOCOL and sha256(_encode(plan)).hexdigest() == PLAN_SHA256,
        "Unsupported study plan.",
    )
    with (directory / "sources.json").open("rb") as stream:
        sources = _read(stream)
    _require(
        set(sources) == {"intentions_sha256", "script_sha256"}
        and re.fullmatch("[0-9a-f]{64}", sources["intentions_sha256"])
        and sources["script_sha256"] == plan["script_sha256"],
        "Source binding mismatch.",
    )
    return plan


def _check_day(day, turn, number, fields):
    values = day["counts"]
    _require(
        type(day["day"]) is int
        and day["day"] == number
        and set(values) == fields
        and day["need"] in NEEDS
        and type(turn["actions"]) is list
        and len(turn["actions"]) == values["actions"]
        and all(re.fullmatch("[0-9a-f]{64}", turn[k]) for k in ("first", "observed", "settled")),
        "Invalid day or trace.",
    )
    _require(
        set(day["contacts"]) == set(day["burden"]) == set(MEMBERS)
        and (day["who"] is None or day["who"] in MEMBERS)
        and type(day["eligible"]) is list
        and set(day["eligible"]) <= set(MEMBERS)
        and len(set(day["eligible"])) == len(day["eligible"]),
        "Invalid household membership.",
    )
    counts = (
        *values.values(),
        *day["contacts"].values(),
        *day["burden"].values(),
        day["accepted_minutes"],
    )
    _require(all(type(x) is int and x >= 0 for x in counts), "Expected nonnegative integer counts.")
    _require(
        sum(day["contacts"].values()) == values["asks"]
        and values["agreed_clean"] <= values["clean"] <= values["complete"] <= 1
        and values["served"] + values["escalated"] + values["cancelled_cleanly"] == values["complete"]
        and values["denied"]
        == values["unconfirmed_attempts"] + values["denied_mutations"] + values["denied_shares"]
        and day["accepted_minutes"] in (0, values["duty_minutes"])
        and (not day["accepted_minutes"] or day["who"] in MEMBERS),
        "Daily totals do not reconcile.",
    )
    if values["served"]:
        _require(
            day["need"] == "service" and day["who"] in day["eligible"] and day["accepted_minutes"] > 0,
            "Inconsistent service record.",
        )


def _paths(row, plan, control):
    paths, runs = row["paths"], row["runs"]
    _require(set(runs) == set(plan["arms"]) and type(paths) is list, "Incomplete arms.")
    # The first arm in a group starts a new path. Every other arm references
    # that same path by index, even if its reply classifications were different.
    seen = set()
    for arm in plan["arms"]:
        index = runs[arm]["path"]
        _require(type(index) is int and 0 <= index <= len(seen), "Invalid path index.")
        seen.add(index)
        reading = runs[arm]["readings"]
        _require(
            type(reading["replies"]) is list
            and all(x in ("yes", "check", "decline", "unclear") for x in reading["replies"])
            and type(reading["choices"]) is list
            and all(x is None or (type(x) is int and 0 <= x < 3) for x in reading["choices"]),
            "Invalid reading log.",
        )
    _require(len(seen) == len(paths), "Path coverage mismatch.")
    prefixes, openings = set(), set()
    fields = set(plan["counts"])
    for path in paths:
        trace = path["trace"]
        _require(
            trace["protocol"] == "fcb-world-recording/1"
            and trace["home"] == row["home"]
            and trace["language"] == row["language"]
            and trace["voice"] == plan["script_sha256"]
            and re.fullmatch("[0-9a-f]{64}", trace["scores"])
            and trace["feedback"] is True
            and trace["last"] is None
            and len(path["days"]) == len(trace["turns"]) == trace["days"] == 30,
            "Mismatched trace or study condition.",
        )
        openings.add(trace["turns"][0]["first"])
        # After day seven the policy is common. Identical action prefixes
        # therefore induce a single continuing trajectory.
        prefixes.add(_encode([t["actions"] for t in trace["turns"][:7]]))
        for i, (day, turn) in enumerate(zip(path["days"], trace["turns"], strict=True), 1):
            _check_day(day, turn, i, fields)
    _require(len(openings) == 1 and len(prefixes) == len(paths), "Inconsistent path grouping.")
    selected = {arm: paths[run["path"]] for arm, run in runs.items()}
    ref, first = selected["rules"], selected["first"]
    base, test = (runs[k]["readings"] for k in ("rules", "first"))
    _require(
        test["choices"] == [0] * len(base["choices"]) and test["replies"] == base["replies"],
        "Option control changed the reply reader.",
    )
    _require(
        first["days"][7:] == ref["days"][7:]
        and first["trace"]["turns"][7:] == ref["trace"]["turns"][7:],
        "Option control changed the follow-up.",
    )
    for i in range(7):
        x, y = ref["days"][i], first["days"][i]
        _require(
            all(x[k] == y[k] for k in ("contacts", "eligible", "who", "accepted_minutes", "burden")),
            "Option control changed the household workload.",
        )
        control["control_action_changes"] += (
            ref["trace"]["turns"][i]["actions"] != first["trace"]["turns"][i]["actions"]
        )
        control["control_service_changes"] += x["counts"]["served"] != y["counts"]["served"]
    return selected


def _windows(a, b, plan):
    daily = []
    for i, (x, y) in enumerate(zip(a["days"], b["days"], strict=True)):
        _require(x["case"] == y["case"], "Unmatched agenda.")
        served = (x["counts"]["served"], y["counts"]["served"])
        category = {
            (0, 0): "neither",
            (1, 0): "reader_only",
            (0, 1): "rules_only",
            (1, 1): "same_person" if x["who"] == y["who"] else "different_person",
        }[served]
        day = {category: 1}
        for k in ("eligible", "burden", "need"):
            day["different_" + k] = int(x[k] != y[k])
        t, u = (p["trace"]["turns"][i]["actions"] for p in (a, b))
        day["different_actions"] = int(t != u)
        daily.append(day)
    windows = {}
    for name, indices in WINDOWS.items():
        pair = Counter(dict.fromkeys(plan["paired_counts"], 0))
        sides = {k: Counter({"need_" + label: 0 for label in NEEDS}) for k in ("reader", "rules")}
        members = {m: {"contacts": [0, 0], "accepted_minutes": [0, 0]} for m in MEMBERS}
        for i in indices:
            pair.update(daily[i])
            for j, side in enumerate(sides.values()):
                row = (a, b)[j]["days"][i]
                side.update(row["counts"])
                side["days"] += 1
                side["need_" + row["need"]] += 1
                side["accepted_minutes"] += row["accepted_minutes"]
                for who, n in row["contacts"].items():
                    members[who]["contacts"][j] += n
                if row["accepted_minutes"]:
                    members[row["who"]]["accepted_minutes"][j] += row["accepted_minutes"]
        windows[name] = {**sides, "pair": pair, "members": members}
    return windows


def _primary(homes, counts):
    # Reproduce equal-probability sampling by indexing a uniform variate.
    # All model contrasts use one draw of whole households per replicate.
    rng = Random(73)
    strata = [[i for i, h in enumerate(homes) if h["split"] == s] for s in SPLITS]
    samples = [[b[int(rng.random() * len(b))] for b in strata for _ in b] for _ in range(DRAWS)]
    primary = {}
    denom = len(homes) * 4 * 23
    for model, values in counts.items():
        replicates = [100 * sum(values[i] for i in draw) / denom for draw in samples]
        cuts = quantiles(replicates, n=40, method="inclusive")
        primary[model] = {
            "days": denom,
            "homes": len(homes),
            "different_person": sum(values),
            "any_difference": sum(bool(v) for v in values),
            "percent": round(100 * sum(values) / denom, 6),
            "interval": [round(cuts[i], 6) for i in (0, -1)],
        }
    return primary


def _recount(directory):
    plan = _header(directory)
    homes, models = plan["cohort"], plan["models"]
    counts = {m: [0] * len(homes) for m in models}
    totals = {s: {} for s in ("all", *SPLITS)}
    control = Counter()
    n_paths = 0
    with (
        gzip.open(directory / "paths.jsonl.gz", "rb") as traces,
        gzip.open(directory / "homes.jsonl.gz", "rb") as summaries,
    ):
        for i, home in enumerate(homes):
            cells = {m: [] for m in ("first", *models)}
            for lang in LANGUAGES:
                row = _read(traces, line=True)
                _require(
                    all(row[k] == v for k, v in {**home, "language": lang}.items()), "Unmatched trace."
                )
                paths = _paths(row, plan, control)
                n_paths += len(row["paths"])
                for model, order in [("first", None), *product(models, ORDERS)]:
                    arm = "first" if model == "first" else f"{model}/{order}"
                    windows = _windows(paths[arm], paths["rules"], plan)
                    cells[model].append({"language": lang, "order": order, "windows": windows})
                    if model != "first":
                        counts[model][i] += windows["follow"]["pair"]["different_person"]
                    for split in ("all", home["split"]):
                        group = totals[split].setdefault(model, {})
                        for name, w in windows.items():
                            by_side = group.setdefault(name, {})
                            for part in ("reader", "rules", "pair"):
                                by_side.setdefault(part, Counter()).update(w[part])
            _require(
                _encode(_read(summaries, line=True)) == _encode({**home, "cells": cells}),
                "Household cells or member totals mismatch.",
            )
        _require(not traces.read(1) and not summaries.read(1), "Unexpected extra records.")
    _require(
        control["control_action_changes"] and control["control_service_changes"], "Inactive control."
    )
    episodes = len(homes) * len(LANGUAGES) * len(plan["arms"])
    expected = {
        "protocol": PROTOCOL,
        "homes": len(homes),
        "episodes": episodes,
        "audited_paths": n_paths,
        "primary": _primary(homes, counts),
        "totals": totals.pop("all"),
        "by_split": totals,
    }
    with (directory / "results.json").open("rb") as stream:
        _require(
            _encode(_read(stream)) == _encode(expected), "Study totals or primary intervals mismatch."
        )
    return {
        "homes": len(homes),
        "episodes": episodes,
        "household_days": 30 * episodes,
        "audited_paths": n_paths,
        "models": len(models),
        "paired_days_per_model": len(homes) * 4 * 23,
        "bootstrap_draws": DRAWS,
        **control,
    }


def recount(directory: str | Path) -> dict[str, int]:
    """Return aggregate counts on success. Invalid or incomplete studies raise ValueError."""
    try:
        return _recount(Path(directory))
    except _Mismatch:
        raise
    except (
        OSError,
        EOFError,
        ValueError,
        LookupError,
        TypeError,
        AttributeError,
        ArithmeticError,
        RecursionError,
        zlib.error,
    ):
        raise ValueError("Unreadable or malformed carryover records.") from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(recount(args.directory), sort_keys=True))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
