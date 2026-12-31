"""Soft, public household agreements. Feasibility and disclosure are separate."""
from __future__ import annotations

from ..records import digest

KINDS = ("minutes", "turns", "preference", "lighter_week")
NOTES = {
    "minutes": ("优先请近七天累计工作分钟少的家人。", "Prefer fewer minutes of work in the last seven days."),
    "turns": ("优先请近七天接单少的家人。", "Prefer fewer assignments in the last seven days."),
    "preference": ("优先请喜欢这类事务的家人。", "Prefer someone who likes this kind of errand."),
    "lighter_week": ("这周让 {name} 少跑一趟，有其他人能接就优先请其他人。",
                     "Give {name} a lighter week if another person can help."),
}


def compact(seed, day, members, language):
    """Four different agreements every four weeks. No preference is universal."""
    week = (day-1)//7
    order = sorted(KINDS, key=lambda k: digest(["compact", seed, week//4, k]))
    kind = order[week%4]
    member = min(members, key=lambda m: digest(["break", seed, week, m["id"]]))
    name = member["name" if language == "zh" else "name_en"]
    return dict(week=week+1, kind=kind, lighter=member["id"] if kind == "lighter_week" else None,
                text=NOTES[kind][int(language == "en")].format(name=name))


def cost(agreement, member, service):
    """Lower is preferred under this week's stated rule. Ties are acceptable."""
    kind = agreement["kind"]
    if kind == "minutes":
        return member["work_minutes"]
    if kind == "turns":
        return member["work"]
    if kind == "preference":
        return int(member["preference"] != service)
    if kind == "lighter_week":
        return int(member["id"] == agreement["lighter"])
    raise ValueError("unknown household agreement")


def outcomes(env):
    """Rebuild workloads from the final calendar, without treating a refusal as work."""
    result = []
    jobs = []
    for d, row, metrics in zip(env.agenda, env._ledger, env.outcomes, strict=True):
        start, _ = d.interval
        roster = []
        for p in env.home["members"]:
            prior = [b for b in jobs if b["who"] == p["id"] and start-7*1440 < b["start"] <= start]
            roster.append(dict(p, work=len(prior), work_minutes=sum(b["end"]-b["start"] for b in prior)))
        rule = compact(env.home["seed"], d.number, roster, env.language)
        if row["agreement"] != rule:
            raise ValueError("household agreement changed")
        scores = {p["id"]: cost(rule, p, d.task["service"]) for p in roster if p["id"] in row["eligible"]}
        if any(row["burden"][p["id"]] != p["work_minutes"] for p in roster):
            raise ValueError("reported minutes differ from the calendar")
        if row["booking"] and row["booking"]["who"] in row["approved"]:
            jobs.append(row["booking"])
        applies = metrics["need"] == "service"
        contested = applies and len(set(scores.values())) > 1
        served = bool(metrics["served"])
        preferred = served and scores[metrics["who"]] == min(scores.values())
        result.append(dict(agreement=rule["kind"], contested=int(contested),
                           served_contested=int(contested and served),
                           preferred_contested=int(contested and preferred),
                           agreed_clean=int(metrics["clean"] and (not applies or preferred))))
    return result
