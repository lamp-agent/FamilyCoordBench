"""Replay both destinations of a changed household request under all menu orders."""

from __future__ import annotations

import argparse
import json
import zlib
from hashlib import sha256
from itertools import product
from pathlib import Path

from fcb.adapters import _encode as wire

from ..households.catalog import household
from ..households.reader import choose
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
from ..world.agreements import outcomes
from ..world.audit import audit
from ..world.environment import HouseholdEnv
from ..world.policies import Rule
from . import amendment_design as design
from . import instructions
from .amendment_design import (
    DESTINATIONS,
    DISPLAYS,
    LANGUAGES,
    PROTOCOL,
    READERS,
    require,
)

PLAN = "69a6d58e8a51721bc29141cb5efdf09cd7142948bd4f6f9ad98f180da15b07ae"
FILES = (*design.FILES, "episodes.jsonl.gz", "results.json")


def _sources(parent, spec):
    """Discard template identifiers, variant numbers and scores after validation."""
    inputs = list(instructions.items())
    cache, known = {}, {}
    for name in spec["archives"]:
        folder = parent / ("linux-cpu" if name == "linux" else "") / "instructions"
        original = instructions.finalize(folder, verify=True)
        for model in spec["models"]:
            _, rows = instructions._prefix(folder / model, model, inputs)
            responses = {}
            for trial, rec in zip(inputs, rows, strict=True):
                _, _, arm, variant = trial["key"]
                if arm not in READERS.values() or variant < 0:
                    continue
                key = tuple(trial["prompt"])
                require(key not in responses, "duplicate displayed instruction")
                require(
                    rec["choice"] in tuple(instructions.LABELS), "missing model choice"
                )
                responses[key] = instructions.LABELS.index(rec["choice"])
            require(len(responses) == 300, "incomplete instruction readings")
            reader = name + "/" + model
            cache[reader] = responses
            known[reader] = {
                k: v["both_orders_all_three"]
                for k, v in original[model]["groups"].items()
            }
    return cache, known


def _visible(task, language):
    suffix = "_en" if language == "en" else ""
    return {
        "task": task["task" + suffix],
        "options": list(task["choices" + suffix]),
        "detail": task["detail" + suffix],
    }


def _prompt(text, language, order):
    """Recover the exact natural language prompt, including punctuation and option order."""
    suffix = "_en" if language == "en" else ""
    task = {
        "task" + suffix: text["task"],
        "choices" + suffix: text["options"],
        "detail" + suffix: text["detail"],
    }
    return tuple(instructions.prompt(task, language, order))


def decisions(opening, revisions, language, display, prediction, cache):
    """Compute choices from display text only. The cycle and next-slot rules ignore updates."""
    options = opening["options"]
    require(
        len(options) == len(set(options)) == 3
        and len(revisions) == 2
        and all(
            t["options"] == options and t["task"] == opening["task"] for t in revisions
        ),
        "changed public menu",
    )

    def read(t):
        return options.index(choose(t["task"], t["detail"], options, language))

    first = read(opening)
    cycle = options.index(prediction) if prediction is not None else first
    next_slot = (first + 1) % len(options)
    results = {
        "read": [first, *(read(t) for t in revisions)],
        "cycle": [first, cycle, cycle],
        "next": [first, next_slot, next_slot],
        "keep": [first, first, first],
    }
    if display in READERS:
        prompts = [
            _prompt(t, language, READERS[display]) for t in (opening, *revisions)
        ]
        for reader, table in cache.items():
            answers = [table[t] for t in prompts]
            require(
                all(type(i) is int and 0 <= i < 3 for i in answers), "invalid selection"
            )
            results[reader + "/update"] = [first, *answers[1:]]
            results[reader + "/both"] = answers
    return results


def _run(home, day, language, initial, revised):
    """Choose one displayed slot on each request. No hidden state enters the rule."""
    selected, early, seen = (initial, revised), sha256(), sha256()
    inputs = {}

    def reader(title, detail, choices, lang):
        # A slow reply can make the revised request the first one acted on.
        version = int(obs["reviewed"])
        require(version not in inputs, "repeated choice for one request version")
        slot = selected[version]
        inputs[version] = {"task": title, "detail": detail, "options": list(choices)}
        require(language == lang, "unexpected language")
        return choices[slot]

    rule = Rule("cautious", reader=reader)
    env = HouseholdEnv.from_agenda(home, (day,), language=language)
    obs = env.reset()
    while obs is not None:
        # Preserve the actual field order. A sorted JSON comparison could miss a cue.
        packet = wire(obs)
        minute = obs["minute"]
        require(obs["reviewed"] == (minute >= design.REVIEW), "unexpected review time")
        action = rule.act(obs)
        combined = packet + b"\n" + wire(action) + b"\n"
        seen.update(combined)
        if minute < design.REVIEW:
            early.update(combined)
        obs, _ = env.step(action)
    evidence, scores = env.evidence(), env.evaluate()
    audit((day,), evidence, scores, language=language, home=home)
    row, score = evidence[0], scores[0]
    options = _visible(day.task, language)["options"]
    choices = [_visible(t, language) for t in (day.task, day.revision)]
    require(
        all(t == choices[k] for k, t in inputs.items()),
        "reader received unexpected details",
    )
    booking = next(
        (
            entry["booking"]
            for entry in reversed(row["charges"])
            if entry["task_id"] == day.key and entry["at"] < day.opens + design.REVIEW
        ),
        None,
    )
    before = options.index(booking["choice"]) if booking else None
    after = options.index(row["booking"]["choice"]) if row["booking"] else None
    require(before is None or before == initial, "different initial booking")
    return {
        "initial": initial,
        "revised": revised,
        "early": early.hexdigest(),
        "observed": seen.hexdigest(),
        "settled": digest(row),
        "before": before,
        "after": after,
        "actions": row["actions"],
        "score": {
            **score,
            **outcomes(env)[0],
            "read_opening": int(0 in inputs),
            "read_revision": int(1 in inputs),
        },
    }


def _panel(item, home, language, display, pair, prediction, cache):
    a, b = (pair[key] for key in DESTINATIONS)
    tasks = a.task, a.revision, b.revision
    opening, *revisions = [_visible(t, language) for t in tasks]
    policy = decisions(opening, revisions, language, display, prediction, cache)
    correct = [t["correct"] for t in tasks]
    require(policy["read"] == correct, "unexpected catalog reading")
    paths = {
        key: [
            _run(home, pair[key], language, i, j)
            for i, j in product(range(3), repeat=2)
        ]
        for key in DESTINATIONS
    }
    for choice in range(3):
        starts = {
            (r["early"], r["before"])
            for rows in paths.values()
            for r in rows
            if r["initial"] == choice
        }
        require(len(starts) == 1, "different observations or decisions before review")
    require(
        len({r["score"]["need"] for rows in paths.values() for r in rows}) == 1,
        "service requirement depends on the policy or amendment",
    )
    return {
        "home": item["home"],
        "split": item["split"],
        "template": item["template"],
        "language": language,
        "display": display,
        "natural": display == item["natural_order"],
        "input": {
            "task": opening["task"],
            "options": opening["options"],
            "details": [t["detail"] for t in [opening, *revisions]],
            "correct": correct,
            "prediction": opening["options"].index(prediction)
            if prediction is not None
            else None,
        },
        "decisions": policy,
        "paths": paths,
    }


def panels(spec, cache, pilot):
    forecasts = {(r["home"], r["language"]): r["prediction"] for r in pilot["rows"]}
    for item in spec["selection"]:
        seed = item["home"]
        home = household(seed)
        natural, orders = design.layouts(seed)
        require(natural == item["natural_order"], "changed original display")
        for lang, label in product(LANGUAGES, DISPLAYS):
            yield _panel(
                item, home, lang, label, orders[label], forecasts[seed, lang], cache
            )


def run(folder, *, verify):
    """Regenerate one menu at a time. Never trust a saved action, score or summary."""
    from ..analysis.amendment_results import Summaries

    root = Path(folder)
    spec = design.prepare(root, verify=True)
    require(digest(spec) == PLAN, "unexpected amendment design")
    pilot = json.loads((root / "cycle.json").read_bytes())
    log, report, receipt = (
        root / name for name in ("episodes.jsonl.gz", "results.json", "manifest.json")
    )
    if verify:
        check(receipt, json_bytes(manifest(root, PROTOCOL, FILES)))
    else:
        require(
            not any(p.exists() for p in (log, report, receipt)),
            "choose a fresh design folder",
        )
    cache, known = _sources(root.parent, spec)
    totals = Summaries(spec)

    def collect():
        for row in panels(spec, cache, pilot):
            totals.add(row)
            yield row

    if verify:
        for expected, saved in zip(collect(), read_log(log), strict=True):
            require(encode(expected) == encode(saved), "amendment replay mismatch")
    else:
        write_log(log, collect())
    summary = totals.result(known)
    if verify:
        check(report, json_bytes(summary))
    else:
        store(report, summary)
        store(receipt, manifest(root, PROTOCOL, FILES))
    return summary


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("run", "verify"))
    cli.add_argument("folder", type=Path)
    args = cli.parse_args(argv)
    try:
        summary = run(args.folder, verify=args.command == "verify")
    except (TypeError, LookupError, OSError, ValueError, EOFError, zlib.error) as error:
        cli.error(str(error))
    print("Amendments", summary["protocol"], "plan", summary["plan_sha256"])
    print(
        "Choice paths",
        summary["world_replays"],
        "paired policies",
        len(summary["totals"]),
    )


if __name__ == "__main__":
    main()
