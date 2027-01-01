"""Pair actual assignments across three durations and both possible first replies."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from ..experiments import contacts
from ..experiments.boundary_cards import PHASES
from ..experiments.contact_boundary import PANEL
from ..experiments.contact_panel import _answers
from ..households.catalog import household, templates
from ..records import check, json_bytes
from . import contact_boundary as analysis
from .second_cards import _choices, _inspect, _presentations, _read, _require, _series
from .second_contact import ORDERS, REPLIES

PLAN = "ff0683dc190d16505100aaea3c258a6ad6f08678372697e8210be13f8c1cb672"
REFERENCES = (
    "most_available",
    "start_gap",
    "without_minute",
    "without_reply",
    "endpoint_matches",
)


def _witnesses(before, after, moved, seams):
    """Locate the lost bookings for the person who was best at the boundary."""

    def best(row):
        return max(
            row["options"], key=lambda o: sum(b["points"] for b in o["branches"])
        )

    previous = best(before)
    (current,) = [o for o in after["options"] if o["who"] == previous["who"]]
    examples = []
    for old, new in zip(previous["branches"], current["branches"], strict=True):
        _require(
            old["reply"] == new["reply"] and new["points"] <= old["points"],
            "changing ends alone cannot raise the best score",
        )
        if old["points"] == new["points"]:
            continue
        overlap = []
        booked = {(j, slot): person for j, slot, person in old["plan"]}
        for start, other, slot, minute in seams:
            a, b = booked.get((moved, start)), booked.get((other, slot))
            if not a or not b:
                continue
            tasks = before["tasks"]
            item = tasks[moved]["resource"]
            shared = item == tasks[other]["resource"] and item != "none"
            if a == b or shared:
                overlap.append(
                    {
                        "person": a if a == b else None,
                        "resource": item if shared else None,
                        "other": other,
                        "time": minute,
                    }
                )
        _require(overlap, "lost points need a conflicting assignment")
        examples.append(
            {
                "reply": old["reply"],
                "before": old["points"],
                "after": new["points"],
                "conflicts": overlap,
            }
        )
    _require(examples or best(after)["who"] == previous["who"], "unexplained switch")
    return examples


def _home(seed, rows, spec, menus, translations):
    profile = household(seed)
    people = {m["id"]: [m["name"], m["name_en"]] for m in profile["members"]}
    by_phase = {r["phase"]: r for r in rows}
    _require(len(rows) == 3 and by_phase.keys() == set(PHASES), "missing duration")
    first, budget = rows[0]["first"], rows[0]["card"]["budget"]
    moved = spec["selection"][str(seed)]["job"] - 1
    cases = []
    for phase in PHASES:
        row = by_phase[phase]
        _require(
            first == row["first"]
            and profile["split"] == row["split"]
            and row["card"]["budget"] == budget,
            "different first person, split or budget",
        )
        terms = _inspect(row, people, translations)
        for answer in REPLIES:
            displayed = [menus[seed, phase, answer, order] for order in ORDERS]
            (repeated,) = {r["in_source"] for r in displayed}
            cases.append(
                dict(_choices(row, answer, displayed, *terms), repeated=repeated)
            )

    # Both slots for one job get a new end. All other facts stay fixed.
    for i, case in enumerate(cases):
        baseline = cases[2 + i % 2]
        _require(
            case["reply"] == baseline["reply"]
            and case["lines"][4:] == baseline["lines"][4:],
            "reply or candidate changed",
        )
        for j, (task, original) in enumerate(
            zip(case["tasks"], baseline["tasks"], strict=True)
        ):
            delta = i // 2 - 1 if j == moved else 0
            slots = [(a, b + delta) for a, b in original["slots"]]
            _require(task == dict(original, slots=slots), "a second fact changed")

    # Each card can meet more than one other start. Keep the exact slots.
    tasks = cases[2]["tasks"]
    seams = [
        [own, other, index, start]
        for own, (_, end) in enumerate(tasks[moved]["slots"])
        for other, task in enumerate(tasks)
        if other != moved
        for index, (start, _) in enumerate(task["slots"])
        if end == start
    ]
    _require(
        seams
        and sorted([[f"j{j}", t] for _, j, _, t in seams])
        == spec["coincident_starts"][str(seed)],
        "boundary list changed",
    )
    return {
        "id": seed,
        "split": profile["split"],
        "people": people,
        "first": first,
        "budget": budget,
        "moved": moved,
        "seams": seams,
        "witnesses": [_witnesses(cases[i], cases[i + 2], moved, seams) for i in (2, 3)],
        "cases": cases,
    }


def build(root, *, answers=None, score=None):
    if score is not None and answers is None:
        raise ValueError("a score needs its original answer file")
    spec, menus, paths, controls = _read(Path(root) / "contact-boundary", plan=PLAN)
    indexed = {(r["home"], r["phase"], r["reply"], r["order"]): r for r in menus}
    _require(len(indexed) == len(menus) == 1152, "missing or repeated question")
    by_home = defaultdict(list)
    for path in paths:
        by_home[path["home"]].append(path)
    translations = {t["task"]: t["task_en"] for t in templates()}
    homes = [
        _home(seed, rows, spec, indexed, translations)
        for seed, rows in sorted(by_home.items())
    ]
    ids = list(_presentations(homes))

    def record(label, letters, report):
        return _series(
            menus,
            ids,
            label,
            letters,
            report,
            recount=analysis.summarize,
            extra="tables_correct",
        )

    series = [
        record(policy, list(analysis.control_choices(menus, policy)), controls[policy])
        for policy in REFERENCES
    ]
    if answers is not None:
        choices = _answers(menus, answers)
        report = PANEL.score_choices(spec, menus, paths, controls, choices)
        if score is not None:
            check(score, json_bytes(report))
        series.append(record("submission", choices, report))
    return {
        "homes": homes,
        "series": series,
        "orders": list(ORDERS),
        "system": contacts.SYSTEM,
        "questions": len(menus),
        "plan": PLAN,
    }
