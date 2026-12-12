"""Exercise the local arena transport with disposable Python processes."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from fcb.arena import play, worker
from fcb.arena.protocol import RULES, SLOTS


def _command(source):
    return [sys.executable, "-B", "-u", "-c", source]


_EMPTY = r"""
import hashlib, json, re, sys
for n, line in enumerate(sys.stdin.buffer, 1):
    message = json.loads(line)
    assert set(message) == {"wave", "prompt", "request_id"} and message["wave"] == n
    assert not message["prompt"].startswith("Wave ")
    request_id = message["request_id"]
    payload = str(n) + "\n" + message["prompt"]
    assert request_id == hashlib.sha256(payload.encode("utf-8")).hexdigest()
    ids = re.findall(r"^#([1-6]) ", message["prompt"], re.M)
    answer = " ".join(i + ":/" for i in ids)
    print(json.dumps({"request_id": request_id, "response": answer}), flush=True)
"""


def _short_episode(seed, branch, index, decisions, label):
    # Exercise play.submit/replay with one shrinking batch per session.
    screens = [f"#{index} day1"]
    if index in (2, 5):
        screens.append(f"#{index} day2")
    done = len(decisions) == len(screens)
    return screens[:len(decisions) + 1], {} if done else None


class WorkerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "new trial"

    def status(self):
        return json.loads((self.out / "transport" / "status.json").read_bytes())

    @patch.object(play, "episode", _short_episode)
    def test_fresh_sessions_and_visible_prompts(self):
        result = worker.collect(self.out, _command(_EMPTY), timeout=5)
        self.assertEqual(self.status(), result)
        self.assertEqual(result["state"], "complete")
        self.assertEqual(result["completed_slots"], list(SLOTS))
        self.assertEqual(result["submitted_waves"], 2 * len(SLOTS))
        self.assertEqual(sorted(p.stem for p in self.out.glob("*.jsonl")), list(SLOTS))
        for slot in SLOTS:
            rows = play.read(self.out / f"{slot}.jsonl")
            self.assertTrue(rows[0]["prompt"].startswith(RULES))
            self.assertEqual(rows[1]["prompt"], "#2 day2\n\n#5 day2")
            self.assertEqual(rows[1]["raw"], "2:/ 5:/")
            packet, records = play.replay(slot, rows)
            self.assertFalse(packet["indices"])
            self.assertEqual(len(records), 6)
        timings = (self.out / "transport" / "timings.jsonl").read_bytes().splitlines()
        self.assertEqual(len(timings), result["submitted_waves"])
        self.assertTrue(all(json.loads(row)["latency_ms"] >= 0 for row in timings))

    def test_cli_real_first_wave_then_wrong_number_keeps_prefix(self):
        source = _EMPTY.replace('answer = " ".join(i + ":/" for i in ids)',
                                'answer = "  1:/ 2:/ 3:/ 4:/ 5:/ 6:/ " if n == 1 else "1:/ 1:/"')
        proc = subprocess.run(
            [sys.executable, "-B", "-m", "fcb.arena.worker", "--out", str(self.out),
             "--timeout", "5", "--worker", *_command(source)],
            capture_output=True, cwd=Path(__file__).resolve().parents[1], timeout=30,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn(b"invalid_submission", proc.stderr)
        status = self.status()
        self.assertEqual((status["state"], status["slot"], status["wave"]), ("aborted", "A", 2))
        self.assertEqual(status["submitted_waves"], 1)
        self.assertEqual(status["completed_slots"], [])
        self.assertFalse((self.out / "B.jsonl").exists())
        rows = play.read(self.out / "A.jsonl")
        self.assertEqual([row["raw"] for row in rows], ["  1:/ 2:/ 3:/ 4:/ 5:/ 6:/ "])
        self.assertTrue(play.replay("A", rows)[0]["indices"])

    @patch.object(play, "episode", _short_episode)
    def test_previous_request_id_rejected_even_with_valid_current_answer(self):
        source = """
import json
for n, answer in enumerate(["1:/ 2:/ 3:/ 4:/ 5:/ 6:/", "2:/ 5:/"]):
    request = json.loads(input())
    if n == 0:
        first = request["request_id"]
    print(json.dumps({"request_id": first, "response": answer}), flush=True)
"""
        with self.assertRaisesRegex(worker.TrialError, "request_id_mismatch"):
            worker.collect(self.out, _command(source), timeout=5)
        status = self.status()
        self.assertEqual(status["error"], "request_id_mismatch")
        self.assertEqual((status["state"], status["wave"]), ("aborted", 2))
        self.assertEqual(status["submitted_waves"], 1)
        self.assertEqual(len(play.read(self.out / "A.jsonl")), 1)

    @patch.object(play, "episode", _short_episode)
    def test_bad_lines_abort_without_echo_or_retry(self):
        cases = [
            (b'{"response":"secret", "response":"x"}\n', "invalid_json"),
            (b'{"response":"secret"}\n', "invalid_response"),
            (b'{"response":"secret", "request_id":"x", "wave":1}\n', "invalid_response"),
            (b'{"response":42, "request_id":"x"}\n', "invalid_response"),
            (b'{"response":"secret", "request_id":"x"}\n', "request_id_mismatch"),
            (b'{"response":"secret"}', "incomplete_line"),
            (b"z" * 65537 + b"\n", "response_too_large"),
            (b"", "early_exit"),
        ]
        for i, (data, reason) in enumerate(cases):
            with self.subTest(reason=reason, case=i):
                self.out = self.out.parent / str(i)
                payload = repr(data) if len(data) < 200 else "b'z' * 65537 + b'\\n'"
                command = _command("import sys\ninput()\nsys.stdout.buffer.write(" + payload + ")")
                with self.assertRaisesRegex(worker.TrialError, f"^{reason}$"):
                    worker.collect(self.out, command, timeout=5)
                status = self.status()
                self.assertEqual(status["error"], reason)
                self.assertEqual(status["submitted_waves"], 0)
                self.assertNotIn("secret", json.dumps(status))
                self.assertFalse(list(self.out.glob("*.jsonl")))

    @patch.object(play, "episode", _short_episode)
    def test_complete_journal_with_failed_exit_is_aborted(self):
        with self.assertRaisesRegex(worker.TrialError, "nonzero_exit"):
            worker.collect(self.out, _command(_EMPTY + "\nsys.exit(17)"), timeout=5)
        self.assertEqual(self.status()["state"], "aborted")
        self.assertEqual(self.status()["completed_slots"], [])
        self.assertEqual(len(play.read(self.out / "A.jsonl")), 2)

    @patch.object(play, "episode", _short_episode)
    def test_unsolicited_line_at_eof_is_rejected(self):
        with self.assertRaisesRegex(worker.TrialError, "unexpected_output"):
            worker.collect(self.out, _command(_EMPTY + "\nprint('extra')"), timeout=5)
        self.assertEqual(self.status()["error"], "unexpected_output")

    def test_timeout_includes_blocked_stdin(self):
        command = _command("import time\ntime.sleep(30)")
        started = time.monotonic()
        with patch.object(worker, "submit", return_value="Wave 1   tag 1234567890ab\n" + " " * 2000000):
            with self.assertRaisesRegex(worker.TrialError, "timeout"):
                worker.collect(self.out, command, timeout=0.4)
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(self.status()["error"], "timeout")
        self.assertEqual(self.status()["submitted_waves"], 0)

    def test_empty_command_bad_timeout_and_existing_folder_fail_before_launch(self):
        with patch.object(worker.subprocess, "Popen") as launch:
            for command, timeout in [([], 1), (["x"], 0), (["x"], float("nan"))]:
                with self.assertRaises(ValueError):
                    worker.collect(self.out, command, timeout)
            self.assertFalse(self.out.exists())
            self.out.mkdir()
            with self.assertRaises(FileExistsError):
                worker.collect(self.out, ["x"])
            self.assertEqual(list(self.out.iterdir()), [])
            launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
