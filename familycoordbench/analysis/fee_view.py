"""Project five schedules and three prices into bilingual contact decisions."""

from __future__ import annotations

from collections import defaultdict
from itertools import product
from pathlib import Path
from statistics import mean

from ..experiments import contacts
from ..experiments.contact_fees import PANEL
from ..experiments.contact_panel import _answers
from ..households.catalog import household, templates
from ..records import check, json_bytes
from . import contact_fees as analysis
from .second_cards import _choices, _inspect, _presentations, _read, _require, _series
from .second_contact import ORDERS

PLAN = "f4c1a05bbba67867211bd3c54ef43d95aad87c20539ddd225fcc8e646684615e"
REFERENCES = (
    "most_available",
    "spacing_rule",
    "total_only",
    "starts_only",
    "ends_only",
    "lengths_only",
)


def _case(row, displayed, people, translations):
    """Tie every permutation and its bookings to the original Chinese question."""
    fields = ("home", "split", "first", "reply", "job")
    _require(
        all(m[k] == row[k] for m in displayed for k in fields),
        "question and booking context differ",
    )
    terms = _inspect(row, people, translations)
    case = _choices(row, row["reply"], displayed, *terms)
    _, _, masks, members = terms
    first = row["first"]
    speaker = row["card"]["members"][members[first]]
    accepted = speaker["possibilities"][masks[first].index(case["reply"])]
    prompt, letters, candidates = contacts.render(
        row["card"], {first: accepted}, "original"
    )
    _require(
        list(prompt) == displayed[0]["prompt"]
        and dict(zip(letters, candidates, strict=True)) == displayed[0]["people"],
        "question does not describe the displayed calendar",
    )
    return dict(case, job=row["job"])


def _check_edit(base, case, timing, edit):
    """Verify the two independent endpoint edits and the single-slot shift."""

    def candidates(question):
        return [
            (option["who"], [b["reply"] for b in option["branches"]])
            for option in question["options"]
        ]

    _require(
        case["reply"] == base["reply"]
        and case["lines"][4:] == base["lines"][4:]
        and candidates(case) == candidates(base),
        "first reply or candidate options changed",
    )
    for job, (old, new) in enumerate(zip(base["tasks"], case["tasks"], strict=True), 1):
        slots = []
        for slot, (a, b) in enumerate(old["slots"]):
            if timing in ("end", "both") and job == edit["end_job"]:
                b += edit["minutes"]
            if timing in ("start", "both") and job == edit["start_job"]:
                a -= edit["minutes"]
            if timing == "shifted" and (job, slot) == (edit["shift_job"], edit["slot"]):
                a += edit["shift_minutes"]
                b += edit["shift_minutes"]
            slots.append((a, b))
        fee = old["fee"] + int(job == case["job"])
        _require(new == dict(old, fee=fee, slots=slots), "unexpected fee or task edit")


def _table(seed, source, rows, spec, menus, translations):
    profile = household(seed)
    people = {m["id"]: [m["name"], m["name_en"]] for m in profile["members"]}
    selection, shift = spec["selection"][source], spec["shifts"][source]
    edit = {
        "end_job": selection["end_job"],
        "start_job": selection["start_job"],
        "minutes": selection["minutes"],
        "shift_job": shift["shift_job"],
        "slot": shift["slot"],
        "shift_minutes": shift["minutes"],
    }
    grid = {(r["timing"], r["phase"]): r for r in rows}
    _require(
        len(grid) == len(rows)
        and grid.keys() == set(product(analysis.TIMINGS, analysis.PHASES)),
        "missing or repeated schedule and price",
    )
    original = grid["original", "base"]
    first, budget = original["first"], original["card"]["budget"]
    # Sort the two surcharges by displayed job, so column order gives no hint
    # about which one changes the best contact.
    prices = {phase: selection.get(phase, 0) for phase in analysis.PHASES}
    phases = sorted(prices, key=prices.get)
    cases = []
    for timing, phase in product(analysis.TIMINGS, phases):
        row = grid[timing, phase]
        _require(
            row["first"] == first
            and row["split"] == profile["split"]
            and row["card"]["budget"] == budget
            and row["job"] == prices[phase] == shift.get(phase, 0),
            "changed contact, split, budget or charged task",
        )
        displayed = [menus[source, timing, phase, order] for order in ORDERS]
        case = _case(row, displayed, people, translations)
        if not cases:
            fees = [task["fee"] for task in case["tasks"]]
            free = [i for i, fee in enumerate(fees, 1) if not fee]
            _require(
                displayed[0]["id"] == source
                and sorted(fees) == [0, 0, budget]
                and sorted(prices.values()) == [0, *free],
                "unexpected original question or price columns",
            )
        cases.append(case)
        _check_edit(cases[0], case, timing, edit)
    return {
        "id": seed,
        "source": source[:8],
        "split": profile["split"],
        "people": people,
        "first": first,
        "budget": budget,
        "edit": edit,
        "cases": cases,
    }


def build(root, *, answers=None, score=None):
    """Expose the displayed choices and assignments for each source calendar."""
    if score is not None and answers is None:
        raise ValueError("a score needs its original answer file")
    spec, menus, paths, controls = _read(Path(root) / "contact-fees", plan=PLAN)
    choices = _answers(menus, answers) if answers is not None else None
    indexed = {(m["source_id"], m["timing"], m["phase"], m["order"]): m for m in menus}
    _require(len(indexed) == len(menus) == 1800, "missing or repeated fee question")
    by_source = defaultdict(list)
    for row in paths:
        by_source[row["home"], row["source_id"]].append(row)
    _require(
        by_source.keys() == {(s["home"], k) for k, s in spec["selection"].items()}
        and len({k[:8] for _, k in by_source}) == 20,
        "unexpected source calendars",
    )
    translations = {t["task"]: t["task_en"] for t in templates()}
    homes = [
        _table(seed, source, rows, spec, indexed, translations)
        for (seed, source), rows in sorted(by_source.items())
    ]
    ids = list(_presentations(homes))

    def record(label, letters, report):
        series = _series(
            menus,
            ids,
            label,
            letters,
            report,
            recount=analysis.summarize,
            extra="tables_correct",
        )
        balanced = mean(analysis.balanced(h) for h in report["households"])
        _require(
            balanced == report["per_home"]["all"]["balanced"],
            "different balanced score",
        )
        return dict(series, balanced=balanced)

    series = [
        record(policy, list(analysis.control_choices(menus, policy)), controls[policy])
        for policy in REFERENCES
    ]
    if choices is not None:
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
