"""Record, replay and independently settle a complete household interaction."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256

from ..records import digest, encode
from .audit import audit
from .environment import HouseholdEnv

TRACE = "fcb-world-recording/1"


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _run(env, agent, previous=None):
    obs = env.reset()
    turns = []
    while obs is not None:
        d = obs["day"]
        opening = digest(obs)
        seen = sha256()
        actions = []
        while obs is not None and obs["day"] == d:
            seen.update(encode(obs) + b"\n")
            if previous is None:
                action = agent.act(obs)
            else:
                _require(d <= len(previous) and len(actions) < len(previous[d-1]["actions"]),
                         "incomplete action history")
                action = previous[d-1]["actions"][len(actions)]
                if agent is not None:
                    predicted = agent.act(deepcopy(obs))
                    _require(encode(predicted) == encode(action), "rule changed its action")
            obs, _ = env.step(action)
            # Only the canonical action, with unexpected user text removed,
            # survives in the record. This also counts invalid actions.
            row = env.actions[-1] if obs is not None and obs["day"] == d else env._ledger[-1]["actions"][-1]
            actions.append(row["action"])
        row = env._ledger[-1]
        turn = dict(first=opening, observed=seen.hexdigest(), settled=digest(row), actions=actions)
        if previous is not None:
            _require(encode(turn) == encode(previous[d-1]), "observation, action or settlement mismatch")
        turns.append(turn)
    if previous is not None:
        _require(len(turns) == len(previous), "unexpected trailing days")
    outcomes = env.evaluate()
    audit(env.agenda, env._ledger, outcomes, language=env.language)
    return turns, outcomes


def record(seed, days, agent, *, last=None, language="zh", feedback=True,
           bank=None):
    env = HouseholdEnv(seed, days, last=last, language=language, feedback=feedback, bank=bank)
    turns, metrics = _run(env, agent)
    data = dict(protocol=TRACE, home=seed, days=days, last=last, language=language,
                feedback=feedback, voice=digest(bank), turns=turns, scores=digest(metrics))
    return data, env


def replay(recording, *, agent=None, bank=None):
    _require(isinstance(recording, dict) and set(recording) == {
        "protocol", "home", "days", "last", "language", "feedback", "voice", "turns", "scores"
    } and recording["protocol"] == TRACE and recording["voice"] == digest(bank),
             "unexpected record format or voice bank")
    _require(isinstance(recording["turns"], list) and all(
        type(t) is dict and type(t.get("actions")) is list for t in recording["turns"]
    ), "invalid action record")
    env = HouseholdEnv(recording["home"], recording["days"], last=recording["last"],
                       language=recording["language"], feedback=recording["feedback"], bank=bank)
    _, metrics = _run(env, agent, recording["turns"])
    _require(digest(metrics) == recording["scores"], "score differs from replay")
    return env


def episode(env):
    return {"metrics": env.evaluate(), "evidence": env.evidence()}
