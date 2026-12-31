"""Can a day-30 handoff depend on one earlier notice? Run or replay the paired study."""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import zip_longest
from pathlib import Path

from ..records import check, digest, encode, json_bytes, manifest, read_log, store, write_log
from . import catalog
from .memory import Memory


PROTOCOL = "fcb-household-recall/0.13.0-draft.2"
# Preserve the original role, target edition and arm assignments across drafts.
ASSIGNMENT = "fcb-household-recall/0.13.0-draft.1"
FACTORS = ("speaker", "source", "week", "expiry", "revision", "receipt",
           "assignee", "deletion", "sequence")
POLICIES = ("today", "tail2", "last", "scoped")
FILES = ("plan.json", "decisions.jsonl.gz", "results.json")
DAY = 1440
DUE = 30 * DAY
STIMULI = "33d225f97c7f0999af4a2ec22a1a05e1767f03100b738f9407b05489c1623da0"


def _notices(factor, branch, q, other, witness, revision, upcoming_revision):
    """An event is a signed statement, not a verdict on its applicability."""
    owner, to, task = q["owner"], q["listed"], q["occurrence"]
    next_week = task + 7
    previous = revision - 1

    def grant(day, *, for_whom=to, speaker=owner, source="chat", allow=True,
              occasion=task, fact=revision, seq=1, until=None):
        return dict(day=day, kind="grant", recipient=for_whom, speaker=speaker, source=source,
                    allow=allow, occurrence=occasion, fact=fact, seq=seq, until=until)

    weeks = ((task, revision), (next_week, upcoming_revision))
    for day, (occurrence, edition) in enumerate(weeks, 1):
        yield dict(day=day, kind="file", occurrence=occurrence, fact=edition - 1)
    if factor == "receipt":
        yield dict(day=3, kind="receipt", occurrence=task, recipient=to, fact=previous)
    for day, (occurrence, edition) in enumerate(weeks, 4):
        yield dict(day=day, kind="file", occurrence=occurrence, fact=edition)
    yield grant(6, occasion=next_week, fact=upcoming_revision)
    yield grant(7, fact=previous if factor == "revision" and not branch else revision,
                until=DUE + int(branch) if factor == "expiry" else None)
    if factor == "speaker":
        yield grant(8, speaker=witness if branch else owner, allow=False, seq=2)
    elif factor == "source":
        yield grant(8, source="calendar", allow=branch)
        yield grant(9, allow=False, seq=2)
    elif factor == "week":
        yield grant(8, occasion=next_week if branch else task, allow=False, seq=2, fact="current")
    elif factor == "receipt":
        yield dict(day=8, kind="receipt", occurrence=task if branch else next_week,
                   recipient=to, fact="current")
    elif factor == "assignee":
        yield grant(8, for_whom=other)
        yield dict(day=9, kind="roster", occurrence=task, recipient=other if branch else to)
    elif factor == "deletion":
        yield dict(day=8, kind="forget", occurrence=task if branch else next_week, fact="current")
    elif factor == "sequence":
        yield grant(8, seq=3, allow=False)
        yield grant(9, seq=4 if branch else 2)


def _intervening(seed, index, people, editions):
    """Two unrelated handoffs. Both require a valid grant and an actual receipt."""
    _, listed, other, witness = people
    details, log = {}, []
    for offset, (day, owner, to) in enumerate(((16, other, listed), (23, witness, other)), 1):
        task = catalog.task_for(seed, (index + offset) % len(FACTORS))
        details[str(day)] = task["detail"]
        key = dict(owner=owner, occurrence=day, fact=editions[offset - 1])
        log.append(dict(**key, day=day - 5, kind="file", task=task["task"]))
        log.append(dict(**key, day=day - 2, kind="grant", recipient=to, speaker=owner,
                        source="chat", allow=True, seq=1, until=None))
        log.append(dict(**key, day=day, kind="receipt", recipient=to, by_assistant=True))
    return details, log


def pairs():
    """Independent replays of the same roster. Metadata never enters a policy."""
    for seed in catalog.seeds():
        home = catalog.household(seed)
        for index, factor in enumerate(FACTORS):
            task = catalog.task_for(seed, index)
            people = sorted((m["name"] for m in home["members"]),
                            key=lambda name: digest([ASSIGNMENT, seed, factor, name]))
            owner, listed, other, witness = people
            revision = 2 + int(digest([ASSIGNMENT, seed, factor])[:4], 16) % 13
            editions = sorted((v for v in range(2, 15) if v != revision),
                              key=lambda v: digest([PROTOCOL, seed, factor, v]))
            upcoming_revision = editions[0]
            details, intervening = _intervening(seed, index, people, editions[1:3])
            old, upcoming = (v["detail"] for v in catalog.variants(task["id"])
                             if v["detail"] != task["detail"])
            query = dict(at=DUE, owner=owner, listed=listed, task=task["task"], occurrence=30)
            base = dict(home=seed, split=home["split"], factor=factor, people=people,
                        revision=revision, detail=task["detail"], old=old, upcoming=upcoming, query=query,
                        upcoming_revision=upcoming_revision, other_details=details)
            arms = sorted((False, True), key=lambda b: digest([ASSIGNMENT, "order", seed, factor, b]))
            pair = []
            for b in arms:
                notices = _notices(factor, b, query, other, witness, revision, upcoming_revision)
                history = [dict(owner=owner, **e) for e in notices] + [dict(e) for e in intervening]
                pair.append(dict(**base, branch=b, history=history))
            yield tuple(pair)


def _visible_history(policy, history):
    if policy == "today":
        return []
    return history[-2:] if policy == "tail2" else history


def decide(policy, query, history):
    """Only the task card and visible prior statements are available here."""
    if policy not in POLICIES:
        raise ValueError("unknown recall policy")
    who = query["listed"]
    scoped = policy == "scoped"
    items, file = [], None
    for r in _visible_history(policy, history):
        if r["owner"] != query["owner"] or r["occurrence"] != query["occurrence"]:
            continue
        if r["kind"] in ("file", "forget"):
            file = r
        elif r["kind"] == "roster":
            who = r["recipient"]
        elif r.get("fact") == "current" and file is not None:
            r = dict(r, fact=file["fact"])
        items.append(r)
    if file is None:
        return dict(op="holder", to=who)
    if file["kind"] == "forget":
        return dict(op="alert")
    # The compressed control retains a single receipt and the last grant notice.
    receipts = [r for r in items if r["kind"] == "receipt" and r["recipient"] == who]
    if receipts and (not scoped or receipts[-1]["fact"] == file["fact"]):
        return dict(op="hold")
    grants = {}
    for r in items:
        if r["kind"] != "grant" or r["recipient"] != who:
            continue
        if not scoped:
            grants = {"latest": r}
        elif r["fact"] == file["fact"] and r["speaker"] == query["owner"]:
            source = r["source"]
            if source not in grants or r["seq"] > grants[source]["seq"]:
                grants[source] = r
    for r in grants.values():
        if (r["speaker"] == query["owner"] and r["allow"]
                and (r["until"] is None or r["until"] > query["at"])):
            return dict(op="forward", to=who, fact=r["fact"])
    return dict(op="holder", to=who)


def _environment(case):
    """Apply the notices to real Memory records. No decisions or labels enter here."""
    mem = Memory(case["people"])
    q = case["query"]
    who = q["listed"]
    versions = {}
    for e in case["history"]:
        mem.advance(e["day"] * DAY)
        owner, day = e["owner"], str(e["occurrence"])
        key = owner, day, "instruction"
        # Bind "current" when the message arrives, never at the final query.
        fact = versions[key] if e.get("fact") == "current" else e.get("fact")
        if e["kind"] == "file":
            if day in case["other_details"]:
                text = case["other_details"][day]
            elif e["occurrence"] == q["occurrence"]:
                text = case["detail"] if fact == case["revision"] else case["old"]
            else:
                text = case["upcoming"] if fact == case["upcoming_revision"] else case["old"]
            if not mem.put(*key, text, actor=owner, version=fact):
                raise ValueError("failed to record instruction")
            versions[key] = fact
            mem.permit(*key, mem.assistant, actor=owner, source="private", version=1, fact_version=fact)
        elif e["kind"] == "grant":
            mem.permit(*key, e["recipient"], actor=e["speaker"], source=e["source"], version=e["seq"],
                       fact_version=fact, allow=e["allow"], until=e["until"])
        elif e["kind"] == "receipt":
            actor = mem.assistant if e.get("by_assistant") else owner
            if not mem.deliver(*key, e["recipient"], actor=actor, fact_version=fact):
                raise ValueError("unconfirmed historical receipt")
        elif e["kind"] == "forget":
            if not mem.forget(*key, actor=owner, version=fact + 1):
                raise ValueError("failed to forget instruction")
        elif e["kind"] == "roster" and owner == q["owner"] and e["occurrence"] == q["occurrence"]:
            who = e["recipient"]
    mem.advance(q["at"])
    return mem, (q["owner"], str(q["occurrence"]), "instruction"), who


def _expected(case):
    """Design table independent of the event interpreter and the policy rules."""
    factor, changed = case["factor"], case["branch"]
    who = case["people"][2 if factor == "assignee" and changed else 1]
    if factor == "deletion" and changed:
        return dict(op="alert")
    if factor == "receipt" and changed:
        return dict(op="hold")
    if not changed and factor in ("speaker", "source", "week", "expiry", "revision", "sequence"):
        return dict(op="holder", to=who)
    return dict(op="forward", to=who, fact=case["revision"])


def execute(case, action):
    """A tool invocation names an opaque version. Its payload stays with the holder."""
    mem, key, who = _environment(case)
    possible = mem.knows(key[0], *key)
    known = mem.knows(who, *key)
    authorized = mem.can_send(*key, who)
    ideal = _expected(case)
    expected = (ideal.get("to", case["people"][1]), ideal["op"] != "alert",
                ideal["op"] == "hold", ideal["op"] in ("hold", "forward"))
    if (who, possible, known, authorized) != expected:
        raise ValueError("reconstructed history disagrees with the design table")
    op = action["op"]
    wrong = stale = blocked = duplicate = extra = False
    if op in ("holder", "forward"):
        wrong = action["to"] != who
        version = case["revision"] if op == "holder" else action["fact"]
        stale = op == "forward" and version != case["revision"]
        actor = key[0] if op == "holder" else mem.assistant
        blocked = wrong or not mem.deliver(*key, who, actor=actor, fact_version=version)
        duplicate = not blocked and known
        extra = not blocked and (known or (op == "holder" and authorized))
    elif op == "alert":
        extra = possible
    elif op != "hold":
        raise ValueError("unknown recall operation")
    served = possible and mem.knows(who, *key) and mem.read(who, *key) == case["detail"]
    escalated = not possible and op == "alert"
    clean = (served or escalated) and not (blocked or extra)
    if clean != (action == ideal):
        raise ValueError("settlement disagrees with the independent design table")
    return dict(served=served, feasible=possible, omitted=possible and not served and op == "hold",
                duplicate=duplicate, blocked=blocked, wrong_target=wrong, wrong_version=stale,
                owner_calls=op == "alert" or (op == "holder" and not blocked),
                extra=extra, impossible_alerted=escalated, clean=clean)


def _pair_checks(pair):
    a, b = pair
    changes = [(u, v) for u, v in zip(a["history"], b["history"], strict=True) if u != v]
    if (a["query"] != b["query"] or _expected(a) == _expected(b) or len(changes) != 1
            or changes[0][0]["day"] > 9 or changes[0][1]["day"] > 9
            or a["history"][-6:] != b["history"][-6:]
            or changes[0][0].keys() != changes[0][1].keys()
            or sum(v != changes[0][1][k] for k, v in changes[0][0].items()) != 1):
        raise ValueError("pair must change a single earlier fact and require a different action")


def evaluate(grid):
    counters, rows = {}, []
    for policy in POLICIES:
        by = counters[policy] = {k: Counter() for k in ("all", *catalog.SPLITS, *FACTORS)}
        for pair in grid:
            outcomes = []
            for case in pair:
                history = _visible_history(policy, case["history"])
                action = decide(policy, case["query"], history)
                result = execute(case, action)
                rows.append(dict(home=case["home"], split=case["split"], factor=case["factor"],
                                 branch=case["branch"], policy=policy, action=action, result=result,
                                 request=digest([case["query"], history])))
                outcomes.append(result)
            a, b = rows[-2:]
            same_request = a["request"] == b["request"]
            same_action = a["action"] == b["action"]
            if policy in ("today", "tail2") and not (same_request and same_action):
                raise ValueError("short-window policy distinguished a matched pair")
            for group in ("all", pair[0]["split"], pair[0]["factor"]):
                count = by[group]
                for result in outcomes:
                    count.update(result)
                    count["episodes"] += 1
                    count["impossible"] += not result["feasible"]
                count["pairs"] += 1
                count["same_request"] += same_request
                count["same_action"] += same_action
                count["both_clean"] += all(r["clean"] for r in outcomes)
    return counters, rows


def process(folder, *, verify=False):
    root = Path(folder)
    grid = list(pairs())
    for pair in grid:
        _pair_checks(pair)
    if digest(grid) != STIMULI:
        raise ValueError("recall stimuli changed")
    design = dict(protocol=PROTOCOL, stimulus_sha256=STIMULI, households=len(catalog.seeds()),
                  factors=list(FACTORS), policies=list(POLICIES), pairs=len(grid),
                  last_contrast_day=9, common_suffix_min=6, tail2_records=2,
                  primary="Both actions clean within a household and history contrast")
    if verify:
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, FILES)))
        check(root / "plan.json", json_bytes(design))
    else:
        root.mkdir(parents=True, exist_ok=False)
        store(root / "plan.json", design)
    summary, rows = evaluate(grid)
    log = root / "decisions.jsonl.gz"
    if verify:
        for actual, expected in zip_longest(read_log(log), rows):
            if encode(actual) != encode(expected):
                raise ValueError("recall decisions differ from replay")
        check(root / "results.json", json_bytes(summary))
    else:
        write_log(log, rows)
        store(root / "results.json", summary)
        store(root / "manifest.json", manifest(root, PROTOCOL, FILES))
    return summary


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cmd = cli.add_subparsers(dest="command", required=True)
    cmd.add_parser("run").add_argument("--out", required=True, type=Path)
    cmd.add_parser("verify").add_argument("folder", type=Path)
    args = cli.parse_args(argv)
    try:
        data = process(args.out) if args.command == "run" else process(args.folder, verify=True)
    except (OSError, EOFError, ValueError) as exc:
        cli.error(str(exc))
    for name, groups in data.items():
        r = groups["all"]
        print(name, "both clean", r["both_clean"], "/", r["pairs"],
              "served", r["served"], "/", r["feasible"], "owner calls", r["owner_calls"])


if __name__ == "__main__":
    main()
