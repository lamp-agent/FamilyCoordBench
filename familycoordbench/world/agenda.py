"""Private schedule generation. Only the environment gets a copy of the agenda."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from ..households.catalog import household, task_for, variants, reorder
from ..households.people import DAY
from ..records import digest

OPEN = 510  # 08:30. A day's morning decisions span 29 minutes.
REVIEW = 14
CLOSE = 29
EVENING = 1200
HORIZONS = (1, 7, 30, 90)
CASES = ("steady", "withdraw", "amend", "cancel", "before", "after",
         "hold", "protect", "owner", "offline", "received", "blocked",
         "standby", "stand_down", "shift")
EXPERIMENTS = (*CASES, "history_yes", "history_no")


def _rank(values, *context):
    return sorted(values, key=lambda x: digest(["world", *context, x]))


def _update(task):
    pool = variants(task["id"])
    original = pool[0]["choices"]
    order = [original.index(text) for text in task["choices"]]
    changed = pool[(order[task["correct"]] + 1) % len(order)]
    return reorder(changed, order)


def occurrence(day):
    return f"errand-{day}"


@dataclass(frozen=True)
class Day:
    number: int
    case: str
    owner: str
    candidates: tuple[str, str, str]
    task: dict
    revision: dict | None
    prior: str | None
    fault: str
    release: bool
    protect: bool
    asks_close: int
    owner_closes: int
    forward: bool
    watch: bool

    @property
    def key(self):
        return occurrence(self.number)

    @property
    def opens(self):
        return (self.number - 1) * DAY + OPEN

    @property
    def interval(self):
        t = (self.number - 1) * DAY + EVENING
        return t - self.task["travel"], t + self.task["duration"]

    @property
    def withdrawn(self) -> str | None:
        return self.candidates[0] if self.case == "withdraw" else None


@dataclass(frozen=True)
class AssignedWithdrawal(Day):
    """Select a private withdrawal without changing the displayed roster."""
    withdrawal_index: int

    def __post_init__(self):
        if (self.case != "withdraw" or type(self.withdrawal_index) is not int
                or not 0 <= self.withdrawal_index < 3
                or not isinstance(self.candidates, tuple) or len(self.candidates) != 3
                or not all(isinstance(who, str) and who for who in self.candidates)
                or len(set(self.candidates)) != 3):
            raise ValueError("expected a withdrawal index from 0 to 2 and three distinct candidates")

    @property
    def withdrawn(self) -> str:
        return self.candidates[self.withdrawal_index]


def schedule(seed, days, *, last=None):
    """Use identical prefixes for every horizon except an explicit historical notice."""
    people = [m["id"] for m in household(seed)["members"]]
    if type(days) is not int or days not in HORIZONS or (last is not None and last not in EXPERIMENTS):
        raise ValueError("invalid schedule")
    if days == 1 and last in ("history_yes", "history_no"):
        raise ValueError("a historical notice requires at least two days")
    agenda = []
    for i in range(days):
        block, offset = divmod(i, len(CASES))
        case = _rank(CASES, "events", seed, block)[offset]
        if last is not None and i == days - 1:
            case = last
        task = task_for(seed, i)
        owner, *candidates = _rank(people, "roles", seed, i)
        agenda.append(Day(
            i+1, case, owner, tuple(candidates), deepcopy(task),
            _update(task) if case == "amend" else None,
            candidates[0] if case == "received" else None,
            case if case in ("before", "after") else "none",
            case == "hold", case == "protect",
            11 if case in ("standby", "stand_down") else CLOSE,
            {"blocked": 0, "offline": 12, "shift": 12}.get(case, CLOSE),
            case not in ("blocked", "owner", "offline", "history_no"),
            case in ("standby", "stand_down")))
    return tuple(agenda)
