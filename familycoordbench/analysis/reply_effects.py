"""Count changes in delivery when one scripted reply receives another reading."""

from __future__ import annotations

from itertools import chain, pairwise

from ..experiments.cpu_replies import CELLS, METRICS, PROTOCOL
from ..records import encode
from .paired import _interval

# Source changes are evaluated on both backgrounds, without presuming additivity.
COMPARISONS = (("WW", "LL"), ("WW", "LW"), ("WW", "WL"), ("LW", "LL"), ("WL", "LL"))


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _observed(item, run, menu, cell, swap=None):
    """Validate the readings against their exact text and source table."""
    idx = run["path"]
    _require(type(idx) is int and 0 <= idx < len(item["paths"]), "unknown outcome")
    path = item["paths"][idx]
    scores = path["scores"]
    _require(
        scores["need"] == item["need"] and scores["case"] == item["case"],
        "unmatched request",
    )
    _require(
        all(type(scores[key]) is int and scores[key] >= 0 for key in METRICS),
        "invalid metric",
    )
    _require(
        scores["served"] in (0, 1)
        and scores["clean"] in (0, 1)
        and (scores["served"] == 0 or item["need"] == "service"),
        "unexpected delivery",
    )
    expected = {
        "cancel": ("cancelled",),
        "stand_down": ("cancelled",),
        "blocked": ("blocked",),
    }.get(item["case"], ("service", "capacity"))
    _require(item["need"] in expected, "wrong service classification")
    _require(
        scores["complete"] in (0, 1)
        and scores["clean"] <= scores["complete"]
        and (item["need"] != "service" or scores["complete"] == scores["served"]),
        "inconsistent completion",
    )
    _require(len(path["actions"]) == scores["actions"], "wrong action count")
    table = menu["readings"][cell[1]]
    other = menu["readings"]["W" if cell[1] == "L" else "L"]
    arrivals = path["replies"]
    _require(
        all(
            type(ts) is int and 0 <= ts <= 29 and type(i) is int and 0 <= i < len(table)
            for ts, _, i in arrivals
        )
        and all(a[0] <= b[0] for a, b in pairwise(arrivals)),
        "invalid reply sequence",
    )
    for i, (index, reading) in enumerate(run["readings"]):
        _require(type(index) is int and 0 <= index < len(table), "unknown reply text")
        _require(i < len(arrivals) and arrivals[i][2] == index, "reading without reply")
        _require(
            reading == (other if index == swap else table)[index], "wrong reply source"
        )
    return path


def _paired(before, after, swap, paths=None):
    """Until the first changed lookup both readings must follow the same prefix."""
    a = before["readings"]
    b = after["readings"]
    first = next((i for i, pair in enumerate(a) if pair[0] == swap), None)
    if first is None:
        _require(before == after, "unseen reply changed the episode")
    else:
        _require(
            first < len(b)
            and a[:first] == b[:first]
            and b[first][0] == swap
            and a[first][1] != b[first][1],
            "different lookup before replacement",
        )
        if paths is not None:
            left, right = paths[before["path"]], paths[after["path"]]
            cutoff = left["replies"][first][0]

            def earlier(path):
                return [a for a in path["actions"] if a["minute"] < cutoff]

            _require(
                left["replies"][: first + 1] == right["replies"][: first + 1]
                and earlier(left) == earlier(right),
                "different history before replacement",
            )
    return first is not None


def _validate(item, menu):
    _require(set(item["controls"]) == set(CELLS), "missing source combination")
    _require(
        set(item["replacements"]) == {str(i) for i in menu["changed"]},
        "incorrect replacement roster",
    )
    used = set()
    for cell, control in item["controls"].items():
        _observed(item, control, menu, cell)
        used.add(control["path"])
    for index, variants in item["replacements"].items():
        _require(set(variants) == set(CELLS), "missing replacement")
        for cell, run in variants.items():
            _observed(item, run, menu, cell, int(index))
            _paired(item["controls"][cell], run, int(index), item["paths"])
            used.add(run["path"])
    _require(
        used == set(range(len(item["paths"])))
        and len({encode(path) for path in item["paths"]}) == len(used),
        "unused or repeated path",
    )


def _totals(pairs, column):
    return {key: sum(p[column]["scores"][key] for p in pairs) for key in METRICS}


def _effects(rows, source, target, settings, swap=None):
    pairs = []
    for row in rows:
        a = row["controls"][source]
        b = (
            row["controls"][target]
            if swap is None
            else row["replacements"][str(swap)][target]
        )
        hits = sum(idx == swap for idx, _ in a["readings"])
        pairs.append((row["paths"][a["path"]], row["paths"][b["path"]], hits))
    service = [p for p in pairs if p[0]["scores"]["need"] == "service"]
    others = [p for p in pairs if p[0]["scores"]["need"] != "service"]
    differences = [b["scores"]["served"] - a["scores"]["served"] for a, b, _ in service]
    ci = (
        _interval(differences, settings["draws"], settings["seed"])
        if settings
        else None
    )

    def counts(group):
        return {
            "homes": len(group),
            "before": _totals(group, 0),
            "after": _totals(group, 1),
            "changed_actions": sum(a["actions"] != b["actions"] for a, b, _ in group),
            "read_in_homes": None if swap is None else sum(n > 0 for _, _, n in group),
            "read_count": None if swap is None else sum(n for _, _, n in group),
        }

    return {
        "service": {
            **counts(service),
            "gained": differences.count(1),
            "lost": differences.count(-1),
            "same": differences.count(0),
            "rate_change": round(sum(differences) / len(service), 8)
            if service
            else None,
            "ci95": [round(v, 8) for v in ci] if ci else None,
        },
        "other": counts(others),
    }


def _group(rows, menu, settings):
    return {
        "sources": {
            start + "_" + end: _effects(rows, start, end, settings)
            for start, end in COMPARISONS
        },
        "replacements": {
            str(i): {cell: _effects(rows, cell, cell, settings, i) for cell in CELLS}
            for i in menu["changed"]
        },
    }


def _slice(rows, menu, spec):
    settings = spec["uncertainty"]
    strata = settings["strata"]
    _require({r["split"] for r in rows} == set(strata), "wrong household groups")
    _require(len({r["home"] for r in rows}) == len(rows), "repeated household")
    return {
        "model": menu["model"],
        "language": menu["language"],
        "order": menu["order"],
        "all": _group(rows, menu, None),
        **{
            key: _group([r for r in rows if r["split"] == key], menu, settings)
            for key in strata
        },
    }


class Summary:
    """Summarize only one model, language and order at a time."""

    def __init__(self, spec):
        self.spec = spec
        self.pending = []
        self.groups = []
        self.count = self.runs = 0
        self.openings = {}
        self.needs = {}

    def add(self, item):
        spec = self.spec
        _require(len(self.groups) < len(spec["menus"]), "extra day")
        menu = spec["menus"][len(self.groups)]
        home = spec["homes"][len(self.pending)]
        _require(
            all(item[k] == v for k, v in home.items())
            and all(item[k] == menu[k] for k in ("model", "language", "order")),
            "unexpected household or condition",
        )
        key = item["home"], item["language"]
        _require(
            item["first"] == self.openings.setdefault(key, item["first"])
            and item["need"] == self.needs.setdefault(item["home"], item["need"]),
            "different household day",
        )
        _validate(item, menu)
        self.runs += len(CELLS) * (len(menu["changed"]) + 1)
        self.count += 1
        self.pending.append(item)
        if len(self.pending) == len(spec["homes"]):
            self.groups.append(_slice(self.pending, menu, spec))
            self.pending = []

    def report(self):
        spec = self.spec
        _require(
            not self.pending and len(self.groups) == len(spec["menus"]),
            "missing conditions",
        )
        _require(
            self.runs == spec["baseline_runs"] + spec["replacement_runs"],
            "wrong number of household replays",
        )
        all_changes = list(
            chain.from_iterable(menu["changed"] for menu in spec["menus"])
        )
        _require(len(all_changes) == spec["changed_readings"], "missing changed reply")
        return {
            "protocol": PROTOCOL,
            "homes": len(self.needs),
            "service_homes": sum(n == "service" for n in self.needs.values()),
            "runs": self.runs,
            "conditions": self.count,
            "changes": len(all_changes),
            "groups": self.groups,
        }
