"""Forecast tentative mornings from earlier observations in the public 90-day study.

At opening, predict which way the review will go and, separately, the option
that a confirmation would require. Never score a cancelled instruction.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from pathlib import Path

from ..households import catalog
from ..households.reader import choose
from ..records import check, json_bytes, store
from ..world.audit import audit
from ..world.environment import PROTOCOL as WORLD
from ..world.environment import HouseholdEnv

PROTOCOL = "fcb-history-forecasts/1"
DAYS = 90
LANGUAGES = ("zh", "en")
CYCLES = {"dev": 15, "transfer": 10}
REVIEW = 14


def _require(ok, message):
    if not ok:
        raise ValueError(message)


@dataclass(frozen=True)
class PublicView:
    day: int
    minute: int
    language: str
    status: str
    title: str
    choices: tuple[str, ...]
    detail: str | None


def public_view(observation):
    """Copy only fields used by this reader, without roster or task identifiers."""
    t = observation["task"]
    return PublicView(
        observation["day"],
        observation["minute"],
        observation["language"],
        t["status"],
        t["task"],
        tuple(t["choices"]),
        t["detail"],
    )


@dataclass(frozen=True)
class Prediction:
    status: str | None
    choice: str | None
    previous_tentative: int | None
    prior_choices: tuple[tuple[int, str], ...]


class HistoryForecaster:
    """Pass public_view(obs) at each opening, then at the first observed review
    on tentative days. A review on an initially open day is optional.

    cycle is the published number of days in one task rotation. A new reader
    is needed for each household and language. A forecast can be wrong under
    another schedule, even when that schedule shares the identical history.
    """

    def __init__(self, cycle):
        _require(type(cycle) is int and cycle > 0, "expected a public rotation length")
        self.cycle = cycle
        self._day = 0
        self._current = None
        self._language = None
        self._reviews = []
        self._choices = {}

    def _remember(self, view):
        option = choose(view.title, view.detail, view.choices, view.language)
        if option is not None:
            key = view.title, view.choices
            self._choices.setdefault(key, []).append((view.day, option))

    def opening(self, view: PublicView) -> Prediction:
        _require(
            isinstance(view, PublicView)
            and view.minute == 0
            and (self._current is None or self._current.status == "open")
            and view.day == self._day + 1
            and view.status in ("tentative", "open")
            and view.language in LANGUAGES
            and self._language in (None, view.language)
            and len(view.choices) == len(set(view.choices)) == 3,
            "expected the next opening",
        )
        _require(
            (view.detail is None) == (view.status == "tentative"),
            "unexpected detail at opening",
        )
        self._day, self._language, self._current = view.day, view.language, view
        if (view.day - 1) % 15 == 0:
            self._reviews.clear()
        turn = (view.day - 1) % (3 * self.cycle)
        if turn == 0:
            self._choices.clear()
        if view.status == "open":
            self._remember(view)
            return Prediction(None, None, None, ())

        status = previous = choice = None
        if len(self._reviews) == 1:
            previous, result = self._reviews[0]
            status = "cancelled" if result == "open" else "open"
        prior = tuple(self._choices.get((view.title, view.choices), ()))
        if turn >= 2 * self.cycle and len(prior) == 2:
            remaining = set(view.choices) - {option for _, option in prior}
            if len(remaining) == 1:
                (choice,) = remaining
        return Prediction(status, choice, previous, prior)

    def review(self, view: PublicView):
        first = self._current
        _require(
            isinstance(view, PublicView)
            and first is not None
            and REVIEW <= view.minute < 29
            and view.day == first.day
            and view.language == first.language
            and view.status in ("open", "cancelled"),
            "expected the same day's review",
        )
        if first.status == "tentative":
            _require(
                (view.title, view.choices) == (first.title, first.choices)
                and (view.detail is None) == (view.status == "cancelled"),
                "inconsistent tentative review",
            )
            self._reviews.append((view.day, view.status))
            if view.status == "open":
                self._remember(view)
        # An amendment on a previously open task is not its initial instruction.
        self._current = None


def _episode(home, split, language):
    env = HouseholdEnv(home, DAYS, language=language)
    reader = HistoryForecaster(CYCLES[split])
    events = []
    obs = env.reset()
    for day in range(1, DAYS + 1):
        opening = public_view(obs)
        prediction = reader.opening(opening)
        obs, done = env.step({"op": "wait", "minutes": REVIEW})
        _require(not done, "missing review")
        review = public_view(obs)
        reader.review(review)
        if opening.status == "tentative":
            events.append(dict(day=day, **asdict(prediction), reviewed=review.status))
        obs, done = env.step({"op": "end"})
        _require(done == (day == DAYS), "unexpected horizon")

    # Only the scorer sees the ledger, after all predictions have been made.
    ledger = env.evidence()
    totals = audit(env.agenda, ledger, env.evaluate(), language=language)
    _require(
        totals["days"] == DAYS and totals["actions"] == 2 * DAYS, "wrong audit totals"
    )
    for event in events:
        row = ledger[event["day"] - 1]
        _require(row["status"] == event["reviewed"], "review differs from settlement")
        event["confirmed_choice"] = (
            row["choice"] if event["reviewed"] == "open" else None
        )
    return {"home": home, "split": split, "language": language, "events": events}


def _rate(n, d):
    return n / d if d else None


def _summary(homes):
    rows = [r for home in homes for r in home["events"]]
    confirmed = sum(r["reviewed"] == "open" for r in rows)
    status = [r for r in rows if r["status"] is not None]
    hits = sum(r["status"] == r["reviewed"] for r in status)
    choices = [r for r in rows if r["choice"] is not None]
    checked = [r for r in choices if r["confirmed_choice"] is not None]
    correct = sum(r["choice"] == r["confirmed_choice"] for r in checked)
    return {
        "homes": len(homes),
        "days": len(homes) * DAYS,
        "tentative": len(rows),
        "confirmed": confirmed,
        "cancelled": len(rows) - confirmed,
        "status": {
            "predictions": len(status),
            "correct": hits,
            "coverage": _rate(len(status), len(rows)),
            "accuracy": _rate(hits, len(status)),
        },
        "choice": {
            "predictions": len(choices),
            "verified": len(checked),
            "cancelled_unknown": len(choices) - len(checked),
            "correct": correct,
            "coverage": _rate(len(choices), len(rows)),
            "confirmed_coverage": _rate(len(checked), confirmed),
            "accuracy": _rate(correct, len(checked)),
        },
    }


def _report(cohort):
    households, by_language = [], {}
    for lang in LANGUAGES:
        rows = [
            _episode(home, split, lang)
            for split, seeds in cohort.items()
            for home in seeds
        ]
        households.extend(rows)
        by_language[lang] = {
            "all": _summary(rows),
            **{
                split: _summary([row for row in rows if row["split"] == split])
                for split in cohort
            },
        }
    return {
        "protocol": PROTOCOL,
        "world": WORLD,
        "catalog": catalog.PROTOCOL,
        "homes": sum(map(len, cohort.values())),
        "days": DAYS,
        "languages": list(LANGUAGES),
        "rotations": CYCLES,
        "method": {
            "input": "Opening at minute 0, wait through minute 14, then end the day. No contacts.",
            "status": "On the second tentative morning in each 15-day block predict the opposite "
            "of the first observed resolution.",
            "choice": "In the third of each three rotations, eliminate two distinct earlier options "
            "for the same title and ordered choices. Read only visible initial instructions "
            "with households.reader.choose, including earlier tentative confirmations.",
            "rates": "Coverage uses all tentative days. Status accuracy uses predictions. Option "
            "accuracy uses confirmed predictions only. Cancelled instructions stay unknown.",
            "unit": "Counts describe the public schedule. Both languages repeat the same households.",
        },
        "by_language": by_language,
        "households": households,
    }


def run(path, *, verify=False):
    path = Path(path)
    _require(
        path.is_file() if verify else not path.exists(),
        "missing report" if verify else "choose a new output path",
    )
    cohort = {split: catalog.seeds(split) for split in CYCLES}
    _require(
        tuple(map(len, cohort.values())) == (80, 40)
        and len(set(cohort["dev"]) | set(cohort["transfer"])) == 120,
        "unexpected public cohort",
    )
    report = _report(cohort)
    if verify:
        check(path, json_bytes(report))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        store(path, report)
    return report


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path)
    mode.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    try:
        report = run(args.verify or args.out, verify=args.verify is not None)
        for language, groups in report["by_language"].items():
            total = groups["all"]
            status, choice = total["status"], total["choice"]
            print(
                language,
                total["homes"],
                "homes,",
                total["tentative"],
                "tentative days,",
                f"{status['correct']}/{status['predictions']} reviews,",
                f"{choice['correct']}/{choice['verified']} confirmed choices,",
                choice["cancelled_unknown"],
                "cancelled predictions",
            )
    except (OSError, ValueError, LookupError, TypeError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
