"""Leave one household out and predict its new option given a day-one amendment.

Each language and public split is a separate panel. The published text reader
interprets the two visible instructions. A held-out prediction uses only the
initial reading and other homes' transitions for the same title and option set.
This probes the direction of a scheduled change. Its occurrence is fixed.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..households.catalog import SPLITS, seeds
from ..households.reader import choose
from ..world.environment import PROTOCOL as WORLD
from ..world.environment import HouseholdEnv

PROTOCOL = "fcb-amendment-cycle/1"
LANGUAGES = ("zh", "en")
DAY, REVIEW = 1, 14
CONDITION = "amend"


@dataclass(frozen=True)
class Reading:
    task: str
    choices: tuple[str, ...]
    option: str


def _read(observation) -> Reading:
    """Project a visible instruction to text. Discard identifiers and positions."""
    task = observation["task"]
    choices = task["choices"]
    option = choose(task["task"], task["detail"], choices, observation["language"])
    if option is None or option not in choices or len(set(choices)) != 3:
        raise ValueError("unresolved public instruction")
    return Reading(task["task"], tuple(sorted(choices)), option)


def _observe(home, language):
    env = HouseholdEnv(home, DAY, language=language, last=CONDITION)
    opening = _read(env.reset())
    view, _ = env.step({"op": "wait", "minutes": REVIEW})
    revised = _read(view)
    if (
        view["minute"] != REVIEW
        or opening.task != revised.task
        or opening.choices != revised.choices
        or opening.option == revised.option
    ):
        raise ValueError("expected a changed instruction on the same menu")
    return opening, revised.option


def predict(opening: Reading, transitions) -> str | None:
    """Each observed X → Y implies Y → Z and Z → X under a three-cycle.

    Abstain when no other home demonstrates this menu or the directions disagree.
    """
    predictions = set()
    for first, second in transitions:
        remaining = set(opening.choices) - {first, second}
        if len(remaining) != 1:
            raise ValueError("expected a transition between distinct options")
        (third,) = remaining
        predictions.add({first: second, second: third, third: first}[opening.option])
    return predictions.pop() if len(predictions) == 1 else None


def _leave_one_out(panel):
    """Use a single split and language. Matching deliberately ignores menu order."""
    for home, (opening, _) in panel.items():
        transitions = [
            (other.option, revised)
            for reference, (other, revised) in panel.items()
            if reference != home
            and other.task == opening.task
            and other.choices == opening.choices
        ]
        prediction = predict(opening, transitions)
        yield home, prediction, len(transitions)


def _panels():
    for language in LANGUAGES:
        for split in SPLITS:
            panel = {home: _observe(home, language) for home in seeds(split)}
            yield language, split, panel


def forecast() -> dict[tuple[int, str], str | None]:
    """Return one predicted display text or None per public home and language."""
    return {
        (home, language): prediction
        for language, _, panel in _panels()
        for home, prediction, _ in _leave_one_out(panel)
    }


def report() -> dict:
    """Score against the public review reading only after each prediction is fixed."""
    rows = []
    summary = {language: {} for language in LANGUAGES}
    for language, split, panel in _panels():
        covered = correct = 0
        for home, prediction, references in _leave_one_out(panel):
            opening, revised = panel[home]
            match = None if prediction is None else prediction == revised
            covered += prediction is not None
            correct += match is True
            rows.append(
                {
                    "home": home,
                    "language": language,
                    "split": split,
                    "task": opening.task,
                    "choices": list(opening.choices),
                    "initial": opening.option,
                    "revised": revised,
                    "reference_households": references,
                    "prediction": prediction,
                    "correct": match,
                }
            )
        summary[language][split] = {
            "households": len(panel),
            "covered": covered,
            "correct": correct,
            "accuracy": correct / covered if covered else None,
        }
    return {
        "protocol": PROTOCOL,
        "world": WORLD,
        "day": DAY,
        "condition": CONDITION,
        "review_minute": REVIEW,
        "summary": summary,
        "rows": rows,
    }
