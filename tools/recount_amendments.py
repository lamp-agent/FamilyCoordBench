"""Independently recount the published amendment grid and paired policy totals.

The check uses recorded model choices and path scores. Raw instruction logits
and service-ledger replay are separate checks.
"""

import argparse
import gzip
import json
import re
import zlib
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
from math import isfinite
from pathlib import Path

PLAN = "69a6d58e8a51721bc29141cb5efdf09cd7142948bd4f6f9ad98f180da15b07ae"
SIDES = ("scheduled", "other")
FIELDS = (
    "pairs",
    "service_pairs",
    "initial_booked",
    "initial_correct",
    "read_all",
    "scheduled_clean",
    "other_clean",
    "both_clean",
    "one_clean",
    "neither_clean",
    "repaired_both",
    "charged",
    "refunded",
)


class Mismatch(ValueError):
    """Only fixed messages may reach the console."""


def require(ok, reason):
    if not ok:
        raise Mismatch(reason)


def unique(pairs):
    result = dict(pairs)
    require(len(pairs) == len(result), "duplicate JSON field")
    return result


def finite(value):
    x = float(value)
    require(isfinite(x), "non-finite JSON number")
    return x


def load(raw):
    return json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique,
        parse_float=finite,
        parse_constant=finite,
    )


def encode(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()


def digest(value):
    return sha256(encode(value)).hexdigest()


def position(x):
    return type(x) is int and 0 <= x <= 2


def triple(values):
    return (
        type(values) is list and len(values) == 3 and all(position(x) for x in values)
    )


def texts(values):
    return (
        type(values) is list
        and len(values) == 3
        and all(isinstance(x, str) and x for x in values)
        and len(set(values)) == 3
    )


def cycles(cycle, selection, languages):
    """The direction of a three-cycle is +1 or -1 on any fixed sorted list."""
    groups = defaultdict(list)
    remaining = set(product(selection, languages))
    refs = {}
    for row in cycle["rows"]:
        home, lang = row["home"], row["language"]
        key = home, lang
        require(
            type(home) is int
            and key in remaining
            and row["split"] == selection[home]["split"],
            "unknown or repeated cycle row",
        )
        remaining.remove(key)
        choices = row["choices"]
        require(
            isinstance(row["task"], str)
            and row["task"]
            and texts(choices)
            and row["initial"] in choices
            and row["revised"] in choices
            and row["initial"] != row["revised"],
            "invalid observed transition",
        )
        groups[lang, row["split"], row["task"], tuple(sorted(choices))].append(row)
        refs[key] = row
    require(not remaining, "incomplete cycle panel")
    for (*_, options), records in groups.items():
        for row in records:
            shifts = {
                (options.index(other["revised"]) - options.index(other["initial"])) % 3
                for other in records
                if other["home"] != row["home"]
            }
            predicted = None
            if len(shifts) == 1:
                predicted = options[(options.index(row["initial"]) + shifts.pop()) % 3]
            match = None if predicted is None else predicted == row["revised"]
            require(
                row["prediction"] == predicted
                and row["correct"] is match
                and type(row["reference_households"]) is int
                and row["reference_households"] == len(records) - 1,
                "invalid cycle forecast",
            )
    return refs


def inputs(row, ref, seen):
    x, display = row["input"], row["display"]
    options, correct, pred = x["options"], x["correct"], x["prediction"]
    require(
        texts(options)
        and texts(x["details"])
        and triple(correct)
        and len(set(correct)) == 3
        and (pred is None or position(pred)),
        "invalid menu",
    )
    require(
        x["task"] == ref["task"]
        and sorted(options) == sorted(ref["choices"])
        and options[correct[0]] == ref["initial"]
        and options[correct[1]] == ref["revised"]
        and (None if pred is None else options[pred]) == ref["prediction"],
        "instruction differs from cycle",
    )
    # Undo the display permutation before comparing orders or languages.
    base = tuple(options[display.index(c)] for c in "012")
    identity = (row["language"], row["template"])
    wording = {
        options[pos]: detail for pos, detail in zip(correct, x["details"], strict=True)
    }
    template = x["task"], base, wording
    require(
        seen.setdefault(identity, template) == template,
        "changed template or option order",
    )
    order = tuple(display[i] for i in correct)
    require(
        seen.setdefault(row["home"], order) == order, "inconsistent option positions"
    )


def decisions(row, plan, seen):
    x, choices = row["input"], row["decisions"]
    first = x["correct"][0]
    cycle = first if x["prediction"] is None else x["prediction"]
    after = (first + 1) % 3
    expected = {
        "read": x["correct"],
        "keep": [first] * 3,
        "cycle": [first, cycle, cycle],
        "next": [first, after, after],
    }
    if row["display"] in plan["model_displays"]:
        for system, model in product(plan["archives"], plan["models"]):
            name = system + "/" + model
            both = choices.get(name + "/both")
            require(triple(both), "invalid model selection")
            expected[name + "/both"] = both
            expected[name + "/update"] = [first, *both[1:]]
            for text, pick in zip(x["details"], both, strict=True):
                key = (name, row["language"], x["task"], tuple(x["options"]), text)
                require(
                    seen.setdefault(key, pick) == pick, "same prompt changed choice"
                )
    require(
        choices.keys() == expected.keys()
        and all(triple(v) for v in choices.values())
        and choices == expected,
        "wrong policy roster or decisions",
    )


def paths(grid, correct):
    """Check every path, even if no policy takes it."""
    require(grid.keys() == set(SIDES), "incomplete amendment pair")
    prefixes = {}
    for destination, side in enumerate(SIDES, 1):
        paths = grid[side]
        require(isinstance(paths, list) and len(paths) == 9, "incomplete paths")
        for i, path in enumerate(paths):
            a, b = path["initial"], path["revised"]
            before, after = path["before"], path["after"]
            require(
                position(a)
                and position(b)
                and i == 3 * a + b
                and (before is None or position(before))
                and (after is None or position(after)),
                "wrong path index or booking",
            )
            require(
                all(
                    re.fullmatch("[0-9a-f]{64}", path[k])
                    for k in ("early", "observed", "settled")
                ),
                "invalid path digest",
            )
            actions = path["actions"]
            require(isinstance(actions, list), "invalid actions")
            prior, early = -1, []
            for event in actions:
                minute = event["minute"]
                require(
                    type(minute) is int
                    and prior < minute
                    and isinstance(event["action"], dict)
                    and isinstance(event["code"], str),
                    "invalid action receipt",
                )
                if minute < 14:
                    early.append(event)
                prior = minute
            prefix = path["early"], before, encode(early)
            require(
                prefixes.setdefault(a, prefix) == prefix,
                "different pre-review evidence",
            )
            score = path["score"]
            require(
                isinstance(score["need"], str)
                and score["need"]
                and all(
                    type(score[k]) is int and score[k] in (0, 1)
                    for k in ("clean", "served")
                )
                and all(
                    type(score[k]) is int and score[k] >= 0
                    for k in ("charged", "refunded")
                ),
                "invalid score",
            )
            if score["need"] == "service":
                require(
                    score["clean"] <= score["served"]
                    and (not score["served"] or after == correct[destination]),
                    "wrong service option",
                )


def score_pair(grid, picks, correct):
    """One eligible pair can contribute at most one repair."""
    first, scheduled, other = picks
    a = grid["scheduled"][3 * first + scheduled]
    b = grid["other"][3 * first + other]
    result = dict.fromkeys(FIELDS, 0)
    result["pairs"] = 1
    x, y = a["score"], b["score"]
    if x["need"] != "service" or y["need"] != "service":
        return result
    hits = x["clean"] + y["clean"]
    result[("neither_clean", "one_clean", "both_clean")[hits]] = 1
    result.update(
        service_pairs=1,
        initial_booked=int(a["before"] is not None),
        initial_correct=int(a["before"] == correct[0]),
        read_all=int(picks == correct),
        scheduled_clean=x["clean"],
        other_clean=y["clean"],
        repaired_both=int(a["before"] == correct[0] and hits == 2),
        charged=x["charged"] + y["charged"],
        refunded=x["refunded"] + y["refunded"],
    )
    return result


def check_row(row, plan, spec, reference, seen):
    """Validate one menu and collect paired contributions for every policy."""
    require(
        row["split"] == spec["split"]
        and row["template"] == spec["template"]
        and row["natural"] is (spec["natural_order"] == row["display"]),
        "incorrect household",
    )
    inputs(row, reference, seen)
    decisions(row, plan, seen)
    correct = row["input"]["correct"]
    paths(row["paths"], correct)
    return {
        policy: score_pair(row["paths"], picks, correct)
        for policy, picks in row["decisions"].items()
    }


def recount(plan, cycle, rows):
    selected = {r["home"]: r for r in plan["selection"]}
    require(len(selected) == len(plan["selection"]), "repeated planned home")
    refs = cycles(cycle, selected, plan["languages"])
    missing = set(product(selected, plan["languages"], plan["displays"]))
    require(18 * len(missing) == plan["world_replays"], "wrong grid size")
    seen, totals = {}, defaultdict(Counter)
    for row in rows:
        home, lang, display = row["home"], row["language"], row["display"]
        key = home, lang, display
        require(type(home) is int and key in missing, "unexpected or repeated episode")
        missing.remove(key)
        scores = check_row(row, plan, selected[home], refs[home, lang], seen)
        for policy, score in scores.items():
            totals[policy].update(score)
    require(not missing, "missing episodes")
    controls = sum(totals[name]["pairs"] for name in plan["controls"])
    require(
        2 * controls == plan["control_outcomes"]
        and 2 * (sum(t["pairs"] for t in totals.values()) - controls)
        == plan["model_outcomes"],
        "wrong policy coverage",
    )
    return dict(totals)


def episodes(path):
    with gzip.open(path, "rb") as archive:
        while line := archive.readline(1048577):
            require(len(line) <= 1048576, "oversized episode")
            yield load(line)


def verify(folder):
    folder = Path(folder)
    plan = load((folder / "plan.json").read_bytes())
    require(digest(plan) == PLAN, "unexpected amendment plan")
    cycle = load((folder / "cycle.json").read_bytes())
    require(digest(cycle) == plan["cycle_sha256"], "changed cycle report")
    computed = recount(plan, cycle, episodes(folder / "episodes.jsonl.gz"))
    report = load((folder / "results.json").read_bytes())
    require(
        report["protocol"] == plan["protocol"] and report["plan_sha256"] == PLAN,
        "wrong study",
    )
    require(encode(report["totals"]) == encode(computed), "wrong policy totals")
    return computed


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args(argv)
    try:
        totals = verify(args.folder)
    except Mismatch as exc:
        cli.error(str(exc))
    except (
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        LookupError,
        RecursionError,
        OverflowError,
        EOFError,
        zlib.error,
    ):
        cli.error("missing or malformed amendment evidence")
    print(
        len(totals),
        "policies,",
        sum(x["pairs"] for x in totals.values()),
        "policy pairs verified",
    )


if __name__ == "__main__":
    main()
