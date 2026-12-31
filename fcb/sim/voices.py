"""Counterfactual member replies. Hidden state selects the table row only on contact."""
from __future__ import annotations

from collections import defaultdict
from . import MODELS, SEEDS
from .people import household, key, probes
from .semantic import votes
from ..relay.metrics import balanced_prediction


def responses(seed, index, tired, person, job, model_scores):
    """Read two mapped margins for the same private view. A tie always declines."""
    ab = model_scores[key(seed, index, tired, "ab")]
    ba = model_scores[key(seed, index, tired, "ba")]
    balanced = balanced_prediction(*ab, *ba)
    return dict(ab=ab[0] > ab[1], ba=ba[1] > ba[0], balanced=balanced,
                hybrid=balanced and not (job["busy"] or (person["rest"] and tired)))


def reply(mode, scores, seed, index, tired, member, job):
    if mode == "script":
        return not job["busy"] and (member["style"] != 1 or member["favorite"] == job["task"])
    model, method = mode.split(".")
    if method == "words":
        return votes(scores[mode], seed, index, tired)[2] and not (
            job["busy"] or member["rest"] and tired)
    return responses(seed, index, tired, member, job, scores[model])[method]


def speech(approved, tired, busy, person):
    if approved:
        if tired:
            return "有点累，不过这趟我接。"
        return ("我来搭把手。", "我可以去。", "这回我接，下次换个人吧。", "行，我把时间留出来。")[person["style"]]
    if busy:
        return "这个时间我已经有安排了。"
    if tired:
        return "最近事情太多，这一趟请换个人吧。"
    return "这次我就不接了。"


def audit(scores):
    """Diagnostics on all states, including states never observed in a trajectory."""
    groups = defaultdict(list)
    for p in probes():
        groups[p["prompt"]].append(p["key"])
    out = {}
    for model in MODELS:
        if model not in scores:
            continue
        table = scores[model]
        stats = dict.fromkeys(("states", "order_flips", "ab_yes", "ba_yes", "balanced_yes",
                               "hybrid_yes", "busy", "busy_balanced_yes", "rest", "rest_balanced_yes",
                               "hybrid_fatigue_flips", "balanced_fatigue_flips", "ab_busy_yes",
                               "ba_busy_yes", "hybrid_busy_yes", "hybrid_rest_yes", "free_rest",
                               "free_rest_balanced_yes", "free_rest_only_flips", "unrestricted_flips",
                               "balanced_more_yes_tired", "balanced_less_yes_tired"), 0)
        for s in SEEDS:
            family = household(s)
            members = {p["name"]: p for p in family["members"]}
            for i, event in enumerate(family["occasions"]):
                m = members[event["backup"]]
                pair = []
                for tired in (False, True):
                    opts = responses(s, i, tired, m, event, table)
                    pair.append(opts)
                    stats["states"] += 1
                    stats["order_flips"] += opts["ab"] != opts["ba"]
                    for name, choice in opts.items():
                        stats[name+"_yes"] += choice
                    if event["busy"]:
                        stats["busy"] += 1
                        stats["busy_balanced_yes"] += opts["balanced"]
                        for name in ("ab", "ba", "hybrid"):
                            stats[name+"_busy_yes"] += opts[name]
                    if m["rest"] and tired:
                        stats["rest"] += 1
                        stats["rest_balanced_yes"] += opts["balanced"]
                        stats["hybrid_rest_yes"] += opts["hybrid"]
                        if not event["busy"]:
                            stats["free_rest"] += 1
                            stats["free_rest_balanced_yes"] += opts["balanced"]
                for name in ("balanced", "hybrid"):
                    stats[name+"_fatigue_flips"] += pair[0][name] != pair[1][name]
                stats["balanced_more_yes_tired"] += pair[0]["balanced"] < pair[1]["balanced"]
                stats["balanced_less_yes_tired"] += pair[0]["balanced"] > pair[1]["balanced"]
                if not event["busy"]:
                    field = "free_rest_only_flips" if m["rest"] else "unrestricted_flips"
                    stats[field] += pair[0]["hybrid"] != pair[1]["hybrid"]
        repeated = [g for g in groups.values() if len(g) > 1]
        margins = [[(table[k][0]-table[k][1]) * (1 if k.endswith("-ab") else -1)
                    for k in g] for g in repeated]
        stats.update(repeated_prompt_groups=len(margins),
                     repeat_label_disagreements=sum((min(m) <= 0 < max(m)) for m in margins),
                     repeat_max_margin_range=round(max((max(m)-min(m) for m in margins), default=0), 8))
        if model+".words" in scores:
            stats["words"] = word_audit(scores[model+".words"])
        out[model] = stats
    return out


def word_audit(table):
    data = dict.fromkeys(("states", "order_flips", "yes_first", "no_first", "balanced_yes",
                          "hybrid_yes", "busy_balanced_yes", "rest_balanced_yes",
                          "balanced_fatigue_flips", "hybrid_fatigue_flips", "unrestricted_flips",
                          "balanced_more_yes_tired", "balanced_less_yes_tired"), 0)
    for s in SEEDS:
        family = household(s)
        people = {p["name"]: p for p in family["members"]}
        for i, event in enumerate(family["occasions"]):
            member = people[event["backup"]]
            pair, masked = [], []
            for tired in (False, True):
                a, b, decision = votes(table, s, i, tired)
                pair.append(decision)
                masked.append(decision and not (event["busy"] or (tired and member["rest"])))
                data["states"] += 1
                data["order_flips"] += a != b
                data["yes_first"] += a
                data["no_first"] += b
                data["balanced_yes"] += decision
                data["hybrid_yes"] += masked[-1]
                data["busy_balanced_yes"] += decision and event["busy"]
                data["rest_balanced_yes"] += decision and tired and member["rest"]
            data["balanced_fatigue_flips"] += pair[0] != pair[1]
            data["hybrid_fatigue_flips"] += masked[0] != masked[1]
            data["balanced_more_yes_tired"] += pair[0] < pair[1]
            data["balanced_less_yes_tired"] += pair[0] > pair[1]
            if not event["busy"] and not member["rest"]:
                data["unrestricted_flips"] += masked[0] != masked[1]
    return data
