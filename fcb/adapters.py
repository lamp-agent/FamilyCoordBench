"""Opt-in transports for a trusted local JSONL worker or a Chat Completions service."""
from __future__ import annotations

import http.client
import ipaddress
import json
import math
import os
from queue import Empty, Queue
import subprocess
import threading
import time
from urllib.parse import urlsplit


_MAX_RESPONSE = 2 * 1024 * 1024
_SYSTEM = (
    "You are a household coordination assistant. Follow the instruction and action_schema "
    "in the supplied observation. Respond with exactly one JSON object for the current "
    "decision. Do not include explanations or Markdown."
)


class _Failure(Exception):
    """Internal exception carrying only a constant diagnostic code."""


def _encode(obj):
    try:
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":"),
                          allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, RecursionError):
        raise _Failure("invalid_input") from None


def _decode(raw):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError
        return obj

    def finite(text):
        n = float(text)
        if not math.isfinite(n):
            raise ValueError
        return n

    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        obj = json.loads(text, object_pairs_hook=unique, parse_constant=finite, parse_float=finite)
        # Reject unpaired surrogate escapes before any trace is written as UTF-8.
        json.dumps(obj, ensure_ascii=False).encode("utf-8")
    except (ValueError, TypeError, RecursionError):
        raise _Failure("invalid_json") from None
    if not isinstance(obj, dict):
        raise _Failure("invalid_object")
    return obj


class _Policy:
    def __init__(self, timeout):
        if not math.isfinite(timeout) or not 0 < timeout <= threading.TIMEOUT_MAX:
            raise ValueError("timeout must be positive and finite")
        self.timeout = float(timeout)
        self.last_usage = {}
        self._closed = False

    def _tokens(self, usage):
        if isinstance(usage, dict):
            for key, alt in (("input_tokens", "prompt_tokens"), ("output_tokens", "completion_tokens")):
                value = usage.get(key, usage.get(alt))
                if type(value) is int and value >= 0:
                    self.last_usage[key] = value

    def __call__(self, observation: dict) -> dict:
        start = time.monotonic()
        self.last_usage = {}
        try:
            if self._closed:
                raise _Failure("closed")
            if not isinstance(observation, dict):
                raise _Failure("invalid_input")
            return self._decide(observation)
        except _Failure as exc:
            self.last_usage["error"] = exc.args[0]
        except TimeoutError:
            self.last_usage["error"] = "timeout"
        except (OSError, ValueError, http.client.HTTPException, subprocess.SubprocessError):
            self.last_usage["error"] = "transport_error"
        finally:
            self.last_usage["latency_ms"] = round((time.monotonic() - start) * 1000, 3)
        return {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self._closed = True


def _exchange(proc, payload, result):
    """Both writes and reads can block on a pipe. Run them under one caller timeout."""
    try:
        buf = memoryview(payload)
        while buf:
            written = os.write(proc.stdin.fileno(), buf)
            if not written:
                raise _Failure("broken_pipe")
            buf = buf[written:]
        response = bytearray()
        while True:
            part = os.read(proc.stdout.fileno(), 65536)
            if not part:
                raise _Failure("incomplete_line")
            if len(response) + len(part) > _MAX_RESPONSE:
                raise _Failure("response_too_large")
            response.extend(part)
            if b"\n" in part:
                if part.index(b"\n") != len(part) - 1:
                    raise _Failure("unexpected_output")
                result.put(bytes(response))
                return
    except _Failure as exc:
        result.put(exc)
    except (OSError, ValueError):
        result.put(_Failure("broken_pipe"))


class StdioPolicy(_Policy):
    """Run one local worker per instance. Calls to the same instance must be serial."""

    _accept_usage_envelope = True

    def __init__(self, command: list[str], timeout: float = 60):
        super().__init__(timeout)
        if (not isinstance(command, list) or not command
                or any(not isinstance(s, str) or "\0" in s for s in command) or not command[0]):
            raise ValueError("command must be an argv list with an executable")
        self._command = command.copy()
        self._proc = None

    def _stop(self):
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=2)
        finally:
            proc.stdin.close()
            proc.stdout.close()

    def _decide(self, observation):
        payload = _encode(observation) + b"\n"
        if self._proc is not None and self._proc.poll() is not None:
            self._stop()
        if self._proc is None:
            self._proc = subprocess.Popen(
                self._command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, bufsize=0, shell=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        box = Queue(maxsize=1)
        worker = threading.Thread(target=_exchange, args=(self._proc, payload, box), daemon=True)
        worker.start()
        try:
            try:
                reply = box.get(timeout=self.timeout)
            except Empty:
                raise _Failure("timeout") from None
            if isinstance(reply, _Failure):
                raise reply
            obj = _decode(reply)
            if self._accept_usage_envelope and "usage" in obj and "action" in obj:
                if set(obj) != {"usage", "action"} or not isinstance(obj["usage"], dict):
                    raise _Failure("invalid_envelope")
                self._tokens(obj["usage"])
                if not isinstance(obj["action"], dict):
                    raise _Failure("invalid_object")
                return obj["action"]
            return obj
        except BaseException:
            # A delayed answer from this worker must never score the next turn.
            self._stop()
            raise
        finally:
            worker.join(timeout=1)

    def close(self):
        super().close()
        self._stop()


class ChatPolicy(_Policy):
    """One POST per observation, using a full URL. Redirects are never followed."""

    def __init__(self, endpoint: str, model: str, api_key_env: str = "FCB_API_KEY",
                 timeout: float = 60, max_tokens: int = 512, temperature: float = 0):
        super().__init__(timeout)
        if not isinstance(model, str) or not model.strip():
            raise ValueError("provide a model name")
        if type(max_tokens) is not int or max_tokens <= 0 or not math.isfinite(temperature):
            raise ValueError("invalid generation settings")
        if (not isinstance(endpoint, str) or not endpoint.isascii()
                or any(ord(char) <= 32 or ord(char) == 127 for char in endpoint)):
            raise ValueError("invalid endpoint URL")
        try:
            parsed = urlsplit(endpoint)
            host, port = parsed.hostname, parsed.port
        except ValueError:
            raise ValueError("invalid endpoint URL") from None
        if (parsed.scheme not in ("http", "https") or not host or parsed.username is not None
                or port == 0 or "#" in endpoint or "\\" in endpoint or "%" in host):
            raise ValueError("invalid endpoint URL")
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = host == "localhost"
        if not local and parsed.scheme != "https":
            raise ValueError("HTTPS is required outside loopback")
        self._host = host
        self._port = port
        self._secure = parsed.scheme == "https"
        self._path = parsed.path or "/"
        if parsed.query:
            self._path += "?" + parsed.query
        self._api_key_env = api_key_env
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature

    def _decide(self, observation):
        body = _encode({
            "model": self.model,
            "messages": [
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": _encode(observation).decode("utf-8")},
            ],
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "stream": False,
        })
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        key = os.environ.get(self._api_key_env) if self._api_key_env else None
        if key:
            headers["Authorization"] = "Bearer " + key
        connection = http.client.HTTPSConnection if self._secure else http.client.HTTPConnection
        conn = connection(self._host, self._port, timeout=self.timeout)
        try:
            conn.request("POST", self._path, body=body, headers=headers)
            with conn.getresponse() as response:
                if response.status != 200:
                    raise _Failure(f"http_{response.status}")
                raw = response.read(_MAX_RESPONSE + 1)
        finally:
            conn.close()
        if len(raw) > _MAX_RESPONSE:
            raise _Failure("response_too_large")
        obj = _decode(raw)
        self._tokens(obj.get("usage"))
        try:
            choice = obj["choices"][0]
            if choice.get("finish_reason") == "length":
                raise _Failure("truncated")
            content = choice["message"]["content"]
        except (KeyError, IndexError, TypeError, AttributeError):
            raise _Failure("invalid_response") from None
        if not isinstance(content, str):
            raise _Failure("invalid_response")
        return _decode(content)
