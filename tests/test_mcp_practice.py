"""Exercise MCP lifecycle, visibility and wire framing using only the standard library."""
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import unittest

from familycoordbench.households.catalog import seeds
from familycoordbench.mcp import LINE_LIMIT, PROTOCOL, Practice, serve
from familycoordbench.records import encode
from familycoordbench.world import HouseholdEnv


def request(uid, method, **params):
    return dict(jsonrpc="2.0", id=uid, method=method, params=params)


def initialize(uid=0, version=PROTOCOL):
    return request(uid, "initialize", protocolVersion=version, capabilities={},
                   clientInfo={"name": "practice-client", "version": "1"})


READY = {"jsonrpc": "2.0", "method": "notifications/initialized"}


def call(uid, name, **args):
    return request(uid, "tools/call", name="practice_" + name, arguments=args)


def start_session(days=1):
    s = Practice(days=days)
    s.handle(initialize())
    s.handle(READY)
    return s


def data(response):
    result = response["result"]
    assert not result["isError"]
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    return result["structuredContent"]


class PracticeTests(unittest.TestCase):
    def test_version_negotiation_id_rules_and_readiness(self):
        s = Practice()
        self.assertEqual(s.handle(request(1, "tools/list"))["error"]["code"], -32002)
        self.assertEqual(s.handle(request(2, "initialize"))["error"]["code"], -32602)
        self.assertIsNone(s.handle(READY))
        reply = s.handle(initialize("client", "2030-01-01"))
        self.assertEqual(reply["id"], "client")
        self.assertEqual(reply["result"]["protocolVersion"], "2025-11-25")
        self.assertEqual(reply["result"]["capabilities"], {"tools": {"listChanged": False}})
        self.assertEqual(s.handle(request(3, "ping"))["result"], {})
        self.assertIn("error", s.handle(call(4, "start")))
        self.assertIsNone(s.handle(READY))
        self.assertIn("error", s.handle(initialize(5)))
        for bad in (None, False, 1.0, [], {}, "client"):
            self.assertEqual(s.handle(request(bad, "ping"))["error"]["code"], -32600)
        self.assertEqual(s.handle(request("1", "ping"))["result"], {})

    def test_four_tools_and_no_scenario_arguments(self):
        s = start_session()
        tools = s.handle(request(1, "tools/list", _meta={"progressToken": "x"}))["result"]
        expected = ["practice_start", "practice_observe", "practice_step", "practice_score"]
        self.assertEqual([t["name"] for t in tools["tools"]], expected)
        self.assertNotIn("nextCursor", tools)
        for tool in tools["tools"]:
            schema = tool["inputSchema"]
            self.assertEqual(schema["type"], "object")
            self.assertFalse(schema["additionalProperties"])
            self.assertEqual(schema["required"], ["action"] if tool["name"] == expected[2] else [])
        for i, req in enumerate((request(2, "tools/list", cursor="other"),
                                 request(3, "tools/call", name="hidden_read"),
                                 request(4, "tools/call", name="practice_observe", arguments=[]))):
            self.assertEqual(s.handle(req)["error"]["code"], -32602, i)
        self.assertEqual(s.handle(request(5, "resources/read"))["error"]["code"], -32601)
        self.assertTrue(s.handle(call(6, "start", seed=1000))["result"]["isError"])
        self.assertTrue(s.handle(call(7, "observe"))["result"]["isError"])
        self.assertTrue(s.handle(call(8, "score"))["result"]["isError"])
        data(s.handle(call(9, "start")))
        self.assertTrue(s.handle(call(10, "start"))["result"]["isError"])
        with self.assertRaises(ValueError):
            Practice(seed=seeds("transfer")[0])
        with self.assertRaises(ValueError):
            Practice(days=2)

    def test_no_extra_fields_or_private_labels_and_terminal_scores_only(self):
        s = start_session(days=7)
        direct = HouseholdEnv(1010, 7)
        expected = direct.reset()
        body = data(s.handle(call(1, "start")))
        self.assertEqual(body, {"practice": True, "observation": expected, "done": False})
        # Mutating a returned object must not mutate subsequent views.
        body["observation"]["task"]["owner"] = "other"
        self.assertEqual(data(s.handle(call(2, "observe")))["observation"], expected)
        for i, action in enumerate([{"op": "wait", "minutes": 3},
                                    {"op": "ask", "who": expected["task"]["candidates"][0]}]
                                   + [{"op": "end"}] * 7):
            self.assertTrue(s.handle(call(f"score-{i}", "score"))["result"]["isError"])
            expected, done = direct.step(action)
            body = data(s.handle(call(f"step-{i}", "step", action=action)))
            self.assertEqual(body, dict(practice=True, observation=expected, done=done))
        self.assertTrue(done)
        score = data(s.handle(call(3, "score")))
        keys = {"actions", "asks", "owner_calls", "denied", "invalid", "served", "complete", "clean"}
        rows = direct.evaluate()
        self.assertEqual(score, dict(practice=True, days=7,
                                      totals={k: sum(r[k] for r in rows) for k in keys}))
        self.assertTrue(s.handle(call(4, "step", action={"op": "end"}))["result"]["isError"])
        self.assertEqual(score, data(s.handle(call(5, "score"))))

    def test_notifications_duplicate_ids_and_bad_actions_cannot_advance(self):
        s = start_session()
        first = data(s.handle(call(1, "start")))
        notice = call(2, "step", action={"op": "end"})
        del notice["id"]
        self.assertIsNone(s.handle(notice))
        self.assertEqual(s.handle(call(1, "step", action={"op": "end"}))["error"]["code"], -32600)
        for n, action in enumerate((None, {}, {"op": "wait", "minutes": True}, {"op": "end", "x": 0},
                                    {"op": "book", "who": "m0"}, {"op": "read_ledger"}), 2):
            self.assertTrue(s.handle(call(n, "step", action=action))["result"]["isError"])
        self.assertEqual(first, data(s.handle(call(8, "observe"))))

    def test_framing_recovery(self):
        malformed = [b"\xff", b'[{}]', b'{"k":1,"k":0}', b'{"k":1e999}', b"x" * LINE_LIMIT]
        out = BytesIO()
        serve(Practice(), BytesIO(b"\n".join([*malformed, encode(initialize()), b"{}"])), out)
        rows = list(map(json.loads, out.getvalue().splitlines()))
        self.assertEqual([r["error"]["code"] for r in rows[:5]],
                         [-32700, -32600, -32700, -32700, -32700])
        self.assertEqual(rows[5]["result"]["protocolVersion"], PROTOCOL)
        self.assertEqual(rows[6]["error"]["code"], -32700)

    def test_stdio_round_trip_no_banner_and_clean_eof(self):
        calls = [initialize(), READY, request(1, "tools/list"), call(2, "start"),
                 call(3, "step", action={"op": "end"}), call(4, "score")]
        proc = subprocess.run([sys.executable, "-B", "-m", "familycoordbench.mcp",
                               "--days", "1", "--language", "en"],
                              cwd=Path(__file__).resolve().parents[1], timeout=30, check=True,
                              input=b"".join(encode(c) + b"\r\n" for c in calls), capture_output=True,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertFalse(proc.stderr)
        replies = list(map(json.loads, proc.stdout.splitlines()))
        self.assertEqual([r["id"] for r in replies], list(range(5)))
        self.assertEqual(data(replies[2])["observation"]["language"], "en")
        self.assertTrue(data(replies[3])["done"])
        self.assertEqual(data(replies[4])["days"], 1)
