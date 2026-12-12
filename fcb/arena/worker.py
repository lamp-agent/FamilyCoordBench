"""Collect a closed-loop arena trial from one fresh local JSONL process per slot."""
from __future__ import annotations

import argparse
import hashlib
import io
import math
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
import threading
import time

from . import PROTOCOL
from .play import read, replay, submit
from .protocol import SLOTS, assignments
from ..adapters import _decode, _Failure
from ..suite import encode


class TrialError(ValueError):
    """A diagnostic code that contains no model text or command-line arguments."""


def _remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TrialError("timeout")
    return seconds


class _Session:
    """Use a single process for the full conversation. There is no restart path."""

    def __init__(self, command, timeout):
        self.timeout = timeout
        self.expecting = threading.Event()
        self.responses = Queue()
        self.proc = subprocess.Popen(
            command, shell=False, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, bufsize=0,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.reader = threading.Thread(target=self._receive, daemon=True)
        self.reader.start()

    def _receive(self):
        # Read even during simulation so unsolicited output cannot accumulate
        # as apparent replies to future prompts.
        try:
            with io.BufferedReader(self.proc.stdout) as stream:
                while True:
                    line = stream.readline(65537)
                    if not line:
                        self.responses.put(None)
                        return
                    if not self.expecting.is_set():
                        raise TrialError("unexpected_output")
                    self.expecting.clear()
                    if len(line) > 65536:
                        raise TrialError("response_too_large")
                    if not line.endswith(b"\n"):
                        raise TrialError("incomplete_line")
                    self.responses.put(line)
        except TrialError as exc:
            self.responses.put(exc)
        except (ValueError, OSError):
            self.responses.put(TrialError("broken_pipe"))

    def _reply(self, deadline):
        try:
            value = self.responses.get(timeout=_remaining(deadline))
        except Empty:
            raise TrialError("timeout") from None
        if isinstance(value, TrialError):
            raise value
        return value

    def exchange(self, wave, prompt):
        deadline = time.monotonic() + self.timeout
        request_id = hashlib.sha256(f"{wave}\n{prompt}".encode("utf-8")).hexdigest()
        request = {"wave": wave, "prompt": prompt, "request_id": request_id}
        wire = (encode(request) + "\n").encode("ascii")
        done = threading.Event()
        failed = []

        def write():
            try:
                view = memoryview(wire)
                while view:
                    n = self.proc.stdin.write(view)
                    if not n:
                        raise BrokenPipeError
                    view = view[n:]
            except (OSError, ValueError):
                failed.append(True)
            finally:
                done.set()

        # A worker that never reads may block the write, including on Windows.
        self.expecting.set()
        threading.Thread(target=write, daemon=True).start()
        if not done.wait(_remaining(deadline)):
            raise TrialError("timeout")
        if failed:
            raise TrialError("broken_pipe")
        raw = self._reply(deadline)
        if raw is None:
            raise TrialError("early_exit")
        try:
            obj = _decode(raw)
        except _Failure as exc:
            raise TrialError(exc.args[0]) from None
        if set(obj) != {"request_id", "response"} or not isinstance(obj["response"], str):
            raise TrialError("invalid_response")
        if obj["request_id"] != request_id:
            raise TrialError("request_id_mismatch")
        return obj["response"]

    def finish(self):
        deadline = time.monotonic() + self.timeout
        self.proc.stdin.close()
        if self._reply(deadline) is not None:
            raise TrialError("unexpected_output")
        try:
            rc = self.proc.wait(timeout=_remaining(deadline))
        except subprocess.TimeoutExpired:
            raise TrialError("timeout") from None
        if rc != 0:
            raise TrialError("nonzero_exit")

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait(timeout=3)
        self.proc.stdin.close()
        self.reader.join(timeout=1)
        self.proc.stdout.close()


def _save(folder, state):
    pending = folder / "status.tmp"
    pending.write_bytes((encode(state) + "\n").encode("ascii"))
    pending.replace(folder / "status.json")


def collect(out, command, timeout=60):
    """Write new journals. On failure preserve the accepted prefix and abort."""
    if not math.isfinite(timeout) or not 0 < timeout <= threading.TIMEOUT_MAX:
        raise ValueError("timeout must be positive and finite")
    if not command or isinstance(command, str) or not command[0]:
        raise ValueError("supply a local executable after --worker")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    meta = out / "transport"
    meta.mkdir()
    state = dict(protocol=PROTOCOL, state="running", timeout_seconds=timeout,
                 slot=None, wave=None, completed_slots=[], submitted_waves=0, error=None)
    _save(meta, state)
    try:
        for slot in SLOTS:
            state.update(slot=slot, wave=1)
            _save(meta, state)
            screen = submit(out, slot)
            session = _Session(command, timeout)
            try:
                while screen != "COMPLETE":
                    header, _, prompt = screen.partition("\n")
                    match = re.fullmatch(r"Wave (\d+) +tag ([a-f0-9]{12})", header)
                    if not match or int(match[1]) != state["wave"] or not prompt:
                        raise TrialError("invalid_screen")
                    started = time.monotonic()
                    response = session.exchange(state["wave"], prompt)
                    latency = round((time.monotonic() - started) * 1000, 3)
                    try:
                        screen = submit(out, slot, match[2], response)
                    except ValueError:
                        raise TrialError("invalid_submission") from None
                    state["submitted_waves"] += 1
                    item = dict(slot=slot, wave=state["wave"], latency_ms=latency)
                    with (meta / "timings.jsonl").open("ab") as log:
                        log.write((encode(item) + "\n").encode("ascii"))
                    if screen != "COMPLETE":
                        state["wave"] += 1
                    _save(meta, state)
                session.finish()
            finally:
                session.close()
            packet, records = replay(slot, read(out / (slot + ".jsonl")))
            if packet["indices"] or len(records) != len(assignments()[slot]):
                raise TrialError("incomplete_replay")
            state["completed_slots"].append(slot)
            _save(meta, state)
        state.update(state="complete", slot=None, wave=None)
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
    parser.add_argument("--out", required=True, type=Path, help="new directory for the eight journals")
    parser.add_argument("--timeout", type=float, default=60, help="seconds per worker round trip")
    parser.add_argument("--worker", nargs=argparse.REMAINDER, required=True,
                        help="trusted local executable and arguments, must be last")
    args = parser.parse_args()
    try:
        state = collect(args.out, args.worker, args.timeout)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Collected {len(state['completed_slots'])} sessions and "
          f"{state['submitted_waves']} waves. Grading is separate.")


if __name__ == "__main__":
    main()
