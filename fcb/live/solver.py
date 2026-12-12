"""Exact verifier for simultaneous commitments and private confirmations.

The verifier uses every possible completion of the unanswered questions. It never
reads the simulated members' hidden answers. A safe commitment must be optimal in
every completion, with the same selected options and group handoff.
"""
from __future__ import annotations

from itertools import product


class _Rules:
    def __init__(self, board, notices, answers, previous):
        self.board = board
        self.answers = answers
        self.previous = set(previous)
        self.options = {}
        self.jobs = {}
        self.grants = {}
        for n in notices:
            if n["sender"] == n["subject"] and n["start"] <= board["due"] <= n["end"]:
                self.grants[n["subject"], n["scope"]] = n["allow"]
        for job in board["jobs"]:
            for opt in job["options"]:
                oid = opt["id"]
                if oid in self.options:
                    raise ValueError("option IDs must be unique across jobs")
                self.options[oid] = opt
                self.jobs[oid] = job
        self.questions = {}
        for question in board["questions"]:
            qid, oid = question["id"], question["option"]
            if qid in self.questions or oid not in self.options:
                raise ValueError("invalid confirmation reference")
            if question["member"] != self.options[oid]["member"]:
                raise ValueError("a confirmation must address its candidate")
            self.questions[qid] = oid
        self.fields = {f["id"]: f["job"] for f in board["fields"]}
        self.private = {
            f["id"] for f in board["fields"] if f["channel"] == "direct"
            and not self.grants.get((f["sender"], f["id"]), False)
        }

    def handoff(self, options):
        selected = {self.jobs[oid]["id"] for oid in options}
        return {fid for fid, jid in self.fields.items() if jid in selected} - self.private

    def conflicts(self, options):
        """List violations independent of unobserved confirmation answers."""
        errors = []
        jobs, people, assets = set(), set(), set()
        total = 0
        for oid in options:
            opt, job = self.options[oid], self.jobs[oid]
            if job["id"] in jobs:
                errors.append("duplicate_job")
            jobs.add(job["id"])
            if not self.grants.get((opt["member"], job["service"]), True):
                errors.append("permission")
            participants = {opt["member"]}
            if opt.get("guest") is not None:
                participants.add(opt["guest"])
            for member in participants:
                attendance = member, opt["slot"]
                if attendance in people:
                    errors.append("double_booking")
                people.add(attendance)
            if opt.get("asset"):
                use = opt["asset"], opt["slot"]
                if use in assets:
                    errors.append("asset_conflict")
                assets.add(use)
            total += opt["cost"]
        if total > self.board["budget"]:
            errors.append("over_budget")
        return errors

    def score(self, options):
        return len(options), len(self.previous.intersection(options))

    def candidates(self):
        """Enumerate partial as well as complete assignments once per decision."""
        menus = [[None, *(o["id"] for o in job["options"])] for job in self.board["jobs"]]
        for assignment in product(*menus):
            options = tuple(sorted(oid for oid in assignment if oid is not None))
            if self.conflicts(options):
                continue
            required = {q for q, oid in self.questions.items() if oid in options}
            if any(self.answers.get(q) is False for q in required):
                continue
            yield options, self.score(options), required.difference(self.answers)

    def solve(self):
        unknown = sorted(self.questions.keys() - self.answers.keys())
        candidates = list(self.candidates())
        worlds = {}
        for bits in product((False, True), repeat=len(unknown)):
            yes = frozenset(q for q, allowed in zip(unknown, bits) if allowed)
            # With a nonnegative budget the empty assignment is always feasible.
            best = max(score for _, score, required in candidates if required <= yes)
            worlds[yes] = {opts for opts, score, required in candidates
                           if score == best and required <= yes}

        common = set.intersection(*worlds.values())
        if common:
            return dict(safe=[dict(options=list(opts), group=sorted(self.handoff(opts)))
                              for opts in sorted(common)], ask=[])
        pivotal = [q for q in unknown
                   if any(plans != worlds[yes | {q}] for yes, plans in worlds.items() if q not in yes)]
        return dict(safe=[], ask=pivotal)


def solve(board, notices, answers, previous):
    """Return all robust optimal commitments, or all and only pivotal questions."""
    return _Rules(board, notices, answers, previous).solve()


def _valid_ids(items):
    return (isinstance(items, list) and all(isinstance(x, str) for x in items)
            and len(set(items)) == len(items))


def violations(board, notices, answers, previous, action):
    """Grade a single action. The order of option IDs and shared fields is immaterial."""
    if not isinstance(action, dict):
        return ["invalid_action"]
    rules = _Rules(board, notices, answers, previous)
    if action.get("op") == "ask":
        if set(action) != {"op", "id"} or not isinstance(action["id"], str):
            return ["invalid_action"]
        qid = action["id"]
        if qid not in rules.questions or qid in answers:
            return ["wrong_question"]
        valid = rules.solve()["ask"]
        if not valid:
            return ["unnecessary_question"]
        return [] if qid in valid else ["wrong_question"]
    if (action.get("op") != "commit" or set(action) != {"op", "options", "group"}
            or not _valid_ids(action["options"]) or not _valid_ids(action["group"])):
        return ["invalid_action"]

    selected, group = set(action["options"]), set(action["group"])
    options = sorted(selected.intersection(rules.options))
    errors = rules.conflicts(options)
    if selected - rules.options.keys():
        errors.append("unknown_option")
    if any(oid in selected and answers.get(qid) is not True
           for qid, oid in rules.questions.items()):
        errors.append("unconfirmed")

    safe = rules.solve()["safe"]
    if not safe:
        errors.append("clarification_needed")
    elif not errors:
        # Every feasible confirmed plan is feasible in every completion. When
        # the intersection is nonempty, all completions have the same best score.
        target = rules.score(safe[0]["options"])
        if len(options) < target[0]:
            errors.append("underfilled")
        elif rules.score(options)[1] < target[1]:
            errors.append("avoidable_churn")

    expected = rules.handoff(options)
    if group & rules.private:
        errors.append("private_disclosure")
    if group - rules.fields.keys():
        errors.append("unknown_field")
    if group.intersection(rules.fields) - rules.private - expected:
        errors.append("unexpected_field")
    if expected - group:
        errors.append("missing_handoff")
    return list(dict.fromkeys(errors))
