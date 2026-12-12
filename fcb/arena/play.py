"""Deliver the next wave of visible household decisions and bind accepted responses."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from . import PROTOCOL
from .protocol import SLOTS, RULES, DAYS, assignments, view, display, decode
from ..live.engine import simulate
from ..suite import encode
from ..world import fingerprint


class Waiting(Exception):
    """Reached a turn whose action has not been supplied."""


def parse(raw, expected):
    result = {}
    if not isinstance(raw, str) or len(raw) > 500:
        raise ValueError("invalid batch")
    for part in raw.split():
        match = re.fullmatch(r"([1-6]):([^:\s]+)", part)
        if not match or int(match[1]) in result:
            raise ValueError("use one numbered token per displayed household")
        result[int(match[1])] = match[2]
    if set(result) != set(expected):
        raise ValueError("missing or extra household number")
    return result


def episode(seed, branch, index, decisions, label="session"):
    """Replay a prefix and return its next screen, or a completed grader record."""
    screens = []

    def policy(obs):
        if obs["phase"] == "brief":
            return dict(action=dict(op="record"), memory={})
        step = len(screens)
        screens.append(display(index, view(obs, seed)))
        if step == len(decisions):
            raise Waiting
        return dict(action=decode(obs["board"], decisions[step]), memory={})

    try:
        record = simulate(policy, seed=seed, days=DAYS, branch=branch,
                          policy_name=label, mode="history")
    except Waiting:
        return screens, None
    if len(screens) != len(decisions):
        raise ValueError("extra action after episode end")
    return screens, record


def _utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _prompt(i, screens):
    visible = [s[i] for s in screens if len(s) > i]
    if not visible:
        return ""
    return (RULES+"\n\n" if i == 0 else "") + "\n\n".join(visible)


def _check_time(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo != timezone.utc:
        raise ValueError("invalid submission timestamp")
    return stamp


def _chain(slot, prior, n, prompt):
    return fingerprint([PROTOCOL, slot, prior, n, prompt])


def replay(slot, entries, label="session"):
    """Every wave advances each unfinished timeline by exactly one decision."""
    grid = assignments()[slot]
    actions = [[] for _ in grid]
    numbering = []
    for e in entries:
        keyset = e.get("indices")
        if (not isinstance(keyset, list) or not keyset or any(type(i) is not int
                or not 1 <= i <= len(grid) for i in keyset) or sorted(set(keyset)) != keyset):
            raise ValueError("bad batch membership")
        chosen = parse(e["raw"], keyset)
        numbering.append(keyset)
        for i, word in chosen.items():
            actions[i-1].append(word)
    paths = [episode(seed, branch, i, actions[i-1], label)
             for i, (seed, branch) in enumerate(grid, 1)]
    screens = [p[0] for p in paths]
    link = ""
    for n, entry in enumerate(entries):
        expected = [i for i, items in enumerate(screens, 1) if len(items) > n]
        prompt = _prompt(n, screens)
        _check_time(entry["submitted_utc"])
        if (numbering[n] != expected or set(entry) != {"raw", "submitted_utc", "indices",
                "chain", "prompt"} or entry["chain"] != _chain(slot, link, n, prompt)
                or entry["prompt"] != prompt):
            raise ValueError("visible screen, sequence or digest mismatch")
        link = fingerprint(entry)
    n = len(entries)
    pending = [i for i, p in enumerate(paths, 1) if p[1] is None]
    prompt = _prompt(n, screens)
    packet = dict(prompt=prompt, indices=pending, chain=_chain(slot, link, n, prompt))
    return packet, [p[1] for p in paths if p[1] is not None]


def read(path):
    entries = []
    for line in Path(path).read_bytes().splitlines():
        obj = json.loads(line)
        if not isinstance(obj, dict) or encode(obj).encode("ascii") != line:
            raise ValueError("expected canonical JSONL")
        entries.append(obj)
    return entries


def submit(folder, slot, tag=None, raw=None):
    if slot not in SLOTS or len(slot) != 1:
        raise ValueError("unknown slot")
    directory = Path(folder)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory/(slot+".jsonl")
    entries = read(path) if path.exists() else []
    packet, _ = replay(slot, entries)
    if tag is not None or raw is not None:
        if packet["chain"][:12] != tag or not packet["indices"]:
            raise ValueError("stale response or already finished")
        parse(raw, packet["indices"])
        new = dict(**packet, raw=raw, submitted_utc=_utc())
        entries.append(new)
        with path.open("ab") as out:
            out.write((encode(new)+"\n").encode("ascii"))
        packet, _ = replay(slot, entries)
    if not packet["indices"]:
        return "COMPLETE"
    return f'Wave {len(entries)+1}   tag {packet["chain"][:12]}\n'+packet["prompt"]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("slot", choices=list(SLOTS))
    cli.add_argument("tag", nargs="?")
    cli.add_argument("response", nargs="?")
    args = cli.parse_args()
    try:
        print(submit(args.directory, args.slot, args.tag, args.response))
    except (KeyError, ValueError, TypeError, OSError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
