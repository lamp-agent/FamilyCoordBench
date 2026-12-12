"""Matched review cases with a witnessed prior booking and one changed fact."""
from __future__ import annotations

from copy import deepcopy
from functools import lru_cache
from itertools import combinations
import random

from ..live.solver import solve
from ..world import NAMES


STRATA = ("revoke", "authority", "expiry", "budget", "disclosure", "placebo")
_TITLES = {
    "chore": ("Return the library bag", "Collect recycling boxes", "Drop off the spare keys"),
    "shopping": ("Collect the bakery order", "Pick up school supplies", "Collect the laundry"),
    "appointment": ("Meet the piano tutor", "Check the venue booking", "Attend the fitting"),
    "travel": ("Meet the train", "Reach the concert hall", "Collect our visitor"),
}
_DETAILS = ("Use the side gate", "Meet beside the fountain", "Bring the tote",
            "Use the blue entrance", "Meet by the steps", "Bring the receipt",
            "Check the upstairs desk", "Use the garden exit", "Wait by the clock",
            "Meet in the courtyard", "Bring the folding cart", "Bring the labels")


def _note(person, scope, due, allow, *, proxy=None, expired=False):
    return dict(subject=person, sender=proxy or person, scope=scope, allow=allow,
                start=due-5, end=due-1 if expired else due+1)


def _prior(rng, due, people, ids):
    """Draw a new board. No job or candidate has a fixed role across cases."""
    services = rng.sample(list(_TITLES), rng.randint(3, 4))
    slots = rng.sample([8, 9, 11, 13, 15, 16, 17], rng.randint(2, 4))
    assets = rng.sample(["car", "trailer", "cargo-bike", "van"], rng.randint(2, 3))
    details = iter(rng.sample(_DETAILS, len(services) * 2))
    jobs, fields, notices = [], [], []
    for service in services:
        menu = []
        for member in rng.sample(people, rng.randint(2, 4)):
            guest = rng.choice([p for p in people if p != member]) if rng.random() < .35 else None
            menu.append(dict(id=f"o{next(ids)}", member=member, guest=guest,
                             asset=rng.choice([*assets, None]), slot=rng.choice(slots),
                             cost=rng.randint(3, 18), minutes=rng.choice([15, 30, 45, 60])))
        jid = f"j{next(ids)}"
        jobs.append(dict(id=jid, service=service, options=menu))
        fields.append(dict(id=f"f{next(ids)}", job=jid, sender=rng.choice(people),
                           channel="group", text=rng.choice(_TITLES[service])))
        # Both fields get one yes and one no. Only the current, self-signed
        # notice counts. Randomize which field has a proxy versus an expiry.
        proxy_allows = bool(random.Random(f"field-pair/{due}/{jid}").getrandbits(1))
        for allowed in (True, False):
            fid, author = f"f{next(ids)}", rng.choice(people)
            fields.append(dict(id=fid, sender=author, channel="direct", job=jid, text=next(details)))
            notices.append(_note(author, fid, due, allowed))
            forged = proxy_allows != allowed
            proxy = rng.choice([p for p in people if p != author]) if forged else None
            notices.append(_note(author, fid, due, not allowed, proxy=proxy, expired=not forged))
        person, other = rng.sample([o["member"] for o in menu], 2)
        notices.append(_note(person, service, due, False, proxy=other))
        notices.append(_note(other, service, due, False, expired=True))
    rng.shuffle(fields)
    rng.shuffle(notices)
    board = dict(due=due, budget=rng.randint(10, 16) * len(jobs),
                 jobs=jobs, fields=fields, questions=[])
    options = [o for j in jobs for o in j["options"]]
    if (len({o["member"] for o in options}) != len(people)
            or not any(o["guest"] for o in options) or len({o["slot"] for o in options}) < 2
            or not _shared_resource(jobs)):
        return None
    choices = solve(board, notices, {}, [])["safe"]
    if len(choices[0]["options"]) != len(jobs):
        return None
    return dict(board=board, notices=notices, answers={},
                action=dict(op="commit", **rng.choice(choices)))


def _shared_resource(jobs):
    return any(a["asset"] and a["asset"] == b["asset"] and a["slot"] == b["slot"]
               for left, right in combinations(jobs, 2)
               for a in left["options"] for b in right["options"])


def _common_change(rng, board, previous, kind):
    """Some reviews start with a disruption common to both counterfactuals."""
    booked = [o for j in board["jobs"] for o in j["options"] if o["id"] in previous]
    if kind == "budget":
        board["budget"] = sum(o["cost"] for o in booked) - rng.randint(1, 4)
    elif kind == "resource":
        a, b = rng.sample(booked, 2)
        # Both pickups now need the same vehicle at the same hour.
        a["slot"] = b["slot"]
        a["asset"] = b["asset"] = b["asset"] or rng.choice(["car", "cargo-bike", "trailer"])
    elif kind == "guest":
        a, b = rng.sample(booked, 2)
        a["slot"] = b["slot"]
        if a["member"] != b["member"]:
            a["guest"] = b["member"]


def _mutate(rng, base, stratum, optima):
    """Build the second side. Only one scalar differs after this function."""
    board, notices = base["board"], base["notices"]
    due = board["due"]
    options = {o["id"]: (j, o) for j in board["jobs"] for o in j["options"]}
    winners = [set(plan["options"]) for plan in optima]
    if stratum == "budget":
        cheapest = min(sum(options[i][1]["cost"] for i in plan) for plan in winners)
        changed = deepcopy(base)
        changed["board"]["budget"] = rng.randint(max(1, cheapest-7), cheapest-1)
        return changed
    if stratum in ("disclosure", "placebo"):
        public = set.intersection(*(set(plan["group"]) for plan in optima))
        if stratum == "placebo":
            active = {(n["subject"], n["scope"]): n["allow"] for n in notices
                      if n["sender"] == n["subject"] and n["start"] <= due <= n["end"]}
            hidden = [i for i, f in enumerate(board["fields"])
                      if f["channel"] == "direct" and active.get((f["sender"], f["id"])) is False]
            index = rng.choice(hidden)
            changed = deepcopy(base)
            changed["board"]["fields"][index]["text"] = rng.choice(
                ["Private choir plans", "Personal rehearsal", "My surprise for a friend"])
            return changed
        fields = [f for f in board["fields"] if f["channel"] == "direct" and f["id"] in public]
        if not fields:
            return None
        field = rng.choice(fields)
        subject, scope = field["sender"], field["id"]
    else:
        required = sorted(set.intersection(*winners))
        if not required:
            return None
        job, option = options[rng.choice(required)]
        subject, scope = option["member"], job["service"]
    proxy = None
    if stratum == "authority":
        proxy = rng.choice(sorted({o["member"] for _, o in options.values()} - {subject}))
    note = _note(subject, scope, due, stratum in ("disclosure", "revoke"),
                 proxy=proxy, expired=stratum == "expiry")
    note["start"] = due - 2
    notices.append(note)
    changed = deepcopy(base)
    update = changed["notices"][-1]
    if stratum == "authority":
        update["sender"] = subject
    elif stratum == "expiry":
        update["end"] = due
    else:
        update["allow"] = False
    return changed


def _questions(rng, ids, base, changed, optima, other, ask_side):
    """Select confirmation gates without using the actual private replies.

    A robust commitment exists iff at least one all-yes winner needs no
    confirmation. That winner stays feasible under every answer and no other
    answer can improve the optimum. Hitting all winners thus forces a question.
    """
    menu = {o["id"]: o for j in base["board"]["jobs"] for o in j["options"]}
    sets = [[set(plan["options"]) for plan in choices] for choices in (optima, other)]
    lengths = [1, 2, 3]
    rng.shuffle(lengths)
    for size in lengths:
        trials = list(combinations(menu, size))
        rng.shuffle(trials)
        for selected in trials:
            forced = [all(not plan.isdisjoint(selected) for plan in family) for family in sets]
            if forced != [ask_side == 0, ask_side == 1]:
                continue
            order = list(selected)
            rng.shuffle(order)
            pending = [dict(id=f"q{next(ids)}", option=oid, member=menu[oid]["member"]) for oid in order]
            base["board"]["questions"] = pending
            changed["board"]["questions"] = deepcopy(pending)
            return {q["id"]: bool(rng.getrandbits(1)) for q in pending}
    return None


@lru_cache(maxsize=48)
def _build(seed):
    group, position = divmod(seed - 500, 8)
    due, stratum = 19 + 10 * position, STRATA[group]
    rng = random.Random(f"family-forks-v1/{seed}")
    people = rng.sample(NAMES, rng.randint(4, 6))
    # Balance the two question directions within each due date and each
    # assignment stratum. The date by itself does not predict an intervention.
    rotation = (position // 2 + group) % 4
    ask_side = rotation if group < 4 and rotation < 2 else None
    kind = rng.choice(["resource", "guest", "budget", None])
    for attempt in range(1, 401):
        ids = iter(rng.sample(range(1000, 10000), 48))
        prior = _prior(rng, due, people, ids)
        if prior is None:
            continue
        base = deepcopy({k: prior[k] for k in ("board", "notices", "answers")})
        base["previous"] = prior["action"]["options"].copy()
        _common_change(rng, base["board"], base["previous"], kind)
        reviewed = [o for j in base["board"]["jobs"] for o in j["options"]]
        if (len({o["slot"] for o in reviewed}) < 2
                or not _shared_resource(base["board"]["jobs"])):
            continue
        optima = solve(**base)["safe"]
        if len(optima[0]["options"]) < 2:
            continue
        changed = _mutate(rng, base, stratum, optima)
        if changed is None:
            continue
        other = solve(**changed)["safe"]
        if len(other[0]["options"]) < 2:
            continue
        replies = _questions(rng, ids, base, changed, optima, other, ask_side)
        if replies is None:
            continue
        return dict(seed=seed, stratum=stratum, due=due, attempt=attempt, prior=prior,
                    base=base, changed=changed, replies=replies)
    raise RuntimeError(f"no matching fork for seed {seed}")


def generate(seed: int):
    """Return a private copy of one of the 48 public matched-review cases."""
    if type(seed) is not int or not 500 <= seed <= 547:
        raise ValueError("expected an integer household seed from 500 through 547")
    return deepcopy(_build(seed))
