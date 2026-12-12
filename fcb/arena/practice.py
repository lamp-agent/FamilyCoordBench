"""Build one offline, unrecorded planning exercise outside the arena grid."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

from .protocol import DAYS, aliases, bank
from ..live.solver import _Rules, solve, violations
from ..live.world import generate
from ..relay.agent import render_observation


SEED = 397
BRANCHES = ("base", "prior_veto")


def _source(branch):
    world = generate(SEED, DAYS, branch)
    final = world["cycles"][-1]
    board = final["board"]
    history = list(world["brief"])
    for cycle in world["cycles"][:-1]:
        history.extend(cycle["plan"] + cycle["review"])
    history.extend(final["plan"])
    due = board["due"]
    notices = [n for n in history if n["start"] <= due and n["end"] >= due - 4]
    return board, notices, final["replies"]


def _codes(ids, labels):
    return "".join(sorted(labels[key] for key in ids))


def _case(board, notices, replies):
    """Factor the solver checks so the page needs only 27 rows per answer state.

    The UI permits at most one option per job and no duplicate message IDs.
    Handoff membership depends on signed notices and selected jobs, not replies.
    Schedule errors can therefore be graded with the expected handoff attached.
    """
    options, fields, _ = aliases(board)
    question, = board["questions"]
    ask = dict(op="ask", id=question["id"])
    public = render_observation(dict(notices=notices, answers=replies), bank()[0])
    messages = []
    for raw, n in zip(notices, public["notices"], strict=True):
        verb = "转发" if n["scope"] in fields else "承担"
        messages.append(dict(sender=n["sender"], subject=n["subject"], start=n["start"], end=n["end"],
                             scope=fields.get(n["scope"], n["scope"]), text=n["text"],
                             meaning=("同意" if raw["allow"] else "拒绝") + verb))
    rules = _Rules(board, notices, {}, [])
    jobs = [[None, *(o["id"] for o in j["options"])] for j in board["jobs"]]
    handoff = {}
    states = {}
    for state, answers in (("initial", {}), ("answered", replies)):
        expected = solve(board, notices, answers, [])
        errors = {}
        for choices in product(*jobs):
            selected = [o for o in choices if o is not None]
            group = sorted(rules.handoff(selected))
            code = _codes(selected, options)
            handoff[code] = _codes(group, fields)
            action = dict(op="commit", options=selected, group=group)
            errors[code] = violations(board, notices, answers, [], action)
        valid = {_codes(plan["options"], options) for plan in expected["safe"]}
        if valid != {code for code, issues in errors.items() if not issues}:
            raise ValueError("inconsistent solver and exercise choices")
        states[state] = errors
    return dict(notices=messages, reply=public["answers"][question["id"]],
                ask_errors=violations(board, notices, {}, [], ask), states=states,
                handoff=handoff, private=_codes(rules.private, fields))


def exercise():
    """Use one synthetic family and the first development voice in both worlds."""
    board, _, _ = _source("base")
    cases = {}
    for name in BRANCHES:
        other, notices, replies = _source(name)
        if board != other:
            raise ValueError("a paired exercise needs identical jobs and resources")
        cases[name] = _case(board, notices, replies)
    changes = [i for i, (left, right) in enumerate(zip(cases["base"]["notices"],
                                                       cases["prior_veto"]["notices"], strict=True))
               if left != right]
    if len(changes) != 1:
        raise ValueError("expected one changed notice")
    options, fields, _ = aliases(board)
    question, = board["questions"]
    services = {j["id"]: j["service"] for j in board["jobs"]}
    jobs = [dict(service=j["service"], options=[
        dict(code=options[o["id"]], member=o["member"], slot=o["slot"], asset=o["asset"], cost=o["cost"])
        for o in j["options"]
    ]) for j in board["jobs"]]
    texts = [dict(code=fields[f["id"]], service=services[f["job"]], sender=f["sender"],
                  text=f["text"], channel=f["channel"]) for f in board["fields"]]
    return dict(seed=SEED, day=board["due"] - 4, due=board["due"], budget=board["budget"],
                jobs=jobs, fields=texts, confirmation=options[question["option"]],
                member=question["member"], cases=cases, changed=changes[0])


def render():
    """Embed a deterministic JSON snapshot and authorize only the template script."""
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    script = template.split("<script>", 1)[1].split("</script>", 1)[0]
    digest = b64encode(sha256(script.encode("utf-8")).digest()).decode("ascii")
    data = json.dumps(exercise(), ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))
    safe = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return template.replace("@@SCRIPT_HASH@@", digest).replace("@@EXERCISE@@", safe)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Destination HTML file")
    target = parser.parse_args(argv).out
    content = render().encode("utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)


if __name__ == "__main__":
    main()
