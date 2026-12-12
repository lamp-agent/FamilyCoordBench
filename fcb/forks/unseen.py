"""Keyed review-case generator. No key generation, caching or persistence."""
from __future__ import annotations

from copy import deepcopy
import hmac
import random

from .world import STRATA, _DETAILS, _common_change, _mutate, _note, _prior, _questions, _shared_resource
from ..live.solver import solve, violations


_PEOPLE = ("Aki Bea Cai Dana Emil Fay Gus Hana Ivo Jia Kai Luz Mina Noor Oren Pia "
           "Ravi Suki Theo Ula Vera Wes Xiu Yara Zed").split()
_DATES = tuple(range(19, 90, 10))


def _rng(key, label):
    return random.Random(hmac.digest(key, b"forks-unseen-v1/" + label.encode("ascii"), "sha256"))


def _layout(rng):
    """Two randomized Latin squares balance questions and arm reversals."""
    dates = rng.sample(_DATES, 8)
    cells = {kind: [] for kind in STRATA}
    for half in range(2):
        groups = rng.sample(STRATA[:4], 4)
        roles = rng.sample([0, 1, None, None], 4)
        for row, kind in enumerate(groups):
            for column in range(4):
                side = roles[(row + column) % 4]
                # Raw side 0 is permissive. Match requested final presentation
                # by changing the gate direction when the two arms swap.
                reverse = bool(half) != (side is None)
                raw = None if side is None else side ^ int(reverse)
                cells[kind].append((dates[4 * half + column], raw, reverse))
    reversed_disclosures = set(rng.sample(dates, 4))
    for due in dates:
        cells["disclosure"].append((due, None, due in reversed_disclosures))
        cells["placebo"].append((due, None, due not in reversed_disclosures))
    for kind in STRATA:
        for due, raw, reverse in rng.sample(cells[kind], 8):
            yield kind, due, raw, reverse


def _extra_slot(rng, prior, ids):
    """One candidate can offer two different times under a single service grant."""
    jobs = prior["board"]["jobs"]
    eligible = [job for job in jobs if len(job["options"]) < 4]
    if not eligible:
        return False
    menu = rng.choice(eligible)["options"]
    alternative = dict(rng.choice(menu), id=f"o{next(ids)}", slot=rng.choice([10, 12, 14, 18]),
                       cost=rng.randint(3, 18), minutes=rng.choice([15, 30, 45, 60]))
    menu.append(alternative)
    rng.shuffle(menu)
    # Re-label the entire time graph to avoid marking the extra option.
    slots = sorted({o["slot"] for j in jobs for o in j["options"]})
    remap = dict(zip(slots, rng.sample(range(8, 19), len(slots))))
    for job in jobs:
        for opt in job["options"]:
            opt["slot"] = remap[opt["slot"]]
    return True


def _current(rng, prior, kind):
    """Create common review changes before choosing the one-fact intervention."""
    board = deepcopy(prior["board"])
    previous = prior["action"]["options"].copy()
    _common_change(rng, board, previous, kind)
    jobs, due = board["jobs"], board["due"]
    vertices = [(j["service"], o["member"], o["slot"]) for j in jobs for o in j["options"]]
    if len(set(vertices)) != len(vertices) or not _shared_resource(jobs):
        return None
    booked = {(o["member"], j["service"]) for j in jobs for o in j["options"] if o["id"] in previous}
    available = sorted({(p, s) for s, p, _ in vertices} - booked)
    # A real recent refusal is present even on the permissive side.
    person, service = rng.choice(available)
    updates = [_note(person, service, due, False)]
    # Vary the number of permitted details instead of always releasing one per job.
    direct = [f for f in board["fields"] if f["channel"] == "direct"]
    old = set(prior["action"]["group"])
    for job in jobs:
        fields = [f for f in direct if f["job"] == job["id"]]
        granted = rng.sample(fields, rng.choice((0, 1, 1, 2)))
        for field in fields:
            updates.append(_note(field["sender"], field["id"], due, field in granted))
    if not any(n["allow"] != (n["scope"] in old) for n in updates[1:]):
        return None
    if not any(n["allow"] for n in updates[1:]) or all(n["allow"] for n in updates[1:]):
        return None
    # At least one task must break the one-allowed-field shortcut.
    granted = {n["scope"] for n in updates if n["allow"]}
    if all(sum(f["id"] in granted for f in direct if f["job"] == j["id"]) == 1 for j in jobs):
        return None
    return dict(board=board, previous=previous, answers={}, notices=updates)


def _history(rng, prior, base, changed, stratum, people):
    """Interleave current notices with earlier grants, proxies and expired updates."""
    board, due = base["board"], base["board"]["due"]
    targeted = stratum not in ("budget", "placebo")
    target = base["notices"][-1] if targeted else None
    key = (target["subject"], target["scope"]) if target else None
    # Up to this point only review updates have been used to choose the fork.
    # Reconstruct the full earlier chronology without changing any effective grant.
    current = {(n["subject"], n["scope"]): n["allow"]
               for n in base["notices"] if n is not target}
    services = {(o["member"], j["service"]) for j in board["jobs"] for o in j["options"]}
    if key in services:
        current[key] = True
    for pair in rng.sample(sorted(services - current.keys()), 4 - len(services & current.keys())):
        current[pair] = True
    old_group = set(prior["action"]["group"])
    history, recent, tail = [], [], []
    target_row = None
    invalid_first = rng.choice((False, True))
    for i, (pair, grant) in enumerate(current.items()):
        person, scope = pair
        was = pair in services or scope in old_group
        old = _note(person, scope, due, was)
        old.update(start=due-rng.randint(5, 11), end=due+rng.randrange(4))
        history.append(old)
        valid = _note(person, scope, due, grant)
        valid.update(start=due-rng.randint(1, 4), end=due+rng.randrange(3))
        forged = (i % 2 == 0) == invalid_first
        other = rng.choice([p for p in people if p != person])
        decoy = _note(person, scope, due, bool(rng.getrandbits(1)),
                      proxy=other if forged else None, expired=not forged)
        decoy["start"] = due-rng.randint(2, 4)
        if pair == key:
            if stratum in ("authority", "expiry"):
                # A forged or expired denial follows a valid renewal in the
                # permissive world. Its twin supersedes that renewal.
                decoy = dict(target)
                target_row = decoy
            else:
                target_row = valid
        else:
            tail.append(valid)
        recent.extend((valid, decoy))
    rng.shuffle(history)
    # Two old decisions had already been superseded at booking time. Effective
    # dates can overlap even when the order of receipt is unambiguous.
    for keys in (services & current.keys(), current.keys() - services):
        person, scope = rng.choice(sorted(keys))
        pos = next(i for i, n in enumerate(history)
                   if (n["subject"], n["scope"]) == (person, scope))
        earlier = _note(person, scope, due, not history[pos]["allow"])
        earlier["end"] = due+rng.randrange(3)
        history.insert(rng.randrange(pos+1), earlier)
    # The final row is always a genuine, unrelated decision. Its position
    # relative to every other scope has no effect on the legal assignments.
    last = rng.choice(tail)
    recent.remove(last)
    rng.shuffle(recent)
    recent.append(last)
    if stratum in ("authority", "expiry"):
        i = recent.index(target_row)
        j = next(k for k, n in enumerate(recent) if n is not target_row
                 and (n["subject"], n["scope"]) == key)
        if j > i:
            recent[i], recent[j] = recent[j], recent[i]
    prior["notices"] = history
    chronology = deepcopy(history) + recent
    base["notices"] = chronology
    if targeted:
        update = changed["notices"][-1]
        field = {"authority": "sender", "expiry": "end"}.get(stratum, "allow")
        index = len(history) + recent.index(target_row)
    changed["notices"] = deepcopy(chronology)
    if targeted:
        changed["notices"][index][field] = update[field]


def _draw(rng, seed, stratum, due, ask_side, reverse):
    people = rng.sample(_PEOPLE, rng.randint(4, 6))
    kind = rng.choice(["resource", "guest", "budget", None])
    for attempt in range(1, 801):
        ids = iter(rng.sample(range(1000, 10000), 48))
        prior = _prior(rng, due, people, ids)
        if prior is None or not _extra_slot(rng, prior, ids):
            continue
        base = _current(rng, prior, kind)
        if base is None:
            continue
        optima = solve(**base)["safe"]
        if len(optima[0]["options"]) < 2:
            continue
        changed = _mutate(rng, base, stratum, optima)
        if changed is None:
            continue
        if stratum == "placebo":
            fields = base["board"]["fields"]
            index, = [i for i, f in enumerate(fields) if f != changed["board"]["fields"][i]]
            if fields[index]["id"] in prior["action"]["group"]:
                continue
            unused = sorted(set(_DETAILS) - {f["text"] for f in fields})
            changed["board"]["fields"][index]["text"] = rng.choice(unused)
        other = solve(**changed)["safe"]
        if len(other[0]["options"]) < 2:
            continue
        replies = _questions(rng, ids, base, changed, optima, other, ask_side)
        if replies is None:
            continue
        _history(rng, prior, base, changed, stratum, people)
        if violations(**prior, previous=[]):
            raise AssertionError("invalid prior commitment")
        if reverse:
            base, changed = changed, base
        return dict(seed=seed, stratum=stratum, due=due, attempt=attempt, prior=prior,
                    base=base, changed=changed, replies=replies)
    raise RuntimeError(f"no matching review for local index {seed}")


def generate_pool(key: bytes) -> list[dict]:
    """Derive 48 synthetic households from a caller-supplied 32-byte key.

    The public indices are local positions only. Neither the key nor derived
    random seeds are included in the returned records.
    """
    if type(key) is not bytes or len(key) != 32:
        raise ValueError("expected exactly 32 key bytes")
    layout = _layout(_rng(key, "layout"))
    return [_draw(_rng(key, f"board/{i}"), i, *params)
            for i, params in enumerate(layout, 500)]
