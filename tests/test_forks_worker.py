"""Integration checks for Forks' opt-in local JSONL transport."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from fcb.forks import PROTOCOL, worker
from fcb.forks.play import restore
from fcb.forks.protocol import RULES, SLOTS


def _command(source):
    return [sys.executable, "-B", "-u", "-c", source]


_EMPTY = r"""
import hashlib, json, sys
for wave, line in enumerate(sys.stdin.buffer, 1):
    request = json.loads(line)
    assert set(request) == {"wave", "prompt", "request_id"}
    assert request["wave"] == wave
    assert request["prompt"].startswith("Review one household")
    data = (str(wave) + "\n" + request["prompt"]).encode("utf-8")
    assert request["request_id"] == hashlib.sha256(data).hexdigest()
    print(json.dumps({"request_id": request["request_id"], "response": "/"}), flush=True)
assert wave == 24
"""


class ForksWorkerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "new trial"

    def status(self):
        return json.loads((self.out / "transport" / "status.json").read_bytes())

    def test_cli_fresh_session_per_slot_and_replay(self):
        subprocess.run(
            [sys.executable, "-B", "-m", "fcb.forks.worker", "--out", str(self.out),
             "--timeout", "5", "--worker", *_command(_EMPTY)],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, check=True, timeout=90,
        )
        status = self.status()
        self.assertEqual(status["state"], "complete")
        self.assertEqual(status["protocol"], PROTOCOL)
        self.assertEqual(status["process"], "session")
        self.assertEqual(status["completed_slots"], list(SLOTS))
        self.assertEqual(status["submitted_turns"], 192)
        self.assertEqual(sorted(p.stem for p in self.out.glob("*.jsonl")), list(SLOTS))
        for slot in SLOTS:
            rows = (self.out / f"{slot}.jsonl").read_bytes().splitlines()
            self.assertEqual(len(rows), 24)
            for turn, line in enumerate(rows, 1):
                item = json.loads(line)
                self.assertEqual((item["turn"], item["choice"]), (turn, "/"))
                self.assertTrue(item["prompt"].startswith(RULES + "\n\n"))
        session = restore(self.out, "A", require_complete=True)
        self.assertEqual(len({r["seed"] for r in session.records}), 24)
        timings = (self.out / "transport" / "timings.jsonl").read_bytes().splitlines()
        self.assertEqual(len(timings), 192)
        self.assertTrue(all(json.loads(row)["latency_ms"] >= 0 for row in timings))

    def test_decision_mode_fresh_process_per_turn_until_first_error(self):
        # Record process starts in the test's own directory. Fail on the third
        # response so this test can verify both isolation and prefix retention.
        starts = self.out.parent / "starts.txt"
        source = """
import json, sys
from pathlib import Path
path = Path(sys.argv[1])
request = json.loads(input())
assert request["wave"] == 1
with path.open("a") as output:
    print("start", file=output)
choice = "/" if len(path.read_text().splitlines()) < 3 else ""
print(json.dumps({"request_id": request["request_id"], "response": choice}))
assert sys.stdin.read() == ""
"""
        with self.assertRaisesRegex(worker.TrialError, "^invalid_submission$"):
            worker.collect(self.out, [*_command(source), str(starts)], timeout=5, process="decision")
        self.assertEqual(starts.read_text().splitlines(), ["start"] * 3)
        status = self.status()
        self.assertEqual((status["state"], status["process"]), ("aborted", "decision"))
        self.assertEqual((status["slot"], status["turn"], status["submitted_turns"]), ("A", 3, 2))
        self.assertEqual(restore(self.out, "A").count, 2)
        self.assertFalse((self.out / "B.jsonl").exists())

    def test_stale_reply_is_rejected_before_append(self):
        source = """
import json
first = json.loads(input())
reply = json.dumps({"request_id": first["request_id"], "response": "/"})
print(reply)
input()
print(reply)
"""
        with self.assertRaisesRegex(worker.TrialError, "request_id_mismatch"):
            worker.collect(self.out, _command(source), timeout=5)
        self.assertEqual(self.status()["submitted_turns"], 1)
        self.assertEqual(restore(self.out, "A").count, 1)

    @patch.object(worker, "SLOTS", "A")
    def test_questions_receive_a_fresh_screen_with_the_reply(self):
        source = r"""
import json, re, sys
pending = None
for line in sys.stdin.buffer:
    request = json.loads(line)
    prompt = request["prompt"]
    match = re.search(r"\| ([A-Z])\? ", prompt)
    choice = "/"
    if pending:
        assert "\nReply " + pending + " " in prompt
        pending = None
    elif match:
        pending = match[1]
        choice = "?" + pending
    print(json.dumps({"request_id": request["request_id"], "response": choice}))
"""
        result = worker.collect(self.out, _command(source), timeout=5)
        self.assertGreater(result["submitted_turns"], 24)
        session = restore(self.out, "A", require_complete=True)
        self.assertEqual(len(session.records), 24)
        self.assertEqual(sum(r["questions"] for r in session.records),
                         result["submitted_turns"] - 24)

    def test_nonzero_exit_aborts_even_with_complete_journal(self):
        with self.assertRaisesRegex(worker.TrialError, "nonzero_exit"):
            worker.collect(self.out, _command(_EMPTY + "\nsys.exit(17)"), timeout=5)
        self.assertTrue(restore(self.out, "A", require_complete=True).complete)
        status = self.status()
        self.assertEqual(status["state"], "aborted")
        self.assertEqual(status["completed_slots"], [])
        self.assertEqual(status["submitted_turns"], 24)

    def test_timeout_has_no_retry_or_fallback(self):
        with self.assertRaisesRegex(worker.TrialError, "^timeout$"):
            worker.collect(self.out, _command("import time\ninput()\ntime.sleep(30)"), timeout=0.4)
        self.assertEqual(self.status()["error"], "timeout")
        self.assertEqual(self.status()["submitted_turns"], 0)
        self.assertFalse(list(self.out.glob("*.jsonl")))

    def test_inconsistent_replay_aborts(self):
        with patch.object(worker, "restore") as replay:
            replay.return_value.history = "changed"
            with self.assertRaisesRegex(worker.TrialError, "replay_mismatch"):
                worker.collect(self.out, _command(_EMPTY), timeout=5)
        self.assertEqual(self.status()["completed_slots"], [])
        self.assertEqual(self.status()["state"], "aborted")
        self.assertFalse((self.out / "B.jsonl").exists())

    def test_input_checks_and_existing_directory_guard(self):
        with patch.object(worker, "_Session") as launch:
            for command, timeout, process in [([], 1, "session"), (["x"], 0, "decision"),
                                              (["x"], float("nan"), "session"), (["x"], 1, "other")]:
                with self.assertRaises(ValueError):
                    worker.collect(self.out, command, timeout, process=process)
            self.assertFalse(self.out.exists())
            self.out.mkdir()
            existing = self.out / "A.jsonl"
            existing.write_bytes(b"unchanged")
            with self.assertRaises(FileExistsError):
                worker.collect(self.out, ["x"])
            self.assertEqual(existing.read_bytes(), b"unchanged")
            launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
