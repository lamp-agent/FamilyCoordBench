"""Screen public schedules for a one-minute interaction with a resident's reply."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path

from ..analysis.contact_patterns import SOURCE
from ..analysis.second_contact import LABELS, ORDERS, REPLIES
from ..joint.audit import Certifier
from ..joint.planner import Planner
from ..records import check, digest, json_bytes, read_log
from . import contact_profiles as profiles
from . import second_contact as source

PROTOCOL = "fcb-contact-boundary/1"
PHASES = ("gap", "touch", "overlap")
ORIGINAL = Path(__file__).resolve().parents[2] / "results" / "second-contact"
SOURCE_PLAN = "45da0f95aad6f205e75a746839a3159a68bd6e98570be10c1826010d9cec6afb"


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _source(root):
    path = Path(root) / "plan.json"
    spec = json.loads(path.read_bytes())
    rows = list(read_log(Path(root) / "menus.jsonl.gz"))
    check(path, json_bytes(spec))
    _require(
        digest(spec) == SOURCE_PLAN and digest(rows) == spec["menus_sha256"] == SOURCE,
        "expected the original second-contact design",
    )
    return spec["support"]["eligible"], rows


def _extend(card, name, minutes):
    """Apply a duration change to every volunteer's early and late offers alike."""
    return dict(
        card,
        offers=[
            dict(o, end=o["end"] + minutes) if o["job"] == name else o
            for o in card["offers"]
        ],
    )


def _answers(card, first):
    member = next(m for m in card["members"] if m["id"] == first)
    pair = sorted(member["possibilities"], key=bool)
    _require(len(pair) == 2 and not pair[0] and pair[1], "unexpected first answers")
    return dict(zip(REPLIES, pair, strict=True))


def _utilities(card, first):
    audit = Certifier(card)
    values = {}
    for reply, accepted in _answers(card, first).items():
        scores = {}
        for member in card["members"]:
            if member["id"] == first:
                continue
            total = 0
            for second in member["possibilities"]:
                allowed = frozenset(accepted + second)
                total += max(
                    plan.points
                    for offers, plan in audit.allocations.items()
                    if offers <= allowed
                )
            scores[member["id"]] = total
        values[reply] = scores
    return values


def _top(values):
    best = max(values.values())
    winners = [who for who, value in values.items() if value == best]
    return winners[0] if len(winners) == 1 else None


def _reason(row, aligned, overlap):
    reply = row["reply"]
    original = {row["people"][k]: v for k, v in row["utilities"].items()}
    if aligned[reply] != original:
        return "changed_before_crossing"
    old, new = _top(original), _top(overlap[reply])
    if old is None or new is None:
        return "tie_after_crossing"
    if old == new:
        return "no_switch"
    (other,) = set(REPLIES) - {reply}
    before, after = _top(aligned[other]), _top(overlap[other])
    if None in (before, after):
        return "other_reply_tied"
    if before != after:
        return "other_reply_switched"
    if before not in (old, new):
        return "third_person"
    return "eligible"


def _original(row, pairs):
    return profiles.material(
        row["home"], row["panel"], row["value"], pairs[str(row["home"])], row["timing"]
    )


def _matches(card):
    """Encode equality between an end and another job's start, including slot identities."""
    windows = {
        item["id"]: sorted(
            {(o["start"], o["end"]) for o in card["offers"] if o["job"] == item["id"]}
        )
        for item in card["jobs"]
    }
    return {
        (a, i, b, j)
        for a, jobs in windows.items()
        for i, (_, end) in enumerate(jobs)
        for b, others in windows.items()
        if a != b
        for j, (start, _) in enumerate(others)
        if end == start
    }


def select(pairs, menus):
    """Classify all 340 x 3 x 5 candidate edits before breaking ties."""
    options, counts = defaultdict(list), Counter()
    for row in menus:
        if row["order"] != "ABC":
            continue
        card, _ = _original(row, pairs)
        first = row["first"]
        prompt, people = source._visible(
            card, first, _answers(card, first)[row["reply"]], "ABC"
        )
        _require(
            (prompt, people) == (row["prompt"], row["people"]), "wrong source material"
        )
        for job, item in enumerate(card["jobs"], 1):
            name = item["id"]
            ends = {o["end"] for o in card["offers"] if o["job"] == name}
            starts = {o["start"] for o in card["offers"] if o["job"] != name}
            for minutes in range(5):
                if not any(end + minutes in starts for end in ends):
                    counts["no_boundary"] += 1
                    continue
                before = _utilities(_extend(card, name, minutes), first)
                longer = _extend(card, name, minutes + 1)
                after = _utilities(longer, first)
                reason = _reason(row, before, after)
                if reason == "eligible":
                    shorter = _extend(card, name, minutes - 1)
                    if _utilities(shorter, first) != before:
                        reason = "gap_changed_scores"
                    elif _matches(shorter) != _matches(longer):
                        reason = "different_endpoint_matches"
                counts[reason] += 1
                if reason == "eligible":
                    key = digest([PROTOCOL, row["id"], job])
                    options[str(row["home"])].append((minutes, key, row["id"], job))
    selection = {}
    for h, choices in sorted(options.items()):
        minutes, _, code, job = min(choices)
        selection[h] = {
            "source_id": code,
            "job": job,
            "minutes": minutes,
            "eligible": len(choices),
        }
    return selection, dict(counts)


def _prepare(row, pair, edit, phase):
    card, terms = _original(row, pair)
    name = card["jobs"][edit["job"] - 1]["id"]
    minutes = edit["minutes"] + PHASES.index(phase) - PHASES.index("touch")
    public = _extend(card, name, minutes)
    # Keep the service description consistent even though booking reads the offer times.
    terms = dict(terms)
    terms[name] = dict(terms[name], duration=terms[name]["duration"] + minutes)
    return public, terms


def _panel(row, pairs, edit, phase):
    prepared = _prepare(row, pairs, edit, phase)
    card, first = prepared[0], row["first"]
    _require(all(o["start"] < o["end"] < 1440 for o in card["offers"]), "invalid day")
    values = _utilities(card, first)
    auditor, planner = Certifier(card), Planner(card)
    branches = {
        who: source._episodes(
            row["home"], row["value"], prepared, first, who, planner, auditor
        )
        for who in auditor.index
        if who != first
    }
    shared = {
        "home": row["home"],
        "split": row["split"],
        "source_id": row["id"],
        "phase": phase,
        "first": first,
    }
    owners = {job["owner"]: job["weight"] for job in card["jobs"]}
    menus = []
    for reply, accepted in _answers(card, first).items():
        bit = card["members"][auditor.index[first]]["possibilities"].index(accepted)
        for who, records in branches.items():
            scores = [
                r["points"] for r in records if r["state"][auditor.index[first]] == bit
            ]
            _require(
                len(scores) == 8 and sum(scores) == 4 * values[reply][who],
                "wrong assignment points",
            )
        for order in ORDERS:
            prompt, people = source._visible(card, first, accepted, order)
            menus.append(
                dict(
                    **shared,
                    id=digest(prompt),
                    prompt=prompt,
                    reply=reply,
                    order=order,
                    people=people,
                    utilities={k: values[reply][who] for k, who in people.items()},
                    owns={k: owners.get(who, 0) for k, who in people.items()},
                )
            )
    return menus, dict(**shared, card=card, branches=branches)


def _boundaries(item, edit):
    """A single duration edit can cross multiple starts, even in different periods."""
    card = item["card"]
    name = card["jobs"][edit["job"] - 1]["id"]
    ends = {o["end"] for o in card["offers"] if o["job"] == name}
    starts = {(o["job"], o["start"]) for o in card["offers"] if o["job"] != name}
    return sorted([[other, time] for other, time in starts if time in ends])


def build(root=ORIGINAL):
    pairs, original = _source(root)
    selection, counts = select(pairs, original)
    _require(
        sum(counts.values()) == 5100
        and counts["eligible"] == 41
        and set(pairs) - set(selection) == {"1061", "1080"}
        and len(selection) == 32,
        "changed eligibility for the one-minute study",
    )
    source_rows = {r["id"]: r for r in original}
    paths, menus = [], []
    for home, phase in product(selection, PHASES):
        edit = selection[home]
        row = source_rows[edit["source_id"]]
        cases, branch = _panel(row, pairs, edit, phase)
        paths.append(branch)
        menus.extend(cases)
    menus.sort(key=lambda m: m["id"])
    for row in menus:
        row["in_source"] = row["id"] in source_rows
    keys = {m["id"] for m in menus}
    wins = Counter(max(m["utilities"], key=m["utilities"].get) for m in menus)
    _require(
        len(keys) == len(menus) == 1152 and wins == dict.fromkeys(LABELS, 384),
        "wrong or repeated boundary prompts",
    )
    support = {
        "source_plan_sha256": SOURCE_PLAN,
        "source_menus_sha256": SOURCE,
        "selection": selection,
        "excluded_homes": [1061, 1080],
        "dispositions": counts,
        "source_prompts_repeated": len(keys & source_rows.keys()),
        "source_repeats_by_phase": {
            phase: sum(row["in_source"] for row in menus if row["phase"] == phase)
            for phase in PHASES
        },
        "coincident_starts": {
            str(item["home"]): _boundaries(item, selection[str(item["home"])])
            for item in paths
            if item["phase"] == "touch"
        },
        "source_homes": 34,
        "households": len(selection),
    }
    return support, menus, paths
