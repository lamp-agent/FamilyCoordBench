"""Use disposable local Python children only. No models or external endpoints."""
import sys
import unittest
from unittest.mock import patch

from fcb.sim import worker
from fcb.sim.worker import channel, WorkerError
from fcb.suite import encode


def _command(code):
    return [sys.executable, "-B", "-u", "-c", code]


_LOOP = r"""
import json, sys
seen = set()
for i, raw in enumerate(sys.stdin.buffer, 1):
    req = json.loads(raw)
    assert set(req) == {"request_id", "observation"}
    key = req["request_id"]
    assert isinstance(key, str) and key not in seen
    seen.add(key)
    action = {"arbitrary": req["observation"], "turn": i}
    msg = {"request_id": key, "action": action}
    sys.stdout.buffer.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
"""
_READ = r"""
import json, sys, time
request = json.loads(sys.stdin.buffer.readline())
key = request["request_id"]
"""


class SimWorkerTests(unittest.TestCase):
    def test_one_child_per_episode_utf8_no_action_filter(self):
        observation = {"家人": "安", "list": [3, False, None], "other": {"day": 1}}
        for _ in range(2):
            with channel(_command(_LOOP), timeout=5) as choose:
                for i in range(1, 15):
                    self.assertEqual(choose(observation), {"arbitrary": observation, "turn": i})
            with self.assertRaisesRegex(WorkerError, "^channel_closed$"):
                choose({})

    def test_previous_id_is_rejected_and_channel_cannot_retry(self):
        code = _READ + """
for i in range(2):
    if i:
        json.loads(sys.stdin.buffer.readline())
    print(json.dumps({"request_id": key, "action": {}}))
"""
        with self.assertRaisesRegex(WorkerError, "^request_id_mismatch$"):
            with channel(_command(code), timeout=5) as choose:
                self.assertEqual(choose({"day": 3}), {})
                with self.assertRaisesRegex(WorkerError, "^request_id_mismatch$"):
                    choose({"day": 3})
                with self.assertRaisesRegex(WorkerError, "^channel_closed$"):
                    choose({})

    def test_reject_bad_json_duplicate_keys_bad_envelopes_and_long_lines(self):
        cases = [
            ('print("private worker output")', "invalid_json"),
            ('print(\'{"request_id":"x","request_id":"y","action":{}}\')', "invalid_json"),
            ('print(\'{"request_id":"x","action":{"nested":{"k":1,"k":2}}}\')', "invalid_json"),
            ('print(\'{"request_id":"x","action":{"k":NaN}}\')', "invalid_json"),
            ('sys.stdout.buffer.write(b"\\xff\\n")', "invalid_json"),
            ('print(json.dumps({"action": {}}))', "invalid_response"),
            ('print(json.dumps({"action": [], "request_id": key}))', "invalid_response"),
            ('print(json.dumps({"action": {}, "request_id": key, "usage": {}}))', "invalid_response"),
            ('print("x"*65536)', "response_too_large"),
            ('sys.stdout.write("{}")', "incomplete_line"),
            ('sys.exit(0)', "early_exit"),
        ]
        for statement, error in cases:
            with self.subTest(statement=statement):
                with self.assertRaisesRegex(WorkerError, f"^{error}$"):
                    with channel(_command(_READ + statement), timeout=5) as choose:
                        choose({"private": "not logged"})

    def test_stored_action_bytes_and_request_limits(self):
        code = _READ + """
print(json.dumps({"request_id": key, "action": {"x": "a" * request["observation"]["n"]}}))
"""
        with channel(_command(code), timeout=5) as choose:
            self.assertEqual(len(encode(choose({"n": 1016})).encode("ascii")), 1024)
        with self.assertRaisesRegex(WorkerError, "^action_too_large$"):
            with channel(_command(code), timeout=5) as choose:
                choose({"n": 1017})
        for obs, reason in [({"x": "z" * 65536}, "request_too_large"),
                            ({"k": float("inf")}, "invalid_observation"),
                            ({1: "n", "1": "s"}, "invalid_observation")]:
            with self.subTest(reason=reason), self.assertRaisesRegex(WorkerError, reason):
                with channel(_command(_LOOP), timeout=5) as choose:
                    choose(obs)

    def test_eof_requires_no_extra_output_and_a_zero_exit(self):
        for suffix, code in [("print('extra')", "unexpected_output"),
                             ("sys.exit(9)", "nonzero_exit")]:
            with self.subTest(suffix=suffix), self.assertRaisesRegex(WorkerError, f"^{code}$"):
                with channel(_command(_LOOP + "\n" + suffix), timeout=5) as choose:
                    self.assertEqual(choose({})["turn"], 1)

    def test_timeout_and_caller_errors_reap_children(self):
        original = worker._Session
        children = []

        def capture(*args):
            session = original(*args)
            children.append(session.proc)
            return session

        with patch.object(worker, "_Session", side_effect=capture):
            with self.assertRaisesRegex(WorkerError, "^timeout$"):
                with channel(_command("import time\ntime.sleep(30)"), timeout=0.4) as choose:
                    choose({"x": "a" * 60000})
            with self.assertRaisesRegex(RuntimeError, "caller"):
                with channel(_command(_LOOP), timeout=5) as choose:
                    choose({})
                    raise RuntimeError("caller")
        self.assertEqual(len(children), 2)
        for proc in children:
            self.assertIsNotNone(proc.poll())
            self.assertTrue(proc.stdin.closed and proc.stdout.closed)

    def test_bad_configuration_fails_before_launch(self):
        with patch.object(worker, "_Session") as launch:
            for command, timeout in [([], 1), ("not a list", 1), (["x"], 0),
                                     (["x"], float("nan")), (["x"], float("inf"))]:
                with self.assertRaises(WorkerError):
                    with channel(command, timeout):
                        self.fail("invalid configuration accepted")
            launch.assert_not_called()
            launch.side_effect = FileNotFoundError("private command path")
            with self.assertRaisesRegex(WorkerError, "^launch_failed$"):
                with channel(["x"]):
                    self.fail("missing worker accepted")


if __name__ == "__main__":
    unittest.main()
