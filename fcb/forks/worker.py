"""Collect unscored Forks journals from a trusted local JSONL worker."""
from __future__ import annotations

import argparse
from contextlib import closing
import math
from pathlib import Path
import threading
import time

from . import PROTOCOL
from .play import Session, restore
from .protocol import SLOTS
from ..arena.worker import TrialError, _Session, _save
from ..suite import encode


PROCESSES = ("session", "decision")


def _decision(active, path, channel, meta, state):
    packet = active.packet()
    state["turn"] = packet["turn"]
    _save(meta, state)
    wave = 1 if state["process"] == "decision" else packet["turn"]
    started = time.monotonic()
    response = channel.exchange(wave, packet["prompt"])
    latency = round((time.monotonic() - started) * 1000, 3)
    try:
        active.append(path, packet["digest"][:12], response)
    except ValueError:
        raise TrialError("invalid_submission") from None
    state["submitted_turns"] += 1
    timing = dict(slot=active.slot, turn=packet["turn"], latency_ms=latency)
    with (meta / "timings.jsonl").open("ab") as stream:
        stream.write((encode(timing) + "\n").encode("ascii"))
    _save(meta, state)


def collect(out, command, timeout=60, *, process="session", label="session"):
    """Start a new trial. Preserve accepted choices and abort on the first failure."""
    if process not in PROCESSES:
        raise ValueError("process must be session or decision")
    if not math.isfinite(timeout) or not 0 < timeout <= threading.TIMEOUT_MAX:
        raise ValueError("timeout must be positive and finite")
    if not command or isinstance(command, str) or not command[0]:
        raise ValueError("supply a local executable after --worker")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    meta = out / "transport"
    meta.mkdir()
    state = dict(protocol=PROTOCOL, state="running", process=process, timeout_seconds=timeout,
                 slot=None, turn=None, completed_slots=[], submitted_turns=0, error=None)
    _save(meta, state)
    try:
        for slot in SLOTS:
            state.update(slot=slot, turn=1)
            _save(meta, state)
            path = out / (slot + ".jsonl")
            active = Session(slot, label)
            if len(active.cells) != 24 or len({cell[0] for cell in active.cells}) != 24:
                raise TrialError("invalid_schedule")
            while not active.complete:
                state["turn"] = active.count + 1
                with closing(_Session(command, timeout)) as channel:
                    _decision(active, path, channel, meta, state)
                    if process == "session":
                        while not active.complete:
                            _decision(active, path, channel, meta, state)
                    channel.finish()
            replay = restore(out, slot, label, require_complete=True)
            if (replay.history != active.history or replay.count != active.count
                    or len(replay.records) != 24 or replay.records != active.records):
                raise TrialError("replay_mismatch")
            state["completed_slots"].append(slot)
            _save(meta, state)
        state.update(state="complete", slot=None, turn=None)
        _save(meta, state)
        return state
    except BaseException as exc:
        code = "interrupted" if isinstance(exc, KeyboardInterrupt) else "transport_error"
        state.update(state="aborted", error=str(exc) if isinstance(exc, TrialError) else code)
        _save(meta, state)
        if isinstance(exc, (KeyboardInterrupt, SystemExit, TrialError)):
            raise
        raise TrialError(code) from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="new directory for the journals")
    parser.add_argument("--timeout", type=float, default=60, help="seconds per worker round trip")
    parser.add_argument("--process", choices=PROCESSES, default="session",
                        help="start a fresh worker for each session (default) or decision")
    parser.add_argument("--worker", nargs=argparse.REMAINDER, required=True,
                        help="trusted local executable and arguments, must be last")
    args = parser.parse_args()
    try:
        state = collect(args.out, args.worker, args.timeout, process=args.process)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Collected {len(state['completed_slots'])} sessions and "
          f"{state['submitted_turns']} decisions. Grading is separate.")


if __name__ == "__main__":
    main()
