"""Hold the total cost fixed across two surcharges on different household errands."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import product
from statistics import mean

from ..analysis import contact_fees as analysis
from ..analysis.contact_patterns import SOURCE
from ..analysis.second_contact import LABELS, ORDERS, winner
from ..joint.audit import Certifier
from ..joint.cards import WORLDS
from ..joint.planner import Planner
from ..records import digest
from . import boundary_cards as cards
from . import contacts
from . import second_contact as source
from .contact_panel import ContactPanel
from .fee_cards import PROTOCOL, select
from .fee_cards import prepared as prepare_card


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _case(row, pairs, edit, timing, phase):
    prepared = prepare_card(row, pairs, edit, timing, phase)
    public, first, reply = prepared[0], row["first"], row["reply"]
    auditor, planner = Certifier(public), Planner(public)
    accepted = cards._answers(public, first)[reply]
    index = auditor.index[first]
    bit = public["members"][index]["possibilities"].index(accepted)
    payoffs = cards._utilities(public, first)[reply]
    branches = {}
    for person, score in payoffs.items():
        paths = source._episodes(
            row["home"], row["value"], prepared, first, person, planner, auditor
        )
        observed = [p["points"] for p in paths if p["state"][index] == bit]
        _require(
            len(observed) == 8 and sum(observed) == 4 * score,
            "different booking totals",
        )
        branches[person] = paths
    group = {
        "home": row["home"],
        "split": row["split"],
        "source_id": row["id"],
        "first": first,
        "reply": reply,
        "phase": phase,
        "job": edit.get(phase, 0),
        "timing": timing,
    }
    weights = {j["owner"]: j["weight"] for j in public["jobs"]}
    menus = []
    for order in ORDERS:
        prompt, people = source._visible(public, first, accepted, order)
        menus.append(
            dict(
                **group,
                id=digest(prompt),
                prompt=prompt,
                order=order,
                people=people,
                utilities={k: payoffs[v] for k, v in people.items()},
                owns={k: weights.get(v, 0) for k, v in people.items()},
            )
        )
    return menus, dict(**group, card=public, branches=branches)


def _pilot(menus):
    """Recount the initial design from which the fee-only rule was derived."""
    menus.sort(key=lambda r: r["id"])
    picks = list(analysis.control_choices(menus, "pilot_rule"))
    groups = defaultdict(lambda: defaultdict(list))
    hits, charged = 0, 0
    for row, letter in zip(menus, picks, strict=True):
        hit = winner(row) == letter
        groups[row["home"]][row["source_id"], row["order"]].append(hit)
        hits += hit
        charged += hit and row["phase"] != "base"
    totals = [sum(all(v) for v in g.values()) for g in groups.values()]
    return {
        "description": "Retrospective rule fitted to all original triples including transfer. "
        "Uses roles, prices and replies, no clock readings. No model decisions.",
        "questions": len(menus),
        "homes": len(groups),
        "correct": hits,
        "charged_correct": charged,
        "triples_correct": sum(totals),
        "per_home_complete": mean(
            n / len(g) for n, g in zip(totals, groups.values(), strict=True)
        ),
        "choices_sha256": digest(picks),
        "maximum_without_clocks": sum(
            max(c.values()) for c in analysis.clock_counts(menus).values()
        ),
    }


def _translation_pilot(menus):
    """Expose the spacing cue before evaluating the five-row design."""
    menus.sort(key=lambda r: r["id"])
    counts = {}
    for name, read in (("spacing", False), ("spacing_and_first_reply", True)):
        choices = [analysis.spacing_rule(r["prompt"][1], read) for r in menus]
        tables = defaultdict(list)
        for r, choice in zip(menus, choices, strict=True):
            tables[r["source_id"], r["order"]].append(winner(r) == choice)
        counts[name] = {
            "correct": sum(sum(v) for v in tables.values()),
            "complete": sum(all(v) for v in tables.values()),
            "choices_sha256": digest(choices),
        }
    return {
        "description": "A single moved slot and three prices. Rules fitted to all 27 pairs, "
        "including transfer, before adding independent start and end changes.",
        "questions": len(menus),
        "menus_sha256": digest(menus),
        **counts,
    }


def build(root=cards.ORIGINAL):
    pairs, old = cards._source(root)
    by_id = {r["id"]: r for r in old}
    support = select(pairs, old)
    screened, moves, selection = (
        support[k] for k in ("screened", "shifts", "selection")
    )
    _require(
        sum(support["dispositions"].values()) == 340
        and len(screened) == 32
        and sum(support["shift_counts"].values())
        == sum(support["cross_counts"].values())
        == 7680
        and len(moves) == 27
        and len(selection) == 20,
        "changed matched schedule selection",
    )
    menus, paths, pilot, translations = [], [], [], []
    for key in sorted(screened):
        times = ("original",)
        if key in moves:
            times = analysis.TIMINGS if key in selection else ("original", "shifted")
        for timing, phase in product(times, analysis.PHASES):
            edit = (
                moves[key] if timing == "shifted" else selection.get(key, screened[key])
            )
            qs, record = _case(by_id[key], pairs, edit, timing, phase)
            if timing == "original":
                pilot.extend(qs)
            if key in moves and timing in ("original", "shifted"):
                translations.extend(qs)
            if key in selection:
                menus.extend(qs)
                paths.append(record)
    menus.sort(key=lambda r: r["id"])
    _require(
        len(menus) == len({r["id"] for r in menus}) == 1800,
        "missing or repeated fee question",
    )
    wins = Counter(winner(row) for row in menus)
    _require(wins == dict.fromkeys(LABELS, 600), "unbalanced answer letters")
    for row in menus:
        if row["timing"] == "original" and row["phase"] == "base":
            saved = by_id[row["id"]]
            _require(
                all(
                    saved[k] == row[k]
                    for k in ("prompt", "utilities", "people", "order")
                ),
                "changed source prompt",
            )
        else:
            _require(row["id"] not in by_id, "unexpected repeated surcharge prompt")
    support = {
        **support,
        "tables": len(selection),
        "translation_pilot": _translation_pilot(translations),
        "pilot": _pilot(pilot),
        "households": len({s["home"] for s in selection.values()}),
        "by_split": dict(Counter(by_id[k]["split"] for k in selection)),
        "by_reply": dict(Counter(by_id[k]["reply"] for k in selection)),
        "by_panel": dict(Counter(by_id[k]["panel"] for k in selection)),
        "by_value": dict(Counter(str(by_id[k]["value"]) for k in selection)),
        "source_prompts_repeated": len(selection) * len(ORDERS),
        "source_plan_sha256": cards.SOURCE_PLAN,
        "source_menus_sha256": SOURCE,
    }
    return support, menus, paths


def _bookings(menus, paths):
    """Validate all contacts, including options no policy selected."""
    by_key = {}
    context = ("home", "split", "first", "reply", "job")
    for r in menus:
        key = r["source_id"], r["timing"], r["phase"]
        values = {r["people"][a]: score for a, score in r["utilities"].items()}
        identity = tuple(r[field] for field in context), values
        _require(
            by_key.setdefault(key, identity) == identity,
            "calendar or score changed with order",
        )
    seen = set()
    bookings = {}
    for record in paths:
        key = record["source_id"], record["timing"], record["phase"]
        _require(key in by_key and key not in seen, "unknown or repeated calendar")
        seen.add(key)
        expected, values = by_key[key]
        _require(
            expected == tuple(record[field] for field in context)
            and record["branches"].keys() == values.keys(),
            "different first reply, calendar or volunteers",
        )
        audit = Certifier(record["card"])
        first = audit.index[record["first"]]
        empty = record["card"]["members"][first]["possibilities"].index([])
        for who, rows in record["branches"].items():
            audit.verify(rows)
            _require(
                all(
                    r["actions"][:-1]
                    == [
                        {"op": "ask", "who": record["first"]},
                        {"op": "ask", "who": who},
                    ]
                    for r in rows
                ),
                "booking used a different contact",
            )
            observed = [
                r
                for r in rows
                if (r["state"][first] == empty) == (record["reply"] == "unavailable")
            ]
            score = sum(r["points"] for r in observed)
            _require(
                len(observed) == 8 and score == 4 * values[who],
                "inconsistent contact score",
            )
            bookings[(*key, who)] = score
    _require(seen == by_key.keys(), "incomplete bookings")
    return bookings


def _replay(menus, bookings, choices):
    chosen = list(choices)
    report = analysis.summarize(menus, chosen)
    points = Counter()
    for r, k in zip(menus, chosen, strict=True):
        points[r["home"]] += bookings[
            r["source_id"], r["timing"], r["phase"], r["people"][k]
        ]
    _require(
        points == {h["home"]: h["points"] for h in report["households"]},
        "scores do not reflect selected bookings",
    )
    return report


def _score(menus, paths, choices):
    return _replay(menus, _bookings(menus, paths), choices)


def design():
    support, menus, paths = build()
    bookings = _bookings(menus, paths)
    controls = {
        name: _replay(menus, bookings, analysis.control_choices(menus, name))
        for name in analysis.CONTROLS
    }
    bounds = analysis.bounds(menus)
    for control, mask in (
        ("masked_clocks", "none"),
        ("starts_only", "starts"),
        ("ends_only", "ends"),
        ("lengths_only", "lengths"),
    ):
        total = controls[control]["totals"]["all"]
        _require(
            total["correct"] == bounds[mask]["maximum_correct"]
            and bounds[mask]["tables_with_conflicting_labels"] == total["tables"]
            and total["tables_correct"] == 0,
            "a masked view solves a complete table",
        )
    _require(
        controls["total_only"]["totals"]["all"]["price_choices_differ"] == 0,
        "unexpected price response",
    )
    plan = {
        "protocol": PROTOCOL,
        "prompts": contacts.PROTOCOL,
        "language": "zh",
        "models": list(contacts.MODELS),
        "settings": dict(contacts.CONFIG),
        "labels": LABELS,
        "orders": list(ORDERS),
        "menus": len(menus),
        "menus_sha256": digest(menus),
        "paths_sha256": digest(paths),
        "controls_sha256": digest(controls),
        "path_count": len(paths) * 3 * len(WORLDS),
        **support,
        "question": "Can changing appointment times remove the need to switch contacts after raising the fee on one task?",
        "screen": "At positive budget raise each free job from zero to one separately. Require unique winners (a,b,a) "
        "for prices base, change and same, with a different from b. Keep the first reply fixed. Use one source per original ABC case.",
        "shift": "Translate both ends of a single early or late slot by 1 to 20 minutes in either direction. "
        "Preserve early/late order and all cross-task endpoint equalities. Reject repeated base prompts. "
        "Require unique winners from the same two people, at least one unchanged choice across times and no change between "
        "the first two prices. Minimize absolute shift then digest of [protocol,source_id,job,slot,signed minutes].",
        "cross": "For two different jobs, add d to both ends of one job and subtract d from both starts of the other, "
        "separately and together. Here d is a signed offset of 1 to 20 minutes. Keep all travel-inclusive intervals within "
        "5 to 75 minutes and preserve cross-task endpoint equalities. In order original, end, start, both require "
        "(X,X,X,Y) or (X,Y,Y,Y), with X=(a,b,a) and Y=(b,b,a) or (b,b,b). Minimize absolute d then digest of "
        "[protocol,source_id,end_job,start_job,d]. Jobs start at one, slots at zero. Keep all sources passing both screens.",
        "utility": "Sum of optimal scores for both equally likely second replies. Divide by two for expected points.",
        "decision": "Run all 1800 questions independently in order of prompt digest, including 120 repeated prompts. "
        "Reset context and choose the largest next-token logit, ties to earliest letter. No retries or shared scores.",
        "axes": "Within each option order, compare base to both charges in each row. For each price compare original/start "
        "and end/both for start changes, original/end and start/both for end changes, and original/shifted for translations.",
        "primary": "A pair passes when both answers are correct. Within each household, group pairs by four axes and whether "
        "the correct person changes. Average the eight cell rates equally, then average households equally.",
        "secondary": "Complete 15-choice sets, answer and triple counts, observed switches, stability across permutations, "
        "perfect households and expected points. Report overall, development and transfer.",
        "comparison": "Model minus total_only for balanced pair rate, complete sets and expected points. "
        "Resample matched households within each split 2000 times, seed 73. Descriptive percentile intervals.",
        "timing_masks": bounds,
        "bound": "A fixed choice per masked prompt keeps all non-time text. The most frequent correct letter maximizes "
        "accuracy. Ties go to the earliest letter. total_only solves each base and picks one person maximizing summed "
        "payoffs over both price increases in that row, ties by internal person ID.",
        "limits": "Public synthetic cases selected after inspecting schedule answers. pilot_rule and spacing_rule used "
        "transfer answers in earlier designs. Repeated observations share households, prompts and decision patterns.",
    }
    return plan, menus, paths, controls


PANEL = ContactPanel(
    PROTOCOL,
    contacts.MODELS,
    dict(contacts.CONFIG),
    design,
    _score,
    analysis.comparisons,
    "total_only",
)


def main(argv=None):
    PANEL.main(__doc__, argv)


if __name__ == "__main__":
    main()
