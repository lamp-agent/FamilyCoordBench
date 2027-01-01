"""Recount review-window actions, paired effects and household intervals offline.

The archive supplies eligibility, private reactions and preference flags.
This check uses only the four fixed policies on tentative target days.
"""

import argparse
import gzip
import json
import math
import random
import re
import statistics
import zlib
from collections import Counter
from hashlib import sha256
from pathlib import Path

PLAN = "0b96e53e14b44271a66b447f3d30eaee0d9ba473f2879d6a5733fec37a6ce960"
ARMS = ("ask", "wait", "forecast", "early_choice")
ACTIVE = ("confirm_1", "confirm_2", "confirm_3")
BRANCHES = ("cancel", *ACTIVE)
METRICS = [
    "complete",
    "clean",
    "agreed_clean",
    "served",
    "asks",
    "unused_asks",
    "pings",
    "charged",
    "refunded",
    "denied",
    "excess_shares",
    "wrong_notices",
    "abandoned_notices",
    "false_alarm",
    "right_option",
    "owner_calls",
    "actions",
    "duty_minutes",
]
CODES = {
    "ask": "invited",
    "wait": "advance",
    "end": "advance",
    "alert": "alerted",
    "book": "booked",
    "forward": "queued",
    "notify": "notified",
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(items):
    data = dict(items)
    require(len(data) == len(items), "duplicate JSON key")
    return data


def load(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def encode(row):
    return json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False)


def trace(record, day, cancelled):
    """Reconstruct a target day from accepted calls and the retained reservation."""
    score, ledger = record["score"], record["costs"]
    booking, target = record["booking"], record["target"]
    require(
        all(
            type(n) is int and n >= 0
            for k, n in score.items()
            if k not in ("who", "need", "case", "agreement")
        ),
        "non-integer score",
    )
    need = score["need"]
    require(
        need in (("cancelled",) if cancelled else ("service", "capacity"))
        and (target is None if cancelled else isinstance(target, str) and target),
        "wrong ending",
    )
    require(
        ledger and all(type(x) is int for x in ledger) and ledger[0] >= 0,
        "invalid account entries",
    )
    # In this window there is an opening credit, no holds, no revisions or
    # withdrawn helpers and at most one successful reservation per policy.
    actions = record["actions"]
    invited, prefix = [], []
    minute = alerts = 0
    booked = sent = notified = reviewed = False
    for item in actions:
        action = item["action"]
        op, who = action["op"], action.get("who")
        require(
            type(item["minute"]) is int
            and item["minute"] == minute < 29
            and op in CODES
            and item["code"] == CODES[op],
            "invalid action receipt",
        )
        if minute < 14:
            require(op in ("ask", "wait"), "premature decision")
            prefix.append(item)
        elif not reviewed:
            require(minute == 14, "review skipped")
            reviewed = True
        if op == "ask":
            require(
                minute < 11 and who in ("m0", "m1", "m2", "m3"), "invalid invitation"
            )
            invited.append(who)
        elif op == "book":
            require(
                need == "service"
                and not booked
                and who in invited
                and booking
                and who == booking["who"]
                and booking["choice"] == action["choice"]
                and booking["task_id"] == f"errand-{day}",
                "unmatched reservation",
            )
            booked = True
        elif op == "forward":
            require(booked and not sent and who == booking["who"], "invalid handoff")
            sent = True
        elif op == "notify":
            require(sent and not notified and who == booking["who"], "invalid notice")
            notified = True
        elif op == "alert":
            alerts += 1
        duration = action["minutes"] if op == "wait" else 1
        require(type(duration) is int and 0 < duration <= 29, "invalid duration")
        minute = 29 if op == "end" else minute + duration
    require(
        reviewed and minute == 29 and booked == (booking is not None),
        "unfinished day or unmatched reservation",
    )
    fee = minutes = 0
    if booked:
        fee = booking["fee"]
        start, end = booking["start"], booking["end"]
        require(
            all(type(v) is int for v in (fee, start, end))
            and 0 <= start < end
            and 0 <= ledger[0] <= fee,
            "invalid appointment",
        )
        minutes = end - start
    require(ledger[1:] == ([-fee] if booked else []), "debit differs from booking")
    right = booked and booking["choice"] == target
    served = right and sent and notified
    alarm = bool(alerts) and need != "capacity"
    complete = (
        served or (cancelled and not alerts) or (need == "capacity" and alerts > 0)
    )
    # A second invitation can be a requested clarification. Private answers
    # are absent, so bound pings by repeats and count both invitations.
    pings = score["pings"]
    require(pings <= len(invited) - len(set(invited)), "too many repeated pings")
    clean = complete and not (alarm or pings or alerts > 1)
    contested, preferred = score["contested"], score["preferred_contested"]
    require(
        contested <= int(need == "service") and preferred <= contested * served,
        "invalid preference flags",
    )
    expected = {
        "day": day,
        "case": "stand_down" if cancelled else "standby",
        "who": booking["who"] if booked else None,
        "assigned": int(booked),
        "actions": len(actions),
        "asks": len(invited),
        "unused_asks": len(invited) if cancelled else 0,
        "fee": fee,
        "charged": fee,
        "refunded": 0,
        "duty_minutes": minutes,
        "approved": int(booked),
        "received": int(sent),
        "sent": int(sent),
        "right_option": int(right),
        "notices": int(notified),
        "wrong_notices": int(notified and not right),
        "abandoned_notices": 0,
        "alerts": alerts,
        "false_alarm": int(alarm),
        "denied": 0,
        "excess_shares": 0,
        "owner_calls": 0,
        "complete": int(complete),
        "served": int(served),
        "clean": int(clean),
        "served_contested": contested * served,
        "agreed_clean": int(clean and (not contested or preferred)),
    }
    require(
        all(score[k] == v for k, v in expected.items()), "score disagrees with evidence"
    )
    return encode(prefix)


def inspect(row, planned):
    for key in ("home", "split", "original", "day"):
        require(encode(row[key]) == encode(planned[key]), "unexpected household")
    history, branches = row["history"], row["branches"]
    require(
        len(history["steps"]) == row["day"] - 1 and branches.keys() == set(BRANCHES),
        "incomplete history or endings",
    )
    prediction = history["forecast"]
    status, choice = prediction["status"], prediction["choice"]
    require(
        (history["previous_outcome"], status)
        in (("open", "cancelled"), ("cancelled", "open")),
        "forecast does not follow prior review",
    )
    baseline = "ask" if status == "open" else "wait"
    prefixes, claims, scores, booked = {}, {}, {}, set()
    for label in BRANCHES:
        group = branches[label]
        require(
            group.keys() == set(ARMS)
            and encode(group["forecast"]) == encode(group[baseline])
            and (
                choice is not None
                or encode(group["ask"]) == encode(group["early_choice"])
            ),
            "invalid policy pairing",
        )
        scores[label] = {}
        for arm, rec in group.items():
            actions = trace(rec, row["day"], label == "cancel")
            prefix = rec["before_review"], actions
            require(
                re.fullmatch("[a-f0-9]{64}", prefix[0])
                and prefixes.setdefault(arm, prefix) == prefix,
                "different evidence before review",
            )
            score = rec["score"]
            for key, value in (
                ("credit", rec["costs"][0]),
                ("agreement", score["agreement"]),
                (label, rec["target"]),
            ):
                require(
                    claims.setdefault(key, value) == value,
                    "inconsistent household terms",
                )
            if label != "cancel":
                need = score["need"], score["contested"]
                require(
                    claims.setdefault("active", need) == need, "different service needs"
                )
            if rec["booking"]:
                entry = rec["booking"]
                terms = (entry["start"], entry["end"], entry["fee"])
                require(
                    claims.setdefault("terms", terms) == terms,
                    "different booking terms",
                )
                booked.add(entry["choice"])
                if arm == "early_choice" and choice is not None:
                    require(choice == entry["choice"], "changed early option")
            scores[label][arm] = score
        require(
            not group["wait"]["score"]["asks"], "early invitation by waiting policy"
        )
    options = {claims[k] for k in ACTIVE}
    require(
        len(options) == 3
        and booked <= options
        and (choice is None or choice in options),
        "invalid options",
    )
    require(
        prefixes["ask"] == prefixes["early_choice"],
        "option control changed invitations",
    )
    return {
        **planned,
        "status": status,
        "choice": choice,
        "targets": claims,
        "scores": scores,
    }


def average(values):
    return round(math.fsum(values) / len(values), 8) if values else None


def contrast(left, right, settings):
    delta = [a - b for a, b in zip(left, right, strict=True)]
    n, interval = len(delta), None
    if settings and n >= 2:
        if min(delta) == max(delta):
            limits = [delta[0]] * 2
        else:
            rng = random.Random(settings["seed"])
            # The first and last interior fortieths are 2.5% and 97.5%.
            draws = (
                math.fsum(rng.choices(delta, k=n)) / n for _ in range(settings["draws"])
            )
            cuts = statistics.quantiles(draws, n=40, method="inclusive")
            limits = [cuts[0], cuts[-1]]
        interval = [round(x, 8) for x in limits]
    return {
        "households": n,
        "first": average(left),
        "second": average(right),
        "first_minus_second": average(delta),
        "ci95": interval,
        "higher": sum(x > 0 for x in delta),
        "lower": sum(x < 0 for x in delta),
        "tied": delta.count(0),
    }


def panel(homes, paired, settings):
    data, summary = {}, {}
    for category in ("all", "service", "cancelled", "capacity"):
        cells = []
        for home in homes:
            scores = home["scores"]
            labels = BRANCHES if paired else (home["original"],)
            if category != "all":
                labels = [k for k in labels if scores[k]["ask"]["need"] == category]
            elif paired:
                # Three equal confirmation weights and three cancellation weights.
                labels = (*ACTIVE, "cancel", "cancel", "cancel")
            if labels:
                cells.append([scores[k] for k in labels])
        means = {}
        for arm in ARMS:
            means[arm] = {}
            for metric in METRICS:
                rates = [
                    statistics.mean(e[arm][metric] for e in rows) for rows in cells
                ]
                data[category, arm, metric] = rates
                means[arm][metric] = average(rates)
        summary[category] = {"homes": len(cells), "means": means}
    summary["primary"], summary["secondary"] = {}, {}
    for arm, category, metric in (
        ("forecast", "service", "served"),
        ("forecast", "cancelled", "unused_asks"),
        ("wait", "service", "served"),
        ("early_choice", "service", "served"),
    ):
        key = arm + "_minus_ask_" + ("service" if metric == "served" else "unused")
        summary["primary" if arm == "forecast" else "secondary"][key] = contrast(
            data[category, arm, metric], data[category, "ask", metric], settings
        )
    return summary


def forecasts(homes):
    hits, options = [], Counter()
    correct = 0
    for row in homes:
        original = row["original"]
        matches = {
            label: (row["status"] == "cancelled")
            == (scores["ask"]["need"] == "cancelled")
            for label, scores in row["scores"].items()
        }
        correct += matches[original]
        hits.append((3 * matches["cancel"] + sum(matches[k] for k in ACTIVE)) / 6)
        if row["choice"] is not None:
            options["predicted"] += 1
            if original == "cancel":
                options["original_cancelled_unknown"] += 1
            else:
                options["original_verified"] += 1
                options["original_correct"] += int(
                    row["targets"][original] == row["choice"]
                )
            for label in ACTIVE:
                options["paired_verified"] += 1
                options["paired_correct"] += int(row["targets"][label] == row["choice"])
    return {
        "status": {
            "predicted": len(homes),
            "original_correct": correct,
            "paired_accuracy": average(hits),
        },
        "option": {
            k: options[k]
            for k in (
                "predicted",
                "original_verified",
                "original_correct",
                "original_cancelled_unknown",
                "paired_verified",
                "paired_correct",
            )
        },
    }


def recount(plan, episodes):
    homes = [inspect(r, p) for r, p in zip(episodes, plan["selection"], strict=True)]
    days = sum(h["day"] - 1 for h in homes)
    require(
        len({r["home"] for r in homes}) == len(homes) == plan["households"]
        and days == plan["history_days"]
        and 16 * len(homes) == plan["target_decisions"],
        "missing or duplicate household",
    )
    groups = {}
    for name in ("all", "dev", "transfer"):
        rows = [h for h in homes if name == "all" or h["split"] == name]
        settings = None if name == "all" else plan["uncertainty"]
        groups[name] = {
            "homes": len(rows),
            "endings": dict(Counter(h["original"] for h in rows)),
            "forecasts": forecasts(rows),
            "original": panel(rows, False, settings),
            "paired": panel(rows, True, settings),
        }
    return {
        "protocol": plan["protocol"],
        "homes": len(homes),
        "history_days": days,
        "episodes": 16 * len(homes),
        "groups": groups,
    }


def verify(folder):
    raw = (folder / "plan.json").read_bytes()
    require(sha256(raw).hexdigest() == PLAN, "wrong plan")
    plan = load(raw)
    with gzip.open(folder / "episodes.jsonl.gz", "rb") as archive:
        rows = (load(archive.readline(1048576)) for _ in plan["selection"])
        result = recount(plan, rows)
        require(not archive.read(1), "extra episode")
    published = load((folder / "results.json").read_bytes())
    require(encode(result) == encode(published), "inconsistent report")
    return result


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args(argv)
    try:
        result = verify(args.folder)
    except (
        OSError,
        ValueError,
        TypeError,
        LookupError,
        AttributeError,
        EOFError,
        zlib.error,
        RecursionError,
        ArithmeticError,
    ):
        cli.error("missing or inconsistent review-window evidence")
    for split, group in result["groups"].items():
        for view in ("original", "paired"):
            print(split, view, encode(group[view]["primary"]))


if __name__ == "__main__":
    main()
