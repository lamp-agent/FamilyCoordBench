"""Unscored participant interface. Bind one accepted action to the current screen."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from . import PROTOCOL
from .protocol import SLOTS, RULES, schedule, screen
from .engine import Review
from ..suite import encode
from ..world import fingerprint


class Session:
    def __init__(self, slot, name="session"):
        self.slot = slot
        self.name = name
        self.cells = schedule()[slot]
        self.records = []
        self.history = fingerprint([PROTOCOL, slot])
        self.count = 0
        self.time = None
        self.game = Review(self.cells[0], name)

    @property
    def complete(self):
        return self.game is None

    def packet(self):
        if self.complete:
            raise ValueError("session has finished")
        prompt = RULES+"\n\n"+screen(self.game.obs)
        link = fingerprint([self.history, self.count, prompt])
        return dict(turn=self.count+1, prompt=prompt, digest=link)

    def accept(self, item):
        expected = self.packet()
        if (not isinstance(item, dict) or set(item) != {*expected, "choice", "utc"}
                or encode({k: item[k] for k in expected}) != encode(expected)):
            raise ValueError("incorrect turn, journal link or participant screen")
        stamp = datetime.fromisoformat(item["utc"])
        if stamp.tzinfo != timezone.utc or self.time and stamp < self.time:
            raise ValueError("invalid submission timestamp")
        self.game.apply(item["choice"])
        self.time = stamp
        self.history = fingerprint(item)
        self.count += 1
        if self.game.done:
            self.records.append(self.game.record())
            idx = len(self.records)
            self.game = Review(self.cells[idx], self.name) if idx < len(self.cells) else None

    def append(self, path, tag, value):
        pending = self.packet()
        if tag != pending["digest"][:12]:
            raise ValueError("stale tag")
        item = dict(**pending, utc=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                    choice=value)
        self.accept(item)
        with Path(path).open("ab") as out:
            out.write(encode(item).encode("ascii")+b"\n")


def restore(folder, slot, name="session", *, require_complete=False):
    session = Session(slot, name)
    path = Path(folder)/(slot+".jsonl")
    if path.exists():
        for line in path.read_bytes().splitlines():
            item = json.loads(line)
            if encode(item).encode("ascii") != line:
                raise ValueError("noncanonical journal")
            session.accept(item)
    if require_complete and not session.complete:
        raise ValueError("incomplete session "+slot)
    return session


def play(folder, slot, tag=None, choice=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    active = restore(folder, slot)
    if tag is not None or choice is not None:
        active.append(folder/(slot+".jsonl"), tag, choice)
    if active.complete:
        return "COMPLETE"
    packet = active.packet()
    return f'Turn {packet["turn"]}   tag {packet["digest"][:12]}\n'+packet["prompt"]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("slot", choices=list(SLOTS))
    cli.add_argument("tag", nargs="?")
    cli.add_argument("choice", nargs="?")
    args = cli.parse_args()
    try:
        print(play(args.directory, args.slot, args.tag, args.choice))
    except (TypeError, ValueError, KeyError, OSError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
