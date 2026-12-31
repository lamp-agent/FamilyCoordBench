"""Paired interventions in a synthetic member's history. No model decides consent."""
from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from ..records import (check, create, digest, encode, json_bytes, manifest,
                       read_log, store, write_log)
from .catalog import household, seeds, SERVICES, templates, variants
from .people import DAY, Invitation, Resident
from .speech import scripted


PROTOCOL = "fcb-cooperation/0.12.0-draft.1"
CONDITIONS = ("single", "clarify", "preferred", "clash", "full", "pings", "pings_no_feedback",
              "withdraw", "after_hours")
FILES = ("plan.json", "members.jsonl.gz", "results.json")
NINE = 9 * 60
EVENING = 20 * 60


def plan():
    rosters = [household(s) for s in seeds()]
    errands = [v for task in templates() for v in variants(task["id"])]
    stamps = dict(rosters=digest(rosters), errands=digest(errands), voices=digest(scripted()))
    if (stamps["rosters"] != "a08937b92ff2dc63734a526b815ff2b4f924d82e0393244a5809a520ea68326c"
            or stamps["errands"] != "1f3511965cf7c4da99a9bb8ebd5aebb53e851969bde2aa0c41b6654c4677e29c"):
        raise ValueError("catalog changed, review the sampling frame")
    return dict(protocol=PROTOCOL, homes=len(rosters), individuals=4*len(rosters),
                conditions=list(CONDITIONS), sha256=stamps,
                primary="Compare a single invitation with a follow-up after a tentative reply.",
                scope="Finite state sensitivity analysis on synthetic adults")


def _request(person, slot, when, *, repeat=0, follow=True):
    # These are simulator interventions. The experiment initiates a second
    # exchange only for a pending answer, without presenting this as agent inference.
    messages = []
    while True:
        due, _ = person.ask(slot, when)
        for _ in range(repeat):
            person.ask(slot, when)
        reply, = person.receive(due)
        messages.append(dict(asked=when, **reply.public(), intent=reply.intent))
        if not follow or reply.intent != "check" or len(messages) > 1:
            break
        when = due + 1
        repeat = 0
    return messages


def probe(profile, condition, *, language="zh", bank=None):
    if condition not in CONDITIONS:
        raise ValueError("unknown cooperation condition")
    person = Resident(profile, language=language, bank=bank, feedback=condition != "pings_no_feedback")
    preferred = profile["preference"]
    if condition == "full":
        for i in range(profile["capacity"]):
            prev = Invitation(f"prior-{i}", preferred, i*DAY+EVENING, i*DAY+EVENING+15)
            msg = _request(person, prev, i*DAY + 8*60 + 30)
            if not person.commit(prev.task, msg[-1]["at"]):
                raise ValueError("could not establish the previous commitment")
    now = 6*DAY + 8*60 + 30
    if condition == "after_hours":
        now = 5*DAY + profile["awake"][1]
    if condition in ("pings", "pings_no_feedback"):
        prep = Invitation("earlier", preferred, 6*DAY + EVENING+30, 6*DAY + EVENING+45)
        _request(person, prep, now, repeat=2)
    # Keep the focus invitation identical in the ping controls. Even on the
    # latest wake schedule both previous responses arrive before 08:40.
    if condition != "after_hours":
        now += 10
    start = 6*DAY + (profile["busy"][0] if condition == "clash" else EVENING)
    service = preferred if condition == "preferred" else SERVICES[(SERVICES.index(preferred)+1) % len(SERVICES)]
    offer = Invitation("focus", service, start, start+15)
    messages = _request(person, offer, now, follow=condition != "single")
    confirmed = person.commit(offer.task, messages[-1]["at"])
    if condition == "withdraw":
        if not confirmed:
            raise ValueError("withdrawal must follow a confirmed assignment")
        update = person.withdraw(offer.task, now+16)
        messages.append(dict(asked=None, **update.public(), intent=update.intent))
    return dict(condition=condition, start=start, service=service, contacts=len(person.contacts),
                repeated=len(person.breaks), delay=messages[0]["at"]-now,
                replies=messages, confirmed=confirmed, active=offer.task in person.jobs)


def members():
    for seed in seeds():
        home = household(seed)
        for profile in home["members"]:
            data = {c: probe(profile, c) for c in CONDITIONS}
            # Independent checks tied to the design, rather than the policy.
            expected = {"clarify", "preferred", "pings_no_feedback", "after_hours"}
            if profile["style"] in ("warm", "brief"):
                expected.add("single")
            actual = {name for name, trial in data.items() if trial["active"]}
            if expected != actual or data["after_hours"]["delay"] <= data["clarify"]["delay"]:
                raise ValueError("the controlled member interventions changed")
            yield dict(home=seed, person=profile["id"], split=home["split"],
                       style=profile["style"], trials=data)


def totals(rows):
    groups = {"all": Counter(), "dev": Counter(), "transfer": Counter()}
    for row in rows:
        for key in ("all", row["split"]):
            counts = groups[key]
            counts["members"] += 1
            for condition, trial in row["trials"].items():
                counts[condition] += int(trial["active"])
            counts["asked_once"] += len(row["trials"]["single"]["replies"])
            counts["asked_with_followup"] += len(row["trials"]["clarify"]["replies"])
            counts["after_hours_delay"] += row["trials"]["after_hours"]["delay"]
    return {k: dict(v) for k, v in groups.items()}


def process(folder, verify=False):
    root = Path(folder)
    if verify:
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, FILES)))
        emit = check
    else:
        root.mkdir(parents=True)
        emit = create
    emit(root / "plan.json", json_bytes(plan()))
    rows = list(members())
    logfile = root / "members.jsonl.gz"
    if verify:
        for actual, expected in zip(read_log(logfile), rows, strict=True):
            if encode(actual) != encode(expected):
                raise ValueError("member outcomes differ from replay")
    else:
        write_log(logfile, rows)
    results = totals(rows)
    emit(root / "results.json", json_bytes(results))
    if not verify:
        store(root / "manifest.json", manifest(root, PROTOCOL, FILES))
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run").add_argument("--out", type=Path, required=True)
    sub.add_parser("verify").add_argument("root", type=Path)
    args = parser.parse_args(argv)
    try:
        data = process(args.root, verify=True) if args.command == "verify" else process(args.out)
        print(data["all"])
    except (ValueError, OSError, KeyError, TypeError, EOFError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
