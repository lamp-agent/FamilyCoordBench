"""Offline transport checks. No HTTP requests or provider credentials are used."""
from io import BytesIO
import json
import os
import sys
import time
import unittest
from unittest.mock import patch

from fcb.adapters import ChatPolicy, StdioPolicy, _MAX_RESPONSE


def local(code, timeout=5):
    return StdioPolicy([sys.executable, "-B", "-u", "-c", code], timeout=timeout)


class StdioTests(unittest.TestCase):
    def test_reuses_worker_and_flushes_long_utf8_lines(self):
        code = """
import sys, json
for line in sys.stdin.buffer:
    data = json.loads(line)
    sys.stderr.buffer.write(b'.' * 300000)
    if 'first' in data:
        count = 0
    count += 1
    answer = {'n':count,'text':data['text']}
    if count == 1:
        answer = {'action':answer,'usage':{'input_tokens':10,'output_tokens':12,'extra':'drop'}}
    sys.stdout.buffer.write(json.dumps(answer,ensure_ascii=False).encode('utf-8') + b'\\r\\n')
"""
        with local(code) as policy:
            payload = "家庭\n中文" * 20000
            self.assertEqual(policy({"first": True, "text": payload}), {"n": 1, "text": payload})
            self.assertEqual(policy.last_usage["input_tokens"], 10)
            self.assertEqual(policy.last_usage["output_tokens"], 12)
            self.assertNotIn("extra", policy.last_usage)
            self.assertEqual(policy({"text": "second"}), {"n": 2, "text": "second"})
            self.assertEqual(set(policy.last_usage), {"latency_ms"})
        self.assertIsNone(policy._proc)
        policy.close()
        self.assertEqual(policy({}), {})
        self.assertEqual(policy.last_usage["error"], "closed")

    def test_invalid_payloads_restart_cleanly(self):
        for payload in (b'\xff\n', b'junk\n', b'{"k": 1}', b'[]\n', b'{"v":NaN}\n',
                        b'{"v":1e999}\n', b'{"a":1,"a":0}\n', b'{"action":[],"usage":{}}\n',
                        b'{"action":{},"usage":[]}\n', b'{"action":{},"usage":{},"extra":1}\n'):
            with self.subTest(payload=payload):
                code = "import sys; sys.stdin.buffer.readline(); sys.stdout.buffer.write(" + repr(payload) + ")"
                with local(code) as policy:
                    self.assertEqual(policy({}), {})
                    self.assertIn("error", policy.last_usage)
                    self.assertIsNone(policy._proc)

    def test_too_much_output(self):
        with local("import sys; sys.stdin.readline(); print('x'*3000000)") as policy:
            self.assertEqual(policy({}), {})
            self.assertEqual(policy.last_usage["error"], "response_too_large")

    def test_deadline_includes_a_blocked_write(self):
        with local("import time; time.sleep(30)", timeout=0.25) as policy:
            started = time.monotonic()
            self.assertEqual(policy({"large": "z" * 1048576}), {})
            self.assertLess(time.monotonic() - started, 6)
            self.assertEqual(policy.last_usage["error"], "timeout")
            self.assertIsNone(policy._proc)

    def test_incomplete_reply_cannot_poison_next_call(self):
        code = """
import sys,json,time
for line in sys.stdin:
    if json.loads(line)['hang']:
        print('{', end='', flush=True)
        time.sleep(30)
    print('{"ok":true}', flush=True)
"""
        with local(code, timeout=0.3) as policy:
            self.assertEqual(policy({"hang": True}), {})
            self.assertEqual(policy.last_usage["error"], "timeout")
            policy.timeout = 5
            self.assertEqual(policy({"hang": False}), {"ok": True})
            self.assertNotIn("error", policy.last_usage)

    def test_setup_and_input_errors(self):
        for value in ([], "python -u", [None], [""]):
            with self.assertRaises(ValueError):
                StdioPolicy(value)
        with StdioPolicy(["fcb-deliberately-nonexistent-executable-3e6d"]) as policy:
            self.assertEqual(policy({"n": float("inf")}), {})
            self.assertEqual(policy.last_usage["error"], "invalid_input")
            self.assertEqual(policy({}), {})
            self.assertEqual(policy.last_usage["error"], "transport_error")


def response(obj, status=200):
    result = BytesIO(obj if isinstance(obj, bytes) else json.dumps(obj).encode())
    result.status = status
    return result


def completion(content, usage=None, finish_reason="stop"):
    return response({"choices": [{"message": {"content": content}, "finish_reason": finish_reason}],
                     "usage": usage})


class ChatTests(unittest.TestCase):
    def test_endpoint_checks(self):
        for endpoint in ("http://example.invalid", "https://user:pass@example.invalid/v1",
                         "http://127.0.0.1.example.org", "ftp://localhost", "http://[::1",
                         "http://localhost:123/x#bad", "http://localhost\\@evil.invalid",
                         "http://localhost:0", "http://127.0.0.1\n.example.org", ""):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                ChatPolicy(endpoint, "trial")
        for value in (0, float("nan"), -1, float("inf")):
            with self.assertRaises(ValueError):
                ChatPolicy("http://localhost", "trial", timeout=value)

    @patch.dict(os.environ, {"FCB_TEST_TOKEN": "sample-placeholder"})
    @patch("fcb.adapters.http.client.HTTPSConnection")
    def test_body_usage_and_redirect(self, connect):
        conn = connect.return_value
        conn.getresponse.side_effect = [
            completion('{"op":"ask"}', {"prompt_tokens": 42, "completion_tokens": 7,
                                        "debug": "private text"}),
            response(b"private text", status=307),
        ]
        endpoint = "https://api.example.invalid:8443/v1/chat/completions?version=test"
        observation = {"instruction": "排序", "action_schema": {"op": "ask"}}
        with ChatPolicy(endpoint, "demo", api_key_env="FCB_TEST_TOKEN", timeout=4) as policy:
            connect.assert_not_called()
            self.assertEqual(policy(observation), {"op": "ask"})
            connect.assert_called_once_with("api.example.invalid", 8443, timeout=4)
            args, kwargs = conn.request.call_args
            self.assertEqual(args, ("POST", "/v1/chat/completions?version=test"))
            self.assertEqual(kwargs["headers"]["Authorization"], "Bearer sample-placeholder")
            data = json.loads(kwargs["body"])
            self.assertEqual(json.loads(data["messages"][1]["content"]), observation)
            self.assertIn("JSON", data["messages"][0]["content"])
            self.assertEqual(data["model"], "demo")
            self.assertEqual(policy.last_usage["input_tokens"], 42)
            self.assertEqual(policy.last_usage["output_tokens"], 7)
            self.assertEqual(policy(observation), {})
            self.assertEqual(policy.last_usage["error"], "http_307")
            self.assertEqual(set(policy.last_usage), {"latency_ms", "error"})
            self.assertEqual(conn.request.call_count, 2)
            self.assertEqual(conn.close.call_count, 2)
            self.assertNotIn("sample-placeholder", repr(policy.__dict__))
            self.assertNotIn("private text", repr(policy.last_usage))

    @patch("fcb.adapters.http.client.HTTPConnection")
    def test_invalid_content_and_transport_failures(self, connect):
        cases = [
            (response({"choices": []}), "invalid_response"),
            (completion(None), "invalid_response"),
            (completion("[]"), "invalid_object"),
            (completion("Here is the JSON object {}"), "invalid_json"),
            (completion("{}", finish_reason="length"), "truncated"),
            (response(b" " * (_MAX_RESPONSE + 1)), "response_too_large"),
            (response(b"PRIVATE", 429), "http_429"),
            (TimeoutError("PRIVATE"), "timeout"),
            (OSError("PRIVATE"), "transport_error"),
        ]
        conn = connect.return_value
        conn.getresponse.side_effect = [reply for reply, code in cases]
        with ChatPolicy("http://[::1]:9999/v1/chat/completions", "demo", api_key_env="") as policy:
            for _, code in cases:
                with self.subTest(code=code):
                    self.assertEqual(policy({"instruction": "PRIVATE"}), {})
                    self.assertEqual(policy.last_usage["error"], code)
                    self.assertNotIn("PRIVATE", repr(policy.last_usage))
                    self.assertNotIn("Authorization", conn.request.call_args.kwargs["headers"])
        self.assertEqual(conn.close.call_count, len(cases))

    @patch("fcb.adapters.http.client.HTTPConnection")
    def test_parse_failure_keeps_reported_token_usage(self, connect):
        connect.return_value.getresponse.return_value = completion(
            "invalid", {"input_tokens": 12, "output_tokens": 0, "debug": "PRIVATE"})
        policy = ChatPolicy("http://127.0.0.1/v1/chat/completions", "demo", api_key_env="")
        self.assertEqual(policy({}), {})
        self.assertEqual(policy.last_usage["input_tokens"], 12)
        self.assertEqual(policy.last_usage["output_tokens"], 0)
        self.assertEqual(policy.last_usage["error"], "invalid_json")
        self.assertNotIn("debug", policy.last_usage)


if __name__ == "__main__":
    unittest.main()
