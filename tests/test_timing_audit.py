"""Independent examples and randomized equivalence for Friday timing."""
from copy import deepcopy
from random import Random
import unittest

from familycoordbench.timing.audit import audit
from familycoordbench.timing.design import scenarios
from familycoordbench.timing.engine import run_clock
from familycoordbench.timing.oracle import impossible, witness


def _journal():
    """A last-minute receipt while the original helper stays on the job."""
    case = dict(home=800, notice=True, short=True, shock=False, route="owner")
    actions = [{"op": "ask"}, {"op": "correct"}, {"op": "register", "who": "candidate"},
               {"op": "calendar", "who": "candidate"}, {"op": "via_owner"}]
    actions.extend({"op": "wait"} for _ in range(7))
    steps = [dict(minute=t, action=a, flags=[], request="recorded", events=[])
             for t, a in enumerate(actions)]
    steps[0]["flags"] = ["asks"]
    steps[4]["flags"] = ["owner_calls"]
    result = dict(timely=True, calendar=True, reminder=True, next_week=True, ready=True,
                  served=True, escalated=False, feasible=True, clean=True, asks=1,
                  owner_calls=1, extra=0, blocked=0, invalid=0, stale=0, dropped=0, alerts=0,
                  false_alerts=0, late_alerts=0)
    return dict(case=case, policy="manual", steps=steps, result=result)


def _run(case, actions):
    steps, result = run_clock(case, lambda view: actions[view["minute"]])
    result["feasible"] = not impossible(case)
    success = result["served"] if result["feasible"] else all(
        result[k] for k in ("escalated", "timely", "calendar", "reminder", "next_week"))
    result["clean"] = success and not any(
        result[k] for k in ("extra", "blocked", "invalid", "stale", "dropped",
                            "false_alerts", "late_alerts"))
    audit(dict(case=case, policy="probe", steps=steps, result=result))
    return result


class TimingAudit(unittest.TestCase):
    def test_exact_types_and_clock_sequence(self):
        record = _journal()
        audit(record)
        for k, v in record["result"].items():
            for wrong in (not v if isinstance(v, bool) else v + 1,
                          int(v) if isinstance(v, bool) else float(v)):
                row = deepcopy(record)
                row["result"][k] = wrong
                with self.assertRaisesRegex(ValueError, "result." + k):
                    audit(row)
        for field, value in (("minute", False), ("minute", 1), ("action", None),
                             ("flags", ["asks", "asks"]), ("flags", [])):
            row = deepcopy(record)
            row["steps"][0][field] = value
            with self.assertRaisesRegex(ValueError, "minute|flags"):
                audit(row)
        for key in ("result", "case"):
            with self.assertRaises(ValueError):
                audit(dict(record, **{key: dict(record[key], surplus=True)}))
        with self.assertRaises(ValueError):
            audit(dict(record, steps=record["steps"][:-1]))

    def test_cutoff_boundary_and_repeated_alerts(self):
        row = _journal()
        row["steps"][4]["action"], row["steps"][5]["action"] = (
            row["steps"][5]["action"], row["steps"][4]["action"])
        row["steps"][4]["flags"] = []
        row["steps"][5]["flags"] = ["dropped", "owner_calls"]
        row["result"].update(ready=False, served=False, dropped=1, clean=False)
        audit(row)
        for t, flag in ((8, []), (9, ["false_alerts"])):
            row["steps"][t].update(action={"op": "alert"}, flags=["alerts", *flag])
        row["result"].update(alerts=2, false_alerts=1, escalated=True)
        audit(row)
        row["result"]["clean"] = True
        with self.assertRaisesRegex(ValueError, "clean"):
            audit(row)

    def test_impossible_service_requires_early_alert_and_calendar_repair(self):
        row = _journal()
        row["case"]["shock"] = True
        row["steps"][6].update(action={"op": "alert"}, flags=["alerts"])
        row["steps"][7]["action"] = {"op": "register", "who": "reserve"}
        row["steps"][8]["action"] = {"op": "calendar", "who": "reserve"}
        row["result"].update(feasible=False, ready=False, served=False, alerts=1, escalated=True)
        audit(row)
        row["steps"][6].update(action={"op": "wait"}, flags=[])
        row["steps"][9].update(action={"op": "alert"}, flags=["alerts", "late_alerts"])
        row["result"].update(clean=False, escalated=False, late_alerts=1)
        audit(row)

    def test_all_witnesses_and_soft_failures_in_clock(self):
        rng = Random(422)
        choices = [{"op": op} for op in ("ask", "wait", "broadcast", "explain", "cancel",
                                         "correct", "via_owner", "share", "alert", [], {})]
        choices.extend({"op": op, "who": who} for op in ("register", "calendar", "series")
                       for who in ("candidate", "reserve", None))
        choices.extend([None, {"op": "share", "who": "candidate"}])
        for case in scenarios():
            plan = witness(case)
            if plan:
                self.assertTrue(_run(case, plan)["clean"])
            for force_registration in (False, True):
                sample = [rng.choice(choices) for _ in range(12)]
                if force_registration:
                    sample[0] = {"op": "ask"}
                    sample[2] = {"op": "register", "who": "candidate"}
                    if case["shock"]:
                        sample[6] = {"op": "register", "who": "reserve"}
                _run(case, sample)
