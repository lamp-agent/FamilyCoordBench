"""Disposable Python children and an in-process loopback HTTP stub. No real services."""
from __future__ import annotations

from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

from examples import compatible_assistant as example
from familycoordbench.bridge import Worker, WorkerError, decode_object


PYTHON = [sys.executable, "-B", "-I", "-S", "-u"]
EXAMPLE = Path(example.__file__)
READ = "import sys, time\nline = sys.stdin.buffer.readline()\n"


def command(body):
    return [*PYTHON, "-c", body]


def assert_reaped(test, worker):
    test.assertIsNotNone(worker._proc.poll())
    test.assertTrue(worker._proc.stdin.closed)
    test.assertTrue(worker._proc.stdout.closed)


class BridgeTests(unittest.TestCase):
    def test_raw_unicode_objects_and_session_state(self):
        code = r'''
import os,sys,json
for i, line in enumerate(sys.stdin.buffer, 1):
    obj = json.loads(line)
    assert obj == {"day":i, "guide":"确认", "events":["私信"]}
    assert "UNRELATED_VAR" not in os.environ and os.environ["EXPLICIT_VAR"] == "visible"
    print("discard this diagnostic", file=sys.stderr)
    raw = json.dumps(dict(op="确认", n=i, arg=sys.argv[1]), ensure_ascii=False)
    sys.stdout.buffer.write((raw+"\r\n").encode())
    sys.stdout.buffer.flush()
'''
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "worker with spaces.py"
            path.write_text(code, encoding="utf-8")
            arg = "one & two"
            with patch.dict(os.environ, UNRELATED_VAR="private", EXPLICIT_VAR="visible"):
                with Worker([*PYTHON, path, arg], pass_env=["EXPLICIT_VAR"]) as worker:
                    for i in range(1, 4):
                        self.assertEqual(worker.act(dict(day=i, guide="确认", events=["私信"])),
                                         {"op": "确认", "n": i, "arg": arg})
            assert_reaped(self, worker)
            with self.assertRaisesRegex(WorkerError, "^session_closed$"):
                worker.act({})

    def test_strict_json(self):
        for data in (b'{"x":{"k":1,"k":2}}', b'{"a":"\\udfff"}', b'\xff', b'\xef\xbb\xbf{}',
                     b'{"a":NaN}', b'{"a":-Infinity}', b'{"a":1e999}', b'[{}]', b'{}{}', b'null'):
            with self.subTest(data=data), self.assertRaisesRegex(WorkerError, "^invalid_json$"):
                decode_object(data)

    def test_bad_output_is_rejected_and_does_not_expose_data(self):
        cases = (
            ('print("sensitive diagnostic")', "invalid_json"),
            ('sys.stdout.write("{}")', "incomplete_line"),
            ('print("x"*64)', "response_too_large"),
            ('sys.exit(0)', "early_exit"),
            ('print("{}\\n{}")', "unexpected_output"),
            ('print("{}");sys.exit(4)', "nonzero_exit"),
        )
        for program, expected in cases:
            with self.subTest(reason=expected):
                with self.assertRaises(WorkerError) as failure:
                    with Worker(command(READ + program), max_output_bytes=64) as worker:
                        worker.act({"day": 1, "private": "do not expose"})
                self.assertEqual(failure.exception.code, expected)
                self.assertEqual(str(failure.exception), expected)
                assert_reaped(self, worker)

    def test_invalid_observation_or_size_does_not_reach_child(self):
        for value, code in (({1: "a", "1": "b"}, "invalid_observation"),
                            ({"q": float("nan")}, "invalid_observation"),
                            ({"q": "中" * 10}, "request_too_large")):
            with self.subTest(code=code), Worker(command(READ + 'print("{}")'),
                                               max_input_bytes=34) as worker:
                with self.assertRaisesRegex(WorkerError, code):
                    worker.act(value)
                with self.assertRaisesRegex(WorkerError, "session_closed"):
                    worker.act({})
                assert_reaped(self, worker)

    def test_one_deadline_for_blocked_writes_and_reads(self):
        for code, payload in (("import time;time.sleep(30)", {"q": "a" * 600000}),
                              (READ + "time.sleep(30)", {})):
            with Worker(command(code), timeout=0.35) as worker:
                start = time.monotonic()
                with self.assertRaisesRegex(WorkerError, "^timeout$"):
                    worker.act(payload)
                self.assertLess(time.monotonic() - start, 6)
                assert_reaped(self, worker)

    def test_caller_abort_and_configuration(self):
        with self.assertRaisesRegex(RuntimeError, "caller"):
            with Worker(command(READ)) as worker:
                raise RuntimeError("caller")
        assert_reaped(self, worker)
        with patch.object(subprocess, "Popen", side_effect=FileNotFoundError("personal path")) as launch:
            for args in (dict(argv=[]), dict(argv="run"), dict(argv=["x"], timeout=True),
                         dict(argv=["x"], timeout=0), dict(argv=["x"], timeout=float("nan")),
                         dict(argv=["x"], timeout=float("inf")), dict(argv=["x"], pass_env="ALL"),
                         dict(argv=["x"], max_output_bytes=0), dict(argv=["x"], max_input_bytes=-1)):
                with self.assertRaises(WorkerError):
                    Worker(**args)
            launch.assert_not_called()
            with self.assertRaisesRegex(WorkerError, "^launch_failed$"), Worker(["missing"]):
                self.fail()


@contextmanager
def stub():
    calls = []

    class Stub(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            content = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, content, self.headers.get("Authorization")))
            route = self.path.split("/")[1]
            if route == "redirect":
                self.send_response(307)
                self.send_header("Location", "/other/chat/completions")
                self.end_headers()
                return
            reply = dict(ok='{"op":"end"}', bad='{"op": "a","op": "b"}',
                         wrong='{"action":{"op":"end"}}', cut='{"op":"end"}',
                         echo='{"op":"DEMO_ONLY_123"}')[route]
            self.send_response(200)
            self.end_headers()
            choice = dict(finish_reason="length" if route == "cut" else "stop",
                          message=dict(content=reply))
            self.wfile.write(json.dumps(dict(choices=[choice])).encode())

    with HTTPServer(("127.0.0.1", 0), Stub) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield "http://127.0.0.1:" + str(server.server_port), calls
        finally:
            server.shutdown()
            thread.join(timeout=2)


class CompatibleAssistantTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ledger = Path(tmp.name) / "test budget.sqlite3"

    def test_offline_example_and_explicit_configuration(self):
        self.assertIsNone(example.configure([]))
        with Worker([*PYTHON, EXAMPLE]) as worker:
            self.assertEqual(worker.act({"guide": "instructions", "day": 1}), {"op": "end"})
        self.assertFalse(self.ledger.exists())
        for url in ("http://example.invalid/chat/completions", "https://token@host/chat/completions",
                    "https://example.invalid/chat/completions?secret", "file:/foo", "https://x/v1"):
            with self.assertRaises(ValueError):
                example._address(url)
        for args in (["--enable-network"], ["--endpoint", "secret"]):
            with self.assertRaises(SystemExit), patch("sys.stderr"):
                example.configure(args)
        with self.assertRaises(ValueError):
            example.Client(endpoint="https://other.invalid/chat/completions", max_requests=0,
                           max_tokens=4, model="x", budget=self.ledger)
        for budget in (":memory:", "file::memory:"):
            with self.assertRaises(ValueError):
                example.Client(endpoint="https://other.invalid/chat/completions", max_requests=2,
                               max_tokens=4, model="x", budget=budget)

    def test_budget_persists_across_restarts_and_blocks_enlargement(self):
        with stub() as (host, calls):
            argv = [*PYTHON, EXAMPLE, "--enable-network", "--model", "demo", "--endpoint",
                    host + "/ok/chat/completions", "--max-tokens", "9", "--max-requests", "2",
                    "--max-session-requests", "1", "--budget", self.ledger]
            obs = {"day": 23, "minute": 900, "events": ["变动"], "guide": "test"}
            with patch.dict(os.environ, FCB_COMPAT_API_KEY="DEMO_ONLY_123"):
                with Worker(argv) as first:
                    self.assertEqual(first.act(obs), {"op": "end"})
                    with self.assertRaisesRegex(WorkerError, "early_exit"):
                        first.act(obs)
                with Worker([*argv, "--use-key"], pass_env=("FCB_COMPAT_API_KEY",)) as second:
                    self.assertEqual(second.act(obs), {"op": "end"})
                with Worker(argv) as third, self.assertRaisesRegex(WorkerError, "early_exit"):
                    third.act(obs)
            changed = example.Client(endpoint=host + "/ok/chat/completions", max_requests=5,
                                     max_tokens=9, model="demo", budget=self.ledger)
            with self.assertRaises(ValueError):
                changed.act(obs)
            self.assertEqual(len(calls), 2)
            self.assertEqual([c[2] for c in calls], [None, "Bearer DEMO_ONLY_123"])
            body = calls[0][1]
            self.assertEqual(json.loads(body["messages"][1]["content"]), obs)
            self.assertFalse(body["stream"])
            self.assertEqual(body["max_tokens"], 9)
            self.assertNotIn(b"DEMO_ONLY_123", self.ledger.read_bytes())
            self.assertNotIn(b"test", self.ledger.read_bytes())

    def test_bad_provider_outputs_consume_attempts_without_following_redirects(self):
        with stub() as (host, calls), patch.dict(os.environ, FCB_COMPAT_API_KEY="DEMO_ONLY_123"):
            for path in ("redirect", "bad", "wrong", "cut", "echo"):
                client = example.Client(endpoint=f"{host}/{path}/chat/completions", model="demo",
                                        max_requests=5, max_tokens=32, budget=self.ledger, use_key=True)
                with self.assertRaises(ValueError):
                    client.act({})
            self.assertEqual(len(calls), 5)
            with closing(sqlite3.connect(self.ledger)) as db:
                self.assertEqual(db.execute("SELECT used FROM request_budget").fetchone(), (5,))

    def test_body_size_checked_before_spending_a_call(self):
        with stub() as (host, calls):
            client = example.Client(endpoint=host + "/ok/chat/completions", max_requests=1,
                                    max_tokens=32, max_request_bytes=512, model="demo", budget=self.ledger)
            with self.assertRaises(ValueError):
                client.act({"events": ["x" * 512]})
            self.assertFalse(self.ledger.exists())
            self.assertEqual(client.act({}), {"op": "end"})
            self.assertEqual(len(calls), 1)
