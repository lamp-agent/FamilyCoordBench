"""Select paired shifts for the public fixed-budget fee comparisons."""

from __future__ import annotations

from collections import Counter
from itertools import combinations, permutations, product

from ..analysis.second_contact import winner
from ..records import digest
from . import boundary_cards as cards
from . import second_contact as source

PROTOCOL = "fcb-contact-fees/1"


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _charge(public, position):
    """The same one-unit change applies to every helper and slot."""
    target = public["jobs"][position - 1]["id"]
    offers = [o for o in public["offers"] if o["job"] == target]
    _require(
        offers and all(o["fee"] == 0 for o in offers) and public["budget"] > 0,
        "need a free task and a positive budget",
    )
    return dict(
        public,
        offers=[dict(o, fee=1) if o["job"] == target else o for o in public["offers"]],
    )


def _screen(row, prepared):
    public, terms = prepared
    if public["budget"] == 0:
        return "no_budget", {}
    free = [
        i for i, job in enumerate(public["jobs"], 1) if terms[job["id"]]["fee"] == 0
    ]
    _require(
        len(free) == 2 and sum(t["fee"] for t in terms.values()) == public["budget"],
        "changed original prices",
    )
    people = row["people"]
    old = people[winner(row)]
    results = [
        cards._top(cards._utilities(_charge(public, j), row["first"])[row["reply"]])
        for j in free
    ]
    if None in results:
        return "tied", {}
    if results.count(old) == 2:
        return "both_stay", {}
    if old not in results:
        return "both_change", {}
    same = results.index(old)
    return "eligible", {
        "home": row["home"],
        "same": free[same],
        "change": free[1 - same],
    }


def move(card, job, slot, minutes):
    """Shift both endpoints for all three volunteers in exactly one slot."""
    target = card["jobs"][job - 1]["id"]
    times = sorted({o["start"] for o in card["offers"] if o["job"] == target})
    _require(len(times) == 2 and slot in (0, 1), "expected two slots")
    start = times[slot]
    times[slot] += minutes
    if times[0] >= times[1]:
        return None
    return dict(
        card,
        offers=[
            dict(o, start=o["start"] + minutes, end=o["end"] + minutes)
            if o["job"] == target and o["start"] == start
            else o
            for o in card["offers"]
        ],
    )


def _pattern(card):
    """Within one source the only constraint affected by a shift is overlap."""
    times = [
        sorted(
            {(o["start"], o["end"]) for o in card["offers"] if o["job"] == job["id"]}
        )
        for job in card["jobs"]
    ]
    return tuple(
        a < d and c < b
        for left, right in combinations(times, 2)
        for (a, b), (c, d) in product(left, right)
    )


def _winners(row, public, prices):
    cases = (public, _charge(public, prices["change"]), _charge(public, prices["same"]))
    return tuple(
        cards._top(cards._utilities(case, row["first"])[row["reply"]]) for case in cases
    )


def _classify(before, after):
    if None in after:
        return "tied"
    if not set(after) <= set(before):
        return "third_person"
    if after[0] != after[1]:
        return "still_switches"
    if all(a != b for a, b in zip(before, after, strict=True)):
        return "no_stay"
    return "eligible"


def _pair(row, card, prices, original_ids, counts):
    """Keep a fee whose effect vanishes after the move. Recompute every selected card later."""
    before = _winners(row, card, prices)
    _require(before[0] == before[2] != before[1], "expected one switch")
    endpoints = cards._matches(card)
    first = row["first"]
    accepted = cards._answers(card, first)[row["reply"]]
    options, classes = [], {}
    offsets = (*range(-20, 0), *range(1, 21))
    for job, slot, minutes in product((1, 2, 3), (0, 1), offsets):
        shifted = move(card, job, slot, minutes)
        if shifted is None:
            reason = "invalid"
        elif cards._matches(shifted) != endpoints:
            reason = "endpoint"
        elif (
            digest(source._visible(shifted, first, accepted, "ABC")[0]) in original_ids
        ):
            reason = "reused"
        else:
            pattern = _pattern(shifted)
            if pattern not in classes:
                classes[pattern] = _classify(before, _winners(row, shifted, prices))
            reason = classes[pattern]
        counts[reason] += 1
        if reason == "eligible":
            key = digest([PROTOCOL, row["id"], job, slot, minutes])
            options.append((abs(minutes), key, job, slot, minutes))
    if not options:
        return None
    _, _, job, slot, minutes = min(options)
    return dict(
        prices, shift_job=job, slot=slot, minutes=minutes, eligible=len(options)
    )


def _retime(card, end_job, start_job, minutes, timing):
    """Vary the full interval including travel for each booking. Leave the other endpoint fixed."""
    earlier = card["jobs"][end_job - 1]["id"]
    later = card["jobs"][start_job - 1]["id"]
    offers = []
    for o in card["offers"]:
        if timing in ("end", "both") and o["job"] == earlier:
            o = dict(o, end=o["end"] + minutes)
        if timing in ("start", "both") and o["job"] == later:
            o = dict(o, start=o["start"] - minutes)
        offers.append(o)
    return dict(card, offers=offers)


def _cross_reason(changes, before, endpoints, calculate):
    if any(not 5 <= o["end"] - o["start"] <= 75 for o in changes[-1]["offers"]):
        return "invalid"
    if any(cards._matches(c) != endpoints for c in changes):
        return "endpoint"
    after = tuple(calculate(c) for c in changes)
    if any(None in row for row in after):
        return "tied"
    a, b, _ = before
    for alternate in ((b, b, a), (b, b, b)):
        if after in ((before, before, alternate), (alternate, alternate, alternate)):
            return "eligible"
    return "other"


def _cross(row, card, prices, counts):
    """Require a different answer when hiding either starts or ends would make cases identical."""
    before = _winners(row, card, prices)
    endpoints = cards._matches(card)
    cache = {_pattern(card): before}

    def calculate(moved):
        signature = _pattern(moved)
        if signature not in cache:
            cache[signature] = _winners(row, moved, prices)
        return cache[signature]

    options = []
    offsets = (*range(-20, 0), *range(1, 21))
    for (a, b), minutes in product(permutations((1, 2, 3), 2), offsets):
        changes = [_retime(card, a, b, minutes, t) for t in ("end", "start", "both")]
        reason = _cross_reason(changes, before, endpoints, calculate)
        counts[reason] += 1
        if reason == "eligible":
            key = digest([PROTOCOL, row["id"], a, b, minutes])
            options.append((abs(minutes), key, a, b, minutes))
    if not options:
        return None
    _, _, a, b, minutes = min(options)
    return dict(prices, end_job=a, start_job=b, minutes=minutes, eligible=len(options))


def select(pairs, menus):
    outcomes, shifts, crossed = Counter(), Counter(), Counter()
    selected, screened, moves = {}, {}, {}
    original_ids = {row["id"] for row in menus}
    for row in menus:
        if row["order"] != "ABC":
            continue
        prepared = cards._original(row, pairs)
        reason, prices = _screen(row, prepared)
        outcomes[reason] += 1
        if reason == "eligible":
            key = row["id"]
            screened[key] = prices
            edit = _pair(row, prepared[0], prices, original_ids, shifts)
            if edit:
                moves[key] = edit
            crossing = _cross(row, prepared[0], prices, crossed)
            if crossing and edit:
                selected[key] = crossing
    return {
        "screened": screened,
        "dispositions": dict(outcomes),
        "shifts": moves,
        "shift_counts": dict(shifts),
        "selection": selected,
        "cross_counts": dict(crossed),
    }


def prepared(row, pairs, edit, timing, phase):
    public, terms = cards._original(row, pairs)
    if timing == "shifted":
        public = move(public, edit["shift_job"], edit["slot"], edit["minutes"])
        _require(public is not None, "unordered calendar")
    elif timing in ("end", "start", "both"):
        public = _retime(
            public, edit["end_job"], edit["start_job"], edit["minutes"], timing
        )
    else:
        _require(timing == "original", "unknown time condition")
    if phase == "base":
        return public, terms
    position = edit[phase]
    key = public["jobs"][position - 1]["id"]
    altered = dict(terms)
    altered[key] = dict(terms[key], fee=1)
    return _charge(public, position), altered
