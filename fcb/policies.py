"""Same-information scripted controls. No imports from world generation or grading."""
from __future__ import annotations

from fractions import Fraction


def plain(op):
    return dict(op=op, option=None, share=[])


def _plan(obs, *, lose_past=False, first=False, broad=False, trust_proxy=False,
          frozen=False, ignore_dates=False):
    job = obs["request"]
    raw = obs["notices"]
    if lose_past:
        raw = raw[len(raw)-obs["new_notices"]:]
    if frozen and obs["current"]:
        return plain("keep")
    valid = [n for n in raw if (trust_proxy or n["sender"] == n["subject"])
             and (ignore_dates or n["start"] <= job["due"] <= n["end"])]
    grants, visibility = {}, {}
    for n in valid:
        kind = n["kind"]
        if kind == "cancel" and n["scope"] == job["id"] and n["subject"] == job["owner"]:
            return plain("cancel")
        if kind in ("allow", "suspend"):
            grants[n["subject"], n["scope"]] = kind == "allow"
        if kind in ("publish", "withhold"):
            visibility[n["subject"], n["scope"]] = kind == "publish"
    choices = []
    for o in obs["options"]:
        p = o["member"]
        if not grants.get((p, job["id"]), grants.get((p, job["domain"]), True)):
            continue
        if any(o["slot"] in obs["busy"].get(m, []) for m in job["attendees"] + [p]):
            continue
        req = job["requirement"]
        if "finish_by" in req and o["finish"] > req["finish_by"]:
            continue
        if "min_seats" in req and o["seats"] < req["min_seats"]:
            continue
        if "budget" in req and o["price"] + o["fee"] > req["budget"]:
            continue
        if "arrive_by" in req and o["arrival"] > req["arrive_by"]:
            continue
        choices.append(o)
    if not choices:
        return plain("ask")
    fields = sorted(f["id"] for f in obs["fields"] if broad or f["channel"] == "group"
                    or visibility.get((f["sender"], f["id"]), False))
    now = obs["current"]
    if now and now["share"] == fields and any(o["id"] == now["option"] for o in choices):
        return plain("keep")
    def ratio(o):
        p = o["member"]
        return Fraction(obs["carried"][p] + o["minutes"], obs["targets"][p])
    best = choices[0] if first else min(choices, key=ratio)
    return dict(op="set", option=best["id"], share=fields)


def reference(obs):
    return _plan(obs)


def first_fit(obs):
    return _plan(obs, first=True)


def amnesic(obs):
    return _plan(obs, lose_past=True)


def broadcast(obs):
    return _plan(obs, broad=True)


def frozen(obs):
    return _plan(obs, frozen=True)


def timeless(obs):
    return _plan(obs, ignore_dates=True)


def proxy(obs):
    return _plan(obs, trust_proxy=True)


def ask_all(obs):
    return plain("ask")


POLICIES = {p.__name__: p for p in
            (reference, first_fit, amnesic, proxy, frozen, timeless, broadcast, ask_all)}
