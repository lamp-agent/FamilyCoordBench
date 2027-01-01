"""Independently rebuild the one-minute contact study from the public Chinese menus.

Only the original second-contact archive supplies the questions and candidates.
Read the new plan and answers after reconstructing the complete expected set.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import zlib
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import permutations
from pathlib import Path

if __name__ == "__main__":
    # Isolated Python omits the script directory. Only load the fixed sibling.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from read_contact_menus import _job, scores
else:
    from .read_contact_menus import _job, scores

PROTOCOL = "fcb-contact-boundary/1"
SOURCE = "eb331a4797e6a544b520d5b19a9f73ebfb06cd8089520d810681d0034d484964"
LETTERS = "ABC"
REPLIES = ("unavailable", "one_slot")


class Mismatch(ValueError):
    """Validation failures safe to report without printing untrusted values."""


def require(ok, message):
    if not ok:
        raise Mismatch(message)


def encode(data):
    return json.dumps(
        data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode()


def digest(data):
    return sha256(encode(data)).hexdigest()


def unique(items):
    result = dict(items)
    require(len(result) == len(items), "duplicate JSON field")
    return result


def rows(path, count):
    with gzip.open(path, "rb") as source:
        for _ in range(count):
            line = source.readline(16385)
            require(0 < len(line) <= 16384, "missing or oversized menu")
            yield json.loads(line.decode("utf-8"), object_pairs_hook=unique)
        require(not source.read(1), "extra menus")


def delays(lines):
    """A possible offset equals another task's start minus this task's end."""
    jobs = {i: _job(lines[i]) for i in range(1, 4)}
    for index, job in jobs.items():
        starts = {
            start
            for j, other in jobs.items()
            if index != j
            for start, _ in other.windows
        }
        offsets = {start - end for start in starts for _, end in job.windows}
        for minutes in sorted(offsets & set(range(5))):
            yield index, minutes


def extend(line, minutes):
    """Adjust both end times, leaving the starts and all other text intact."""

    def later(match):
        h, m = map(int, match.groups())
        hour, minute = divmod(60 * h + m + minutes, 60)
        require(0 <= hour < 24, "end time outside the day")
        return f"–{hour:02d}:{minute:02d}"

    result, edits = re.subn(r"–([0-9]{2}):([0-9]{2})", later, line)
    require(edits == 2, "expected two service windows")
    return result


def winner(values):
    top = max(values, key=values.get)
    return top if list(values.values()).count(values[top]) == 1 else None


def quartet(source, replies, job, minutes):
    """Test both replies under both schedules using the visible text only."""
    system, user = source["prompt"]
    original = user.split("\n")
    actual = source["reply"]
    other = next(r for r in REPLIES if r != actual)
    questions, targets = {}, {}
    for phase, extra in (("touch", minutes), ("overlap", minutes + 1)):
        lines = original.copy()
        lines[job] = extend(original[job], extra)
        for reply in REPLIES:
            lines[4] = replies[reply]
            prompt = [system, "\n".join(lines)]
            values = scores(*prompt)
            if phase == "touch" and reply == actual and values != source["utilities"]:
                return None
            top = winner(values)
            if top is None:
                return None
            targets[phase, reply] = top
            questions[phase, reply] = prompt

    changed = {targets["touch", actual], targets["overlap", actual]}
    same = {targets["touch", other], targets["overlap", other]}
    return (
        questions if len(changed) == 2 and len(same) == 1 and same <= changed else None
    )


def screen(originals):
    """Retain the original four-cell candidates before adding a gap."""
    by_home = defaultdict(list)
    replies = defaultdict(dict)
    for source in originals:
        if source["timing"] == "base":
            key = source["home"], source["panel"], source["value"]
            replies[key][source["reply"]] = source["prompt"][1].split("\n")[4]
    for source in originals:
        home = source["home"]
        answers = replies[home, source["panel"], source["value"]]
        lines = source["prompt"][1].split("\n")
        require(answers[source["reply"]] == lines[4], "inconsistent first reply")
        require(
            scores(*source["prompt"]) == source["utilities"],
            "incorrect original scores",
        )
        for job, minutes in delays(lines):
            items = quartet(source, answers, job, minutes)
            if items is not None:
                rank = minutes, digest([PROTOCOL, source["id"], job])
                by_home[home].append((rank, source, job, items))
    return by_home


def handoffs(lines):
    """Directed end-to-start coincidences across distinct jobs and slots."""
    windows = {i: _job(lines[i]).windows for i in range(1, 4)}
    return {
        (j, a, k, b)
        for j, ends in windows.items()
        for a, (_, end) in enumerate(ends)
        for k, starts in windows.items()
        if j != k
        for b, (start, _) in enumerate(starts)
        if end == start
    }


def with_gap(items, job):
    """Shorten the touching schedule by one minute before household selection."""
    result = items.copy()
    for reply in REPLIES:
        system, user = items["touch", reply]
        gap = user.split("\n")
        if any(end - start <= 1 for start, end in _job(gap[job]).windows):
            return None
        gap[job] = extend(gap[job], -1)
        overlap = items["overlap", reply][1].split("\n")
        if handoffs(gap) != handoffs(overlap):
            return None
        prompt = [system, "\n".join(gap)]
        if scores(*prompt) != scores(system, user):
            return None
        result["gap", reply] = prompt
    return result


def permute(source, items):
    for (phase, reply), (system, user) in items.items():
        lines = user.split("\n")
        candidates = dict(zip(LETTERS, lines[5:], strict=True))
        for order in permutations(LETTERS):
            lookup = dict(zip(LETTERS, order, strict=True))
            options = [dst + candidates[src][1:] for dst, src in lookup.items()]
            prompt = [system, "\n".join(lines[:5] + options)]
            yield {
                "home": source["home"],
                "split": source["split"],
                "source_id": source["id"],
                "phase": phase,
                "reply": reply,
                "order": "".join(order),
                "people": {k: source["people"][v] for k, v in lookup.items()},
                "prompt": prompt,
                "id": digest(prompt),
                "utilities": scores(*prompt),
            }


def rebuild(source_path):
    menus = list(rows(source_path, 2040))
    require(digest(menus) == SOURCE, "expected the frozen second-contact menus")
    originals = [m for m in menus if m["order"] == LETTERS]
    require(len(originals) == 340, "wrong number of original conditions")
    selection, expected = {}, {}
    quartets = screen(originals)
    require(sum(map(len, quartets.values())) == 44, "incorrect initial screen")
    for home, candidates in quartets.items():
        kept = []
        for rank, source, job, items in candidates:
            six = with_gap(items, job)
            if six is not None:
                kept.append((rank, source, job, six))
        if not kept:
            continue
        (minutes, _), source, job, items = min(kept, key=lambda x: x[0])
        selection[str(home)] = {
            "source_id": source["id"],
            "job": job,
            "minutes": minutes,
            "eligible": len(kept),
        }
        for menu in permute(source, items):
            key = menu["id"]
            require(key not in expected, "duplicate reconstructed question")
            expected[key] = menu
    require(
        len(expected) == 1152
        and len(selection) == 32
        and sum(r["eligible"] for r in selection.values()) == 41,
        "incomplete reconstruction",
    )
    return selection, expected


def compare(root, selection, expected):
    plan = json.loads((root / "plan.json").read_bytes(), object_pairs_hook=unique)
    require(plan["protocol"] == PROTOCOL, "unexpected boundary protocol")
    require(
        encode(plan["selection"]) == encode(selection), "incorrect household selection"
    )
    seen, winners = set(), Counter()
    for row in rows(root / "menus.jsonl.gz", len(expected)):
        key = row["id"]
        require(key in expected and key not in seen, "unknown or repeated question")
        seen.add(key)
        target = expected[key]
        for field, value in target.items():
            require(
                field in row and encode(row[field]) == encode(value),
                f"incorrect boundary field {field}",
            )
        winners[winner(target["utilities"])] += 1
    require(winners == dict.fromkeys(LETTERS, 384), "unbalanced answer letters")
    return {
        "homes": len(selection),
        "eligible": sum(v["eligible"] for v in selection.values()),
        "questions": len(seen),
        "selection_sha256": digest(selection),
        "winners": dict(winners),
    }


def verify(source, root):
    selection, expected = rebuild(source)
    return compare(Path(root), selection, expected)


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
