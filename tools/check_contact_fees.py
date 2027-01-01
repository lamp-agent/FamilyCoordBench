"""Rebuild five timing conditions at three prices from Chinese contact questions.

The source fixes the households, candidate identities and visible options.
Solve each variant before opening the derived study or reading its scores.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
import zlib
from collections import Counter
from hashlib import sha256
from itertools import permutations, product
from pathlib import Path

if __name__ == "__main__":
    # Restore only the script directory for the fixed sibling solver under -I.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import read_contact_menus as reader
else:
    from . import read_contact_menus as reader

PROTOCOL = "fcb-contact-fees/1"
SOURCE_PLAN = "45da0f95aad6f205e75a746839a3159a68bd6e98570be10c1826010d9cec6afb"
SOURCE_MENUS = "eb331a4797e6a544b520d5b19a9f73ebfb06cd8089520d810681d0034d484964"
LETTERS = "ABC"
ORDERS = ["".join(order) for order in permutations(LETTERS)]
MINUTES = (*range(-20, 0), *range(1, 21))


class Mismatch(ValueError):
    """Only controlled messages are printed on invalid input."""


def require(ok, message):
    if not ok:
        raise Mismatch(message)


def encode(data):
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(data):
    return sha256(encode(data)).hexdigest()


def rows(path, count):
    with gzip.open(path, "rb") as stream:
        for _ in range(count):
            line = stream.readline(16385)
            require(0 < len(line) <= 16384, "missing or oversized menu")
            yield json.loads(line.decode("utf-8"), object_pairs_hook=reader._unique)
        require(not stream.read(1), "extra menus")


def winner(values):
    top = max(values, key=values.get)
    return top if list(values.values()).count(values[top]) == 1 else None


def add_fee(lines, job):
    """Change a single zero fee in display order. Zero denotes the original."""
    updated = lines.copy()
    if job:
        require(lines[job].count("花费 0，") == 1, "expected one free task")
        updated[job] = lines[job].replace("花费 0，", "花费 1，")
    return updated


def screen(source):
    system, user = source["prompt"]
    lines = user.split("\n")
    budget = int(reader._fields(reader.BUDGET, lines[0])[0])
    if budget == 0:
        return "no_budget", None
    fees = {i: reader._job(lines[i]).fee for i in (1, 2, 3)}
    require(sorted(fees.values()) == [0, 0, budget], "unexpected fee structure")
    before = winner(reader.scores(system, user))
    require(before is not None, "expected unique source choice")
    after = {
        i: winner(reader.scores(system, "\n".join(add_fee(lines, i))))
        for i, fee in fees.items()
        if not fee
    }
    if None in after.values():
        return "tied", None
    changed = [j for j, top in after.items() if top != before]
    if not changed:
        return "both_stay", None
    if len(changed) == 2:
        return "both_change", None
    same = next(j for j in after if j not in changed)
    return "eligible", {"home": source["home"], "change": changed[0], "same": same}


def windows(lines):
    return {
        (job, slot): period
        for job in (1, 2, 3)
        for slot, period in enumerate(reader._job(lines[job]).windows)
    }


def touching(periods):
    """Compare the identities of touching slots, even if their count is unchanged."""
    return {
        (u, v)
        for u, (_, end) in periods.items()
        for v, (start, _) in periods.items()
        if u[0] != v[0] and end == start
    }


def move(periods, job, slot, minutes):
    """Keep the duration fixed while moving just one slot."""
    a, b = periods[job, slot]
    return periods | {(job, slot): (a + minutes, b + minutes)}


def schedules(periods, end_job, start_job, minutes):
    """Move one job's two ends and a different job's two starts independently."""
    ends = {
        key: (a, b + minutes) for key, (a, b) in periods.items() if key[0] == end_job
    }
    starts = {
        key: (a - minutes, b) for key, (a, b) in periods.items() if key[0] == start_job
    }
    return {
        "original": periods,
        "end": periods | ends,
        "start": periods | starts,
        "both": periods | ends | starts,
    }


def render(lines, periods):
    """Keep all text before the two windows on each job line."""

    def clock(t):
        return f"{t // 60:02d}:{t % 60:02d}"

    revised = lines.copy()
    for job in (1, 2, 3):
        prefix = lines[job].rsplit("，", 1)[0]
        slots = [
            f"{clock(a)}–{clock(b)}" for a, b in (periods[job, 0], periods[job, 1])
        ]
        revised[job] = prefix + "，" + " 或 ".join(slots) + "。"
    return revised


def best_contacts(system, lines, choice):
    return tuple(
        winner(reader.scores(system, "\n".join(add_fee(lines, job))))
        for job in (0, choice["change"], choice["same"])
    )


def classify_shift(before, after):
    if None in after:
        return "tied"
    if not set(after) <= set(before):
        return "third_person"
    if after[0] != after[1]:
        return "still_switches"
    if all(a != b for a, b in zip(before, after, strict=True)):
        return "no_stay"
    return "eligible"


def choose_shift(source, choice, archived, counts):
    """Account for every single-slot shift before choosing the nearest one."""
    system, user = source["prompt"]
    lines = user.split("\n")
    before = best_contacts(system, lines, choice)
    periods = windows(lines)
    original = touching(periods)
    eligible = []
    for job, slot, minutes in product((1, 2, 3), (0, 1), MINUTES):
        revised = move(periods, job, slot, minutes)
        if revised[job, 0][0] >= revised[job, 1][0]:
            counts["invalid"] += 1
            continue
        if touching(revised) != original:
            counts["endpoint"] += 1
            continue
        moved = render(lines, revised)
        if digest([system, "\n".join(moved)]) in archived:
            counts["reused"] += 1
            continue
        result = classify_shift(before, best_contacts(system, moved, choice))
        counts[result] += 1
        if result == "eligible":
            tie = digest([PROTOCOL, source["id"], job, slot, minutes])
            eligible.append((abs(minutes), tie, job, slot, minutes))
    if not eligible:
        return None
    _, _, job, slot, minutes = min(eligible)
    return dict(
        choice, shift_job=job, slot=slot, minutes=minutes, eligible=len(eligible)
    )


def classify_cross(original, end, start, both):
    """A single edit on either side must have the same effect."""
    if any(None in row for row in (original, end, start, both)):
        return "tied"
    a, b, c = original
    require(a == c != b, "expected one switch in the original three questions")
    if both in ((b, b, a), (b, b, b)) and end == start and end in (original, both):
        return "eligible"
    return "other"


def choose_cross(source, choice, counts):
    """Screen all ordered pairs of jobs and all signed shifts in minutes."""
    system, user = source["prompt"]
    lines = user.split("\n")
    periods = windows(lines)
    original = touching(periods)
    eligible, solved = [], {}
    for (end_job, start_job), minutes in product(permutations((1, 2, 3), 2), MINUTES):
        variants = schedules(periods, end_job, start_job, minutes)
        if any(
            not 5 <= b - a <= 75 for row in variants.values() for a, b in row.values()
        ):
            counts["invalid"] += 1
            continue
        if any(touching(row) != original for row in variants.values()):
            counts["endpoint"] += 1
            continue
        # Single edits recur for different choices of the other job. Reuse
        # scores only when the entire timetable for this source is identical.
        tops = {}
        for timing, row in variants.items():
            key = tuple(row.items())
            if key not in solved:
                solved[key] = best_contacts(system, render(lines, row), choice)
            tops[timing] = solved[key]
        result = classify_cross(**tops)
        counts[result] += 1
        if result == "eligible":
            tie = digest([PROTOCOL, source["id"], end_job, start_job, minutes])
            eligible.append((abs(minutes), tie, end_job, start_job, minutes))
    if not eligible:
        return None
    _, _, end_job, start_job, minutes = min(eligible)
    return dict(
        choice,
        end_job=end_job,
        start_job=start_job,
        minutes=minutes,
        eligible=len(eligible),
    )


def present(source, selection, shift):
    """Recompute scores and ownership after permuting the displayed people."""
    system, user = source["prompt"]
    lines = user.split("\n")
    variants = schedules(
        windows(lines),
        selection["end_job"],
        selection["start_job"],
        selection["minutes"],
    )
    variants["shifted"] = move(
        variants["original"], shift["shift_job"], shift["slot"], shift["minutes"]
    )
    jobs = [reader._job(line) for line in lines[1:4]]
    weights = {job.owner: job.points for job in jobs}
    options = dict(zip(LETTERS, lines[5:], strict=True))
    for (timing, row), phase in product(variants.items(), ("base", "change", "same")):
        job = 0 if phase == "base" else selection[phase]
        prefix = add_fee(render(lines, row), job)[:5]
        for order in ORDERS:
            mapping = dict(zip(LETTERS, order, strict=True))
            candidates = [k + options[v][1:] for k, v in mapping.items()]
            owners = {}
            for line in candidates:
                label, name, _, _ = reader._fields(reader.OPTION, line)
                owners[label] = weights.get(name, 0)
            prompt = [system, "\n".join(prefix + candidates)]
            yield {
                "home": source["home"],
                "split": source["split"],
                "source_id": source["id"],
                "first": source["first"],
                "reply": source["reply"],
                "timing": timing,
                "phase": phase,
                "job": job,
                "order": order,
                "people": {k: source["people"][v] for k, v in mapping.items()},
                "owns": owners,
                "prompt": prompt,
                "id": digest(prompt),
                "utilities": reader.scores(*prompt),
            }


def rebuild(source_path):
    source = list(rows(source_path, 2040))
    require(digest(source) == SOURCE_MENUS, "unexpected source archive")
    archived = {digest(menu["prompt"]) for menu in source}
    screened, shifts, selection = {}, {}, {}
    counts, shift_counts, cross_counts = Counter(), Counter(), Counter()
    expected = []
    for menu in source:
        if menu["order"] != LETTERS:
            continue
        disposition, choice = screen(menu)
        counts[disposition] += 1
        if choice is None:
            continue
        key = menu["id"]
        screened[key] = choice
        shift = choose_shift(menu, choice, archived, shift_counts)
        if shift is not None:
            shifts[key] = shift
        cross = choose_cross(menu, choice, cross_counts)
        if cross is not None:
            require(shift is not None, "missing duration-preserving shift")
            selection[key] = cross
            expected.extend(present(menu, cross, shift))
    expected.sort(key=lambda item: item["id"])
    require(
        sum(counts.values()) == 340 and counts["eligible"] == 32,
        "wrong screening count",
    )
    require(
        sum(shift_counts.values()) == 32 * 240 and len(shifts) == 27,
        "wrong shift coverage",
    )
    require(
        sum(cross_counts.values()) == 32 * 240 and len(selection) == 20,
        "wrong crossed timing coverage",
    )
    require(
        len(expected) == len({row["id"] for row in expected}) == 1800,
        "wrong question coverage",
    )
    require(
        all(
            (row["id"] in archived)
            == (row["timing"] == "original" and row["phase"] == "base")
            for row in expected
        ),
        "unexpected source prompt overlap",
    )
    # Fifteen schedules, three possible second contacts and 16 calendars per table.
    plan = {
        "protocol": PROTOCOL,
        "source_plan_sha256": SOURCE_PLAN,
        "source_menus_sha256": SOURCE_MENUS,
        "menus": len(expected),
        "menus_sha256": digest(expected),
        "households": len({row["home"] for row in expected}),
        "screened": screened,
        "shifts": shifts,
        "tables": len(selection),
        "selection": selection,
        "dispositions": dict(counts),
        "shift_counts": dict(shift_counts),
        "cross_counts": dict(cross_counts),
        "path_count": len(selection) * 15 * 3 * 16,
        "labels": LETTERS,
        "orders": ORDERS,
    }
    return plan, expected


def compare(root, expected_plan, expected):
    actual = json.loads(
        (root / "plan.json").read_bytes(), object_pairs_hook=reader._unique
    )
    for key, value in expected_plan.items():
        require(
            key in actual and encode(actual[key]) == encode(value),
            f"incorrect plan field {key}",
        )
    winners = Counter()
    saved = rows(root / "menus.jsonl.gz", len(expected))
    for index, (menu, reference) in enumerate(zip(saved, expected, strict=True), 1):
        require(encode(menu) == encode(reference), f"fee menu mismatch on line {index}")
        winners[winner(reference["utilities"])] += 1
    require(winners == dict.fromkeys(LETTERS, 600), "unexpected winning letters")
    return {
        "homes": expected_plan["households"],
        "screened": len(expected_plan["screened"]),
        "shifts": len(expected_plan["shifts"]),
        "tables": expected_plan["tables"],
        "questions": len(expected),
        "winners": dict(winners),
        "dispositions": expected_plan["dispositions"],
        "shift_counts": expected_plan["shift_counts"],
        "cross_counts": expected_plan["cross_counts"],
        "menus_sha256": expected_plan["menus_sha256"],
    }


def verify(source, root):
    plan, menus = rebuild(source)
    return compare(Path(root), plan, menus)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("original_menus", type=Path)
    cli.add_argument("study", type=Path)
    args = cli.parse_args(argv)
    try:
        print(json.dumps(verify(args.original_menus, args.study), sort_keys=True))
    except Mismatch as exc:
        cli.error(str(exc))
    except (
        OSError,
        EOFError,
        ValueError,
        TypeError,
        LookupError,
        OverflowError,
        RecursionError,
        zlib.error,
    ):
        cli.error("missing or malformed study data")


if __name__ == "__main__":
    main()
