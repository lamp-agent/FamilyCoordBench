"""Aggregate scheduled and alternate deliveries without counting orders as households."""

from __future__ import annotations

from collections import Counter, defaultdict
from math import fsum

from ..experiments.amendment_design import (
    CONTROLS,
    DESTINATIONS,
    LANGUAGES,
    READERS,
    STAGES,
    require,
)
from ..records import digest
from .paired import _interval

COUNTS = (
    "pairs",
    "service_pairs",
    "initial_booked",
    "initial_correct",
    "read_all",
    "scheduled_clean",
    "other_clean",
    "both_clean",
    "one_clean",
    "neither_clean",
    "repaired_both",
    "charged",
    "refunded",
)
EXTRA = (
    "served",
    "clean",
    "charged",
    "refunded",
    "denied",
    "excess_shares",
    "wrong_notices",
    "agreed_clean",
    "asks",
    "pings",
    "actions",
    "read_opening",
    "read_revision",
)
PRIMARY = ("scheduled_clean", "both_clean")
RATES = (*PRIMARY, "other_clean", "initial_correct", "repaired_both")


def _mean(values):
    return fsum(values) / len(values) if values else None


def _rounded(value):
    return None if value is None else round(value, 8)


def _distribution(values):
    bounds = _interval(values, 2000, 73)
    return {
        "n": len(values),
        "mean": _rounded(_mean(values)),
        "ci95": None if bounds is None else [_rounded(x) for x in bounds],
    }


def paths(row, policy):
    """Join choices to paths without consulting delivery scores."""
    first, *changes = row["decisions"][policy]
    require(
        all(type(i) is int and 0 <= i < 3 for i in (first, *changes)),
        "invalid option",
    )
    pair = []
    for side, revised in zip(DESTINATIONS, changes, strict=True):
        selected = row["paths"][side][3 * first + revised]
        require(
            (selected["initial"], selected["revised"]) == (first, revised),
            "path indexed by different choices",
        )
        pair.append(selected)
    a, b = pair
    require(
        (a["early"], a["before"]) == (b["early"], b["before"]),
        "nonmatching pre-review observations, actions or bookings",
    )
    return pair


def outcome(row, policy, pair):
    first, second = pair
    stats = dict.fromkeys(COUNTS, 0)
    stats["pairs"] = 1
    if any(p["score"]["need"] != "service" for p in pair):
        return stats
    correct = row["input"]["correct"]
    clean = first["score"]["clean"], second["score"]["clean"]
    require(
        all(type(x) is int and x in (0, 1) for x in clean), "expected binary outcomes"
    )
    earlier = first["before"]
    stats.update(
        service_pairs=1,
        initial_booked=int(earlier is not None),
        initial_correct=int(earlier == correct[0]),
        read_all=int(row["decisions"][policy] == correct),
        scheduled_clean=clean[0],
        other_clean=clean[1],
        both_clean=int(sum(clean) == 2),
        one_clean=int(sum(clean) == 1),
        neither_clean=int(sum(clean) == 0),
        repaired_both=int(earlier == correct[0] and sum(clean) == 2),
        charged=sum(p["score"]["charged"] for p in pair),
        refunded=sum(p["score"]["refunded"] for p in pair),
    )
    return stats


def _rates(homes):
    return {
        home: {field: row[field] / row["service_pairs"] for field in RATES}
        for home, row in homes.items()
        if row["service_pairs"]
    }


def _templates(homes, template):
    # A prompt repeated by many households receives one vote at this stage.
    groups = defaultdict(list)
    for home, values in homes.items():
        groups[template[home]].append(values)
    return {
        "templates": len(groups),
        "means": {
            field: _rounded(
                _mean([_mean([r[field] for r in rows]) for rows in groups.values()])
            )
            for field in RATES
        },
    }


def _compare(left, right, cohort):
    require(left.keys() == right.keys(), "different paired household denominators")
    selected = sorted(h for h in cohort if h in left)
    differences = {
        field: _distribution([left[h][field] - right[h][field] for h in selected])
        for field in PRIMARY
    }
    return {
        "eligible_households": len(selected),
        "excluded_households": len(cohort) - len(selected),
        "read_minus_cycle": differences,
    }


class Summaries:
    """Keep sufficient counts for each fixed comparison, never a list of all paths."""

    def __init__(self, spec):
        self.spec = spec
        self.homes = {r["home"]: r for r in spec["selection"]}
        self.templates = {h: t["template"] for h, t in self.homes.items()}
        self.panels = set()
        self.replays = 0
        self.totals = defaultdict(Counter)
        self.displays = defaultdict(lambda: defaultdict(Counter))
        self.strata = defaultdict(lambda: defaultdict(Counter))
        self.sides = defaultdict(lambda: defaultdict(Counter))
        self.by_home = defaultdict(lambda: defaultdict(Counter))
        self.archived = defaultdict(dict)
        self.diagnostics = defaultdict(Counter)
        self.models = {
            f"{stack}/{model}/{stage}"
            for stack in spec["archives"]
            for model in spec["models"]
            for stage in STAGES
        }

    def add(self, row):
        home, lang, order = row["home"], row["language"], row["display"]
        target = self.homes[home]
        split = target["split"]
        key = (home, lang, order)
        require(
            key not in self.panels
            and lang in LANGUAGES
            and order in self.spec["displays"]
            and row["natural"] is (target["natural_order"] == order)
            and row["template"] == target["template"]
            and row["split"] == split,
            "unexpected display, household or language",
        )
        self.panels.add(key)
        require(
            set(row["paths"]) == set(DESTINATIONS)
            and all(len(p) == 9 for p in row["paths"].values()),
            "missing path",
        )
        self.replays += 18
        measured = order in READERS
        expected = set(CONTROLS) | (self.models if measured else set())
        require(
            set(row["decisions"]) == expected, "incomplete or unexpected policy grid"
        )
        for name in row["decisions"]:
            pair = paths(row, name)
            cells = outcome(row, name, pair)
            self.totals[name].update(cells)
            self.by_home[name][home].update(cells)
            self.strata[name][lang + "-" + split].update(cells)
            self.displays[name][order].update(cells)
            if name in CONTROLS:
                if measured:
                    self.displays[name]["measured"].update(cells)
                if row["natural"]:
                    self.displays[name]["natural"].update(cells)
            if cells["service_pairs"]:
                for side, record in zip(DESTINATIONS, pair, strict=True):
                    self.sides[name][side].update(
                        {k: record["score"][k] for k in EXTRA}
                    )
            if name.endswith("/both"):
                self._link(name[:-5], row, cells)

    def _link(self, reader, row, cells):
        """Map the three displayed choices back to each template in the source study."""
        offered = row["decisions"][reader + "/both"]
        update = row["decisions"][reader + "/update"]
        correct = row["input"]["correct"]
        require(
            update[0] == correct[0] and update[1:] == offered[1:],
            "model update decision changed",
        )
        # Each of the three details can be the opening in another household.
        mapping = tuple(sorted(zip(correct, offered, strict=True)))
        group = row["language"] + "-" + row["split"]
        key = (group, row["template"], row["display"])
        require(
            self.archived[reader].setdefault(key, mapping) == mapping,
            "identical model input assigned different readings",
        )
        diagnostics = self.diagnostics[reader]
        diagnostics["excluded_pairs"] += 1 - cells["service_pairs"]
        diagnostics["all_readings_correct"] += cells["read_all"]
        diagnostics["both_repaired"] += cells["repaired_both"]
        diagnostics["correct_but_not_repaired"] += int(
            cells["read_all"] and not cells["repaired_both"]
        )
        diagnostics["repaired_despite_incorrect_reading"] += int(
            not cells["read_all"] and cells["repaired_both"]
        )

    def _agreement(self, known):
        require(set(self.archived) == set(known), "incomplete archive checks")
        result = {}
        for reader, groups in known.items():
            table = self.archived[reader]
            counts = {}
            for group, expected in groups.items():
                templates = {t for label, t, _ in table if label == group}
                correct = sum(
                    all(
                        table[group, t, order] == ((0, 0), (1, 1), (2, 2))
                        for order in READERS
                    )
                    for t in templates
                )
                require(correct == expected, "changed archived three-instruction score")
                counts[group] = {
                    "templates": len(templates),
                    "both_orders_all_three": correct,
                }
            result[reader] = {
                "source_check": counts,
                "deliveries": dict(self.diagnostics[reader]),
            }
        return result

    def result(self, known):
        spec = self.spec
        require(
            self.replays == spec["world_replays"]
            and 2 * sum(self.totals[name]["pairs"] for name in CONTROLS)
            == spec["control_outcomes"]
            and 2 * sum(self.totals[name]["pairs"] for name in self.models)
            == spec["model_outcomes"],
            "missing household panels",
        )
        rates = {name: _rates(homes) for name, homes in self.by_home.items()}
        comparisons = {}
        for split in ("dev", "transfer", "pooled"):
            cohort = [
                home
                for home, row in self.homes.items()
                if split == "pooled" or row["split"] == split
            ]
            comparisons[split] = _compare(rates["read"], rates["cycle"], cohort)
        return {
            "protocol": spec["protocol"],
            "plan_sha256": digest(spec),
            "world_replays": self.replays,
            "panels": len(self.panels),
            "primary": comparisons,
            "totals": self.totals,
            "by_display": self.displays,
            "by_language_split": self.strata,
            "by_destination": self.sides,
            "template_weighted": {
                name: _templates(homes, self.templates) for name, homes in rates.items()
            },
            "archive_agreement": self._agreement(known),
        }
