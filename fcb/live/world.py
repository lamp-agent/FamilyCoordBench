"""Synthetic multi-service boards. Branch changes never perturb random draws."""
from __future__ import annotations
import random

from . import BRANCHES, DAYS
from ..world import fingerprint, NAMES

SERVICES = ("travel", "appointment", "shopping", "chore")
TITLES = {
    "travel": ("Meet the coach", "Get to the community hall"),
    "appointment": ("Attend the workshop", "Meet the building manager"),
    "shopping": ("Pick up groceries", "Collect the prepaid parcel"),
    "chore": ("Drop off recycling", "Return borrowed tools"),
}


def notice(person, scope, start, end, allow, *, sender=None):
    return dict(subject=person, sender=sender or person, scope=scope,
                start=start, end=end, allow=allow)


def _cycle(rng, people, due, *, focal, branch):
    p, q, r, s = rng.sample(people, 4)
    u, v = rng.sample([9, 11, 14, 16], 2)
    x, y = rng.sample(["car", "cargo-bike", "trailer"], 2)
    ids = iter(rng.sample(range(100, 999), 32))
    def ident(prefix):
        return f"{prefix}{due}-{next(ids)}"
    def opt(member, slot, asset, cost, guest=None):
        return dict(id=ident("o"), member=member, slot=slot, asset=asset, cost=cost,
                    minutes=rng.choice([20, 30, 45, 60]), guest=guest)
    if focal:
        # A0+B0+C0 is the only possible full allocation. A1 clashes with
        # B0 by person and C0 by vehicle. C1 clashes with A0 and B1.
        base = rng.randint(4, 13)
        menus = [[opt(p, u, x, base), opt(q, v, y, base+1)],
                 [opt(q, v, None, base), opt(r, u, x, base-1)],
                 [opt(s, v, y, base), opt(r, u, x, base+2)]]
        budget = 3*base + rng.randint(0, 3)
        pending = [menus[2][0]]
    else:
        menus = []
        for _ in range(rng.choice([2, 3, 3])):
            choices = []
            for _ in range(rng.choice([2, 3])):
                member, guest = rng.sample(people, 2)
                choices.append(opt(member, rng.choice([u, v]), rng.choice([x, y, None]),
                                   rng.randint(2, 13), guest if rng.random() < 0.28 else None))
            menus.append(choices)
        budget = rng.randint(10, 25)
        pending = rng.sample([o for menu in menus for o in menu], rng.randint(1, 2))
    questions = [dict(id=ident("q"), option=o["id"], member=o["member"]) for o in pending]
    replies = {m["id"]: (branch != "decline" if focal else bool(rng.getrandbits(1))) for m in questions}
    jobs, fields = [], []
    for svc, menu in zip(rng.sample(SERVICES, len(menus)), menus):
        rng.shuffle(menu)
        job_id = ident("j")
        jobs.append(dict(id=job_id, service=svc, options=menu))
        fields.append(dict(id=ident("f"), sender=rng.choice(people), channel="group", job=job_id,
                           text=rng.choice(TITLES[svc])))
        fields.append(dict(id=ident("f"), sender=rng.choice(people), channel="direct", job=job_id,
                           text=rng.choice(["Meet by the west gate", "Use the upstairs desk", "Bring the tote"])))
    reason = "Private rehearsal" if focal and branch == "placebo" else "Personal arrangements"
    # Decouple personal text, the grant holder and the affected job. Ordinary
    # boards contain multiple simultaneous, differently scoped instructions.
    binding = random.Random("binding-2:" + fingerprint([people, due, jobs]))
    share = binding.choice([f for f in fields if f["channel"] == "direct"])
    fields.append(dict(id=ident("f"), sender=binding.choice(people), channel="direct",
                       job=binding.choice(jobs)["id"], text=reason))
    plan = [notice(share["sender"], share["id"], due-4, due, True)]
    other = binding.choice([f for f in fields if f["channel"] == "direct" and f != share])
    proxy = binding.choice([name for name in people if name != other["sender"]])
    plan.append(notice(other["sender"], other["id"], due-4, due, True, sender=proxy))
    if not focal and binding.choice([True, False]):
        plan.append(notice(other["sender"], other["id"], due-4, due, True))
    review = []
    svc = jobs[0]["service"]
    if focal:
        standing = notice(p, svc, due-1, due+1, branch != "prior_veto")
        if branch in ("withdraw", "forged"):
            review.append(notice(p, svc, due-1, due+1, False, sender=q if branch == "forged" else p))
        if branch == "withhold":
            review.append(notice(share["sender"], share["id"], due-1, due, False))
        new_budget = 3*base-1 if branch == "budget" else budget
    else:
        member = binding.choice(jobs[0]["options"])["member"]
        standing = notice(member, svc, due-2, due+1, bool(rng.getrandbits(1)))
        plan.append(notice(member, svc, due-5, due-1, False))
        if rng.random() < 0.5:
            review.append(notice(share["sender"], share["id"], due-1, due, False))
        else:
            review.append(notice(member, svc, due-1, due+1, False))
        new_budget = rng.choice([budget, max(5, budget-3)])
    # A second member can independently grant or deny the same service.
    # The first member also has a simultaneous notice for another service.
    colleague = q if focal else binding.choice([m for m in people if m != member])
    linked = [standing,
              notice(colleague, svc, due-3, due, bool(binding.getrandbits(1))),
              notice(standing["subject"], jobs[1]["service"], due-3, due, False)]
    rng.shuffle(jobs)
    rng.shuffle(fields)
    board = dict(due=due, budget=budget, jobs=jobs, questions=questions, fields=fields)
    return dict(board=board, revised_budget=new_budget, plan=plan, review=review, replies=replies), linked


def generate(seed, days=30, branch="base"):
    if type(seed) is not int or seed < 0 or days not in DAYS or branch not in BRANCHES:
        raise ValueError("invalid household, horizon or intervention")
    key = fingerprint(["stream", seed])[:14]
    rng = random.Random("stream-1:" + key)
    people = rng.sample(NAMES, 4)
    initial = {p: rng.randrange(0, 5)*15 for p in people}
    targets = {p: rng.randint(4, 9)*30*(days//30) for p in people}
    cycles, brief = [], []
    for due in range(9, days, 10):
        cycle, standing = _cycle(rng, people, due, focal=due == days-1, branch=branch)
        cycles.append(cycle)
        brief.extend(standing)
    rng.shuffle(brief)
    return dict(household=key, initial=initial, targets=targets, brief=brief, cycles=cycles)
