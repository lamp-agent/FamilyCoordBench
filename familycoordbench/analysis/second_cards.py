"""Project the frozen second-contact paths into bilingual decisions and actual assignments."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from ..experiments import contacts
from ..experiments import second_contact as experiment
from ..households.catalog import household, templates
from ..joint.audit import Certifier
from ..records import check, digest, json_bytes, read_log
from .second_contact import LABELS, ORDERS, control_choices, key, summarize

# Published before collecting choices. A different design requires a separate projection.
PLAN = "45da0f95aad6f205e75a746839a3159a68bd6e98570be10c1826010d9cec6afb"
REFERENCES = ("most_available", "first_letter", "original_times")


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _read(root, *, plan=PLAN):
    spec = json.loads((root / "plan.json").read_bytes())
    _require(digest(spec) == plan, "expected the published second-contact plan")
    check(root / "plan.json", json_bytes(spec))
    menus = list(read_log(root / "menus.jsonl.gz"))
    paths = list(read_log(root / "paths.jsonl.gz"))
    _require(
        digest(menus) == spec["menus_sha256"] and digest(paths) == spec["paths_sha256"],
        "question or path differs from the published study",
    )
    controls = json.loads((root / "controls.json").read_bytes())
    _require(digest(controls) == spec["controls_sha256"], "unexpected rule outcomes")
    check(root / "controls.json", json_bytes(controls))
    return spec, menus, paths, controls


def _terms(card, translations):
    offers, tasks = {}, []
    for index, job in enumerate(card["jobs"]):
        options = [o for o in card["offers"] if o["job"] == job["id"]]
        (fee_resource,) = {(o["fee"], o["resource"]) for o in options}
        windows = sorted({(o["start"], o["end"]) for o in options})
        _require(
            len(windows) == 2 and job["id"] == f"j{index}", "unexpected task or windows"
        )
        for offer in options:
            slot = windows.index((offer["start"], offer["end"]))
            offers[offer["id"]] = [index, slot, offer["who"]]
        tasks.append(
            {
                "title": [job["title"], translations[job["title"]]],
                "owner": job["owner"],
                "points": job["weight"],
                "fee": fee_resource[0],
                "resource": fee_resource[1],
                "slots": windows,
            }
        )
    return tasks, offers


def _branch(rows, slot, who, mask, offers, tasks, members):
    """Collapse only the two uncontacted people's calendar bits."""
    matching = [r for r in rows if r["state"][members[who]] == slot]
    _require(len(matching) == 4, "expected four calendars per observed reply pair")
    (plan,) = {
        (tuple(r["actions"][-1]["offers"]), r["points"], r["fee"]) for r in matching
    }
    keys, points, fee = plan
    assigned = [offers[k] for k in keys]
    assigned.sort(key=lambda v: (tasks[v[0]]["slots"][v[1]], v[0]))
    _require(
        sum(tasks[j]["points"] for j, _, _ in assigned) == points
        and sum(tasks[j]["fee"] for j, _, _ in assigned) == fee,
        "assignment does not account for points and fees",
    )
    return {"reply": mask, "points": points, "fee": fee, "plan": assigned}


def _question(record, answer, menus, tasks, offers, masks, members):
    home, panel, value, timing = (
        record[k] for k in ("home", "panel", "value", "timing")
    )
    displayed = [menus[home, panel, value, answer, timing, order] for order in ORDERS]
    return dict(
        panel=0 if panel == "low" else 1,
        value=value,
        **_choices(record, answer, displayed, tasks, offers, masks, members),
    )


def _choices(record, answer, displayed, tasks, offers, masks, members):
    """Project an observed first reply into candidates under all six orders."""
    original = displayed[0]
    speaker = original["first"]
    (bit,) = [
        i
        for i, mask in enumerate(masks[speaker])
        if bool(mask) == (answer == "one_slot")
    ]
    observed = masks[speaker][bit]
    choices = []
    lines = original["prompt"][1].split("\n")
    _require(len(lines) == 8, "expected a complete question")
    for label in LABELS:
        who = original["people"][label]
        compatible = [
            r for r in record["branches"][who] if r["state"][members[speaker]] == bit
        ]
        branches = [
            _branch(compatible, k, who, m, offers, tasks, members)
            for k, m in enumerate(masks[who])
        ]
        choices.append({"who": who, "branches": branches})
    # Reconstruct every permutation as the reader will see it in the browser.
    for order, row in zip(ORDERS, displayed, strict=True):
        suffix = []
        for letter, original_letter in zip(LABELS, order, strict=True):
            pos = LABELS.index(original_letter)
            item = choices[pos]
            _require(
                row["people"][letter] == item["who"]
                and row["utilities"][letter]
                == sum(b["points"] for b in item["branches"]),
                "order does not preserve identity and expected points",
            )
            suffix.append(letter + lines[5 + pos][1:])
        prompt = [contacts.SYSTEM, "\n".join(lines[:5] + suffix)]
        _require(
            row["prompt"] == prompt and row["id"] == digest(prompt),
            "visible text changed",
        )
    return {
        "reply": observed,
        "options": choices,
        "tasks": tasks,
        "lines": lines,
    }


def _inspect(record, people, translations):
    """Recheck every branch before exposing its allocation."""
    card = record["card"]
    mask_lookup = {
        name: sum(1 << slot for slot in slots)
        for slots, name in contacts.PERIODS.items()
    }
    checker = Certifier(card)
    names, _, replies = contacts._projection(card)
    _require(names == {k: v[0] for k, v in people.items()}, "unknown household names")
    masks = {
        m["id"]: [mask_lookup[replies[m["id"], tuple(o)]] for o in m["possibilities"]]
        for m in card["members"]
    }
    for branch in record["branches"].values():
        checker.verify(branch)
    tasks, offers = _terms(card, translations)
    return tasks, offers, masks, checker.index


def _household(seed, rows, spec, menus, translations):
    profile = household(seed)
    people = {m["id"]: [m["name"], m["name_en"]] for m in profile["members"]}
    first = rows[0]["first"]
    initial_budget = rows[0]["card"]["budget"]
    schedule = spec["support"]["eligible"][str(seed)]["delay"]
    cases = []
    for record in rows:
        card = record["card"]
        _require(
            first == record["first"]
            and profile["split"] == record["split"]
            and card["budget"] == initial_budget,
            "unexpected household or budget",
        )
        tasks, offers, masks, members = _inspect(record, people, translations)
        for answer in record["replies"]:
            item = _question(record, answer, menus, tasks, offers, masks, members)
            timing = record["timing"]
            item["moved"] = -1 if timing == "base" else int(schedule[timing][1:])
            cases.append(item)
    # Label shifts by the task they affect. Do not reveal which shift changes the answer.
    cases.sort(key=lambda c: (c["moved"], c["panel"], c["value"], c["reply"]))
    _require(
        len(cases) == 10
        and cases[7]["moved"] == -1
        and 0 <= cases[8]["moved"] < cases[9]["moved"],
        "expected eight original cases and two different delays",
    )
    (base,) = [
        k
        for k, c in enumerate(cases[:8])
        if c["panel"] == cases[8]["panel"]
        and c["reply"] == cases[8]["reply"]
        and c["value"] == cases[8]["value"]
    ]
    delay = schedule["minutes"]
    for case in cases[8:]:
        original = cases[base]
        _require(
            all(original[k] == case[k] for k in ("value", "reply", "panel")),
            "a different setting was used for the delay",
        )
        for j, (a, b) in enumerate(zip(original["tasks"], case["tasks"], strict=True)):
            delta = delay if j == case["moved"] else 0
            windows = [a["slots"][0], tuple(t + delta for t in a["slots"][1])]
            _require(dict(a, slots=windows) == b, "expected one shifted late slot")
    return {
        "id": seed,
        "split": profile["split"],
        "people": people,
        "first": first,
        "budget": initial_budget,
        "base": base,
        "delay": delay,
        "cases": cases,
    }


def _presentations(homes):
    for home in homes:
        for case in home["cases"]:
            lines = case["lines"]
            for order in ORDERS:
                tail = [
                    label + lines[5 + LABELS.index(key)][1:]
                    for label, key in zip(LABELS, order, strict=True)
                ]
                yield digest([contacts.SYSTEM, "\n".join(lines[:5] + tail)])


def _series(
    menus, ids, label, choices, score, *, recount=summarize, extra="timing_correct"
):
    """Bind each letter to a visible question, never to a position in a file."""
    report = recount(menus, choices)
    _require(
        all(report[k] == score[k] for k in ("totals", "households")),
        "choices do not reproduce the supplied score",
    )
    by_id = {m["id"]: k for m, k in zip(menus, choices, strict=True)}
    _require(len(set(ids)) == len(ids) and set(ids) == by_id.keys(), "missing question")
    metrics = (
        "correct",
        "perfect_homes",
        "stable",
        "all_orders_correct",
        extra,
    )
    return {
        "kind": label,
        "letters": "".join(by_id[k] for k in ids),
        "counts": {k: report["totals"]["all"][k] for k in metrics},
    }


def build(root, *, answers=None, score=None):
    """Reveal only A/B/C choices from an optional, complete local submission."""
    if score is not None and answers is None:
        raise ValueError("a score needs its original answer file")
    spec, menus, paths, controls = _read(Path(root) / "second-contact")
    lookup = {key(m): m for m in menus}
    _require(len(lookup) == len(menus), "repeated question")
    by_home = defaultdict(list)
    for row in paths:
        by_home[row["home"]].append(row)
    translations = {t["task"]: t["task_en"] for t in templates()}
    homes = [
        _household(seed, rows, spec, lookup, translations)
        for seed, rows in sorted(by_home.items())
    ]
    _require(
        len(homes) == 34 and len(menus) == len(homes) * 60,
        "incomplete set of households",
    )
    ids = list(_presentations(homes))
    series = [
        _series(
            menus, ids, policy, list(control_choices(menus, policy)), controls[policy]
        )
        for policy in REFERENCES
    ]
    if answers is not None:
        choices = experiment._answers(menus, answers)
        report = experiment.score_choices(spec, menus, paths, controls, choices)
        if score is not None:
            check(score, json_bytes(report))
        series.append(_series(menus, ids, "submission", choices, report))
    return {
        "homes": homes,
        "series": series,
        "orders": list(ORDERS),
        "system": contacts.SYSTEM,
        "questions": len(menus),
        "plan": PLAN,
    }
