"""Probe start-time shortcuts and repeated payoff patterns in the second-contact panel."""

from __future__ import annotations

import argparse
import re
import zlib
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from ..records import check, digest, json_bytes, read_log, store
from . import second_contact as reference

PROTOCOL = "fcb-contact-patterns/1"
SOURCE = "eb331a4797e6a544b520d5b19a9f73ebfb06cd8089520d810681d0034d484964"
POLICY = "start_gap"
START = re.compile(r"([0-9]{2}):([0-9]{2})–")
SCORE = re.compile(r"([1-4]) 分，")


def _profile(replies):
    """Identify the four visible types without using early vs late."""
    both, absent = "两场均可" in replies, "都没空" in replies
    if both:
        return "b" if absent else "c"
    return "d" if absent else "a"


def shortcut(message, *, use_gap=True):
    """Choose from the question alone. End times, prices and shared items are ignored."""
    _, one, two, three, first, *options = message.splitlines()
    owners, delayed = {}, False
    for line in (one, two, three):
        weight = int(SCORE.search(line)[1])
        owners[line.partition("：")[0]] = weight
        if use_gap and weight == 2:
            early, late = (int(h) * 60 + int(m) for h, m in START.findall(line))
            delayed = late - early > 25
    priority = "cabd"
    if "都没空" in first:
        priority = "acbd" if 1 in owners.values() else "cbad"
    ranks = {}
    for line in options:
        letter, _, offer = line.partition(". ")
        person, _, replies = offer.partition("：")
        owned = owners.get(person, 0)
        ranks[letter] = (
            not (delayed and owned in (1, 4)),
            priority.index(_profile(replies)),
            owned,
        )
    return min(ranks, key=ranks.get)


def _signature(row):
    # Roles have distinct owners. The same person's job can be worth one or four.
    names = {row["value"]: "variable", 2: "two", 3: "three", 0: "none"}
    scores = tuple(
        sorted(
            (names[points], row["utilities"][k]) for k, points in row["owns"].items()
        )
    )
    return row["panel"], row["value"], row["reply"], row["timing"], scores


def _groups(menus, *, timed):
    by_home = defaultdict(list)
    splits = {}
    for row in menus:
        if row["order"] == "ABC" and (timed or row["timing"] == "base"):
            home = row["home"]
            splits[home] = row["split"]
            by_home[home].append(_signature(row))
    patterns = {h: digest(sorted(items)) for h, items in by_home.items()}
    if len(patterns) != 34 or any(
        len(rows) != (10 if timed else 8) for rows in by_home.values()
    ):
        raise ValueError("incomplete structure comparison")
    groups = {
        s: Counter(p for h, p in patterns.items() if s == splits[h])
        for s in reference.SPLITS
    }
    overlap = [
        h for h, p in patterns.items() if splits[h] == "transfer" and p in groups["dev"]
    ]
    return {
        "distinct": len(set(patterns.values())),
        "by_split": {k: len(v) for k, v in groups.items()},
        "largest": max(Counter(patterns.values()).values()),
        "matched_transfer_homes": sorted(overlap),
        "by_home": {str(h): p for h, p in sorted(patterns.items())},
    }


def weighting(base, policies):
    """Supplementary means. Each split uses only its own observed structures."""

    def points(name):
        return {
            r["home"]: (r["split"], r["basic_points"], r["basic_calendars"])
            for r in policies[name]["households"]
        }

    fixed = points("fixed")
    result = []
    for policy in sorted(policies.keys() - {"fixed"}):
        stats = points(policy)
        if set(stats) != set(fixed) or {str(h) for h in stats} != set(base["by_home"]):
            raise ValueError("unmatched policy")
        for split in reference.SPLITS:
            grouped = defaultdict(list)
            for h, (panel, score, n) in stats.items():
                other, reference_score, m = fixed[h]
                if n != 384 or n != m or other != panel:
                    raise ValueError("unmatched basic calendars")
                if panel == split:
                    grouped[base["by_home"][str(h)]].append(
                        (score - reference_score) / n
                    )
            result.append(
                {
                    "policy": policy,
                    "split": split,
                    "patterns": len(grouped),
                    "homes": sum(map(len, grouped.values())),
                    "per_home": mean(v for values in grouped.values() for v in values),
                    "per_pattern": mean(mean(values) for values in grouped.values()),
                }
            )
    return result


def report(root):
    menus = list(read_log(Path(root) / "menus.jsonl.gz"))
    if digest(menus) != SOURCE:
        raise ValueError("expected the frozen second-contact questions")
    controls = {
        name: reference.summarize(menus, reference.control_choices(menus, name))
        for name in ("profile_rank", "owner_rank", "fixed")
    }
    if list(reference.control_choices(menus, "owner_rank")) != [
        shortcut(m["prompt"][1], use_gap=False) for m in menus
    ]:
        raise ValueError("different owner rule")
    choices = [shortcut(m["prompt"][1]) for m in menus]
    controls[POLICY] = reference.summarize(menus, choices)
    base, complete = (_groups(menus, timed=t) for t in (False, True))
    return {
        "protocol": PROTOCOL,
        "source_menus_sha256": SOURCE,
        "status": "Supplementary diagnostic chosen after inspection of the public design.",
        "pattern": "Ordered scores by calendar, value, first answer, timing and task ownership role.",
        "comparison": "Mean points per basic calendar minus fixed, grouping within each split.",
        "base": base,
        "complete": complete,
        "sensitivity": weighting(base, controls),
        "choices_sha256": digest(choices),
        "start_gap": controls[POLICY],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args(argv)
    try:
        data = report(args.source)
        if args.verify:
            check(args.verify, json_bytes(data))
        else:
            store(args.out, data)
    except (ValueError, KeyError, OSError, TypeError, EOFError, zlib.error) as error:
        parser.error(str(error))
    print(
        "Distinct base and complete payoff patterns:",
        data["base"]["distinct"],
        data["complete"]["distinct"],
    )


if __name__ == "__main__":
    main()
