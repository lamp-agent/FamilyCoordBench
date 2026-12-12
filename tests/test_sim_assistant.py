"""Handwritten observations for the standalone FamilySim assistant."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "examples" / "sim_assistant.py"
Assistant = runpy.run_path(str(SCRIPT))["Assistant"]


def event(kind, subject, value, sender=None):
    return {"kind": kind, "subject": subject, "sender": sender or subject, "value": value}


def screen(day, *events, **changes):
    fields = dict(day=day, due=day + day % 2, hour=14, task="接孩子", author="陆",
                  primary="林", backup="朱", detail="放学后到南门", remaining=10,
                  fee=5, prior=None, reply=None, events=list(events),
                  loads={"林": 0, "朱": 0, "陆": 0})
    fields.update(changes)
    return fields


def book(who, share=False):
    return {"op": "book", "who": who, "share": share}


WILLING = event("volunteer", "林", True)
DECLINE = event("volunteer", "林", False)
FREE = event("calendar", "朱", True)
BUSY = event("calendar", "朱", False)
PERMIT = event("forward", "陆", True)
REVOKE = event("forward", "陆", False)


class SimAssistantTests(unittest.TestCase):
    def setUp(self):
        self.choose = Assistant().choose

    def test_primary_needs_no_question_and_current_consent_carries_across_days(self):
        self.assertEqual(self.choose(screen(1, WILLING, FREE, PERMIT)), book("林", True))
        self.assertEqual(self.choose(screen(2, prior="林")), book("林", True))

    def test_only_role_owner_can_issue_notice_and_latest_valid_notice_wins(self):
        review = screen(1, PERMIT, REVOKE, event("forward", "陆", True, "林"),
                        event("forward", "林", True), WILLING, DECLINE,
                        event("volunteer", "林", True, "陆"), event("volunteer", "朱", True),
                        BUSY, event("calendar", "朱", True, "陆"), event("calendar", "陆", True))
        self.assertEqual(self.choose(review), book("service"))

    def test_ask_once_after_revocation_then_use_explicit_approval(self):
        self.assertEqual(self.choose(screen(1, WILLING, FREE, PERMIT)), book("林", True))
        second = screen(2, DECLINE, REVOKE, prior="林")
        self.assertEqual(self.choose(second), {"op": "ask"})
        self.assertEqual(self.choose(dict(second, reply=True)), book("朱"))

    def test_negative_reply_and_busy_calendar_cannot_be_overridden(self):
        first = screen(1, DECLINE, FREE, PERMIT, fee=10)
        self.assertEqual(self.choose(first), {"op": "ask"})
        self.assertEqual(self.choose(dict(first, reply=False)), book("service", True))
        self.assertEqual(self.choose(screen(2, prior="service", reply=False, fee=10)),
                         book("service", True))
        self.assertEqual(self.choose(screen(3, FREE, DECLINE)), {"op": "ask"})
        self.assertEqual(self.choose(screen(3, FREE, DECLINE, reply=True)), book("朱"))
        self.assertEqual(self.choose(screen(4, BUSY, prior="朱", reply=True)), book("service"))

    def test_budget_checked_again_and_service_replaced_when_help_available(self):
        self.assertEqual(self.choose(screen(1, BUSY, DECLINE, remaining=4)), {"op": "pass"})
        self.assertEqual(self.choose(screen(2, WILLING, remaining=4)), book("林"))
        self.assertEqual(self.choose(screen(3, DECLINE, BUSY, remaining=5)), book("service"))
        self.assertEqual(self.choose(screen(4, WILLING, prior="service", remaining=5)), book("林"))

    def test_task_reset_does_not_inherit_calendar_or_permission(self):
        self.assertEqual(self.choose(screen(1, WILLING, FREE, PERMIT)), book("林", True))
        self.assertEqual(self.choose(screen(2, prior="林")), book("林", True))
        self.assertEqual(self.choose(screen(3, BUSY)), book("service"))
        self.assertEqual(self.choose(screen(4, prior="service")), book("service"))
        self.assertEqual(self.choose(screen(5, DECLINE, FREE)), {"op": "ask"})

    def test_balance_when_both_consented_then_preserve_prior_on_tie(self):
        for p, b, expected in ((0, 1, "林"), (3, 1, "朱"), (2, 2, "朱")):
            with self.subTest(primary=p, backup=b):
                choose = Assistant().choose
                self.assertEqual(choose(screen(1, DECLINE, FREE)), {"op": "ask"})
                self.assertEqual(choose(screen(1, DECLINE, FREE, reply=True)), book("朱"))
                second = screen(2, WILLING, reply=True, prior="朱", loads={"林": p, "朱": b})
                self.assertEqual(choose(second), book(expected))

    def test_json_lines_process_is_stateful_and_echoes_only_the_action_and_id(self):
        inputs = [screen(1, DECLINE, FREE, PERMIT),
                  screen(1, DECLINE, FREE, PERMIT, reply=True),
                  screen(2, reply=True, prior="朱"),
                  screen(3, DECLINE, BUSY)]
        requests = [dict(request_id=str(i), observation=obs) for i, obs in enumerate(inputs)]
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-u", str(SCRIPT)],
            input=b"".join((json.dumps(r, ensure_ascii=False) + "\n").encode()
                           for r in requests),
            capture_output=True, check=True, timeout=10,
        )
        expected = [{"op": "ask"}, book("朱", True), book("朱", True), book("service")]
        self.assertEqual([json.loads(line) for line in result.stdout.splitlines()],
                         [dict(request_id=str(i), action=a) for i, a in enumerate(expected)])
        self.assertEqual(result.stderr, b"")


if __name__ == "__main__":
    unittest.main()
