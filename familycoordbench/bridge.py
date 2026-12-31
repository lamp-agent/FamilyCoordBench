"""One trusted assistant process per session. The wire carries plain JSON objects."""
from __future__ import annotations

import math
import os
from queue import Empty, Queue
import re
import subprocess
import threading
import time

from fcb.adapters import _decode, _encode, _Failure


class WorkerError(ValueError):
    """The only diagnostics returned to the runner are fixed short codes."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def decode_object(raw):
    """Reject duplicate keys at every depth, non-finite numbers and malformed UTF-8."""
    try:
        return _decode(raw)
    except _Failure:
        raise WorkerError("invalid_json") from None


def _request(obj, limit):
    if not isinstance(obj, dict):
        raise WorkerError("invalid_observation")
    try:
        raw = _encode(obj) + b"\n"
        if len(raw) > limit:
            raise WorkerError("request_too_large")
        # An integer key could change type or collide with a string in JSON.
        if _decode(raw) != obj:
            raise WorkerError("invalid_observation")
    except (_Failure, RecursionError):
        raise WorkerError("invalid_observation") from None
    return raw


def _remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise WorkerError("timeout")
    return seconds


def _environment(pass_env):
    # This limits accidental inheritance. The program runs with the caller's privileges.
    names = ("PATH", "SystemRoot", "WINDIR", "SystemDrive", "PATHEXT", "TMP", "TEMP",
             "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", *pass_env)
    return {k: os.environ[k] for k in names if k in os.environ}


class Worker:
    """Serial, synchronous interface. Create a new instance after any transport error."""

    def __init__(self, argv, timeout=10, max_input_bytes=1_048_576, max_output_bytes=65_536,
                 *, pass_env=()):
        if not isinstance(argv, (list, tuple)) or not argv:
            raise WorkerError("invalid_command")
        try:
            args = tuple(os.fspath(arg) for arg in argv)
        except TypeError:
            raise WorkerError("invalid_command") from None
        if (not all(isinstance(arg, str) and "\0" not in arg for arg in args)
                or not args[0] or (os.name == "nt" and args[0].lower().endswith((".cmd", ".bat")))):
            raise WorkerError("invalid_command")
        if (type(timeout) not in (int, float) or not 0 < timeout <= threading.TIMEOUT_MAX
                or not math.isfinite(timeout)):
            raise WorkerError("invalid_timeout")
        if not all(type(n) is int and 1 <= n <= 64 * 1024 * 1024
                   for n in (max_input_bytes, max_output_bytes)):
            raise WorkerError("invalid_limit")
        if not isinstance(pass_env, (tuple, list)) or not all(
                isinstance(k, str) and re.fullmatch("[a-zA-Z_][a-zA-Z0-9_]*", k) for k in pass_env):
            raise WorkerError("invalid_environment")
        self._argv, self._pass_env = args, tuple(pass_env)
        self._timeout, self._input, self._output = timeout, max_input_bytes, max_output_bytes
        self._responses = Queue()
        self._expecting = threading.Event()
        self._proc = self._reader = self._writer = None
        self._closed = False

    def __enter__(self):
        if self._proc is not None or self._closed:
            raise WorkerError("session_closed")
        try:
            self._proc = subprocess.Popen(
                self._argv, shell=False, close_fds=True, env=_environment(self._pass_env),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                bufsize=0, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.SubprocessError, ValueError, OverflowError):
            self._closed = True
            raise WorkerError("launch_failed") from None
        self._reader = threading.Thread(target=self._receive, daemon=True)
        try:
            self._reader.start()
        except RuntimeError:
            self.close()
            raise WorkerError("launch_failed") from None
        return self

    def _receive(self):
        # Keep reading between turns to catch trailing or unsolicited bytes.
        partial = bytearray()
        try:
            while True:
                block = self._proc.stdout.read(min(self._output + 1, 65536))
                if not block:
                    if partial:
                        raise WorkerError("incomplete_line")
                    self._responses.put(None)
                    return
                if not self._expecting.is_set():
                    raise WorkerError("unexpected_output")
                partial.extend(block)
                end = block.find(b"\n")
                if end >= 0 and end + 1 != len(block):
                    raise WorkerError("unexpected_output")
                if len(partial) > self._output:
                    raise WorkerError("response_too_large")
                if end >= 0:
                    self._expecting.clear()
                    self._responses.put(bytes(partial))
                    partial.clear()
        except WorkerError as exc:
            self._responses.put(exc.code)
        except (OSError, ValueError):
            self._responses.put("broken_pipe")

    def _receive_one(self, deadline):
        try:
            item = self._responses.get(timeout=_remaining(deadline))
        except Empty:
            raise WorkerError("timeout") from None
        if isinstance(item, str):
            raise WorkerError(item)
        return item

    def _send(self, raw, deadline):
        # On Windows a full stdin pipe can block even before a timeout on stdout.
        sent = threading.Event()
        error = []

        def write():
            try:
                view = memoryview(raw)
                while view:
                    n = self._proc.stdin.write(view)
                    if not n:
                        raise BrokenPipeError
                    view = view[n:]
            except (OSError, ValueError):
                error.append(True)
            finally:
                sent.set()

        self._expecting.set()
        self._writer = threading.Thread(target=write, daemon=True)
        self._writer.start()
        if not sent.wait(_remaining(deadline)):
            raise WorkerError("timeout")
        if error:
            raise WorkerError("broken_pipe")

    def act(self, observation):
        if self._proc is None or self._closed:
            raise WorkerError("session_closed")
        deadline = time.monotonic() + self._timeout
        try:
            raw = _request(observation, self._input)
            self._send(raw, deadline)
            answer = self._receive_one(deadline)
            if answer is None:
                raise WorkerError("early_exit")
            action = decode_object(answer)
            _remaining(deadline)
            return action
        except WorkerError:
            self.close()
            raise
        except (OSError, RuntimeError, ValueError):
            self.close()
            raise WorkerError("transport_error") from None

    def _finish(self):
        deadline = time.monotonic() + self._timeout
        try:
            self._proc.stdin.close()
            if self._receive_one(deadline) is not None:
                raise WorkerError("unexpected_output")
            if self._proc.wait(timeout=_remaining(deadline)):
                raise WorkerError("nonzero_exit")
        except subprocess.TimeoutExpired:
            raise WorkerError("timeout") from None
        except OSError:
            raise WorkerError("broken_pipe") from None

    def close(self):
        """Abort without waiting for a graceful reply. Never reuse this instance."""
        if self._closed:
            return
        self._closed = True
        child = self._proc
        if child is None:
            return
        try:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            raise WorkerError("shutdown_failed") from None
        finally:
            for thread in (self._writer, self._reader):
                if thread is not None and thread.is_alive():
                    thread.join(timeout=0.25)
            child.stdin.close()
            child.stdout.close()

    def __exit__(self, exc_type, exc, traceback):
        try:
            if exc_type is None and not self._closed:
                self._finish()
        finally:
            self.close()
