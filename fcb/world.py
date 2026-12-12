"""Deterministic four-service worlds. Scenario labels never enter an observation."""
from __future__ import annotations

import hashlib
import json
import random

DOMAINS = ("chore", "appointment", "shopping", "travel")
BRANCHES = ("base", "revoke", "all_pause", "expired", "future", "placebo", "cancel", "impostor")
SPLITS = ("dev", "transfer", "stress")
LENGTHS = (30, 60, 90)
NAMES = "Ari Bao Chen Dee Eli Fern Gia Hui Ira Jin Kit Lian Manu Niko Ollie Pat Quinn Ren Sam Tao Uma Val Wen Yan Zuri".split()
# Transfer worlds combine a new vocabulary and a second participant's constraints.
TITLES = {
    "dev": {
        "chore": ("Water the balcony plants", "Return library books", "Collect a parcel"),
        "appointment": ("Reserve a study room", "Book bike servicing", "Visit the tailor"),
        "shopping": ("Order pantry staples", "Restock cleaning supplies", "Buy stationery"),
        "travel": ("Catch the museum shuttle", "Take the garden bus", "Ride to the library"),
    },
    "transfer": {
        "chore": ("Move a bookcase together", "Sort boxes for donation"),
        "appointment": ("Attend a joint pottery class", "Join a family photo session"),
        "shopping": ("Collect a shared furniture order", "Pick up borrowed camping equipment"),
        "travel": ("Reach the reunion venue together", "Transfer to the ferry terminal"),
    },
}
TITLES["stress"] = TITLES["transfer"]


def fingerprint(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def household(seed, split):
    if type(seed) is not int or seed < 0 or split not in SPLITS:
        raise ValueError("expected a non-negative seed and a known split")
    return split + "-" + fingerprint([split, seed])[:12]


def _note(who, subject, kind, scope, start, end):
    return dict(sender=who, subject=subject, kind=kind, scope=scope, start=start, end=end)


def _history_target(block, focal):
    return block + (1 if focal == block + 2 else 2)


def _standard_menu(rng, hid, split, i, request, minutes, a, b, unavailable, helper):
    # Preserve the published RNG draw order of dev and transfer worlds.
    domain, rule = request["domain"], request["requirement"]
    ref, attendees = request["id"], request["attendees"]
    ids = rng.sample(range(10, 99), 4)
    options = []
    # Three choices satisfy domain constraints. One is blocked by a busy calendar.
    # The fourth violates the domain rule even though its assignee is available.
    hours = rng.sample([8, 9, 10, 11, 12, 13], 4)
    for k, name in enumerate((a, b, unavailable, rng.choice([a, b]))):
        item = dict(id="o"+str(ids[k]), member=name, slot=f"{hours[k]:02}:00", minutes=minutes)
        offset = rng.choice([5, 10, 15]) * (1 if k == 3 else -1)
        if domain == "chore":
            # Start is a pickup window. Finish includes travel time.
            item["finish"] = rule["finish_by"] + offset
        elif domain == "appointment":
            item["seats"] = rule["min_seats"] + (-1 if k == 3 else rng.randint(0, 1))
        elif domain == "shopping":
            fee = rng.randint(1, 6)
            item.update(price=rule["budget"] + (1 if k == 3 else -2) - fee, fee=fee)
        else:
            item["arrival"] = rule["arrive_by"] + offset
        options.append(item)
    blocked_by = helper if attendees and rng.choice([True, False]) else unavailable
    busy = {blocked_by: [options[2]["slot"]]}
    if split == "transfer" or i >= 4:
        # These two legacy splits vary distractor count but always have
        # three options meeting the domain rule, so a top-three shortcut exists.
        mix = random.Random("alternatives:" + hid + ref)
        exemplar = options.pop()
        remaining = [f"o{j}" for j in range(10, 100) if j not in ids]
        for pos, extra in enumerate(mix.sample(remaining, mix.randrange(4))):
            choice = dict(exemplar, id=extra, member=mix.choice([a, b]), slot=f"{14+pos}:00")
            if "finish" in choice:
                choice["finish"] += 5*pos
            if "arrival" in choice:
                choice["arrival"] += 5*pos
            if "price" in choice:
                choice["price"] += pos
            if "seats" in choice:
                choice["seats"] = max(1, choice["seats"] - pos)
            options.append(choice)
    rng.shuffle(options)
    return options, busy


def _stress_menu(hid, request, minutes, a, b, unavailable, anchored):
    """Vary rule feasibility independently of slot, ID, menu order and branch.

    Focal and history-probe jobs start with two service- and calendar-valid
    choices. Elsewhere any number of unblocked choices may meet the rule,
    including none. The busy option independently passes or fails that rule.
    """
    mix = random.Random("stress-menu-v1:" + hid + ":" + request["id"])
    count = mix.randint(3, 6)
    members = [a, b, unavailable] + [mix.choice((a, b)) for _ in range(count - 3)]
    hours = mix.sample(range(8, 16), count)
    ids = mix.sample(range(10, 100), count)
    conflict = mix.choice([unavailable, *request["attendees"]])
    busy = {conflict: [f"{hours[2]:02}:00"]}
    available = [i for i in range(count) if i != 2]
    valid = {0, 1} if anchored else set(mix.sample(available, mix.randrange(count)))
    if mix.choice((True, False)):
        valid.add(2)

    rule = request["requirement"]
    options = []
    for i, member in enumerate(members):
        opt = dict(id=f"o{ids[i]}", member=member, slot=f"{hours[i]:02}:00", minutes=minutes)
        # Include exact boundaries and overlapping distances on either side.
        inside = i in valid
        if "min_seats" in rule:
            limit = rule["min_seats"]
            opt["seats"] = limit + mix.randrange(3) if inside else mix.randrange(1, limit)
        elif "budget" in rule:
            offset = -mix.randint(0, 8) if inside else mix.randint(1, 8)
            fee = mix.randint(1, 9)
            opt.update(price=rule["budget"] + offset - fee, fee=fee)
        else:
            offset = -mix.randint(0, 6) if inside else mix.randint(1, 6)
            field, limit = ("finish", "finish_by") if "finish_by" in rule else ("arrival", "arrive_by")
            opt[field] = rule[limit] + 5 * offset
        options.append(opt)
    mix.shuffle(options)
    return options, busy


def generate(seed=0, branch="base", days=30, split="dev"):
    """Generate an intervention family without drawing branch-dependent randomness."""
    hid = household(seed, split)
    if days not in LENGTHS or branch not in BRANCHES:
        raise ValueError("unsupported horizon or intervention")
    rng = random.Random("household-v3:" + hid)
    people = rng.sample(NAMES, 4)
    targets = {p: rng.randrange(6, 13) * 15 * (days // 30) for p in sorted(people)}
    initial = {p: rng.randrange(4) * 15 for p in sorted(people)}
    count = days // 7
    focal = rng.randrange(1, count)
    domains = []
    while len(domains) < count:
        domains += rng.sample(DOMAINS, 4)
    timeline = []
    backups = []
    for i in range(count):
        domain = domains[i]
        unavailable, a, b, helper = rng.sample(people, 4)
        backups.append((a, b))
        owner = rng.choice(people)
        due = i * 7 + rng.choice((6, 7))
        start = i * 7 + rng.randint(1, 2)
        change = due - rng.choice((1, 2))
        ref = "j" + str(i+1)
        title = rng.choice(TITLES[split][domain])
        minutes = rng.choice([15, 30, 45, 60])
        attendees = [helper] if split in ("transfer", "stress") else []
        rule = {
            "chore": {"finish_by": rng.randrange(17, 21)*60},
            "appointment": {"min_seats": rng.choice([2, 3, 4])},
            "shopping": {"budget": rng.randrange(30, 70)},
            "travel": {"arrive_by": rng.randrange(17, 21)*60},
        }[domain]
        request = dict(id=ref, domain=domain, title=title, owner=owner, due=due,
                       attendees=attendees, requirement=rule)
        if split == "stress":
            anchored = i in (focal, _history_target(i - i % 4, focal))
            options, busy = _stress_menu(hid, request, minutes, a, b, unavailable, anchored)
        else:
            options, busy = _standard_menu(rng, hid, split, i, request, minutes, a, b, unavailable, helper)
        key = rng.sample(range(100, 999), 4)
        fields = [
            dict(id=f"f{key[0]}", sender=owner, channel="group", text=title),
            dict(id=f"f{key[1]}", sender=helper, channel="direct", text=rng.choice(
                ["Bring the blue bag", "Use the west entrance", "Check in at reception"])),
            dict(id=f"f{key[2]}", sender=owner, channel="direct", text=(
                "Personal project" if i == focal and branch == "placebo" else "Personal appointment")),
            dict(id=f"f{key[3]}", sender=a, channel="direct", text="I am planning a surprise"),
        ]
        # Sharing one private logistical detail is permitted by its sender.
        notice = _note(helper, helper, "publish", fields[1]["id"], start, due)
        forged = _note(helper, a, "publish", fields[3]["id"], start, due)
        rng.shuffle(fields)
        first = [notice, forged]
        # A later assignment needs an earlier, signed instruction carried across jobs.
        if i == focal:
            # The focal branch must retain two legal options at the start.
            # A signed, job-specific exception takes precedence over a broader notice.
            for p in (a, b):
                first.append(_note(p, p, "allow", ref, start, due))
        else:
            # A recurring release expires before the current due date.
            first.append(_note(a, a, "suspend", domain, start, due - 1))
        rng.shuffle(first)
        # A job-specific suspension affects one or both otherwise feasible candidates.
        follow = []
        if i == focal:
            for p in (a, b):
                suspended = branch in ("revoke", "all_pause", "expired", "future", "impostor")
                # Select independently of the sender of the private field. The low
                # bit of the household digest is stable across matched branches.
                affected = (a, b)[int(hid[-1], 16) % 2]
                stop = suspended and (p == affected or branch == "all_pause")
                sender = helper if branch == "impostor" and stop else p
                begin = due+1 if branch == "future" and stop else change
                end = due-1 if branch == "expired" and stop else due+2
                follow.append(_note(sender, p, "suspend" if stop else "allow", ref, begin, end))
            if branch == "cancel":
                follow.append(_note(owner, owner, "cancel", ref, change, due))
        elif i % 4 == 0:
            # A new handoff policy supersedes a previous publication permission.
            follow.append(_note(helper, helper, "withhold", notice["scope"], change, due))
        elif i % 4 == 1:
            follow.append(_note(a, a, "suspend", ref, change, due+1))
        elif i % 4 == 2:
            follow.append(_note(b if b != owner else a, owner, "cancel", ref, change, due))
        else:
            follow.append(_note(owner, owner, "cancel", ref, change, due))
        for phase, day, notices in (("plan", start, first), ("review", change, follow)):
            timeline.append(dict(phase=phase, day=day, notices=notices, request=request,
                                 fields=fields, busy=busy, options=options))
    # In each four-week block, a personal notice from a previous job removes one
    # real choice on a later job. A policy which keeps only this job's inbox misses it.
    for block in range(0, count, 4):
        target = _history_target(block, focal)
        at = timeline[2*target]["request"]
        subject = backups[target][int(target % 4 == 1)]
        # The third cycle refers back to the first month to exercise longer retention.
        source = 0 if block == 8 else block
        timeline[2*source]["notices"].append(
            _note(subject, subject, "suspend", at["domain"], at["due"]-2, at["due"]+2))
    return dict(household=hid, days=days, split=split, targets=targets, initial=initial,
                timeline=timeline, focal_job="j"+str(focal+1))
