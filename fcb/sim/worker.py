"""Trusted local JSONL transport for one FamilySim episode.

A request contains request_id and observation. Echo the ID with an action object.
Flush each UTF-8 line and exit cleanly when stdin closes. No retries or fallback.
"""
from __future__ import annotations

from contextlib import contextmanager
import math
import secrets
import subprocess
import threading
import time
from typing import Callable, Iterator

from ..adapters import _decode, _encode, _Failure
from ..arena.worker import _Session, _remaining, TrialError
from ..suite import encode


class WorkerError(ValueError):
    """A transport error whose message contains only a fixed diagnostic code."""


def _exchange(session, observation):
    deadline = time.monotonic() + session.timeout
    if not isinstance(observation, dict):
        raise WorkerError("invalid_observation")
    request_id = secrets.token_hex(16)
    try:
        wire = _encode(dict(request_id=request_id, observation=observation)) + b"\n"
        if len(wire) > 65536:
            raise WorkerError("request_too_large")
        _decode(wire)  # Reject duplicate keys introduced by JSON key conversion.
    except _Failure:
        raise WorkerError("invalid_observation") from None

    # Windows pipe writes can block if the worker stops reading. The deadline
    # covers both the write and the bounded line read in the arena transport.
    done = threading.Event()
    failed = []

    def write():
        try:
            view = memoryview(wire)
            while view:
                n = session.proc.stdin.write(view)
                if not n:
                    raise BrokenPipeError
                view = view[n:]
        except (OSError, ValueError):
            failed.append(True)
        finally:
            done.set()

    session.expecting.set()
    threading.Thread(target=write, daemon=True).start()
    if not done.wait(_remaining(deadline)):
        raise WorkerError("timeout")
    if failed:
        raise WorkerError("broken_pipe")
    raw = session._reply(deadline)
    if raw is None:
        raise WorkerError("early_exit")
    try:
        reply = _decode(raw)
    except _Failure as exc:
        raise WorkerError(str(exc)) from None
    if set(reply) != {"request_id", "action"} or not isinstance(reply["action"], dict):
        raise WorkerError("invalid_response")
    if reply["request_id"] != request_id:
        raise WorkerError("request_id_mismatch")
    # Bound the bytes actually stored by the suite. Legality belongs to the grader.
    action = reply["action"]
    if len(encode(action).encode("ascii")) > 1024:
        raise WorkerError("action_too_large")
    return action


@contextmanager
def channel(command: list[str], timeout: float = 30.0) -> Iterator[Callable[[dict], dict]]:
    """Yield a one-shot-per-observation callable for one fresh worker process."""
    if (not isinstance(command, list) or not command or not command[0]
            or any(not isinstance(s, str) or "\0" in s for s in command)):
        raise WorkerError("invalid_command")
    if (type(timeout) not in (int, float) or not 0 < timeout <= threading.TIMEOUT_MAX
            or not math.isfinite(timeout)):
        raise WorkerError("invalid_timeout")
    try:
        session = _Session(command, timeout)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise WorkerError("launch_failed") from None

    stopped = None

    def choose(observation):
        nonlocal stopped
        if stopped:
            raise WorkerError("channel_closed")
        try:
            return _exchange(session, observation)
        except (TrialError, WorkerError) as exc:
            stopped = str(exc)
            session.close()
            raise WorkerError(stopped) from None

    try:
        yield choose
        if stopped:
            # A caller that caught a transport error cannot mark the episode complete.
            raise WorkerError(stopped)
        try:
            session.finish()
        except TrialError as exc:
            raise WorkerError(str(exc)) from None
        except (OSError, subprocess.SubprocessError):
            raise WorkerError("shutdown_failed") from None
    finally:
        if not stopped:
            stopped = "channel_closed"
            session.close()
