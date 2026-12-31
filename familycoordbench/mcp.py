"""Local MCP stdio practice for one public HouseholdEnv. No study submissions."""
from __future__ import annotations

import argparse
from copy import deepcopy
import sys

from fcb.adapters import _decode, _Failure
from . import __version__
from .households.catalog import seeds
from .records import encode
from .world import HouseholdEnv
from .world.agenda import CLOSE, HORIZONS
from .world.environment import PLAIN_ACTIONS, WHO_ACTIONS, validate_action


PROTOCOL = "2025-11-25"
LINE_LIMIT = 65536
_TOTALS = ("complete", "clean", "served", "denied", "invalid", "asks", "owner_calls", "actions")


def _object(**fields):
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


def _tool(name, description, *, read_only=False, **fields):
    return dict(name=name, description=description, inputSchema=_object(**fields),
                annotations=dict(readOnlyHint=read_only, destructiveHint=False,
                                 openWorldHint=False, idempotentHint=read_only))


_WHO = dict(type="string", enum=["m0", "m1", "m2", "m3"])
_ACTION = dict(type="object", oneOf=[
    _object(op=dict(type="string", enum=list(PLAIN_ACTIONS))),
    _object(op=dict(type="string", enum=list(WHO_ACTIONS)), who=_WHO),
    _object(op=dict(type="string", const="wait"), minutes=dict(type="integer", minimum=1, maximum=CLOSE)),
    _object(op=dict(type="string", const="book"), who=_WHO,
            choice=dict(type="string", minLength=1, maxLength=200)),
])
_TOOLS = [
    _tool("practice_start", "Start the single practice household and read its first observation."),
    _tool("practice_observe", "Read the current observation without advancing time.", read_only=True),
    _tool("practice_step", "Apply one action from the current guide. The end action skips the "
          "remaining minutes of this day.", action=_ACTION),
    _tool("practice_score", "Read aggregate counters after the final day.", read_only=True),
]


def _error(code, message, uid=None):
    result = dict(jsonrpc="2.0", error=dict(code=code, message=message))
    if type(uid) in (str, int):
        result["id"] = uid
    return result


def _result(data):
    body = dict(practice=True, **data)
    return dict(content=[dict(type="text", text=encode(body).decode("utf-8"))],
                structuredContent=body, isError=False)


def _problem(message):
    return dict(content=[dict(type="text", text=message)], isError=True)


class Practice:
    """One stdio session, one immutable selection of a public development household."""

    def __init__(self, seed=1010, days=7, language="zh"):
        if type(seed) is not int or seed not in seeds("dev"):
            raise ValueError("expected a public development household")
        self._env = HouseholdEnv(seed, days, language=language)
        self._phase = "new"
        self._ids = set()
        self._started = self._done = False
        self._observation = None

    def _call(self, name, args):
        if name != "practice_step" and args:
            return _problem("This tool accepts an empty object.")
        if name == "practice_start":
            if self._started:
                return _problem("Already started. Use practice_observe or start a new process.")
            self._observation = self._env.reset()
            self._started = True
        elif not self._started:
            return _problem("Call practice_start first.")
        elif name == "practice_score":
            if not self._done:
                return _problem("Finish the last day before requesting totals.")
            # Each private outcome also contains the hidden case and need. Never emit rows.
            outcomes = self._env.evaluate()
            totals = {k: sum(row[k] for row in outcomes) for k in _TOTALS}
            return _result(dict(days=len(outcomes), totals=totals))
        elif name == "practice_step":
            if self._done:
                return _problem("Session finished. Use practice_score.")
            if set(args) != {"action"} or not validate_action(args["action"]):
                return _problem("Supply one action object matching the guide and input schema.")
            self._observation, self._done = self._env.step(args["action"])
        return _result(dict(observation=deepcopy(self._observation), done=self._done))

    def handle(self, request):
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
            return _error(-32600, "Invalid Request")
        method, uid = request.get("method"), request.get("id")
        if not isinstance(method, str):
            if "result" in request or "error" in request:
                return None  # This server issues no requests.
            return _error(-32600, "Invalid Request", uid)
        params = request.get("params", {})
        if "id" not in request:
            # Notifications are one-way. Never execute a tool without a request ID.
            if (method == "notifications/initialized" and self._phase == "pending"
                    and isinstance(params, dict)):
                self._phase = "ready"
            return None
        if type(uid) not in (int, str) or uid in self._ids:
            return _error(-32600, "Invalid request ID", uid)
        self._ids.add(uid)
        invalid = _error(-32602, "Invalid params", uid)
        if not isinstance(params, dict) or not isinstance(params.get("_meta", {}), dict):
            return invalid
        params = {k: v for k, v in params.items() if k != "_meta"}
        if method == "initialize":
            info = params.get("clientInfo")
            if self._phase != "new":
                return _error(-32600, "Already initialized", uid)
            if (not isinstance(params.get("protocolVersion"), str)
                    or not isinstance(params.get("capabilities"), dict)
                    or not isinstance(info, dict)
                    or not all(isinstance(info.get(k), str) for k in ("name", "version"))):
                return invalid
            self._phase = "pending"
            result = dict(protocolVersion=PROTOCOL, capabilities={"tools": {"listChanged": False}},
                          serverInfo=dict(name="familycoordbench-practice", version=__version__),
                          instructions="Public synthetic practice only. Start once, follow the guide "
                          "and read aggregate counters at the end. No submission is recorded.")
        elif method == "ping":
            if params:
                return invalid
            result = {}
        elif self._phase != "ready":
            return _error(-32002, "Server not initialized", uid)
        elif method == "tools/list":
            if params:
                return invalid  # All four tools fit on one page. There is no cursor.
            result = dict(tools=deepcopy(_TOOLS))
        elif method == "tools/call":
            name, args = params.get("name"), params.get("arguments", {})
            if (set(params) - {"name", "arguments"} or not isinstance(name, str)
                    or not isinstance(args, dict)):
                return invalid
            if name not in {t["name"] for t in _TOOLS}:
                return _error(-32602, "Unknown tool", uid)
            result = self._call(name, args)
        else:
            return _error(-32601, "Method not found", uid)
        return dict(jsonrpc="2.0", id=uid, result=result)


def serve(session, source, sink):
    """Bound every input frame and keep stdout reserved for JSON-RPC messages."""
    while True:
        line = source.readline(LINE_LIMIT + 1)
        if not line:
            return
        if len(line) > LINE_LIMIT or not line.endswith(b"\n"):
            while line and not line.endswith(b"\n"):
                line = source.readline(LINE_LIMIT + 1)
            reply = _error(-32700, "Invalid message framing")
        else:
            try:
                request = _decode(line)
            except _Failure as exc:
                reply = (_error(-32600, "Invalid Request") if str(exc) == "invalid_object"
                         else _error(-32700, "Parse error"))
            else:
                reply = session.handle(request)
        if reply is not None:
            sink.write(encode(reply) + b"\n")
            sink.flush()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, choices=seeds("dev"), default=1010,
                        metavar="DEV_SEED", help="public development household (default 1010)")
    parser.add_argument("--days", type=int, choices=HORIZONS, default=7)
    parser.add_argument("--language", choices=("zh", "en"), default="zh")
    args = parser.parse_args(argv)
    try:
        serve(Practice(**vars(args)), sys.stdin.buffer, sys.stdout.buffer)
    except BrokenPipeError:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
