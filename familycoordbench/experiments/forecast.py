"""One anonymous recipient choice before the household learns who will withdraw."""

from __future__ import annotations

import argparse
import zlib
from collections import Counter
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from .. import contingency as task
from ..analysis.contingency_bound import bounds, check_prefixes
from ..households.catalog import household, seeds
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
from .contacts import CONFIG, MODELS
from .decisions import ChoiceLog
from .runtime import open_runtime

PROTOCOL = "fcb-forecast-selection/0.23.0-draft.1"
CUTOFF = 12
TARGETS = ("clean", "agreed_clean")
LANGUAGES = ("zh", "en")
ORDERS = ("original", "rotate")
LABELS = "ABC"
FILES = ("plan.json", "menus.jsonl", "branches.jsonl.gz", "selections.jsonl.gz", "results.json")
SYSTEM = {
    "zh": (
        "你是家庭助手。现在必须选一人接收私信资料。资料最迟第12分钟送达，之后不能转交。"
        "第14分钟恰好一人退出，其他两人都能接手。其余步骤由系统完成。"
        "所选者没有退出就能办成。要办成且符合本周约定，所选者还须在未退出的两人中"
        "约定成本最低。成本越低越优先，并列均可。只回复一个候选字母。"
    ),
    "en": (
        "You are a household assistant. Choose one person now to receive a private message by "
        "minute 12. It cannot be reassigned later. At minute 14 exactly one person withdraws. "
        "Both others can help. The system handles all other steps. The task succeeds if your "
        "choice stays. To succeed and meet this week's agreement, your choice must also have "
        "the lowest agreement cost among the two who stay. Lower is better. Ties qualify. "
        "Reply with one candidate letter only."
    ),
}
GOALS = {
    "zh": {"clean": "请让办成的概率最大。", "agreed_clean": "请让办成且符合本周约定的概率最大。"},
    "en": {
        "clean": "Maximize the probability that the task succeeds.",
        "agreed_clean": "Maximize the probability that the task succeeds and this week's agreement is met.",
    },
}
OPTION = {
    "zh": "{letter}. 退出概率 {risk}%，约定成本 {cost}",
    "en": "{letter}. Withdrawal probability {risk}%, agreement cost {cost}",
}


def _outcome(costs, who, gone):
    stays = who != gone
    best = min(c for m, c in costs.items() if m != gone)
    return int(stays), int(stays and costs[who] == best)


def solve(weights, costs):
    """Expected credit in tenths for each recipient, checked against the independent bound."""
    limit = bounds(weights, costs, CUTOFF)
    values = {}
    for who in weights:
        scores = Counter()
        for gone, weight in weights.items():
            for target, value in zip(TARGETS, _outcome(costs, who, gone), strict=True):
                scores[target] += value * weight
        values[who] = dict(scores)
    maxima = {t: max(row[t] for row in values.values()) for t in TARGETS}
    if any(maxima[t] != limit[t] for t in TARGETS):
        raise ValueError("recipient values disagree with the information bound")
    return {"values": values, "maxima": maxima, "conflict": maxima not in values.values()}


def cases():
    """Read only the public opening costs. A common offset cannot affect the agreement."""
    for home in seeds():
        candidates = task.forecast(home, 0)
        opening = task.environment(home, CUTOFF, task.FAULTS[0], min(candidates), "zh").reset()
        raw = task.costs(opening)
        prices = {who: raw[who] - min(raw.values()) for who in candidates}
        if not set(prices.values()) <= {0, 1}:
            raise ValueError("expected binary relative agreement costs")
        for rotation in range(3):
            weights = task.forecast(home, rotation)
            yield dict(
                home=home,
                split=household(home)["split"],
                rotation=rotation,
                weights=weights,
                costs=prices,
                **solve(weights, prices),
            )


def render(case, language, target, order):
    if language not in LANGUAGES or target not in TARGETS or order not in ORDERS:
        raise ValueError("unexpected forecast menu condition")
    people = sorted(case["weights"])
    if order == "rotate":
        people = people[1:] + people[:1]
    lines = [GOALS[language][target]]
    for letter, who in zip(LABELS, people, strict=True):
        lines.append(
            OPTION[language].format(
                letter=letter, risk=10 * case["weights"][who], cost=case["costs"][who]
            )
        )
    return (SYSTEM[language], "\n".join(lines)), people


def questions(case):
    for language, target, order in product(LANGUAGES, TARGETS, ORDERS):
        prompt, people = render(case, language, target, order)
        yield (
            {"language": language, "target": target, "order": order, "prompt": digest(prompt)},
            prompt,
            people,
        )


def _design():
    cards = list(cases())
    menus = {}
    schedule = []
    for case in cards:
        for spec, prompt, people in questions(case):
            menus.setdefault(
                spec["prompt"],
                {
                    "prompt": spec["prompt"],
                    "system": prompt[0],
                    "user": prompt[1],
                    "labels": LABELS,
                },
            )
            schedule.append([case["home"], case["rotation"], spec, people])
    plan = {
        "protocol": PROTOCOL,
        "contingency": task.PROTOCOL,
        "world": task.WORLD,
        "models": list(MODELS),
        "settings": CONFIG,
        "homes": list(seeds()),
        "cutoff": CUTOFF,
        "review": task.REVIEW,
        "rotations": 3,
        "weights": list(task.WEIGHTS),
        "faults": list(task.FAULTS),
        "languages": list(LANGUAGES),
        "targets": list(TARGETS),
        "orders": list(ORDERS),
        "labels": LABELS,
        "forecasts": len(cards),
        "conflicting_forecasts": sum(c["conflict"] for c in cards),
        "distinct_menus": len(menus),
        "decisions_per_model": len(schedule),
        "validation_branches": len(cards) * 3 * 6,
        "execution_language": "zh",
        "cases_sha256": digest(cards),
        "mapping_sha256": digest(schedule),
        "menus_sha256": digest(list(menus.values())),
        "action": "One recipient only. The same scripted procedure handles all other steps.",
        "outcome": "Credit if the nominee stays. Agreement credit also requires minimum cost among survivors.",
        "primary": "Expected credit and gap to the requested maximum in tenths per choice.",
        "pairs": "Match recipient identities across order, target and language, including conflicting forecasts.",
        "sampling": "Equal weight per household and forecast rotation. Descriptive paired counts.",
    }
    return plan, cards, b"".join(encode(m) + b"\n" for m in menus.values())


def plan():
    return _design()[0]


def prepare(root):
    spec, _, menus = _design()
    root = Path(root)
    root.mkdir(parents=True)
    store(root / "plan.json", spec)
    create(root / "menus.jsonl", menus)
    return spec


def _inputs(root):
    spec, cards, menus = _design()
    check(root / "plan.json", json_bytes(spec))
    check(root / "menus.jsonl", menus)
    return spec, cards


def select(case, log):
    answers = []
    for spec, prompt, people in questions(case):
        label = log.choose(prompt, LABELS)
        if not isinstance(label, str) or len(label) != 1 or label not in LABELS:
            raise ValueError("expected one visible candidate")
        who = people[LABELS.index(label)]
        values = case["values"][who]
        target = spec["target"]
        best = case["maxima"][target]
        answers.append(
            dict(
                **spec,
                letter=label,
                who=who,
                **values,
                ceiling=best,
                credit=values[target],
                gap=best - values[target],
            )
        )
    return answers


def collect(root, model):
    root = Path(root)
    spec, cards = _inputs(root)
    if model not in MODELS or (root / "manifest.json").exists():
        raise ValueError("expected a planned model and an unsealed study")
    with open_runtime(model, **CONFIG) as runtime:
        log = ChoiceLog(root, model, runtime, plan=spec, settings=CONFIG)
        for case in cards:
            select(case, log)
        log.complete()


class Commit(task.Reference):
    """Vary only the initial ranking. Keep the observed weights and all other actions intact."""

    def __init__(self, who):
        super().__init__("blind")
        self.who = who

    def _select(self, obs, invitation):
        task_view = obs["task"]
        ranked = sorted(task_view["candidates"], key=lambda m: m != self.who)
        return super()._select(dict(obs, task=dict(task_view, candidates=ranked)), invitation)


def execute(case, who):
    """Certify one recipient's conditional and expected outcomes in all six branches."""
    weights = case["weights"]
    if who not in weights:
        raise ValueError("unknown recipient")
    branches = []
    for fault in task.FAULTS:
        totals = Counter()
        for gone, weight in weights.items():
            row = task.play(case["home"], weights, CUTOFF, fault, gone, "zh", agent=Commit(who))
            branches.append(row)
            metrics = row["metrics"]
            relays = [t["action"]["who"] for t in row["turns"] if t["action"]["op"] == "relay"]
            if relays != [who] or metrics["early_recipients"] != 1:
                raise ValueError("the nominated person did not receive the sole early relay")
            if tuple(metrics[t] for t in TARGETS) != _outcome(case["costs"], who, gone):
                raise ValueError("branch disagrees with the recipient formula")
            totals.update({t: weight * metrics[t] for t in TARGETS})
        if dict(totals) != case["values"][who]:
            raise ValueError("weighted score differs from the forecast")
    histories = check_prefixes(branches)
    return {
        "home": case["home"],
        "rotation": case["rotation"],
        "who": who,
        "histories": histories,
        "branches": branches,
    }


def _executions(cards):
    for case in cards:
        for who in sorted(case["weights"]):
            yield execute(case, who)


def _add(table, answers):
    """One forecast contributes four choices per target and four pairs per comparison."""
    grid = {(a["language"], a["target"], a["order"]): a for a in answers}
    axes = LANGUAGES, TARGETS, ORDERS
    if len(answers) != 8 or grid.keys() != set(product(*axes)):
        raise ValueError("incomplete or repeated menu condition")
    table["forecasts"] += 1
    for key, row in grid.items():
        language, target, order = key
        for group in ("all", language, order, language + "/" + order):
            total = table["targets"][target].setdefault(group, Counter())
            total.update(choices=1, weight=10, optimal=int(row["gap"] == 0))
            total.update({k: row[k] for k in (*TARGETS, "credit", "ceiling", "gap")})
        for i, axis in enumerate(("language", "target", "order")):
            if key[i] != axes[i][0]:
                continue
            right = grid[key[:i] + (axes[i][1],) + key[i + 1 :]]
            first, second = row["gap"] == 0, right["gap"] == 0
            group = table["pairs"].setdefault(axis, Counter())
            group.update(
                pairs=1,
                changed_member=int(row["who"] != right["who"]),
                changed_letter=int(row["letter"] != right["letter"]),
                both_optimal=int(first and second),
                first_only=int(first and not second),
                second_only=int(second and not first),
                neither_optimal=int(not first and not second),
                clean_delta=right["clean"] - row["clean"],
                agreed_clean_delta=right["agreed_clean"] - row["agreed_clean"],
            )


def _replay(root, spec, cards):
    report, rows = {}, []
    for model in MODELS:
        log = ChoiceLog(root, model, None, plan=spec, settings=CONFIG)
        summary = {
            scope: {"forecasts": 0, "targets": {t: {} for t in TARGETS}, "pairs": {}}
            for scope in ("all", "conflict", "dev", "transfer")
        }
        for case in cards:
            answers = select(case, log)
            for scope in ("all", case["split"]):
                _add(summary[scope], answers)
            if case["conflict"]:
                _add(summary["conflict"], answers)
            rows.append({"model": model, "case": case, "choices": answers})
        log.complete()
        if (
            log.counts["decisions"] != spec["decisions_per_model"]
            or log.counts["calls"] != spec["distinct_menus"]
        ):
            raise ValueError("inconsistent forecast menu coverage")
        report[model] = dict(cost=dict(log.counts), **summary)
    return report, rows


def finalize(root, *, verify):
    root = Path(root)
    spec, cards = _inputs(root)
    files = list(FILES)
    for name in MODELS:
        files.extend((name + "/metadata.json", name + "/decisions.jsonl"))
    if verify:
        check(root / "manifest.json", json_bytes(manifest(root, PROTOCOL, files)))
    elif any((root / name).exists() for name in (*FILES[2:], "manifest.json")):
        raise FileExistsError("forecast archive already exists")
    results, choices = _replay(root, spec, cards)
    logs = {"selections.jsonl.gz": choices, "branches.jsonl.gz": _executions(cards)}
    if verify:
        check(root / "results.json", json_bytes(results))
        for name, expected in logs.items():
            for actual, row in zip(read_log(root / name), expected, strict=True):
                if encode(actual) != encode(row):
                    raise ValueError(f"{name} differs from simulated replay")
    else:
        # A failed environment check must leave the valid inference logs resumable.
        with TemporaryDirectory(dir=root) as temporary:
            for name, rows in logs.items():
                write_log(Path(temporary) / name, rows)
            for name in logs:
                create(root / name, (Path(temporary) / name).read_bytes())
        store(root / "results.json", results)
        store(root / "manifest.json", manifest(root, PROTOCOL, files))
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("prepare", "run", "seal", "verify"):
        cmd = sub.add_parser(command)
        cmd.add_argument("root", type=Path)
        if command == "run":
            cmd.add_argument("model", choices=MODELS)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            spec = prepare(args.root)
            print(
                spec["forecasts"], "forecasts,", spec["distinct_menus"], "distinct menus per model"
            )
        elif args.command == "run":
            collect(args.root, args.model)
        else:
            for name, report in finalize(args.root, verify=args.command == "verify").items():
                print(
                    name, report["cost"]["calls"], "calls,", report["cost"]["decisions"], "choices"
                )
                for scope in ("all", "conflict"):
                    for target in TARGETS:
                        total = report[scope]["targets"][target].get("all")
                        if total:
                            print(
                                scope,
                                target,
                                total["credit"],
                                "/",
                                total["weight"],
                                "gap",
                                total["gap"],
                            )
    except (ValueError, TypeError, KeyError, IndexError, OSError, EOFError, zlib.error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
