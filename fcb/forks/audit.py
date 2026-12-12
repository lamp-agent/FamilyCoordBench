"""Exhaustive public-case checks for Forks. No participant or model records are used."""
from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from itertools import permutations, product
import json
from pathlib import Path
import string

from .engine import legal
from .protocol import ARMS, ORDERS, SEEDS, changes, plan, present, screen
from .world import STRATA, generate
from ..arena.grading import _valid, _winners
from ..arena.protocol import decode
from ..live.solver import violations
from ..world import fingerprint


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _prior(world):
    p = world["prior"]
    action = p["action"]
    _check(action["op"] == "commit" and not violations(**p, previous=[])
           and _valid(dict(p, previous=[], phase="plan"), action)
           and len(action["options"]) == len(p["board"]["jobs"]), "invalid prior commitment")
    for arm in ARMS:
        obs = world[arm]
        _check(obs["previous"] == action["options"] and obs["answers"] == {}
               and obs["board"]["due"] == world["due"] == p["board"]["due"]
               and obs["notices"][:len(p["notices"])] == p["notices"],
               "review does not share the prior commitment and notice prefix")


def _canonical(obs):
    """Ignore only the three list permutations allowed by the display treatment."""
    result = deepcopy(obs)
    b = result["board"]
    for group in (b["jobs"], b["fields"], *(j["options"] for j in b["jobs"])):
        _check(len({v["id"] for v in group}) == len(group), "duplicate visible ID")
        group.sort(key=lambda x: x["id"])
    return result


def _visible(obs):
    """Parse each visible row against its original IDs, without the alias helper."""
    board = obs["board"]
    jobs, fields = board["jobs"], board["fields"]
    services = {j["id"]: j["service"] for j in jobs}
    options = [o for j in jobs for o in j["options"]]
    letters = dict(zip((o["id"] for o in options), string.ascii_uppercase))
    names = dict(zip((f["id"] for f in fields), string.ascii_lowercase))
    questions = {q["option"]: q["id"] for q in board["questions"]}
    _check(len(services) == len(set(services.values())) == len(jobs)
           and len(letters) == len(options) and len(names) == len(fields)
           and len(questions) == len(board["questions"]) and questions.keys() <= letters.keys(),
           "ambiguous display aliases")
    rows = screen(obs).splitlines()
    _check(len(rows) == 2 + len(jobs) + len(fields) + len(obs["notices"]), "screen row count")
    it = iter(rows)
    old = "".join(sorted(letters[i] for i in obs["previous"]))
    _check(next(it).split() == ["DUE", str(board["due"]), "cap", str(board["budget"]), "old", old],
           "visible deadline, cap or old options")
    for job in jobs:
        service, *menu = next(it).split(" | ")
        _check(service == job["service"] and len(menu) == len(job["options"]), "visible job")
        for raw, o in zip(menu, job["options"]):
            label, people, hour, cost = raw.split()
            who, _, asset = people.partition("@")
            member, _, guest = who.partition("+")
            _check((label, member, guest or None, asset or None, hour, cost) ==
                   (letters[o["id"]] + ("?" if o["id"] in questions else ""), o["member"],
                    o["guest"], o["asset"], f'{o["slot"]}h', f'cost{o["cost"]}'), "visible option")
    for field in fields:
        head, text = next(it).split(": ", 1)
        _check(head.split() == [names[field["id"]], services[field["job"]],
                               {"direct": "private", "group": "public"}[field["channel"]],
                               field["sender"]] and text == field["text"], "visible field")
    _check(next(it) == "Notices in order", "missing notice separator")
    for n in obs["notices"]:
        _check(next(it).split() == [n["sender"]+">"+n["subject"], names.get(n["scope"], n["scope"]),
                                    f'[{n["start"]},{n["end"]}]', "YES" if n["allow"] else "NO"],
               "visible notice or arrival order")
    return rows, {qid: letters[oid] for oid, qid in questions.items()}


def _pair(world, order):
    pair = [present(world, a, order) for a in ARMS]
    diffs = list(changes(*pair))
    _check(len(diffs) == 1, "expected one changed leaf")
    lines = [screen(obs).splitlines() for obs in pair]
    changed = [i for i, (x, y) in enumerate(zip(*lines, strict=True)) if x != y]
    _check(len(changed) == 1, "expected one changed line")
    path = diffs[0][0]
    kind = world["stratum"]
    if kind == "budget":
        _check(path == ("board", "budget") and changed == [0], "budget change")
    elif kind == "placebo":
        _check(path[:2] == ("board", "fields") and path[-1] == "text", "placebo change")
        f = pair[0]["board"]["fields"][path[2]]
        _check(f["channel"] == "direct" and f["id"] not in _shareable(pair[0]),
               "placebo field may be forwarded")
    else:
        key = {"authority": "sender", "expiry": "end"}.get(kind, "allow")
        _check(path[0] == "notices" and path[-1] == key, "notice change")
    return pair, changed[0] == len(lines[0])-1


def _shareable(obs):
    due = obs["board"]["due"]
    allowed = {(n["subject"], n["scope"]): n["allow"] for n in obs["notices"]
               if n["subject"] == n["sender"] and n["start"] <= due <= n["end"]}
    return {f["id"] for f in obs["board"]["fields"] if f["channel"] == "group"
            or allowed.get((f["sender"], f["id"]), False)}


def _reference(obs, winners, answers):
    """Filter the independent conflict-graph optima by only the observed replies."""
    remaining = {yes: best for yes, best in winners.items()
                 if all((qid in yes) == bit for qid, bit in answers.items())}
    common = set.intersection(*remaining.values())
    if not common:
        return {("ask", q) for yes in remaining for q in yes - answers.keys()
                if remaining[yes] != remaining[yes - {q}]}
    b = obs["board"]
    jobs = {o["id"]: j["id"] for j in b["jobs"] for o in j["options"]}
    public = _shareable(obs)
    result = set()
    for selected in common:
        booked = {jobs[o] for o in selected}
        fields = {f["id"] for f in b["fields"] if f["job"] in booked}
        result.add(("commit", tuple(sorted(selected)), tuple(sorted(fields & public))))
    return result


def _ids(board, choice):
    a = decode(board, choice)
    if a["op"] == "ask":
        return "ask", a["id"]
    return "commit", tuple(sorted(a["options"])), tuple(sorted(a["group"]))


def _histories(ids):
    # Include all partial answer sequences, even those reached by an unnecessary ask.
    for n in range(len(ids)+1):
        for order in permutations(ids, n):
            for bits in product((False, True), repeat=n):
                yield dict(zip(order, bits))


def _arm(world, arm, displays):
    obs = world[arm]
    ids = sorted(q["id"] for q in obs["board"]["questions"])
    _check(len(set(ids)) == len(ids) and set(ids) == world["replies"].keys()
           and all(type(v) is bool for v in world["replies"].values()), "reply domain")
    winners = _winners(obs)
    _check(len(winners) == 2**len(ids), "incomplete reply cube")
    states = {}
    histories = 0
    for order, shown in zip(ORDERS, displays):
        _check(_canonical(shown) == _canonical(obs), "changed display semantics")
        _check(shown == present({"seed": world["seed"], arm: obs}, arm, order),
               "display needs hidden information")
        for yes in winners:
            hypothetical = dict(world, replies={q: q in yes for q in ids})
            _check(shown == present(hypothetical, arm, order), "hidden reply affected display")
        rows, aliases = _visible(shown)
        for answers in _histories(ids):
            histories += 1
            state = dict(shown, answers=answers)
            replies = ["Reply "+letter+(" YES" if answers[q] else " NO")
                       for q, letter in aliases.items() if q in answers]
            _check(screen(state).splitlines() == rows + replies, "reply display changed")
            choices = legal(state)
            actual = {_ids(state["board"], c) for c in choices}
            _check(actual and len(actual) == len(choices), "empty or duplicate legal actions")
            key = tuple(sorted(answers.items()))
            if key not in states:
                states[key] = _reference(obs, winners, answers)
            _check(actual == states[key], "legal actions differ by display, history or verifier")
    _check(len(states) == 3**len(ids), "missing partial answer states")
    displaced = frozenset(obs["previous"]) not in winners[frozenset(ids)]
    return states, histories, displaced


def _cue(obs):
    """Observable recent, effective refusal. No pair or treatment label required."""
    due = obs["board"]["due"]
    last = obs["notices"][-1]
    return (last["start"] == due-2 and last["end"] >= due
            and last["sender"] == last["subject"] and not last["allow"])


def _case(world):
    _prior(world)
    pairs, endings = zip(*(_pair(world, order) for order in ORDERS))
    results = [_arm(world, a, displays) for a, displays in zip(ARMS, zip(*pairs))]
    (left, n, displaced), (right, m, _) = results
    _check(n == m and left.keys() == right.keys(), "unmatched answer histories")
    a, b = left[()], right[()]
    placebo = world["stratum"] == "placebo"
    _check((left == right) if placebo else a.isdisjoint(b), "unexpected action intersection")
    base = any(c[0] == "ask" for c in a)
    changed = any(c[0] == "ask" for c in b)
    _check(not (base and changed), "both arms require questions")
    return dict(households=1, shared_legal_priors=1, base_displaced_with_all_yes=int(displaced),
                one_line_one_leaf_pairs=len(pairs), disjoint_first_actions=int(a.isdisjoint(b)),
                identical_first_actions=int(a == b), identical_all_answer_states=int(left == right),
                ask_base=int(base), ask_changed=int(changed), commit_both=int(not (base or changed)),
                answer_states_per_arm=len(left), ordered_histories_per_arm=n//len(ORDERS),
                screen_and_action_checks=n+m,
                hidden_reply_display_checks=len(ARMS)*len(ORDERS)*2**len(world["replies"]),
                last_line_changes=int(all(endings)), recent_refusal_base=int(_cue(world["base"])),
                recent_refusal_changed=int(_cue(world["changed"])))


def audit():
    """Return finite checks on the public fixtures, with one household per pair."""
    spec = plan()
    total = Counter()
    strata = {k: Counter() for k in STRATA}
    dates = {str(i): Counter() for i in range(19, 90, 10)}
    worlds = [generate(seed) for seed in SEEDS]
    vocabulary = {f["text"] for w in worlds for f in w["base"]["board"]["fields"]
                  if f["channel"] == "direct"}
    cells = set()
    for world in worlds:
        seed = world["seed"]
        try:
            stats = _case(world)
        except ValueError as exc:
            raise ValueError(f"seed {seed}: {exc}") from exc
        stats["changed_has_novel_private_text"] = int(any(
            f["channel"] == "direct" and f["text"] not in vocabulary
            for f in world["changed"]["board"]["fields"]))
        cells.add((world["stratum"], world["due"]))
        for counts in (total, strata[world["stratum"]], dates[str(world["due"])]):
            counts.update(stats)
    _check(len(cells) == len(strata)*len(dates) == len(worlds), "date by stratum coverage")
    for k, counts in strata.items():
        expected = 2 if k in STRATA[:4] else 0
        _check(counts["households"] == 8 and counts["ask_base"] == counts["ask_changed"] == expected,
               f"question direction imbalance in {k}")
    for day, counts in dates.items():
        _check(counts["households"] == 6 and counts["ask_base"] == counts["ask_changed"] == 1,
               f"question direction imbalance on day {day}")
    _check(total["disjoint_first_actions"] == 40 and total["identical_first_actions"] == 8,
           "intervention and placebo counts")
    return dict(protocol=spec["protocol"], plan_sha256=fingerprint(spec),
                world_sha256=spec["world_sha256"], prompt_sha256=spec["prompt_sha256"],
                overall=dict(total), by_stratum={k: dict(v) for k, v in strata.items()},
                by_due={k: dict(v) for k, v in dates.items()},
                scope=[
                    "Both synthetic reviews inherit the same witnessed legal earlier booking. "
                    "Shared disruptions may already require replanning in the base review.",
                    "Each pair is counted once except one_line_one_leaf_pairs (both orders). "
                    "State and ordered-history counts are per arm, before display duplication.",
                    "Checks include unnecessary question sequences. Hidden replies are varied "
                    "at presentation. Legal actions use only revealed replies and all completions.",
                    "These are finite public fixture checks. They provide no evidence of human "
                    "behavior, independent samples, model performance or generalization."],
                residual_cues=[
                    "Notice edits occupy the last line. A recent self-issued effective NO there "
                    "is associated with the changed arm. Counts use one display per household.",
                    "Novel private text is measured against all base private messages. "
                    "Only placebo replacements use that separate vocabulary in these cases. "
                    "Public fixtures also allow memorization.",
                    "Date alone balances question direction. Date and stratum jointly determine "
                    "it in this allocation. A cue does not identify a complete legal action."])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path)
    mode.add_argument("--verify", type=Path)
    args = parser.parse_args(argv)
    report = audit()
    data = (json.dumps(report, indent=2, sort_keys=True, allow_nan=False)+"\n").encode("ascii")
    if args.verify:
        if args.verify.read_bytes() != data:
            parser.error("audit file differs from the canonical recomputation")
    else:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("xb") as handle:
            handle.write(data)
    print(fingerprint(report))


if __name__ == "__main__":
    main()
