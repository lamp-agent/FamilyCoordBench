"""Supplement the frozen household design with position-only controls and template sensitivity."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

from .reader_effects import PIPELINE_SHA256
from ..experiments import instructions, pipeline
from ..experiments.interpretation import cautious
from ..households.reader import choose
from ..households.speech import scripted
from ..records import check, digest, encode, json_bytes, store
from ..world.policies import Rule
from ..world.traces import record


PROTOCOL = "fcb-position-controls/1"
VISIBLE = ("visible_first", "visible_middle", "visible_last")
LETTERS = tuple("letter_" + label for label in instructions.LABELS)
ARMS = (*VISIBLE, *LETTERS, "rules")


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _inputs(root):
    """Bind the public plans without opening any inference logs or response banks."""
    path = Path(root) / "pipeline" / "plan.json"
    spec = json.loads(path.read_bytes())
    check(path, json_bytes(spec))
    tasks = instructions.plan()
    check(Path(root) / "instructions" / "plan.json", json_bytes(tasks))
    _require(digest(spec) == PIPELINE_SHA256 and spec["cohort"] == pipeline.cohort()
             and spec["world"] == pipeline.WORLD and spec["days"] == 1
             and spec["orders"] == list(pipeline.ORDERS) and spec["languages"] == list(pipeline.LANGS)
             and spec["source_plans"]["instructions"] == digest(tasks), "unexpected study design")
    return spec


def _menus():
    """Only the detail-free public prompt is used to index a fixed letter."""
    menus = {}
    for item in instructions.items():
        language, _, order, variant = item["key"]
        if order not in pipeline.ORDERS or variant != -1:
            continue
        title, *lines = item["prompt"][1].splitlines()
        labels = instructions.LABELS
        _require(len(lines) == len(labels) and all(
            line.startswith(letter + ". ") for line, letter in zip(lines, labels, strict=True)
        ), "unexpected prompt menu")
        options = tuple(line[3:] for line in lines)
        key = language, title, tuple(sorted(options)), order
        _require(len(set(options)) == 3 and key not in menus, "ambiguous menu")
        menus[key] = options
    _require(len(menus) == 100, "incomplete prompt menus")
    return menus


def _pick(arm, order, menus, title, detail, options, language):
    if arm in VISIBLE:
        return options[VISIBLE.index(arm)]
    if arm in LETTERS:
        menu = menus[language, title, tuple(sorted(options)), order]
        return menu[LETTERS.index(arm)]
    _require(arm == "rules", "unknown reader")
    return choose(title, detail, options, language)


def _grid():
    for language in pipeline.LANGS:
        for arm in ARMS:
            for order in pipeline.ORDERS if arm in LETTERS else ("display",):
                yield language, arm, order


def _trial(family, language, arm, order, menus, bank):
    calls = []

    def reader(title, detail, options, lang):
        calls.append(detail)
        return _pick(arm, order, menus, title, detail, options, lang)

    agent = Rule("cautious", reader=reader, interpret=cautious)
    trace, env = record(family["home"], 1, agent, last=family["case"], language=language, bank=bank)
    score, = env.evaluate()
    row = dict(language=language, arm=arm, order=order, need=score["need"],
               opening=trace["turns"][0]["first"], trace_sha256=digest(trace))
    if score["need"] != "service":
        return row

    # Evaluate the endpoint separately, after the simulator and its independent
    # ledger have finished. This never supplies an action to the coordinator.
    ledger, = env.evidence()
    task, correct = ledger["public_task"], ledger["choice"]
    title, detail, options = task["task"], task["detail"], task["choices"]
    selected = _pick(arm, order, menus, title, detail, options, language)
    original = menus[language, title, tuple(sorted(options)), "original"]
    final = env.agenda[0].revision or env.agenda[0].task
    suffix = "" if language == "zh" else "_en"
    _require(detail == final["detail"+suffix] and correct == final["choices"+suffix][final["correct"]],
             "final instruction differs from settlement")
    hit = int(selected == correct)
    reached = int(detail in calls)
    _require(score["served"] <= min(hit, reached), "handoff without a matching final selection")
    return dict(row, template=final["id"], variant=original.index(correct),
                visible_index=options.index(correct), target_hit=hit,
                reached_final_reader=reached, served=score["served"])


def _household(family, menus, bank, stream):
    rows = []
    openings = {}
    for language, arm, order in _grid():
        row = _trial(family, language, arm, order, menus, bank)
        _require(openings.setdefault(language, row["opening"]) == row["opening"],
                 "reader changed the initial household observation")
        stream.update(encode([family["home"], row]) + b"\n")
        rows.append(row)
    need = {"cancel": "cancelled", "stand_down": "cancelled", "blocked": "blocked"}.get(
        family["case"], "service")
    _require(all(row["need"] == need for row in rows), "service requirement changed")
    home = dict(family, need=need)
    if need != "service":
        return home
    targets = {(r["template"], r["variant"], r["visible_index"]) for r in rows}
    _require(len(targets) == 1, "unmatched target across conditions")
    template, variant, visible = targets.pop()
    return dict(home, template=template, variant=variant, visible_index=visible, rows=rows)


def _pct(rate):
    return round(float(100 * rate), 6)


def _range(rates):
    low, high = min(rates.values()), max(rates.values())
    return dict(pct=[_pct(low), _pct(high)],
                omit_at_min=sorted(k for k, x in rates.items() if x == low),
                omit_at_max=sorted(k for k, x in rates.items() if x == high))


def _sensitivity(templates, metric):
    """Every home has the same number of repetitions for a given reader."""
    n = len(templates)
    hits = sum(row[metric] for row in templates.values())
    size = sum(row["runs"] for row in templates.values())
    rates = {name: Fraction(row[metric], row["runs"]) for name, row in templates.items()}
    home_rate, template_rate = Fraction(hits, size), sum(rates.values()) / n
    omitted = None
    if n > 1:
        by_home = {name: Fraction(hits-row[metric], size-row["runs"])
                   for name, row in templates.items()}
        by_template = {name: (n*template_rate-rate)/(n-1) for name, rate in rates.items()}
        omitted = dict(home=_range(by_home), template=_range(by_template))
    return dict(count=hits, home_pct=_pct(home_rate), template_pct=_pct(template_rate),
                template_minus_home_pp=_pct(template_rate-home_rate), leave_one_out=omitted)


def _summary(homes):
    eligible = [h for h in homes if h["need"] == "service"]
    _require(bool(eligible), "no service households")
    frequency = Counter(h["template"] for h in eligible)
    result = dict(homes=len(homes), needs=dict(Counter(h["need"] for h in homes)),
                  templates=len(frequency), template_homes=dict(frequency),
                  final_instructions=len({(h["template"], h["variant"]) for h in eligible}),
                  policies={})
    for arm in ARMS:
        templates, cells = defaultdict(Counter), defaultdict(Counter)
        for home in eligible:
            for row in home["rows"]:
                if row["arm"] != arm:
                    continue
                values = dict(runs=1, target_hit=row["target_hit"], served=row["served"],
                              reached_final_reader=row["reached_final_reader"])
                templates[home["template"]].update(values)
                cells[row["language"] + "/" + row["order"]].update(values)
        _require(len(cells) == (4 if arm in LETTERS else 2)
                 and all(c["runs"] == len(eligible) for c in cells.values())
                 and all(templates[k]["runs"] == n*len(cells) for k, n in frequency.items()),
                 "incomplete repeated conditions")
        hit = _sensitivity(templates, "target_hit")
        served = _sensitivity(templates, "served")
        result["policies"][arm] = dict(
            service_runs=len(cells)*len(eligible), cells=dict(cells),
            target_hit=hit, served=served, hits_without_service=hit["count"]-served["count"])
    return result


def _report(spec):
    menus, bank, stream = _menus(), scripted(), sha256()
    homes = [_household(f, menus, bank, stream) for f in spec["cohort"]]
    groups = {"all": _summary(homes)}
    for split in pipeline.SPLITS:
        groups[split] = _summary([h for h in homes if h["split"] == split])
    # Keep the integer counts to make reweighting possible without replay.
    by_template = {}
    for home in homes:
        if home["need"] == "service":
            name = home["template"]
            table = by_template.setdefault(name, dict(split=home["split"], policies=defaultdict(Counter)))
            for row in home["rows"]:
                table["policies"][row["arm"]].update(runs=1, target_hit=row["target_hit"],
                                                     served=row["served"])
    return dict(protocol=PROTOCOL, world=spec["world"], pipeline_plan_sha256=digest(spec),
                instructions_plan_sha256=spec["source_plans"]["instructions"],
                script_sha256=digest(bank), trials_sha256=stream.hexdigest(),
                episodes=len(homes)*len(list(_grid())), model_calls=0, groups=groups,
                by_template=by_template)


def run(path, *, verify=False):
    path = Path(path)
    if verify:
        _require(path.is_file(), "missing shortcut diagnostic")
    else:
        _require(not path.exists(), "choose a new output file")
    result = _report(_inputs(pipeline.RESULTS))
    if verify:
        check(path, json_bytes(result))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        store(path, result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path, help="new JSON file")
    group.add_argument("--verify", type=Path, help="rerun and check the existing report")
    args = parser.parse_args(argv)
    try:
        report = run(args.out or args.verify, verify=args.verify is not None)
        total = report["groups"]["all"]
        print(report["episodes"], "episodes,", total["needs"]["service"], "service homes")
        for name, row in total["policies"].items():
            print(name, "target hits", row["target_hit"]["count"], "served", row["served"]["count"],
                  "out of", row["service_runs"])
    except (OSError, KeyError, IndexError, ValueError, TypeError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
