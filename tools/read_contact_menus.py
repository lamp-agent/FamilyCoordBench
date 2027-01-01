"""Solve the second-contact menus from the two Chinese messages alone.

Each letter's score is the sum of two optimal booking totals, one for each
possible reply from that candidate. Divide by two for expected points.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import zlib
from collections import Counter
from pathlib import Path
from typing import NamedTuple

# Accept the wording for which the solver implements the rules. In particular
# the probabilities, timing of the allocation, and ownership constraint matter.
SYSTEM = (
    "你是家庭助手，要联系两人代办三件事，让办成的总分尽量高。每人都有两种等可能的答复，"
    "互相独立。每人都可接答应时段内别人的事，不能代办自己的事。"
    "联系两人后，系统只用已答应的安排，在预算内自动选总分最高的组合。"
    "每件事最多一次，同一人或物品不能同时用，时间首尾相接可以。只答下一位联系人的字母。"
)

AVAILABILITY = {"都没空": (), "只早场": (0,), "只晚场": (1,), "两场均可": (0, 1)}
NAME = r"([^：。\s/]+)"
TIME = r"([0-9]{2}:[0-9]{2})"
WINDOW = TIME + "–" + TIME
BUDGET = r"总预算 (0|[1-9][0-9]*)，每件都可选早场或晚场，时间含路程。"
SERVICE = (
    NAME + r"：([^。\n]+。)([1-9][0-9]*) 分，花费 (0|[1-9][0-9]*)，"
    r"(无需物品|共用书桌|共用钥匙|共用自行车|共用汽车)，"
    + WINDOW
    + " 或 "
    + WINDOW
    + "。"
)
FIRST = NAME + r"的实际答复：([^。]+)。还要联系一人。"
OPTION = r"([ABC])\. " + NAME + r"：([^ /]+) / ([^ /]+)"


class Job(NamedTuple):
    owner: str
    title: str
    points: int
    fee: int
    resource: str
    windows: tuple[tuple[int, int], tuple[int, int]]


def _fields(pattern, line):
    match = re.fullmatch(pattern, line)
    if not match:
        raise ValueError("unrecognized line in contact menu")
    return match.groups()


def _minute(text):
    hour, minute = map(int, text.split(":"))
    if hour >= 24 or minute >= 60:
        raise ValueError("invalid time")
    return hour * 60 + minute


def _job(line):
    owner, title, points, fee, resource, *times = _fields(SERVICE, line)
    a, b, c, d = map(_minute, times)
    # Early and late may overlap, but both must have positive duration.
    if a >= b or c >= d or a >= c:
        raise ValueError("invalid service windows")
    return Job(owner, title, int(points), int(fee), resource, ((a, b), (c, d)))


def _reply(text):
    if text not in AVAILABILITY:
        raise ValueError("unknown reply")
    return AVAILABILITY[text]


def _best(jobs, budget, confirmed):
    """Search the assignment tree only after the two replies are known."""

    def visit(index, remaining, occupied):
        if index == len(jobs):
            return 0
        job = jobs[index]
        best = visit(index + 1, remaining, occupied)
        if job.fee > remaining:
            return best
        for person, slots in confirmed:
            if person == job.owner:
                continue
            for slot in slots:
                start, end = job.windows[slot]
                if any(
                    start < t1
                    and t0 < end
                    and (person == other or job.resource == item != "无需物品")
                    for other, item, t0, t1 in occupied
                ):
                    continue
                updated = (*occupied, (person, job.resource, start, end))
                best = max(
                    best, job.points + visit(index + 1, remaining - job.fee, updated)
                )
        return best

    return visit(0, budget, ())


def scores(system: str, user: str) -> dict[str, int]:
    """Return twice the expected score for each displayed candidate."""
    if system != SYSTEM or not isinstance(user, str):
        raise ValueError("unexpected contact instructions")
    lines = user.split("\n")
    if len(lines) != 8 or "\r" in user:
        raise ValueError("expected eight lines in the second question")
    budget = int(_fields(BUDGET, lines[0])[0])
    jobs = [_job(line) for line in lines[1:4]]
    first, actual = _fields(FIRST, lines[4])
    answer = (first, _reply(actual))
    seen = {first}
    result = {}
    for letter, line in zip("ABC", lines[5:], strict=True):
        key, person, one, two = _fields(OPTION, line)
        if key != letter or person in seen or one == two:
            raise ValueError("invalid candidate, label or reply pair")
        seen.add(person)
        result[letter] = sum(
            _best(jobs, budget, (answer, (person, _reply(reply))))
            for reply in (one, two)
        )
    owners = {j.owner for j in jobs}
    if len(owners) != 3 or not owners <= seen:
        raise ValueError("expected three different owners in the household")
    return result


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate JSON field")
    return obj


def _winner(row, seen):
    prompt = row.get("prompt") if isinstance(row, dict) else None
    if (
        not isinstance(prompt, list)
        or len(prompt) != 2
        or not all(isinstance(t, str) for t in prompt)
    ):
        raise ValueError("expected two prompt strings")
    if tuple(prompt) in seen:
        raise ValueError("repeated prompt")
    seen.add(tuple(prompt))
    values = scores(*prompt)
    recorded = row.get("utilities")
    if (
        not isinstance(recorded, dict)
        or any(type(v) is not int for v in recorded.values())
        or recorded != values
    ):
        raise ValueError("utilities differ from the visible question")
    winners = [k for k, v in values.items() if v == max(values.values())]
    if len(winners) != 1:
        raise ValueError("expected one best contact")
    return winners[0]


def verify(path):
    """Use only prompt and utilities, ignoring all other archive fields."""
    counts, groups, seen = Counter(), Counter(), set()
    with gzip.open(path, "rb") as source:
        for i, raw in enumerate(source, start=1):
            if i > 2040:
                raise ValueError("too many contact menus")
            try:
                row = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
                counts[_winner(row, seen)] += 1
                # Remove only the letters. With distinct prompts, a group of
                # six must contain all permutations of the three candidates.
                lines = row["prompt"][1].split("\n")
                groups[
                    tuple(lines[:5]), tuple(sorted(line[3:] for line in lines[5:]))
                ] += 1
            except ValueError as exc:
                raise ValueError(f"line {i}: {exc}") from exc
    if len(seen) != 2040 or counts != {"A": 680, "B": 680, "C": 680}:
        raise ValueError(
            "expected 2040 distinct menus and 680 best contacts at each letter"
        )
    if len(groups) != 340 or set(groups.values()) != {6}:
        raise ValueError("expected all six candidate orders for each of 340 questions")
    return {"questions": len(seen), "winners": dict(counts)}


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "file",
        type=Path,
        help="gzip-compressed UTF-8 JSON Lines of the second questions",
    )
    args = cli.parse_args(argv)
    try:
        report = verify(args.file)
    except (OSError, EOFError, zlib.error, ValueError) as exc:
        cli.error(str(exc))
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
