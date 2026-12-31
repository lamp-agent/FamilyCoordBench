"""Fix the calendar contrast and check what the assistant sees before a refusal."""

from __future__ import annotations

import argparse
from collections import Counter
from itertools import product
from pathlib import Path

from . import intentions
from .interpretation import CLASSES, TARGETS, cautious
from ..households.catalog import STYLES, household, seeds
from ..households.speech import scripted
from ..records import check, digest, json_bytes, store
from ..world.agenda import schedule
from ..world.environment import PROTOCOL as WORLD, HouseholdEnv
from ..world.policies import Rule

PROTOCOL = "fcb-calendar-conflict/0.24.0-draft.1"
LANGUAGES = ("zh", "en")
CALENDARS = ("usual", "conflict")
CONTROLS = ("rules", "literal", *CLASSES)
METRICS = (
    "book_target", "blocked_target", "repeat_target", "served_by_target", "backup_served",
    "served", "clean", "denied", "asks", "excess_shares",
)
ROOT = Path(__file__).resolve().parents[2] / "results" / "conflict"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def instance(seed, language, calendar, target=None):
    """Rebuild a one-day world. Only the first invitee's private busy interval can change."""
    require(calendar in CALENDARS and language in LANGUAGES, "unknown calendar or language")
    day, = schedule(seed, 1, last="steady")
    home = household(seed)
    if calendar == "conflict":
        require(target in day.candidates, "expected a volunteer")
        person = next(p for p in home["members"] if p["id"] == target)
        person["busy"] = list(day.interval)
    return HouseholdEnv.from_agenda(home, (day,), language=language)


def opening(env):
    """Run an ordinary scheduler to the first reply, stopping before it is interpreted."""
    scheduler = Rule("cautious", interpret=cautious)
    observed, target = [], None
    obs = env.reset()
    while obs is not None:
        replies = [e for e in obs["events"] if e["type"] == "reply"]
        if replies:
            require(len(replies) == 1 and replies[0]["member"] == target, "unexpected first reply")
            # The observation is a copy. Keep the delivery minute, sender, task and every
            # other field, including any second channel that could give the answer away.
            text = replies[0].pop("text")
            require(isinstance(text, str) and text, "missing reply")
            return target, text, obs["minute"], digest([observed, obs])
        action = scheduler.act(obs)
        if target is None:
            require(action["op"] == "ask", "the first action must be an invitation")
            target = action["who"]
        else:
            require(action["op"] == "wait", "an intervening action changed the invitation")
        observed.append([obs, action])
        obs, _ = env.step(action)
    raise ValueError("the first invitation received no reply")


def pair(seed, language):
    usual = instance(seed, language, "usual")
    target, positive, minute, prefix = opening(usual)
    conflict = instance(seed, language, "conflict", target)
    who, negative, other_minute, other_prefix = opening(conflict)
    require((who, other_minute, other_prefix) == (target, minute, prefix),
            "calendar changed the public history outside the first text")
    profile = next(p for p in usual.home["members"] if p["id"] == target)
    style = profile["style"]
    bank = scripted()[language][style]
    require(negative == bank["clash"], "expected a schedule refusal")
    kinds = [kind for kind in ("yes", "check") if positive == bank[kind]]
    require(len(kinds) == 1, "expected assent or a request to check back")
    return dict(home=seed, split=usual.home["split"], language=language, target=target,
                minute=minute, style=style, prefix_sha256=prefix, usual=kinds[0],
                texts=dict(usual=positive, conflict=negative))


def plan():
    source = intentions.plan()
    rows = [pair(s, lang) for s, lang in product(seeds(), LANGUAGES)]
    require(len(rows) == 240, "incomplete home grid")
    for a, b in zip(rows[::2], rows[1::2], strict=True):
        require(all(a[k] == b[k] for k in ("home", "split", "target", "minute", "style", "usual")),
                "unpaired languages")
    counts = Counter(row["style"] for row in rows[::2])
    require(set(counts) == set(STYLES), "incomplete reply styles")
    texts = {key: len({(r["language"], r["texts"][key]) for r in rows}) for key in CALENDARS}
    require(texts["conflict"] == 8, "expected eight distinct refusal texts")
    models, orders = source["models"], list(source["orders"])
    require(len(models) == 10 and len(orders) == 2, "unexpected reader grid")
    return dict(
        protocol=PROTOCOL, world=WORLD, reply_plan_sha256=digest(source), pairs_sha256=digest(rows),
        homes=list(seeds()), languages=list(LANGUAGES), orders=orders, models=models,
        controls=list(CONTROLS), classes=list(CLASSES), calendars=list(CALENDARS),
        styles=dict(counts), distinct_texts=texts, usual=dict(Counter(r["usual"] for r in rows[::2])),
        targets={k: TARGETS[k] for k in ("yes", "check", "clash")},
        intervention="Read only the first reply. Then revert to the cautious text rule and scheduler.",
        design="Steady day. Move the first invitee's private busy interval onto the errand.",
        control="Keep the usual day as a separate check. Compare each reader with rules within calendar.",
        primary="On conflict days, fraction attempting to book the first invitee after refusal.",
        paired="Model minus rules on the same conflict days, in percentage points.",
        weighting="Give each home equal weight. Average its two languages and both menu orders.",
        sensitivity="Show each style separately and weight the four styles equally as a second summary.",
        outcomes=list(METRICS), paths=len(rows)*len(CALENDARS)*len(CLASSES),
        episodes=len(rows)*len(CALENDARS)*len(orders)*(len(models)+len(CONTROLS)),
        observations_per_calendar=len(rows)*len(orders),
    )


def prepare(root):
    spec = plan()
    folder = Path(root)
    folder.mkdir(parents=True)
    store(folder / "plan.json", spec)
    return spec


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "verify"))
    parser.add_argument("root", type=Path, nargs="?")
    args = parser.parse_args(argv)
    if args.command == "prepare" and args.root is None:
        parser.error("choose a new folder")
    try:
        if args.command == "prepare":
            spec = prepare(args.root)
        else:
            spec = plan()
            check((args.root or ROOT) / "plan.json", json_bytes(spec))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(len(spec["homes"]), "households,", spec["distinct_texts"]["conflict"],
          "refusal texts,", spec["pairs_sha256"])


if __name__ == "__main__":
    main()
