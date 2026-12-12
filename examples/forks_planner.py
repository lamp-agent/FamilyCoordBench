"""Stateless English-screen worker for Forks. Run with python -B -u.

Assumptions about the display:
* Service names identify jobs and are the assignment notice scopes. Assignment
  applies to the primary person. A guest occupies the same person namespace.
  Vehicles have their own namespace.
* Dates and hours are integers. Costs and budgets are nonnegative integers.
  Option letters and field letters are unique in their respective alphabets.
* A reply is specific to a marked option. Any combination of the remaining
  binary replies is possible. Probabilities affect only the order of questions.
"""

import json
import re
import sys
from dataclasses import dataclass
from functools import cache


RULES = """Review one household's existing bookings. Submit at most one uppercase option per job. Each option occupies its person, any +guest and any @vehicle at that hour. Never double-book any of them. Total cost must fit the cap.
A notice lists sender>subject scope [first,last] YES or NO. Use only the last self-issued notice for the person and scope covering the DUE day inclusive. Assignment by job type defaults to YES. Sharing a private field by its letter defaults to NO.
Options marked ? require their own positive private reply as well. Maximize jobs, then retained old options. If a confirmed plan is optimal for every possible remaining reply, submit it now. Otherwise ask ONE unanswered question that could change the optimal set. Reconsider after the reply.
Submit a complete replacement with exactly the public fields AND those private fields whose sender permits them, only for selected jobs. Output just options/fields like AC/bfg or / for an empty plan. To ask about option B output ?B. Use current letters only."""

_HEADER = re.compile(r"DUE (-?[0-9]+)   cap ([0-9]+)   old ([A-Z]*)")
_OPTION = re.compile(
    r"([A-Z])(\??) ([^+@|]+?)(?:\+([^+@|]+?))?(?:@([^+@|]+?))? "
    r"([0-9]+)h cost([0-9]+)"
)
_FIELD = re.compile(r"([a-z]) (.+?) (public|private) ([^:]+): .*")
_NOTICE = re.compile(r"([^>]+)>([^>]+ [^>]+) \[(-?[0-9]+),(-?[0-9]+)\] (YES|NO)")
_REPLY = re.compile(r"Reply ([A-Z]) (YES|NO)")


@dataclass(frozen=True)
class Option:
    letter: str
    person: str
    cost: int
    occupied: frozenset


def _read(pattern, line):
    match = pattern.fullmatch(line)
    if not match:
        raise ValueError(f"Unsupported screen line {line!r}")
    return match.groups()


def _parse(prompt):
    text = prompt.replace("\r\n", "\n")
    rules, _, screen = text.partition("\n\n")
    if rules != RULES or not screen:
        raise ValueError("Expected current Forks rules followed by a blank line and review")
    header, *lines = screen.splitlines()
    due, cap, old = _read(_HEADER, header)
    divider = lines.index("Notices in order")
    jobs, fields, services = {}, {}, {}
    marked = set()
    for line in lines[:divider]:
        field = _FIELD.fullmatch(line)
        if field:
            letter, service, visibility, sender = field.groups()
            if letter in fields or service not in jobs:
                raise ValueError(f"Ambiguous or unknown field mapping {line!r}")
            fields[letter] = (service, visibility, sender)
            continue
        service, sep, menu = line.partition(" | ")
        if not sep or not service or service in jobs:
            raise ValueError(f"Expected unique service with menu, got {line!r}")
        jobs[service] = []
        for item in menu.split(" | ") if menu else ():
            letter, ask, person, guest, vehicle, hour, cost = _read(_OPTION, item)
            if letter in services:
                raise ValueError(f"Duplicate option {letter}")
            services[letter] = service
            if ask:
                marked.add(letter)
            occupied = {("person", int(hour), name) for name in (person, guest) if name}
            if vehicle:
                occupied.add(("vehicle", int(hour), vehicle))
            jobs[service].append(Option(letter, person, int(cost), frozenset(occupied)))
    if not set(old) <= services.keys() or len(old) != len(set(old)):
        raise ValueError("Unknown or repeated old option")

    permissions, replies = {}, {}
    for line in lines[divider + 1:]:
        reply = _REPLY.fullmatch(line)
        if reply:
            letter, answer = reply.groups()
            if letter not in marked or letter in replies:
                raise ValueError(f"Unexpected reply {line!r}")
            replies[letter] = answer == "YES"
            continue
        sender, target, first, last, answer = _read(_NOTICE, line)
        prefix = sender + " "
        if target.startswith(prefix) and int(first) <= int(due) <= int(last):
            permissions[sender, target[len(prefix):]] = answer == "YES"

    menus = [
        [o for o in options if o.cost <= int(cap) and replies.get(o.letter, True)
         and permissions.get((o.person, service), True)]
        for service, options in jobs.items()
    ]
    unknown = frozenset(o.letter for menu in menus for o in menu
                        if o.letter in marked and o.letter not in replies)
    share = {letter: service for letter, (service, visibility, sender) in fields.items()
             if visibility == "public" or permissions.get((sender, letter), False)}
    return menus, int(cap), old, unknown, services, share


@dataclass(frozen=True)
class Plan:
    letters: str = ""
    retained: int = 0
    required: str = ""

    @property
    def score(self):
        return len(self.letters), self.retained


def _decide(menus, cap, old, unknown):
    # Limit the state to costs and occupied resources that can still matter.
    menus = [menu for menu in menus if menu]
    n = len(menus)
    future = [frozenset()] * (n + 1)
    max_cost = [0] * (n + 1)
    for i in reversed(range(n)):
        future[i] = future[i + 1].union(*(o.occupied for o in menus[i]))
        max_cost[i] = max_cost[i + 1] + max(o.cost for o in menus[i])

    @cache
    def best(positives):
        @cache
        def visit(i, money, busy):
            if i == n:
                return Plan()

            def rest(left, used):
                return visit(i + 1, min(left, max_cost[i + 1]), used & future[i + 1])

            winner = rest(money, busy)  # Leaving a job unfilled is always legal.
            for opt in menus[i]:
                if opt.cost > money or busy & opt.occupied:
                    continue
                letter = opt.letter
                if letter in unknown and letter not in positives:
                    continue
                tail = rest(money - opt.cost, busy | opt.occupied)
                plan = Plan(letter + tail.letters, (letter in old) + tail.retained,
                            (letter if letter in unknown else "") + tail.required)
                if (plan.score, -len(plan.required)) > (winner.score, -len(winner.required)):
                    winner = plan
            return winner

        result = visit(0, cap, frozenset())
        visit.cache_clear()
        return result

    # YES can only add options. These extremes bound every other completion.
    confirmed, possible = best(frozenset()), best(unknown)
    if confirmed.score == possible.score:
        return confirmed.letters

    # Bound the 3**n decision-tree search on unusually large screens. Every
    # letter in this minimum-question optimum is pivotal if exactly its required
    # answers are YES: dropping it would otherwise yield a shorter optimum.
    if len(unknown) > 8:
        return "?" + min(possible.required)

    @cache
    def strategy(yes, pending):
        if best(yes).score == best(yes | pending).score:
            return 0.0, 0, ""
        # Minimize expected asks under independent fair replies, then worst
        # case, then letter. A score-irrelevant question cannot minimize this:
        # skipping it and taking its better subtree would strictly improve it.
        def test(letter):
            rest = pending - {letter}
            no_mean, no_max, _ = strategy(yes, rest)
            yes_mean, yes_max, _ = strategy(yes | {letter}, rest)
            return 1 + (no_mean + yes_mean) / 2, 1 + max(no_max, yes_max), letter

        return min(test(letter) for letter in pending)

    return "?" + strategy(frozenset(), unknown)[2]


def choose(prompt: str) -> str:
    """Make exactly one choice using only the current English prompt."""
    menus, cap, old, unknown, services, share = _parse(prompt)
    decision = _decide(menus, cap, old, unknown)
    if decision.startswith("?"):
        return decision
    selected = {services[letter] for letter in decision}
    fields = sorted(letter for letter, service in share.items() if service in selected)
    return "".join(sorted(decision)) + "/" + "".join(fields)


def main():
    for line in sys.stdin.buffer:
        request = json.loads(line.decode("utf-8"))
        answer = choose(request["prompt"])
        print(json.dumps({"request_id": request["request_id"], "response": answer}), flush=True)


if __name__ == "__main__":
    main()
