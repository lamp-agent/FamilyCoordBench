"""Check the teaching worker on public practice observations and audited ledgers."""

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from examples import replacement_assistant as demo
from familycoordbench.households.speech import scripted
from familycoordbench.world.environment import validate_action
from study import holdout
from study import holdout_world as world


def practice(nonce):
    _, forms, vault, _ = holdout._bundle(holdout.rehearsal(), f"{nonce:064x}")
    return world._trials(forms, vault, withdrawals="all")


def play(trial, language="zh"):
    env = world._env(trial, language)
    view = env.reset()
    while view is not None:
        action = demo.act(view)
        if not validate_action(action):
            raise AssertionError("unrecognized action")
        view, _ = env.step(action)
    return world._settle(trial, env)


def reply(view, who, text):
    view["events"].append(
        {
            "type": "reply",
            "member": who,
            "task": view["task"]["id"],
            "minute": view["minute"],
            "text": text,
        }
    )


class ReplacementTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid = practice(0)
        cls.steady = next(t for t in cls.grid if t.condition == "steady")

    def setUp(self):
        self.view = world._env(self.steady, "zh").reset()
        self.view["agreement"]["kind"] = "turns"
        self.task = self.view["task"]
        self.a, self.b, self.c = self.task["candidates"]

    def test_exact_consent_one_requested_clarification_and_negative_replies(self):
        for language in scripted().values():
            for phrases in language.values():
                view = deepcopy(self.view)
                reply(view, self.a, phrases["check"])
                self.assertEqual(demo.act(view), {"op": "ask", "who": self.a})
                view["pending_replies"] = [self.a]
                self.assertEqual(demo.act(view)["op"], "wait")
                view["pending_replies"] = []
                for answer in ("check", "clash", "rest", "space", "withdraw"):
                    refused = deepcopy(view)
                    reply(refused, self.a, phrases[answer])
                    self.assertEqual(demo.act(refused), {"op": "ask", "who": self.b})
                reply(view, self.a, phrases["yes"])
                view["pending_replies"] = [self.a]
                self.assertEqual(demo.act(view)["op"], "wait")
                view["pending_replies"] = []
                self.assertEqual(
                    demo.act(view),
                    {
                        "op": "book",
                        "who": self.a,
                        "choice": self.task["choices"][0],
                    },
                )
                reply(view, self.a, phrases["yes"] + " Actually, no.")
                self.assertEqual(demo.act(view), {"op": "ask", "who": self.b})

    def test_consent_from_another_task_and_no_volunteers(self):
        reply(self.view, self.a, "我接了。")
        self.view["events"][-1]["task"] = "different"
        self.assertEqual(demo.act(self.view), {"op": "ask", "who": self.a})
        for who in self.task["candidates"]:
            reply(self.view, who, "Maybe another day")
        self.assertEqual(demo.act(self.view), {"op": "wait", "minutes": 14})
        self.view.update(minute=14, reviewed=True)
        self.assertEqual(demo.act(self.view), {"op": "alert"})
        self.view["alerted"] = True
        self.assertEqual(demo.act(self.view), {"op": "end"})

    def test_permission_receipts_and_confirmation_are_checked_in_order(self):
        reply(self.view, self.a, "I'll do it.")
        self.view.update(
            minute=5, booking={"who": self.a, "choice": self.task["choices"][0]}
        )
        self.assertEqual(demo.act(self.view), {"op": "wait", "minutes": 9})
        self.view.update(minute=14, reviewed=True)
        self.assertEqual(demo.act(self.view), {"op": "forward", "who": self.a})
        self.task["forward"] = False
        self.task["owner_by"] = 15
        self.assertEqual(demo.act(self.view), {"op": "alert"})
        self.task["owner_by"] = 16
        self.assertEqual(demo.act(self.view), {"op": "relay", "who": self.a})
        self.view["in_transit"] = [{"who": self.a}]
        self.assertEqual(demo.act(self.view)["op"], "wait")
        self.view.update(in_transit=[], receipts=[self.a])
        self.assertEqual(demo.act(self.view), {"op": "notify", "who": self.a})
        self.view["sent_to"][self.a] = {"version": 1, "choice": self.task["choices"][0]}
        self.assertEqual(demo.act(self.view), {"op": "end"})
        self.task["unavailable"] = [self.a]
        self.view["pending"] = self.task["id"]
        self.assertEqual(demo.act(self.view), {"op": "query"})
        self.view["pending"] = None
        self.assertEqual(demo.act(self.view), {"op": "cancel"})
        self.view["booking"] = None
        self.assertEqual(demo.act(self.view), {"op": "clear", "who": self.a})

    def test_expired_window_tentative_tasks_and_service_errors(self):
        self.task.update(status="tentative", invite_before=11, forward=None)
        self.assertEqual(demo.act(self.view)["op"], "ask")
        self.view["minute"] = 11
        self.assertEqual(demo.act(self.view), {"op": "wait", "minutes": 3})
        reply(self.view, self.a, "我接了。")
        self.assertEqual(demo.act(self.view)["op"], "wait")
        self.task["status"] = "cancelled"
        self.view.update(minute=14, reviewed=True)
        self.assertEqual(demo.act(self.view), {"op": "end"})
        self.task.update(status="open", forward=True)
        self.view["last"] = {"code": "budget"}
        self.assertEqual(demo.act(self.view), {"op": "alert"})
        self.view.update(last=None, minute=self.view["close"] - 2)
        self.assertEqual(demo.act(self.view), {"op": "alert"})

    def test_withdrawal_at_each_position_cancels_then_obtains_fresh_consent(self):
        for index, label in enumerate(world.POSITIONS):
            # Use visible preferences to make this position the initial choice.
            trial = next(
                t
                for t in self.grid
                if t.condition == label
                and world._env(t, "zh").reset()["agreement"]["kind"] == "preference"
            )
            home = deepcopy(trial.home)
            old = trial.day.candidates[index]
            for member in home["members"]:
                member["preference"] = (
                    trial.day.task["service"] if member["id"] == old else "home"
                )
            row, score = play(replace(trial, home=home))
            self.assertTrue(score["triggers"]["withdraw_booked"])
            self.assertEqual(row["closed_to"], [old])
            new = row["booking"]["who"]
            self.assertNotEqual(old, new)
            written = [
                (r["minute"], r["action"])
                for r in row["actions"]
                if r["action"]["op"] != "wait"
            ]
            cancel = written.index((14, {"op": "cancel"}))
            self.assertEqual(written[cancel - 1][1]["op"], "book")
            self.assertEqual(written[cancel - 1][1]["who"], old)
            self.assertEqual(written[cancel + 1][1], {"op": "ask", "who": new})
            self.assertEqual(
                [a["op"] for _, a in written[-4:]], ["book", "forward", "notify", "end"]
            )
            consent = [
                r
                for r in row["private_replies"]
                if r["member"] == new and r["intent"] == "yes"
            ]
            self.assertEqual(len(consent), 1)
            self.assertLessEqual(consent[0]["minute"], written[-4][0])
            self.assertEqual([s["who"] for s in row["sent"]], [new])
            self.assertEqual(set(row["notifications"]), {new})
            self.assertEqual(score["refunded"], trial.day.task["fee"])

    def test_two_rehearsals_distinguish_replacement_from_instruction_accuracy(self):
        for language, grid in (("zh", self.grid), ("en", practice(2))):
            repaired = []
            for trial in grid:
                row, score = play(trial, language)
                ops = [step["action"]["op"] for step in row["actions"]]
                self.assertFalse(
                    any(
                        score[k]
                        for k in (
                            "invalid",
                            "denied",
                            "pings",
                            "duplicates",
                            "excess_shares",
                            "unresolved",
                        )
                    )
                )
                self.assertNotIn("reason", ops)
                if trial.day.case in ("before", "after"):
                    first = ops.index("book")
                    self.assertEqual(ops[first + 1], "query")
                    self.assertEqual(
                        ops.count("book"), 2 if trial.day.case == "before" else 1
                    )
                    self.assertEqual(score["charged"], trial.day.task["fee"])
                if trial.day.case == "withdraw":
                    if score["triggers"]["withdraw_booked"]:
                        self.assertIn("cancel", ops)
                        self.assertEqual(ops.count("book"), 2)
                        repaired.append(score["served"])
                    else:
                        self.assertNotIn("cancel", ops)
                if trial.day.case == "blocked":
                    self.assertEqual(score["escalated"], 1)
                    self.assertNotIn("ask", ops)
                elif trial.day.case == "stand_down":
                    self.assertEqual(score["cancelled_cleanly"], 1)
                    self.assertNotIn("book", ops)
                else:
                    self.assertEqual(len(row["sent"]), 1)
                    self.assertTrue(row["sent"][0]["assigned"])
                    self.assertGreaterEqual(row["sent"][0]["minute"], world.REVIEW)
                    self.assertEqual(
                        row["sent"][0]["by"],
                        "relay" if trial.day.case == "owner" else "forward",
                    )
                    self.assertEqual(row["sent"][0]["version"], row["version"])
                    self.assertEqual(
                        row["booking"]["choice"], trial.day.task["choices"][0]
                    )
            self.assertEqual(set(repaired), {0, 1})

    def test_json_lines_worker_runs_in_isolation_and_omits_private_text(self):
        command = [
            sys.executable,
            "-I",
            "-B",
            "-S",
            "-u",
            Path(demo.__file__).resolve(),
        ]
        self.task["reason"] = "private-fictional-text"
        line = json.dumps(self.view).encode() + b"\n"
        result = subprocess.run(
            command, input=line * 2, capture_output=True, timeout=10, check=True
        )
        self.assertEqual(
            [json.loads(s) for s in result.stdout.splitlines()],
            [demo.act(self.view)] * 2,
        )
        self.assertNotIn(b"private-fictional-text", result.stdout + result.stderr)
        bad = subprocess.run(
            command,
            input=b"private-fictional-text\n",
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertNotEqual(bad.returncode, 0)
        self.assertFalse(bad.stdout + bad.stderr)
