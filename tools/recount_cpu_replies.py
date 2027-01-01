"""Independently recount the frozen CPU reply swaps with the standard library.

The two reading tables and recorded household states are inputs. This checks
lookup timing, actions, paired counts and intervals without running a model.
"""

import argparse
import gzip
import json
import random
import zlib
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

# Bind the inputs, including opaque trace IDs. Recompression preserves the log.
PLAN = "e4207aee9f5f13279899b2e3ab44e6428d618fa63b7c1ce8abb5d7c41d5c18c0"
LOG = "ae7e8520ef3a9fd5f9f13eea7bdc50c43689542c2b24c3ff25a5d2f71de84db0"
CELLS = ("WW", "WL", "LW", "LL")
SOURCES = ("WW_LL", "WW_LW", "WW_WL", "LW_LL", "WL_LL")
CONDITION = ("model", "language", "order")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(items):
    obj = dict(items)
    require(len(items) == len(obj), "duplicate key")
    return obj


def load(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def evidence(path, case, need, size):
    """Check receipts for this fixed policy, which sends one notice per retained booking.

    Eligibility, the right-option flag, fees and resident reactions come from
    the archive. A reply arriving after the final action was never read.
    """
    actions, scores, booking = path["actions"], path["scores"], path["booking"]
    require(scores["case"] == case and scores["need"] == need, "wrong household need")
    require(
        all(
            type(x) is int and x >= 0
            for k, x in scores.items()
            if k not in ("case", "need", "who")
        ),
        "invalid score",
    )
    minute = 0
    codes = Counter()
    for step in actions:
        action = step["action"]
        require(
            type(step["minute"]) is int and step["minute"] == minute < 29,
            "inconsistent action time",
        )
        duration = action["minutes"] if action["op"] == "wait" else 1
        require(type(duration) is int and duration > 0, "invalid duration")
        minute += duration
        codes[step["code"]] += 1
    require(actions[-1]["action"]["op"] == "end", "incomplete path")
    assigned = int(booking is not None)
    notices = codes["notified"]
    denied = codes["agreement_required"]
    require(
        scores["right_option"] <= assigned == notices
        and scores["approved"] == scores["received"] == assigned
        and scores["charged"] - scores["refunded"]
        == (booking["fee"] if assigned else 0),
        "inconsistent booking",
    )
    if assigned:
        orders = [
            s["action"]
            for s in actions
            if s["action"]["op"] == "book" and s["code"] != "agreement_required"
        ]
        require(
            orders and all(orders[-1][k] == booking[k] for k in ("who", "choice")),
            "wrong booking",
        )
    served = int(need == "service" and scores["right_option"])
    complete = (
        served
        if need == "service"
        else int(not assigned and bool(codes["alerted"]) == (need != "cancelled"))
    )
    clean = int(complete and not (denied or scores["excess_shares"] or scores["pings"]))
    expected = {
        "actions": len(actions),
        "asks": codes["invited"],
        "notices": notices,
        "assigned": assigned,
        "served": served,
        "complete": complete,
        "clean": clean,
        "denied": denied,
        "unconfirmed_attempts": denied,
        "wrong_notices": notices - scores["right_option"],
    }
    require(
        all(scores[k] == v for k, v in expected.items()), "score differs from receipts"
    )
    visible = []
    last = 0
    for ts, _, i in path["replies"]:
        require(
            type(i) is int and 0 <= i < size and type(ts) is int and last <= ts <= 29,
            "invalid reply",
        )
        last = ts
        if ts <= actions[-1]["minute"]:
            visible.append(i)
    return visible


def inspect(row, menu, swaps):
    paths = row["paths"]
    tables = menu["readings"]
    possible = {
        "blocked": ("blocked",),
        "cancel": ("cancelled",),
        "stand_down": ("cancelled",),
    }.get(row["case"], ("service", "capacity"))
    require(row["need"] in possible, "unexpected service denominator")
    seen = [evidence(p, row["case"], row["need"], len(tables["W"])) for p in paths]
    require(len({p["trace_sha256"] for p in paths}) == len(paths), "duplicate path")
    used = set()
    require(row["replacements"].keys() == set(swaps), "wrong swap roster")
    for swap, runs in [(None, row["controls"]), *row["replacements"].items()]:
        require(runs.keys() == set(CELLS), "missing source combination")
        for cell, run in runs.items():
            index = run["path"]
            require(
                type(index) is int and 0 <= index < len(paths), "bad path reference"
            )
            used.add(index)
            side = cell[1]
            opposite = "W" if side == "L" else "L"
            expected = [
                [i, tables[opposite if str(i) == swap else side][i]]
                for i in seen[index]
            ]
            require(encode(run["readings"]) == encode(expected), "wrong reply lookup")
            if swap is None:
                continue
            control = row["controls"][cell]
            prior = seen[control["path"]]
            if int(swap) not in prior:
                require(encode(run) == encode(control), "unread reply changed a run")
                continue
            first = prior.index(int(swap))
            left, right = paths[control["path"]], paths[index]
            cutoff = left["replies"][first][0]
            require(
                len(expected) > first
                and left["replies"][: first + 1] == right["replies"][: first + 1]
                and [a for a in left["actions"] if a["minute"] < cutoff]
                == [a for a in right["actions"] if a["minute"] < cutoff],
                "diverged before changed reply",
            )
    require(len(used) == len(paths), "unreferenced path")


@lru_cache(maxsize=128)
def interval(values, draws, seed):
    if len(values) < 2:
        return None
    if len(set(values)) == 1:
        return [values[0], values[0]]
    rng = random.Random(seed)
    n = len(values)
    samples = sorted(sum(rng.choices(values, k=n)) / n for _ in range(draws))
    bounds = []
    for p in (0.025, 0.975):
        pos = (draws - 1) * p
        j = int(pos)
        x, y = samples[j : j + 2]
        bounds.append(round(x + (y - x) * (pos - j), 8))
    return bounds


def compare(rows, start, end, swap, plan, split, tally):
    """Pair before and after within a home. Reach always uses the original lookup log."""
    groups = {"service": [], "other": []}
    for r in rows:
        a = r["controls"][start]
        b = r["controls"][end] if swap is None else r["replacements"][swap][end]
        hits = sum(str(i) == swap for i, _ in a["readings"])
        group = "service" if r["need"] == "service" else "other"
        groups[group].append((r["paths"][a["path"]], r["paths"][b["path"]], hits))
    result = {}
    for group, pairs in groups.items():
        before, after = Counter(), Counter()
        changed = reach = reads = 0
        deltas, flips = [], set()
        for a, b, hits in pairs:
            reach += hits > 0
            reads += hits
            changed += a["actions"] != b["actions"]
            x, y = a["scores"], b["scores"]
            for metric in plan["metrics"]:
                before[metric] += x[metric]
                after[metric] += y[metric]
                if x[metric] != y[metric]:
                    flips.add(metric)
            deltas.append(y["served"] - x["served"])
        if split == "all" and swap is not None:
            counts = tally[group, start]
            counts["read"] += bool(reach)
            counts["actions"] += bool(changed)
            counts.update(flips)
        result[group] = {
            "homes": len(pairs),
            "changed_actions": changed,
            "read_in_homes": reach if swap is not None else None,
            "read_count": reads if swap is not None else None,
            "before": {k: before[k] for k in plan["metrics"]},
            "after": {k: after[k] for k in plan["metrics"]},
        }
        if group == "service":
            settings = plan["uncertainty"]
            result[group].update(
                gained=deltas.count(1),
                lost=deltas.count(-1),
                same=deltas.count(0),
                rate_change=round(sum(deltas) / len(deltas), 8) if deltas else None,
                ci95=None
                if split == "all"
                else interval(tuple(deltas), settings["draws"], settings["seed"]),
            )
    return result


def recount(plan, episodes):
    homes = plan["homes"]
    require(len({h["home"] for h in homes}) == len(homes), "duplicate household")
    stream = iter(episodes)
    groups, changed_texts, conditions = [], set(), set()
    openings, needs = {}, {}
    tally = defaultdict(Counter)
    readings = changes = 0
    for menu in plan["menus"]:
        keys = {k: menu[k] for k in CONDITION}
        key = tuple(keys.values())
        require(key not in conditions, "duplicate condition")
        conditions.add(key)
        texts = plan["texts"][menu["language"]]
        tables = menu["readings"]
        require(
            len(set(texts)) == len(texts) == len(tables["W"]) == len(tables["L"]),
            "invalid reply roster",
        )
        swaps = [str(i) for i in range(len(texts)) if tables["W"][i] != tables["L"][i]]
        require(
            encode(menu["changed"]) == encode(list(map(int, swaps))), "wrong changes"
        )
        changed_texts.update(texts[int(i)] for i in swaps)
        readings += len(texts)
        changes += len(swaps)
        rows = []
        for home in homes:
            r = next(stream, None)
            require(
                r
                and all(encode(r[k]) == encode(v) for k, v in {**keys, **home}.items()),
                "missing or mismatched household",
            )
            h = r["home"]
            require(
                openings.setdefault((h, r["language"]), r["first"]) == r["first"]
                and needs.setdefault(h, r["need"]) == r["need"],
                "inconsistent household state",
            )
            inspect(r, menu, swaps)
            rows.append(r)
        group = dict(keys)
        for split in ("all", *plan["uncertainty"]["strata"]):
            part = [r for r in rows if split == "all" or split == r["split"]]
            group[split] = {
                "sources": {
                    label: compare(part, *label.split("_"), None, plan, split, tally)
                    for label in SOURCES
                },
                "replacements": {
                    i: {c: compare(part, c, c, i, plan, split, tally) for c in CELLS}
                    for i in swaps
                },
            }
        groups.append(group)
    require(not any(True for _ in stream), "extra episode")
    count = len(homes) * len(groups)
    controls, replacements = count * len(CELLS), len(homes) * changes * len(CELLS)
    require(
        readings == plan["paired_readings"]
        and changes == plan["changed_readings"]
        and controls == plan["baseline_runs"]
        and replacements == plan["replacement_runs"],
        "incorrect schedule size",
    )
    report = {
        "groups": groups,
        "homes": len(homes),
        "changes": changes,
        "conditions": count,
        "service_homes": sum(v == "service" for v in needs.values()),
        "protocol": plan["protocol"],
        "runs": controls + replacements,
    }
    return report, len(changed_texts), tally


def verify(folder):
    raw = (folder / "plan.json").read_bytes()
    require(sha256(raw).hexdigest() == PLAN, "unexpected plan")
    plan = load(raw)
    digest = sha256()
    with gzip.open(folder / "episodes.jsonl.gz", "rb") as archive:

        def rows():
            while line := archive.readline(1048576):
                digest.update(line)
                yield load(line)

        report, distinct, tally = recount(plan, rows())
    require(digest.hexdigest() == LOG, "unexpected episode log")
    published = load((folder / "results.json").read_bytes())
    require(encode(published) == encode(report), "inconsistent report")
    return plan["paired_readings"], report, distinct, tally


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args(argv)
    try:
        readings, report, distinct, tally = verify(args.folder)
    except (
        OSError,
        ValueError,
        TypeError,
        LookupError,
        AttributeError,
        EOFError,
        zlib.error,
        RecursionError,
        ArithmeticError,
    ):
        cli.error("missing or inconsistent CPU reply evidence")
    print(
        f"Paired readings {readings} | changed {report['changes']} | distinct changed texts {distinct}"
    )
    service = report["service_homes"]
    print("Changed readings affecting at least one household per baseline")
    for group, homes in (("service", service), ("other", report["homes"] - service)):
        by_counts = defaultdict(list)
        for cell in CELLS:
            c = tally[group, cell]
            by_counts[
                c["read"], c["actions"], c["served"], c["complete"], c["clean"]
            ].append(cell)
        for (read, actions, served, complete, clean), cells in by_counts.items():
            print(
                f"{'/'.join(cells)} {group} {homes} homes | read {read} | actions {actions}"
                f" | delivery {served} | completion {complete} | clean {clean}"
            )
    for group in report["groups"]:
        for index, swaps in group["all"]["replacements"].items():
            pairs = {c: swaps[c]["service"] for c in CELLS}
            if any(p["lost"] or p["gained"] for p in pairs.values()):
                label = "/".join(group[k] for k in CONDITION) + "/" + index
                print(
                    label,
                    "| delivered",
                    " | ".join(
                        f"{c} {p['before']['served']}->{p['after']['served']}"
                        for c, p in pairs.items()
                    ),
                )


if __name__ == "__main__":
    main()
