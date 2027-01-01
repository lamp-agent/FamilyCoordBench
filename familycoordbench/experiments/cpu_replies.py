"""Replay every changed scripted reply from the paired CPU measurements."""

from __future__ import annotations

import argparse
import json
import zlib
from hashlib import sha256
from itertools import product
from pathlib import Path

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
from ..world.audit import audit
from . import intentions
from . import pipeline as original

PROTOCOL = "fcb-cpu-replies/1"
PAIR = "f0027d2cbcd19f1ae76c0b24ce182dac31862e9cdd517c01df2d0f576cbf755f"
FILES = ("plan.json", "episodes.jsonl.gz", "results.json")
# First letter selects the task reader, second letter selects the reply reader.
CELLS = ("WW", "WL", "LW", "LL")
STACK = {"W": "windows", "L": "linux"}
OBSERVED = {"WW": "left", "LL": "right"}
METRICS = (
    "served",
    "complete",
    "clean",
    "assigned",
    "asks",
    "wrong_notices",
    "denied",
    "unconfirmed_attempts",
    "excess_shares",
    "charged",
    "refunded",
)


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _load(root, expected):
    folder = root / "pipeline"
    check(folder / "plan.json", json_bytes(original.plan()))
    check(
        folder / "manifest.json",
        json_bytes(manifest(folder, original.PROTOCOL, original.FILES)),
    )
    _require(
        sha256((folder / "manifest.json").read_bytes()).hexdigest() == expected,
        "unexpected pipeline archive",
    )
    sources, banks, cache = original._sources(root)
    check(folder / "sources.json", json_bytes(sources))
    _require(banks["script"] == original.scripted(), "script changed")
    rows = {}
    for row in read_log(folder / "episodes.jsonl.gz"):
        if row["source"] == "script":
            key = (row["home"], row["language"])
            _require(key not in rows, "repeated script day")
            rows[key] = row
    expected_keys = set(product((h["home"] for h in original.cohort()), original.LANGS))
    _require(rows.keys() == expected_keys, "missing script day")
    return cache, rows


def _scripts(bank):
    forms = {}
    for language, voices in bank.items():
        texts = sorted(text for style in voices.values() for text in style.values())
        _require(len(texts) == len(set(texts)) == 24, "unexpected scripted texts")
        forms[language] = texts
    return forms


def contexts():
    return product(original.GGUF, original.LANGS, original.ORDERS)


def _menu(model, language, order, texts, caches):
    readings = {}
    for side, cache in caches.items():
        replies = cache[model][1]
        readings[side] = [replies[language, text, order] for text in texts]
        _require(
            all(r in intentions.CLASSES for r in readings[side]), "unknown reply class"
        )
    changed = [
        i
        for i, pair in enumerate(zip(readings["W"], readings["L"], strict=True))
        if pair[0] != pair[1]
    ]
    return {
        "model": model,
        "language": language,
        "order": order,
        "readings": readings,
        "changed": changed,
    }


def prepare(root):
    """Bind the replay to the measured pair without loading weights or making calls."""
    root = Path(root)
    pair = (root / "cpu-comparison/comparison.json").read_bytes()
    _require(sha256(pair).hexdigest() == PAIR, "unexpected CPU comparison")
    pins = json.loads(pair)["pipeline_manifest_sha256"]
    caches, archived = {}, {}
    for cell, side in OBSERVED.items():
        path = root if cell == "WW" else root / "linux-cpu"
        caches[cell[0]], archived[cell] = _load(path, pins[side])
    forms = _scripts(original.scripted())
    menus = [
        _menu(m, lang, order, forms[lang], caches) for m, lang, order in contexts()
    ]
    homes = original.cohort()
    changes = sum(len(menu["changed"]) for menu in menus)
    spec = {
        "protocol": PROTOCOL,
        "analysis": "Exploratory. The CPU outcomes and an English reply were examined before this study.",
        "scope": "All scripted replies, both menu orders and both languages. One day per public home.",
        "comparison_sha256": PAIR,
        "pipeline_manifest_sha256": pins,
        "sources": STACK,
        "cells": list(CELLS),
        "cell_order": "Instruction source followed by reply source. WW and LL are measured tables.",
        "swap": "For one exact text, use the other reply table on every reading in that condition.",
        "instruments": "Recompute actions from saved decisions. No new model calls.",
        "unit": "For each model, language and order compare within each household.",
        "uncertainty": {
            "draws": 2000,
            "seed": 73,
            "interval": [2.5, 97.5],
            "strata": list(original.SPLITS),
        },
        "metrics": list(METRICS),
        "homes": homes,
        "texts": forms,
        "menus": menus,
        "paired_readings": sum(len(forms[m["language"]]) for m in menus),
        "changed_readings": changes,
        "baseline_runs": len(menus) * len(homes) * len(CELLS),
        "replacement_runs": changes * len(homes) * len(CELLS),
    }
    return spec, caches, archived


class _Readings:
    """Record only actual lookups by the original policy, in order."""

    def __init__(self, table, language, order, texts, alternate=None):
        self.table = table
        self.language = language
        self.order = order
        self.lookup = {text: i for i, text in enumerate(texts)}
        self.alternate = alternate
        self.events = []

    def __getitem__(self, key):
        lang, text, order = key
        _require(
            lang == self.language and order == self.order and text in self.lookup,
            "unexpected reply lookup",
        )
        index = self.lookup[text]
        value = self.table[key]
        if self.alternate is not None and index == self.alternate[0]:
            _require(value != self.alternate[1], "expected a changed classification")
            value = self.alternate[1]
        self.events.append([index, value])
        return value


def _check_original(reference, index, first, path, log):
    run = reference["runs"][index]
    target = reference["paths"][run["path"]]
    _require(
        first == reference["first"]
        and path["scores"]["need"] == reference["need"]
        and path["trace_sha256"] == target["trace_sha256"]
        and [a["action"] for a in path["actions"]] == target["actions"]
        and {key: path["scores"][key] for key in original.METRICS} == target["scores"]
        and log["choices"] == run["choices"]
        and log["replies"] == run["replies"],
        "unmodified run differs from archived pipeline",
    )


def _play(home, menu, cell, cache, texts, bank, swap=None):
    model, language, order = (menu[k] for k in ("model", "language", "order"))
    tasks = cache[cell[0]][model][0]
    replies = cache[cell[1]][model][1]
    alternate = None
    if swap is not None:
        other = "W" if cell[1] == "L" else "L"
        alternate = (swap, menu["readings"][other][swap])
    reader = _Readings(replies, language, order, texts, alternate)
    agent, log = original._policy(
        model + "/both", order, language, {model: (tasks, reader)}
    )
    trace, env = original.record(
        home["home"], 1, agent, last=home["case"], language=language, bank=bank
    )
    (turn,) = trace["turns"]
    evidence, scores = env.evidence(), env.evaluate()
    audit(env.agenda, evidence, scores, language=language)
    (day,) = evidence
    (score,) = scores
    _require([value for _, value in reader.events] == log["replies"], "missing reply")
    _require(turn["actions"] == [a["action"] for a in day["actions"]], "missing action")
    # The final transaction and receipt fields are outcomes, never policy inputs.
    path = {
        "trace_sha256": digest(trace),
        "actions": day["actions"],
        "scores": score,
        "booking": day["booking"],
        "replies": [
            [e["minute"], e["member"], reader.lookup[e["text"]]]
            for e in day["events"]
            if e["type"] == "reply"
        ],
    }
    return turn["first"], path, log, reader.events


def _episode(home, menu, texts, caches, archived, bank, index):
    language = menu["language"]
    key = home["home"], language
    paths = []
    before = archived["WW"][key]
    initial, need = before["first"], before["need"]

    def run(cell, replacement=None):
        first, path, log, readings = _play(
            home, menu, cell, caches, texts, bank, replacement
        )
        _require(
            first == initial and path["scores"]["need"] == need,
            "unmatched initial conditions",
        )
        if cell in OBSERVED and replacement is None:
            _check_original(archived[cell][key], index, first, path, log)
        if path not in paths:
            paths.append(path)
        return {
            "path": paths.index(path),
            "readings": readings,
            "choices": log["choices"],
        }

    controls = {cell: run(cell) for cell in CELLS}
    trials = {str(i): {cell: run(cell, i) for cell in CELLS} for i in menu["changed"]}
    return dict(
        **home,
        model=menu["model"],
        language=language,
        order=menu["order"],
        first=initial,
        need=need,
        paths=paths,
        controls=controls,
        replacements=trials,
    )


def _episodes(spec, caches, archive):
    original_index = {
        tuple(pair): i for i, pair in enumerate(original.plan()["run_order"])
    }
    bank = original.scripted()
    for menu in spec["menus"]:
        language = menu["language"]
        idx = original_index[menu["model"] + "/both", menu["order"]]
        for home in spec["homes"]:
            yield _episode(
                home, menu, spec["texts"][language], caches, archive, bank, idx
            )
        print(
            "Replayed",
            menu["model"],
            language,
            menu["order"],
            len(menu["changed"]),
            "changed replies",
            flush=True,
        )


def run(root, folder, *, verify=False):
    from ..analysis.reply_effects import Summary

    spec, caches, archive = prepare(root)
    folder = Path(folder)
    if verify:
        check(folder / "manifest.json", json_bytes(manifest(folder, PROTOCOL, FILES)))
        check(folder / "plan.json", json_bytes(spec))
    else:
        folder.mkdir(parents=True)
        store(folder / "plan.json", spec)
    paired = Summary(spec)
    path = folder / "episodes.jsonl.gz"
    feed = _episodes(spec, caches, archive)
    if verify:
        for actual, saved in zip(feed, read_log(path), strict=True):
            _require(encode(actual) == encode(saved), "reply replay differs")
            paired.add(actual)
    else:

        def generate():
            for record in feed:
                paired.add(record)
                yield record

        write_log(path, generate())
    results = paired.report()
    if verify:
        check(folder / "results.json", json_bytes(results))
    else:
        store(folder / "results.json", results)
        store(folder / "manifest.json", manifest(folder, PROTOCOL, FILES))
    return results


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("run", "verify"))
    cli.add_argument("folder", type=Path)
    cli.add_argument("--root", type=Path, default=Path("results"))
    args = cli.parse_args(argv)
    try:
        results = run(args.root, args.folder, verify=args.command == "verify")
    except (OSError, ValueError, LookupError, TypeError, EOFError, zlib.error) as error:
        cli.error(str(error))
    print(
        results["runs"],
        "household runs,",
        results["changes"],
        "changed reply classifications",
    )


if __name__ == "__main__":
    main()
