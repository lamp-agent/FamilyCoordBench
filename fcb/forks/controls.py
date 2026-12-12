"""Observation-only review controls with the live planner's independent search.

The oracle knows the public rules and current observations. Private replies only
become available after a question. All controls use identical neutral workload
inputs because workload and duration are absent from the review display.
"""
from __future__ import annotations

from . import engine, protocol
from ..live.policies import ask_first, lookahead, sticky


CONTROLS = ("oracle", "keep", "proxy", "no_dates", "eager")


def choose(name, obs):
    """Encode a decision using just this review's current menu and notices."""
    if name not in CONTROLS:
        raise ValueError("unknown review control")
    board = obs["board"]
    due = board["due"]
    jobs = [dict(job, options=[dict(o, minutes=0) for o in job["options"]])
            for job in board["jobs"]]
    members = {o["member"] for job in jobs for o in job["options"]}
    notices = obs["notices"]
    if name == "proxy":
        notices = [dict(n, sender=n["subject"]) for n in notices]
    elif name == "no_dates":
        notices = [dict(n, start=due, end=due) for n in notices]

    live = dict(phase="review", day=due, memory={}, board=dict(board, jobs=jobs),
                previous=obs["previous"], answers=obs["answers"], notices=notices,
                loads=dict.fromkeys(members, 0), targets=dict.fromkeys(members, 1))
    # Sticky still computes the current disclosure set. Ask-first uses the
    # same assignment search once every private reply has been received.
    planner = {"keep": sticky, "eager": ask_first}.get(name, lookahead)
    return protocol.encode_action(board, planner(live)["action"])


def run(name):
    """Simulate every preassigned cell in the frozen order, without shared state."""
    if name not in CONTROLS:
        raise ValueError("unknown review control")
    return [engine.simulate(cell, name, lambda obs: choose(name, obs))
            for cell in protocol.grid()]
