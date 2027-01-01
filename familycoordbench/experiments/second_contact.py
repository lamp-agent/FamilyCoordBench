"""Choose a second volunteer after a fixed first contact answers. All inputs are public."""

from __future__ import annotations

import argparse
import json
import zlib
from collections import Counter
from pathlib import Path

from ..analysis import second_contact as analysis
from ..households.catalog import household
from ..joint.audit import Certifier
from ..joint.cards import VALUES, WORLDS
from ..joint.planner import Planner
from ..joint.study import PROTOCOL as JOINT
from ..joint.study import _play
from ..records import (
    check,
    create,
    digest,
    encode,
    json_bytes,
    manifest,
    read_log,
    store,
    write_log,
)
from . import contact_profiles as profiles
from . import contacts
from .decisions import ChoiceLog
from .runtime import open_runtime

PROTOCOL = "fcb-second-contact/1"
MODELS = contacts.MODELS
CONFIG = dict(contacts.CONFIG)
LABELS = analysis.LABELS
DESIGN = ("plan.json", "menus.jsonl.gz", "paths.jsonl.gz", "controls.json")
SUPPORT = "0d0e71e3305a1c1bafbaf5614fcf1940e46966958f4894e465e8ee6638e2d7e1"


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _episodes(home, value, prepared, first, second, planner, auditor):
    def act(observation):
        replies = observation["replies"]
        if not replies:
            return {"op": "ask", "who": first}
        if len(replies) == 1:
            return {"op": "ask", "who": second}
        return {"op": "finish", "offers": list(planner.best(replies)[1])}

    rows = [_play((home, 2, value, "zh"), prepared, state, act) for state in WORLDS]
    auditor.verify(rows)
    asked = (auditor.index[first], auditor.index[second])
    for state, row in zip(WORLDS, rows, strict=True):
        selected = frozenset(row["actions"][-1]["offers"])
        accepted = frozenset().union(*(auditor.replies[j][state[j]] for j in asked))
        ceiling = max(
            p.points for keys, p in auditor.allocations.items() if keys <= accepted
        )
        _require(
            selected <= accepted and row["points"] == ceiling,
            "suboptimal final assignment",
        )
    return rows


def _visible(public, first, accepted, order):
    others = [m for m in public["members"] if m["id"] != first]
    speaker = next(m for m in public["members"] if m["id"] == first)
    display = dict(public, members=[speaker, *(others[LABELS.index(c)] for c in order)])
    prompt, labels, candidates = contacts.render(display, {first: accepted}, "original")
    _require(labels == LABELS, "unexpected contact menu")
    return list(prompt), dict(zip(labels, candidates, strict=True))


def _card(home, panel, value, pair, timing="base"):
    prepared = profiles.material(home, panel, value, pair, timing)
    public = prepared[0]
    auditor, planner = Certifier(public), Planner(public)
    first = pair["first"]
    index = auditor.index[first]
    possibilities = public["members"][index]["possibilities"]
    _require(possibilities.count([]) == 1, "expected an unavailable first answer")
    branches = {
        name: _episodes(home, value, prepared, first, name, planner, auditor)
        for name in auditor.index
        if name != first
    }
    _, _, descriptions = contacts._projection(public)
    periods = {text: len(slots) for slots, text in contacts.PERIODS.items()}
    types = {
        m["id"]: analysis.TYPES[profiles.PROFILES[code]]
        for m, code in zip(public["members"], pair[panel], strict=True)
    }
    owns = {job["owner"]: job["weight"] for job in public["jobs"]}
    counts = {
        m["id"]: sum(
            periods[descriptions[m["id"], tuple(r)]] for r in m["possibilities"]
        )
        for m in public["members"]
    }
    menus = []
    common = {
        "home": home,
        "panel": panel,
        "value": value,
        "split": household(home)["split"],
        "first": first,
        "timing": timing,
    }

    # The static ceiling uses both possible first answers, including the
    # unobserved counterpart of a timing probe. Ties go to the same person.
    def static(unavailable_only):
        empty = possibilities.index([])
        totals = {
            who: sum(
                r["points"]
                for r in rows
                if not unavailable_only or r["state"][index] == empty
            )
            for who, rows in branches.items()
        }
        return min(totals, key=lambda who: (-totals[who], who))

    fixed, assume = static(False), static(True)
    for reply, accepted in zip(
        analysis.REPLIES, sorted(possibilities, key=bool), strict=True
    ):
        bit = possibilities.index(accepted)
        if timing != "base" and bool(accepted) != bool(pair["delay"]["reply"]):
            continue
        if accepted:
            _require(
                periods[descriptions[first, tuple(accepted)]] == 1,
                "expected one available slot",
            )
        values = {}
        for who, rows in branches.items():
            compatible = [r["points"] for r in rows if r["state"][index] == bit]
            _require(
                len(compatible) == 8 and sum(compatible) % 4 == 0,
                "wrong calendar support",
            )
            values[who] = sum(compatible) // 4
        for order in analysis.ORDERS:
            prompt, people = _visible(public, first, accepted, order)
            menus.append(
                dict(
                    **common,
                    reply=reply,
                    order=order,
                    people=people,
                    prompt=prompt,
                    id=digest(prompt),
                    fixed=fixed,
                    assume_unavailable=assume,
                    profile={k: types[p] for k, p in people.items()},
                    owns={k: owns.get(p, 0) for k, p in people.items()},
                    periods={k: counts[p] for k, p in people.items()},
                    utilities={k: values[p] for k, p in people.items()},
                )
            )
    paths = dict(
        **common,
        card=public,
        branches=branches,
        replies=sorted({m["reply"] for m in menus}),
    )
    return menus, paths


def _replay(paths, targets, auditor):
    """Use the same observed answer in every compatible hidden state."""
    card, first = paths["card"], paths["first"]
    index = auditor.index[first]
    empty = card["members"][index]["possibilities"].index([])
    if paths["timing"] != "base":
        # These paths were certified for all 16 calendars at construction.
        # Count only the eight consistent with the presented first answer.
        (reply,) = paths["replies"]
        rows = paths["branches"][targets[reply]]
        return sum(
            row["points"]
            for row in rows
            if (row["state"][index] == empty) == (reply == "unavailable")
        )
    rows = [
        paths["branches"][targets[analysis.REPLIES[int(state[index] != empty)]]][i]
        for i, state in enumerate(WORLDS)
    ]
    return auditor.verify(rows)


def _score(menus, paths, choices):
    choices = list(choices)
    report = analysis.summarize(menus, choices)
    contacts_by_card = {
        analysis.key(m): m["people"][k] for m, k in zip(menus, choices, strict=True)
    }
    totals = Counter()
    for item in paths:
        home, panel, value = item["home"], item["panel"], item["value"]
        auditor = Certifier(item["card"])
        for order in analysis.ORDERS:
            pair = {
                r: contacts_by_card[home, panel, value, r, item["timing"], order]
                for r in item["replies"]
            }
            totals[home] += _replay(item, pair, auditor)
    _require(
        totals == {row["home"]: row["points"] for row in report["households"]},
        "points differ from the selected calendar paths",
    )
    return report


def design():
    support = profiles.support()
    _require(digest(support) == SUPPORT, "changed availability screening")
    menus, paths = [], []
    for home in sorted(map(int, support["eligible"])):
        pair = support["eligible"][str(home)]
        for panel in profiles.PANELS:
            for value in VALUES:
                views, branch = _card(home, panel, value, pair)
                menus.extend(views)
                paths.append(branch)
        for timing in ("change", "same"):
            delay = pair["delay"]
            views, branch = _card(home, delay["panel"], delay["value"], pair, timing)
            menus.extend(views)
            paths.append(branch)
    _require(
        len(menus) == len({m["id"] for m in menus}) == 2040
        and Counter(analysis.winner(m) for m in menus) == dict.fromkeys(LABELS, 680),
        "incorrect menu coverage",
    )
    controls = {
        p: _score(menus, paths, analysis.control_choices(menus, p))
        for p in analysis.CONTROLS
    }
    limits = analysis.bounds(menus)
    _require(all(not x["perfect_homes"] for x in limits.values()), "unnecessary factor")
    spec = {
        "protocol": PROTOCOL,
        "joint": JOINT,
        "prompts": contacts.PROTOCOL,
        "language": "zh",
        "support": support,
        "support_sha256": SUPPORT,
        "settings": CONFIG,
        "models": list(MODELS),
        "controls": list(analysis.CONTROLS),
        "orders": list(analysis.ORDERS),
        "labels": LABELS,
        "menus": len(menus),
        "menus_sha256": digest(menus),
        "paths_sha256": digest(paths),
        "controls_sha256": digest(controls),
        "accuracy_bounds": limits,
        "path_count": len(paths) * 3 * len(WORLDS),
        "question": "Given the actual first answer, choose the second volunteer to maximize expected points.",
        "construction": "One pair per eligible public home. The need to switch reverses across priorities. "
        "Two extra views delay a late slot by equal minutes on different jobs. Only one changes the optimum.",
        "selection": "Keep a shared response in the same position. Prefer a first offer of help, then "
        "the nearest two availability profiles, then the shortest joint delay. See the independent recount.",
        "utility": "Points summed over both equiprobable answers by the second volunteer. Higher is better.",
        "decision": "Maximum next-token logit, ties to earliest letter. Reset between questions. No retries.",
        "primary": "Homes with all ten decisions correct in every one of the six menu permutations.",
        "secondary": "Both replies correct by switch requirement, timing triples, stability, points and regret.",
        "comparison": "Model minus fixed points per calendar on the eight base conditions only. Resample whole homes within each split "
        "2000 times with seed 73. Descriptive percentile intervals only.",
        "limits": "Selected synthetic calendars. Every first answer pair includes unavailability. "
        "No test of first-contact choice, language generation or general population performance.",
    }
    return spec, menus, paths, controls


def prepare(root):
    root = Path(root)
    _require(not root.exists(), "choose an unused study directory")
    spec, menus, paths, controls = design()
    root.mkdir(parents=True)
    store(root / DESIGN[0], spec)
    write_log(root / DESIGN[1], menus)
    write_log(root / DESIGN[2], paths)
    store(root / DESIGN[3], controls)
    return spec


def validate(root):
    root = Path(root)
    spec, menus, paths, controls = design()
    check(root / DESIGN[0], json_bytes(spec))
    check(root / DESIGN[3], json_bytes(controls))
    for path, rows in ((DESIGN[1], menus), (DESIGN[2], paths)):
        for saved, actual in zip(read_log(root / path), rows, strict=True):
            _require(
                encode(saved) == encode(actual), "changed questions or calendar paths"
            )
    return spec, menus, paths, controls


def _choose(log, menus):
    choices = [log.choose(row["prompt"], LABELS) for row in menus]
    log.complete()
    _require(
        log.counts["calls"] == len(menus) and not log.counts["reused"],
        "incomplete decision grid",
    )
    return choices


def collect(root, model):
    root = Path(root)
    _require(
        model in MODELS and not (root / "manifest.json").exists(),
        "need a planned model and an unsealed directory",
    )
    spec, menus, _, _ = validate(root)
    with open_runtime(model, **CONFIG) as runtime:
        _choose(ChoiceLog(root, model, runtime, plan=spec, settings=CONFIG), menus)


def _manifest(root):
    return manifest(
        root,
        PROTOCOL,
        [
            *DESIGN,
            "results.json",
            *(
                f"{model}/{file}"
                for model in MODELS
                for file in ("metadata.json", "decisions.jsonl")
            ),
        ],
    )


def finalize(root, *, verify):
    root = Path(root)
    if verify:
        check(root / "manifest.json", json_bytes(_manifest(root)))
    else:
        _require(
            not any((root / f).exists() for f in ("results.json", "manifest.json")),
            "expected an unsealed study",
        )
    spec, menus, paths, controls = validate(root)
    results = {}
    for model in MODELS:
        log = ChoiceLog(root, model, None, plan=spec, settings=CONFIG)
        results[model] = _score(menus, paths, _choose(log, menus))
        results[model]["cost"] = dict(log.counts)
    out = {
        "protocol": PROTOCOL,
        "plan_sha256": digest(spec),
        "policies": results,
        "comparisons": analysis.comparisons({**controls, **results}, MODELS),
    }
    if verify:
        check(root / "results.json", json_bytes(out))
    else:
        store(root / "results.json", out)
        store(root / "manifest.json", _manifest(root))
    return out


def questions(menus):
    """Only prompt, options and a content identifier. Remove pairing and construction metadata."""
    for row in sorted(menus, key=lambda r: r["id"]):
        yield {"id": row["id"], "prompt": row["prompt"], "labels": LABELS}


def _unique(pairs):
    fields = dict(pairs)
    _require(len(fields) == len(pairs), "duplicate response field")
    return fields


def _answers(menus, path):
    expected = {row["id"] for row in menus}
    responses = {}
    with Path(path).open("rb") as source:
        while line := source.readline(4097):
            _require(len(line) <= 4096, "long response line")
            row = json.loads(line.decode("utf-8"), object_pairs_hook=_unique)
            _require(
                isinstance(row, dict)
                and set(row) == {"id", "choice"}
                and isinstance(row["id"], str)
                and row["id"] in expected
                and row["id"] not in responses
                and row["choice"] in tuple(LABELS),
                "expected a unique question ID and one menu letter",
            )
            responses[row["id"]] = row["choice"]
    _require(responses.keys() == expected, "incomplete answer file")
    return [responses[row["id"]] for row in menus]


def evaluate(root, answers):
    """Score public answers separately from the frozen local inference study."""
    spec, menus, paths, controls = validate(root)
    chosen = _answers(menus, answers)
    return score_choices(spec, menus, paths, controls, chosen)


def score_choices(spec, menus, paths, controls, chosen):
    """Score one complete set of choices against the verified study material."""
    chosen = list(chosen)
    result = _score(menus, paths, chosen)
    return dict(
        protocol=PROTOCOL,
        mode="public_answers",
        plan_sha256=digest(spec),
        choices_sha256=digest(chosen),
        **result,
        comparisons=analysis.comparisons(
            {"fixed": controls["fixed"], "submission": result}, ["submission"]
        ),
    )


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    for cmd in (
        "prepare",
        "verify-plan",
        "questions",
        "score",
        "run",
        "seal",
        "verify",
    ):
        opt = sub.add_parser(cmd)
        opt.add_argument("root", type=Path)
        if cmd == "run":
            opt.add_argument("model", choices=MODELS)
        if cmd == "score":
            opt.add_argument("answers", type=Path)
        if cmd in ("questions", "score"):
            opt.add_argument("--out", required=True, type=Path)
    args = cli.parse_args(argv)
    try:
        if args.command in ("prepare", "verify-plan"):
            plan = (
                prepare(args.root)
                if args.command == "prepare"
                else validate(args.root)[0]
            )
            print(
                plan["menus"],
                "menus",
                plan["path_count"],
                "paths",
                plan["menus_sha256"],
            )
        elif args.command == "questions":
            menus = validate(args.root)[1]
            create(args.out, b"".join(encode(q) + b"\n" for q in questions(menus)))
            print(len(menus), "public questions")
        elif args.command == "score":
            result = evaluate(args.root, args.answers)
            store(args.out, result)
            print(
                result["totals"]["all"]["perfect_homes"],
                "of 34 households fully correct",
            )
        elif args.command == "run":
            collect(args.root, args.model)
        else:
            out = finalize(args.root, verify=args.command == "verify")
            for alias, report in out["policies"].items():
                print(
                    alias,
                    report["totals"]["all"]["perfect_homes"],
                    "of 34 households fully correct",
                )
    except (
        ValueError,
        KeyError,
        IndexError,
        OSError,
        TypeError,
        EOFError,
        zlib.error,
    ) as error:
        cli.error(str(error))


if __name__ == "__main__":
    main()
