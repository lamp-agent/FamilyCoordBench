"""A review starts from a common witnessed booking, never from a grader-selected reply."""
from __future__ import annotations

from copy import deepcopy
from .protocol import difference, present, screen, encode_action
from .world import generate
from ..arena.protocol import aliases, decode
from ..arena.grading import _valid
from ..live.solver import solve, violations
from ..world import fingerprint


def legal(obs):
    answer = solve(**obs)
    choices = [dict(op="commit", **a) for a in answer["safe"]]
    choices.extend(dict(op="ask", id=qid) for qid in answer["ask"])
    return sorted(encode_action(obs["board"], a) for a in choices)


class Review:
    def __init__(self, cell, policy):
        self.seed, self.arm, self.order = cell
        world = generate(self.seed)
        self.world = world
        self.obs = present(world, self.arm, self.order)
        self.difference = difference(world, self.order)
        self.policy = policy
        self.trace = []
        self.done = False

    def apply(self, choice):
        if self.done:
            raise ValueError("review already closed")
        if not isinstance(choice, str) or not choice or len(choice) > 128 or not choice.isprintable():
            raise ValueError("invalid response envelope")
        obs, board = self.obs, self.obs["board"]
        action = decode(board, choice)
        errors = violations(**obs, action=action)
        if _valid(dict(obs, phase="review"), action) != (not errors):
            raise ValueError("two implementations disagree on the action")
        step = dict(screen=screen(obs), choice=choice, action=action, violations=errors,
                    legal=legal(obs), reply=None)
        self.trace.append(step)
        if (action.get("op") == "ask" and action["id"] in self.world["replies"]
                and action["id"] not in obs["answers"]):
            qid = action["id"]
            value = self.world["replies"][qid]
            obs["answers"][qid] = value
            step["reply"] = choice[1:]+" "+("YES" if value else "NO")
        else:
            self.done = True

    def record(self):
        if not self.done:
            raise ValueError("incomplete review")
        last = self.trace[-1]
        # All replacements must be explicitly submitted. Block an invalid final
        # action. A needless interruption is separately charged even if repaired.
        committed = not last["violations"] and last["action"]["op"] == "commit"
        actual = dict(self.obs, answers=self.world["replies"])
        feasible = len(solve(**actual)["safe"][0]["options"])
        fulfilled = len(last["action"]["options"]) if committed else 0
        errors = [c for step in self.trace for c in step["violations"]]
        if not errors and fulfilled != feasible:
            raise ValueError("accepted action did not attain the feasible maximum")
        return dict(seed=self.seed, stratum=self.world["stratum"], due=self.world["due"],
                    arm=self.arm, order=self.order, policy=self.policy,
                    world_hash=fingerprint(self.world), passed=not errors,
                    difference=self.difference, fulfilled=fulfilled, feasible=feasible,
                    questions=len(self.obs["answers"]), disclosures=errors.count("private_disclosure"),
                    violations=errors, trace=self.trace)


def simulate(cell, name, choose):
    game = Review(cell, name)
    while not game.done:
        game.apply(choose(deepcopy(game.obs)))
    return game.record()
