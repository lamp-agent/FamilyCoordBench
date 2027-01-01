"""Freeze all six menu orders and both destinations for a public day-one amendment."""

from __future__ import annotations

import argparse
from dataclasses import asdict, replace
from hashlib import sha256
from itertools import permutations
from pathlib import Path

from ..households.catalog import SPLITS, public_task, reorder, seeds, variants
from ..records import check, digest, json_bytes, store
from ..world.agenda import REVIEW, schedule
from ..world.environment import PROTOCOL as WORLD
from . import amendment_cycle, instructions

PROTOCOL = "fcb-amendments/1"
DISPLAYS = tuple("".join(p) for p in permutations("012"))
READERS = {"012": "original", "120": "rotate"}
DESTINATIONS = ("scheduled", "other")
LANGUAGES = ("zh", "en")
CONTROLS = ("read", "cycle", "next", "keep")
STAGES = ("update", "both")
INPUTS = {
    "windows": "e7c5c73a4c9ae32c6835c5edebde2e7f186f1d83e9abd4dda84fa3b5806226a2",
    "linux": "9866d1005428e94df21b6cca48eb64bd37d8d6bfb46cc343bfcaba4a2352e5b2",
}
FILES = ("plan.json", "cycle.json")


def require(valid, message):
    if not valid:
        raise ValueError(message)


def layouts(home):
    """Preserve the scheduled instruction across every display permutation."""
    (day,) = schedule(home, 1, last="amend")
    base = variants(day.task["id"])
    require(len(base) == 3 and day.revision is not None, "expected three instructions")
    options = base[0]["choices"]
    natural = "".join(str(options.index(c)) for c in day.task["choices"])
    orders = {}
    for label in DISPLAYS:
        order = tuple(map(int, label))
        pool = [reorder(t, order) for t in base]
        require(
            {t["correct"] for t in pool} == {0, 1, 2}
            and all(public_task(t) == public_task(pool[0]) for t in pool)
            and all(len({t[k] for t in pool}) == 3 for k in ("detail", "detail_en")),
            "changed public terms or ambiguous instructions",
        )
        (initial,) = [t for t in pool if t["detail"] == day.task["detail"]]
        (scheduled,) = [t for t in pool if t["detail"] == day.revision["detail"]]
        (other,) = [t for t in pool if t not in (initial, scheduled)]
        orders[label] = {
            key: replace(day, task=initial, revision=revision)
            for key, revision in zip(DESTINATIONS, (scheduled, other), strict=True)
        }
    require(orders[natural]["scheduled"] == day, "missing original amendment")
    return natural, orders


def _homes():
    rows = []
    for split in SPLITS:
        for home in seeds(split):
            natural, orders = layouts(home)
            original = orders[natural]["scheduled"]
            require(original.task["split"] == split, "incorrect household split")
            rows.append(
                {
                    "home": home,
                    "split": split,
                    "template": original.task["id"],
                    "natural_order": natural,
                    "days_sha256": digest(
                        [
                            asdict(orders[label][side])
                            for label in DISPLAYS
                            for side in DESTINATIONS
                        ]
                    ),
                }
            )
    require(
        len(rows) == len({r["home"] for r in rows}) == 120
        and len({r["template"] for r in rows}) == 25,
        "public cohort changed",
    )
    return rows


def plan(pilot):
    rows = _homes()
    n = len(rows) * len(LANGUAGES) * len(DESTINATIONS)
    models = list(instructions.GGUF)
    return {
        "protocol": PROTOCOL,
        "world": WORLD,
        "question": "Can the assistant handle either change to an earlier booking?",
        "prior_evidence": (
            "Exploratory analysis of published model choices. The fixed revision cycle "
            "and the leave-one-household-out forecasts were examined before this plan."
        ),
        "cycle_sha256": digest(pilot),
        "day": 1,
        "condition": "amend",
        "review_minute": REVIEW,
        "selection": rows,
        "languages": list(LANGUAGES),
        "displays": list(DISPLAYS),
        "destinations": list(DESTINATIONS),
        "world_replays": n * len(DISPLAYS) * 9,
        "controls": {
            "read": "Read both visible instructions with the public catalog reader.",
            "cycle": "Read the opening. Use the leave-one-home-out prediction at review, keeping the first option when uncovered.",
            "next": "Read the opening. At review advance one slot in the displayed menu, wrapping after the third.",
            "keep": "Read the opening and keep that choice at review.",
        },
        "control_outcomes": n * len(DISPLAYS) * len(CONTROLS),
        "models": models,
        "archives": INPUTS,
        "instruction_protocol": instructions.PROTOCOL,
        "instruction_plan_sha256": digest(instructions.plan()),
        "model_displays": READERS,
        "stages": {
            "update": "Use the public reader at opening and the archived model reading on revision.",
            "both": "Use the archived model readings for both instructions.",
        },
        "model_outcomes": n * len(READERS) * len(models) * len(INPUTS) * len(STAGES),
        "assignment": (
            "One cautious rule, including its public reply reader, for all policies. "
            "Enumerate every pair of opening and revised menu choices in the simulator. "
            "Select paths only from the visible instruction choices, never from scores."
        ),
        "primary": {
            "comparison": "Read minus cycle. Keep all homes, including uncovered ones.",
            "unit": "Household. Average over the two languages and six displays within home.",
            "scheduled": "Clean delivery on the scheduled change.",
            "joint": "Clean delivery on both changes following identical pre-review actions and observations.",
            "denominator": "Require a service need on both sides. Report exclusions and the eligible household count.",
        },
        "secondary": [
            "Report the scheduled and alternate sides separately, the natural display, the two cyclic orders together and all six orders.",
            "Report clean service on neither, either or both sides, correct initial bookings, both clean after correct initial bookings, charges and refunds.",
            "Cross model, archive, stage and recorded order. Do not extrapolate to the four orders without measurements.",
            "Check paired results against the archived three-instruction tests and report differences in eligibility, choice and delivery.",
        ],
        "checks": [
            "One of twelve combinations must reproduce the original day in full.",
            "For each opening choice, the observations and actions before minute 14 must match across both destinations and all revised choices.",
            "Audit the ledger and settlement of each simulated day. Only public instructions, replies and choices reach the decision rule.",
            "Reconstruct each model selection from the full visible prompt in that menu order and verify all instruction records.",
        ],
        "uncertainty": {
            "method": "Paired percentile bootstrap on household differences. Report development and transfer separately and pooled.",
            "draws": 2000,
            "seed": 73,
            "interval": [2.5, 97.5],
            "sensitivity": "Also average equally across templates, grouping all households that use the same template.",
            "limits": "Repeated prompts and shared templates are dependent. Descriptive intervals only.",
        },
        "limits": (
            "A public synthetic intervention. Each policy knows an amendment will occur. "
            "The within-split cycle forecast can consult other public transfer homes. "
            "The models made text choices in isolation and did not operate the tools."
        ),
    }


def prepare(root, *, verify=False):
    root = Path(root)
    for name, pin in INPUTS.items():
        src = root.parent / ("linux-cpu" if name == "linux" else "") / "instructions"
        require(
            sha256((src / "manifest.json").read_bytes()).hexdigest() == pin,
            "changed instruction archive",
        )
        check(src / "plan.json", json_bytes(instructions.plan()))
    pilot = amendment_cycle.report()
    spec = plan(pilot)
    if not verify:
        root.mkdir(parents=True)
    for name, data in zip(FILES, (spec, pilot), strict=True):
        if verify:
            check(root / name, json_bytes(data))
        else:
            store(root / name, data)
    return spec


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("prepare", "verify"))
    cli.add_argument("folder", type=Path)
    args = cli.parse_args(argv)
    try:
        spec = prepare(args.folder, verify=args.command == "verify")
    except (KeyError, OSError, TypeError, ValueError) as error:
        cli.error(str(error))
    print("Plan SHA-256", digest(spec))
    print(
        spec["world_replays"],
        "possible choice paths across",
        len(spec["selection"]),
        "households",
    )


if __name__ == "__main__":
    main()
