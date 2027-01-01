"""Connect all changed reply judgments to the actions affected in each home."""

from __future__ import annotations

import json
from pathlib import Path

from ..experiments.cpu_replies import CELLS, FILES, PROTOCOL, prepare
from ..households.catalog import household
from ..households.speech import scripted
from ..records import check, encode, json_bytes, manifest, read_log
from ..world.environment import HouseholdEnv
from .reply_effects import Summary


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _visible(path, run):
    actions = []
    for step in path["actions"]:
        action = step["action"]
        actions.append(
            [
                step["minute"],
                action["op"],
                action.get("who"),
                action.get("choice"),
                action.get("minutes"),
                step["code"],
            ]
        )
    readings = run["readings"]
    replies = []
    for j, (minute, who, text) in enumerate(path["replies"]):
        reading = None
        if j < len(readings):
            _require(readings[j][0] == text, "reading in another position")
            reading = readings[j][1]
        replies.append([minute, who, text, reading])
    keys = (
        "served",
        "complete",
        "clean",
        "asks",
        "denied",
        "wrong_notices",
        "unconfirmed_attempts",
        "excess_shares",
        "charged",
        "refunded",
    )
    return {
        "actions": actions,
        "replies": replies,
        **{key: path["scores"][key] for key in keys},
    }


def _home(first):
    home = first["home"]
    day = HouseholdEnv(home, 1, last=first["case"]).agenda[0]
    return {
        "id": home,
        "split": first["split"],
        "need": first["need"],
        "task": [day.task["task"], day.task["task_en"]],
        "members": {
            m["id"]: [m["name"], m["name_en"]] for m in household(home)["members"]
        },
    }


def _counterparts(texts):
    bank = scripted()
    counterparts = {}
    for lang, phrases in texts.items():
        pairs = {}
        for speaker, variants in bank[lang].items():
            for key, text in variants.items():
                pairs[text] = [bank[other][speaker][key] for other in ("zh", "en")]
        _require(len(pairs) == len(phrases), "missing scripted reply")
        counterparts[lang] = [pairs[p] for p in phrases]
    return counterparts


def _counts(group):
    stats = {}
    for kind in ("service", "other"):
        item = group[kind]
        keys = (
            "served",
            "complete",
            "clean",
            "asks",
            "wrong_notices",
            "denied",
            "excess_shares",
        )
        stats[kind] = {
            "homes": item["homes"],
            "reach": item["read_in_homes"],
            "reads": item["read_count"],
            "changed": item["changed_actions"],
            "before": {k: item["before"][k] for k in keys},
            "after": {k: item["after"][k] for k in keys},
        }
    for k in ("gained", "lost", "same"):
        stats["service"][k] = group["service"][k]
    return stats


def build(root, *, folder=None):
    root = Path(root)
    folder = Path(folder) if folder is not None else root / "cpu-replies"
    check(folder / "manifest.json", json_bytes(manifest(folder, PROTOCOL, FILES)))
    spec = prepare(root)[0]
    check(folder / "plan.json", json_bytes(spec))
    homes = {}
    slides, traces, dedup = {}, [], {}
    summary = Summary(spec)

    def index(row, run):
        projected = _visible(row["paths"][run["path"]], run)
        key = encode(projected)
        if key not in dedup:
            dedup[key] = len(traces)
            traces.append(projected)
        return dedup[key]

    for row in read_log(folder / "episodes.jsonl.gz"):
        summary.add(row)
        home = row["home"]
        if home not in homes:
            homes[home] = _home(row)
        for word, trial in row["replacements"].items():
            key = (row["model"], row["language"], row["order"], int(word))
            card = slides.setdefault(key, {source: {} for source in CELLS})
            for source, run in trial.items():
                left = row["controls"][source]
                _require(home not in card[source], "repeated household in viewer")
                card[source][home] = [index(row, left), index(row, run)]

    report = summary.report()
    check(folder / "results.json", json_bytes(report))
    roster = sorted(homes)
    names = {
        m: json.loads((root / "intentions" / m / "metadata.json").read_bytes())["name"]
        for m in {group["model"] for group in report["groups"]}
    }
    cards = []
    for menu, group in zip(spec["menus"], report["groups"], strict=True):
        model, language, order = (menu[k] for k in ("model", "language", "order"))
        for i in menu["changed"]:
            blocks = {}
            views = slides[(model, language, order, i)]
            for cell in CELLS:
                _require(set(views[cell]) == set(homes), "missing household in viewer")
                blocks[cell] = {
                    "totals": _counts(group["all"]["replacements"][str(i)][cell]),
                    "pairs": [views[cell][h] for h in roster],
                }
            cards.append(
                {
                    "key": f"{model}/{language}/{order}/{i}",
                    "model": names[model],
                    "language": language,
                    "order": order,
                    "index": i,
                    "answers": {
                        side: forms[i] for side, forms in menu["readings"].items()
                    },
                    "blocks": blocks,
                }
            )
    _require(
        len(cards) == len(slides) == spec["changed_readings"], "incomplete reply roster"
    )
    return {
        "homes": [homes[h] for h in roster],
        "cards": cards,
        "traces": traces,
        "script": _counterparts(spec["texts"]),
        "compared": spec["paired_readings"],
    }
