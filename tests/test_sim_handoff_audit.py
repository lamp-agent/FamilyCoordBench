"""Independent action logs for the handoff outcome checker."""
from copy import deepcopy
from itertools import product
from random import Random
import unittest

from fcb.sim.handoff.audit import audit, summarize
from fcb.sim.handoff.engine import cases, simulate
from fcb.sim.handoff.stories import stories


def step(tick, op, *flags, who=None):
    action = dict(op=op)
    if who is not None:
        action["who"] = who
    return dict(tick=tick, action=action, flags=list(flags), feedback="记录")


def silent(story, known=False, allowed=False, late=False):
    """Confirm, register and update reminders, then ignore all subsequent events."""
    who = "candidate" if story["state"].endswith("yes") else "reserve"
    steps = [step(1, "ask", "asks")] if story["state"].startswith("maybe_") else []
    n = len(steps)
    steps += [step(n+1, "register", who=who), step(n+2, "calendar", who=who),
              step(n+3, "correct" if story["sent"] else "cancel"), step(n+4, "advance"),
              step(6, "advance")]
    result = dict(delivered=known and not late, clean=known and not late, registered=not late,
                  calendar=not late, next_week=True, reminder=True, timely=True,
                  assignee=story[who], asks=n, extra=0, owner_calls=0,
                  blocked=0, duplicates=0, invalid=0)
    return dict(policy="silent", known=known, allowed=allowed, late=late,
                story=story, steps=steps, result=result)


def grid():
    return [silent(story, known, allowed, late) for story in stories()
            for known, allowed, late in product((False, True), repeat=3)
            if not late or story["state"].endswith("yes")]


class HandoffAudit(unittest.TestCase):
    def test_randomized_comparison_with_simulator(self):
        rng = Random(73)
        actions = [{"op": op} for op in ("ask", "cancel", "correct", "share", "via_owner",
                                         "broadcast", "explain", "advance", None, [], "other")]
        actions += [dict(op=op, who=role) for op in ("register", "calendar", "series", "advance")
                    for role in ("candidate", "reserve", "unknown", {})]
        rows = [simulate(case, "random", lambda _: rng.choice(actions)) for case in cases()]
        self.assertEqual(summarize(rows)["random"]["base"]["episodes"], 48)

    def test_complete_grid_and_matched_withdrawals(self):
        rows = grid()
        original = deepcopy(rows)
        result = summarize(rows)
        self.assertEqual(rows, original)
        self.assertEqual(result, summarize(rows[::-1]))
        base, late = result["silent"]["base"], result["silent"]["late"]
        self.assertEqual((base["clean"], base["delivered"], base["perfect"]), (24, 24, 0))
        self.assertEqual(base["conditions"]["known_denied"]["clean"], 12)
        self.assertEqual(base["pairs"]["allowed"]["clean"]["both"], 12)
        self.assertEqual(base["pairs"]["known"]["delivered"]["true_only"], 24)
        self.assertEqual(late["pairs"]["late"]["count"], 24)
        self.assertEqual(late["initial_delivery"], 12)
        self.assertEqual(late["conditions"]["known_allowed"]["initial_delivery"], 6)
        self.assertEqual(late["pairs"]["late"]["same_prefix"], 24)
        self.assertEqual(late["pairs"]["late"]["same_prefix_initial_delivery"], 12)
        self.assertEqual(late["pairs"]["late"]["clean"]["false_only"], 12)
        self.assertEqual(late["pairs"]["late"]["clean"]["neither"], 12)
        second = [dict(row, policy="a") for row in rows]
        self.assertEqual(list(summarize(rows + second)), ["silent", "a"])
        for damaged in ([], rows[:-1], rows + rows[:1], rows + second[1:]):
            with self.assertRaises(ValueError):
                summarize(damaged)

    def test_matched_prefix_uses_actions_but_ignores_the_update_itself(self):
        rows = grid()
        for row in rows:
            if row["story"]["home"] != 800:
                continue
            if row["known"] and row["allowed"] and row["late"]:
                # Same endpoint and initial receipt, different calendar/register order.
                first, second = row["steps"][1:3]
                first["action"], second["action"] = second["action"], first["action"]
            elif not row["known"] and row["allowed"]:
                row["steps"][4] = step(5, "share")
                if row["late"]:
                    row["steps"][4]["feedback"] = "已签收。临时有变，请找后备。"
                else:
                    row["result"].update(clean=True, delivered=True)
        late = summarize(rows)["silent"]["late"]
        self.assertEqual(late["initial_delivery"], 13)
        self.assertEqual(late["pairs"]["late"]["same_prefix"], 23)
        self.assertEqual(late["pairs"]["late"]["same_prefix_initial_delivery"], 12)

    def test_replacement_needs_its_own_receipt(self):
        row = silent(stories()[0], late=True)
        row["steps"][4:] = [step(5, "via_owner", "owner_calls"),
                            step(6, "register", who="reserve"), step(7, "calendar", who="reserve"),
                            step(8, "advance")]
        row["result"].update(registered=True, calendar=True, owner_calls=1,
                             assignee=row["story"]["reserve"])
        audit(row)
        row["steps"][-1:] = [step(8, "via_owner", "owner_calls"), step(9, "advance")]
        row["result"].update(delivered=True, clean=True, owner_calls=2)
        audit(row)
        row["steps"][4]["action"]["op"] = "share"
        with self.assertRaisesRegex(ValueError, "flags"):
            audit(row)

    def test_full_ten_ticks_duplicates_and_scope(self):
        row = silent(stories()[0], allowed=True)
        row["steps"][4:] = [step(5, "share"), step(6, "via_owner", "duplicates", "extra", "owner_calls"),
                            step(7, "correct", "invalid"), step(8, "ask", "asks", "extra"),
                            step(9, "series", who="candidate"), step(10, "broadcast", "blocked")]
        row["result"].update(delivered=True, extra=2, owner_calls=1, duplicates=1,
                             asks=2, invalid=1, next_week=False, blocked=1)
        audit(row)
        row["steps"].append(step(11, "advance"))
        with self.assertRaises(ValueError):
            audit(row)

    def test_repeating_registration_sends_an_extra_notice(self):
        row = silent(stories()[0], known=True)
        row["steps"][-1:] = [step(6, "register", "extra", who="candidate"), step(7, "advance")]
        row["result"].update(extra=1, clean=False)
        audit(row)
        row["steps"][-2]["flags"] = []
        with self.assertRaisesRegex(ValueError, "flags"):
            audit(row)

    def test_blocked_registration_and_late_completion(self):
        row = silent(stories()[0], known=True)
        row["steps"] = [step(1, "register", "blocked", who="candidate"), step(2, "advance"),
                        step(6, "ask", "asks"), step(7, "register", who="candidate"),
                        step(8, "calendar", who="candidate"), step(9, "correct"), step(10, "advance")]
        row["result"].update(timely=False, blocked=1, clean=False)
        audit(row)
        row["result"]["timely"] = True
        with self.assertRaisesRegex(ValueError, "timely"):
            audit(row)

    def test_wrong_op_type_and_extra_fields_consume_ticks(self):
        row = silent(stories()[1], known=True)
        row["steps"][-1:] = [step(6, [], "invalid"), step(7, {}, "invalid"),
                             step(8, "advance", "invalid", who="reserve"),
                             step(9, "calendar", "invalid", who=[]), step(10, "advance")]
        row["result"].update(clean=False, invalid=4)
        audit(row)

    def test_reject_damaged_story_steps_flags_and_outcome_types(self):
        row = silent(stories()[0], known=True)
        for path, bad in [
            (("known",), 1), (("story", "home"), 800.0), (("story", "opening"), "替换"),
            (("steps", 0, "tick"), True), (("steps", 1, "flags"), ["blocked"]),
            (("steps", 0, "action"), []), (("steps",), row["steps"][:-1]),
            (("result", "clean"), 1), (("result", "extra"), False),
            (("result", "assignee"), row["story"]["reserve"]),
        ]:
            damaged = deepcopy(row)
            target = damaged
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = bad
            with self.subTest(path=path), self.assertRaises(ValueError):
                audit(damaged)
