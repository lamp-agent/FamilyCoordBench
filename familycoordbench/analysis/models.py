"""Rebuild the model results explorer from the sealed local studies."""

from __future__ import annotations

import argparse
import json
import zlib
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path

from ..experiments import (
    contacts,
    crossed,
    forecast,
    instructions,
    intentions,
    pipeline,
    recovery,
    repeat,
    voices,
)
from ..experiments.runtime import _gguf_spec, validate_study
from ..households.catalog import household
from ..records import check, create, digest, json_bytes, manifest, read_log
from . import (
    conflict,
    contact_positions,
    forecast_pairs,
    overlap,
    reader_effects,
    rotation,
)

PROTOCOL = "fcb-model-report/0.24.0-draft.1"
# Display related checkpoints together, independently of any observed result.
MODELS = (
    "qwen05",
    "qwen15",
    "qwen3b",
    "qwen2_05",
    "qwen3_06",
    "qwen3_17",
    "qwen3_4",
    "smol360",
    "smol17",
    "phi3mini",
)
SOURCES = {
    "instructions": instructions,
    "intentions": intentions,
    "pipeline": pipeline,
    "reader-effects": reader_effects,
    "recovery": recovery,
    "contacts": contacts,
    "forecast": forecast,
    "crossed": crossed,
    "conflict": conflict,
    "instruction-pilot": repeat,
}
MEASURED = ("instructions", "intentions", "recovery", "contacts", "forecast")
COUNTS = ("calls", "input_tokens", "output_tokens", "latency_us", "reused", "decisions")
LEDGER = (
    "service_days",
    "served",
    "service_clean",
    "nonservice_days",
    "nonservice_clean",
    "nonservice_complete",
    "wrong_notices",
    "excess_shares",
    "denied",
    "asks",
    "days_denied",
    "unresolved_calls",
    "denied_shares",
    "actions",
    "days_with_tasks",
    "service_denied",
    "service_excess_shares",
    "days_excess",
    "false_alarm",
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _take(mapping, keys):
    return {key: mapping[key] for key in keys}


def _files(name):
    if name in ("instructions", "intentions", "instruction-pilot"):
        pilot = name == "instruction-pilot"
        models = repeat.MODELS if pilot else MODELS
        base = ["binding.json" if pilot else "plan.json", "results.json"]
        logs = ("metadata.json", "responses.jsonl")
    elif name in ("contacts", "recovery", "forecast"):
        models = recovery.MODELS
        base = (
            ["plan.json", "controls.jsonl.gz", "results.json", "episodes.jsonl.gz"]
            if name == "recovery"
            else list(SOURCES[name].FILES)
        )
        logs = ("metadata.json", "decisions.jsonl")
    else:
        return SOURCES[name].FILES
    return base + [f"{model}/{file}" for model in models for file in logs]


def _load(root, name):
    """Read fixed filenames. Full trajectory verification is separate in verify_local."""
    folder = root / name
    raw = json_bytes(manifest(folder, SOURCES[name].PROTOCOL, _files(name)))
    check(folder / "manifest.json", raw)
    table = json.loads((folder / "results.json").read_bytes())
    check(folder / "results.json", json_bytes(table))
    return table, sha256(raw).hexdigest()


def _shared_design(plans):
    """The transfer studies reuse the full roster. The tool pair shares a smaller sample."""
    homes = {r["home"]: r["split"] for r in plans["pipeline"]["cohort"]}
    crossing = plans["crossed"]["cohort"]
    forecasts = plans["forecast"]["homes"]
    require(
        len(crossing) == len(forecasts) == len(homes)
        and {r["home"]: r["roster"] for r in crossing} == homes
        and set(forecasts) == homes.keys()
        and all(
            plans[name]["world"] == plans["pipeline"]["world"] for name in ("crossed", "forecast", "recovery")
        ),
        "different household roster or world protocol",
    )
    sample = plans["recovery"]["cohort"]
    require(
        sample == recovery.cohort()
        and plans["contacts"]["grid"]
        == [list(key) for key in product(sample, contacts.VALUES, contacts.ORDERS)],
        "contact selection and recovery must share a cohort",
    )


def _lineage(root, tables, hashes):
    """Separate valid archives can still come from different measurement runs."""
    plans = {}
    for name in hashes:
        if name == "instruction-pilot":
            continue
        path = root / name / "plan.json"
        plan = json.loads(path.read_bytes())
        check(path, json_bytes(plan))
        require(plan["protocol"] == SOURCES[name].PROTOCOL, "wrong protocol for " + name)
        plans[name] = plan

    # The reply study uses the shared voice archive even for a fresh measurement root.
    # Its contents are checked when rebuilding the reply examples below.
    source_plans = {name: digest(plans[name]) for name in ("instructions", "intentions")}
    source_plans["voices"] = digest(voices.plan())
    manifests = _take(hashes, ("instructions", "intentions"))
    manifests["voices"] = sha256((intentions.ARCHIVE / "manifest.json").read_bytes()).hexdigest()
    sources = {"manifests_sha256": manifests, "messages_sha256": intentions.MESSAGES_SHA256}
    for name in ("pipeline", "crossed"):
        require(plans[name]["source_plans"] == source_plans, "different reader plans for " + name)
        check(root / name / "sources.json", json_bytes(sources))

    effects = tables["reader-effects"]
    require(
        plans["crossed"]["pipeline"] == plans["reader-effects"]["pipeline"] == pipeline.PROTOCOL
        and digest(plans["pipeline"])
        == plans["reader-effects"]["pipeline_plan_sha256"]
        == reader_effects.PIPELINE_SHA256
        and plans["crossed"]["script_sha256"] == digest(pipeline.scripted())
        and effects["pipeline"] == {"manifest_sha256": hashes["pipeline"], "sources": sources},
        "paired analysis or crossing refers to a different pipeline",
    )
    _shared_design(plans)

    # The two readers share a runtime configuration. Tool studies use a larger context.
    for name in MEASURED:
        readers = name in ("instructions", "intentions")
        settings = SOURCES[name].SETTINGS if readers else SOURCES[name].CONFIG
        for alias in MODELS if readers else recovery.MODELS:
            path = root / name / alias / "metadata.json"
            metadata = json.loads(path.read_bytes())
            validate_study(metadata, alias, settings)
            check(path, json_bytes(metadata))
            if name == "intentions":
                check(root / "instructions" / alias / "metadata.json", json_bytes(metadata))

    if "instruction-pilot" in hashes:
        # The pilot stores trial and file bindings, not a digest of the subsequent run.
        # Recompute its comparison against the actual instruction rows in this report.
        pilot = tables["instruction-pilot"]
        require(set(pilot) == set(repeat.MODELS), "incomplete repeat")
        matched = repeat.process(root / "instruction-pilot", root / "instructions", verify=True)
        require(matched == pilot, "pilot differs from this instruction run")


def _tally(groups, label):
    out = Counter()
    for group in groups:
        for name, value in group.items():
            require(type(value) is int and value >= 0, "invalid count in " + label)
            out[name] += value
    return dict(out)


def _performance(report, cells):
    """Preserve language and order as repeats when grouping by simulated voice."""
    units = list(product(pipeline.SPLITS, pipeline.LANGS, pipeline.SOURCES, pipeline.ORDERS))
    seen = set()
    arms = pipeline.arms()
    folded = {source: {arm: Counter() for arm in arms} for source in pipeline.SOURCES}
    for row in cells:
        key = row["split"], row["language"], row["source"], row["order"]
        require(
            key in units and key not in seen and set(row["arms"]) == set(arms),
            "missing, duplicated or unexpected household cell",
        )
        seen.add(key)
        for arm, values in row["arms"].items():
            folded[row["source"]][arm].update(_take(values, LEDGER))
    require(len(seen) == len(units), "incomplete household grid")
    for arm in arms:
        total = _tally([folded[src][arm] for src in pipeline.SOURCES], arm)
        require(
            total == _take(report["groups"]["all"]["arms"][arm], LEDGER),
            "totals differ from household archive",
        )
        for src in pipeline.SOURCES:
            cell = folded[src][arm]
            require(
                (cell["service_days"], cell["nonservice_days"]) == (384, 96)
                and cell["service_clean"] <= cell["served"] <= 384
                and cell["nonservice_clean"] <= cell["nonservice_complete"] <= 96,
                "unexpected service denominator or outcome",
            )
    return {src: {arm: dict(counts) for arm, counts in rows.items()} for src, rows in folded.items()}


def _paired(primary, scores):
    rows = defaultdict(dict)
    for row in primary:
        model, mode = row["left"]["arm"].split("/")
        part = row["change"]
        other = {"tasks": "replies", "replies": "tasks"}[part]
        require(
            model in MODELS
            and mode == "both"
            and part not in rows[model]
            and row["primary"]
            and row["split"] == "all"
            and row["homes"] == 96
            and row["pairs"] == 384,
            "unexpected component comparison",
        )
        for side, suffix in (("left", "both"), ("right", other)):
            name = f"{model}/{suffix}"
            require(
                row[side] == {"arm": name, "source": "script", "order": "both"}
                and scores["script"][name]["served"] == row[side + "_served"],
                "paired endpoint differs from scripted handoffs",
            )
        require(
            row["higher"] + row["lower"] + row["same"] == row["homes"]
            and abs(row["effect_pp"] - 100 * (row["left_served"] - row["right_served"]) / row["pairs"])
            < 0.000001,
            "inconsistent paired difference",
        )
        rows[model][part] = _take(
            row,
            (
                "left_served",
                "right_served",
                "effect_pp",
                "ci95_pp",
                "higher",
                "same",
                "lower",
                "discordant_pairs",
            ),
        )
    require(len(primary) == 2 * len(MODELS), "missing component comparison")
    return dict(rows)


def _costs(costs):
    by_study, by_model = {}, {}
    for name, rows in costs.items():
        expect = MODELS if name in MEASURED[:2] else recovery.MODELS
        require(set(rows) == set(expect), "incomplete checkpoint costs for " + name)
        valid = {}
        for model, record in rows.items():
            row = dict(record)
            row.setdefault("reused", 0)
            row.setdefault("decisions", row["calls"])
            require(
                row["calls"] > 0
                and row["input_tokens"] >= row["calls"]
                and row["output_tokens"] == 0
                and row.get("invalid", 0) == 0
                and row["decisions"] == row["calls"] + row["reused"],
                "invalid scoring cost",
            )
            valid[model] = _take(row, COUNTS)
            by_model.setdefault(model, {})[name] = valid[model]
        by_study[name] = _tally(valid.values(), name)
    require(set(by_study) == set(MEASURED), "incomplete cost report")
    return {"total": _tally(by_study.values(), "all studies"), "studies": by_study, "models": by_model}


def _ordering(scores):
    """Compare signed differences in counts, treating ties separately in each bank."""
    results = {}
    for voice in pipeline.SOURCES:
        if voice == "script":
            continue
        groups = {k: [] for k in ("reversed", "preserved", "tied_before", "tied_after", "tied_both")}
        for a, b in combinations(MODELS, 2):
            first, second = (
                scores[source][a + "/both"]["served"] - scores[source][b + "/both"]["served"]
                for source in ("script", voice)
            )
            if not first or not second:
                kind = "tied_both" if first == second else "tied_after" if first else "tied_before"
            else:
                kind = "reversed" if first * second < 0 else "preserved"
            groups[kind].append([a, b, first, second])
        results[voice] = groups
    return results


def _sensitivity(rows, scores):
    """Retain the existing secondary contrasts for two model readers together."""
    selected = defaultdict(lambda: defaultdict(dict))
    count = 0
    for row in rows:
        count += 1
        key = row["change"]
        arm = row["left"]["arm"]
        if key not in ("order", "source") or row["split"] != "all" or not arm.endswith("/both"):
            continue
        model = arm.removesuffix("/both")
        voice = row["left"]["source"]
        target = selected[model][voice]
        require(
            not row["primary"]
            and row["homes"] == 96
            and row["right"]["arm"] == arm
            and model in MODELS
            and voice in pipeline.SOURCES
            and key not in target,
            "unknown or repeated sensitivity check",
        )
        before, after = row["right_served"], row["left_served"]
        baseline = scores[voice][arm]["served"]
        if key == "order":
            require(
                row["pairs"] == 192
                and row["left"]["order"] == "rotate"
                and row["right"]["order"] == "original"
                and row["right"]["source"] == voice
                and before + after == baseline,
                "incorrect order comparison",
            )
        else:
            require(
                voice != "script"
                and row["pairs"] == 384
                and row["left"]["order"] == "both"
                and row["right"]["order"] == "both"
                and row["right"]["source"] == "script"
                and before == scores["script"][arm]["served"]
                and after == baseline,
                "incorrect voice comparison",
            )
        require(
            abs(row["effect_pp"] - 100 * (after - before) / row["pairs"]) < 0.000001,
            "inconsistent sensitivity estimate",
        )
        target[key] = _take(
            row, ("pairs", "left_served", "right_served", "discordant_pairs", "effect_pp", "ci95_pp")
        )
    require(
        count == 919
        and all(
            set(selected[m][v]) == ({"order"} if v == "script" else {"order", "source"})
            for m, v in product(MODELS, pipeline.SOURCES)
        ),
        "incomplete sensitivity grid",
    )
    return {m: dict(by_voice) for m, by_voice in selected.items()}


def _instructions(table):
    result = {}
    for model in MODELS:
        groups = table[model]["groups"]
        require(
            set(groups) == {"zh-dev", "zh-transfer", "en-dev", "en-transfer"},
            "missing instruction group",
        )
        slices = {"all": _tally(groups.values(), "all instructions")}
        for lang in pipeline.LANGS:
            slices[lang] = _tally([v for k, v in groups.items() if k.startswith(lang + "-")], lang)
        for name, row in slices.items():
            n = 50 if name == "all" else 25
            require(
                row["templates"] == n
                and row["questions"] == 3 * n
                and all(row["masked_" + k] == n for k in instructions.ARMS)
                and row["all_nine"] <= row["both_orders_all_three"] <= n,
                "unbalanced or incomplete instruction controls",
            )
        result[model] = slices
    return result


def _replies(table):
    result = {}
    for model in MODELS:
        row = table[model]
        require(
            (row["unique"]["all"]["pairs"], row["conflicting_targets"], row["max_target_matches"])
            == (136, 1, 143),
            "unexpected reply labels",
        )
        sets = {}
        for key, group in {"all": row["all"], **row["by_source"]}.items():
            totals = _take(group, ("cells", "both_orders_match"))
            require(totals["cells"] == (144 if key == "all" else 48), "wrong reply count")
            for order in pipeline.ORDERS:
                cases = group[order]
                confirmed = sum(cases["matrix"]["yes"].values())
                totals[order] = dict(
                    _take(cases, ("matches", "false_confirmation", "missed_confirmation", "unclear")),
                    yes=confirmed,
                    other=totals["cells"] - confirmed,
                )
            sets[key] = totals
        result[model] = {"slots": sets, "unique": row["unique"]}
    return result


def _book_example(trials, choices):
    """A fixed, balanced triple. Keep the original requested quantity visible."""
    result = {lang: [] for lang in pipeline.LANGS}
    by_key = {tuple(trial["key"]): (trial, rec) for trial, rec in zip(trials, choices, strict=True)}
    for lang, index in product(pipeline.LANGS, range(3)):
        selection = {}
        for arm in instructions.ARMS:
            trial, rec = by_key[lang, "books", arm, index]
            letter = rec["choice"]
            lines = trial["prompt"][1].splitlines()
            options = [v.split(". ", 1)[1] for v in lines[2:]]
            pick = instructions.LABELS.index(letter)
            if arm == "original":
                item = {
                    "task": lines[0],
                    "detail": lines[1],
                    "expected": options[trial["order"].index(index)],
                }
                result[lang].append(item)
            selection[arm] = {
                "letter": letter,
                "option": options[pick],
                "correct": trial["order"][pick] == index,
            }
        result[lang][-1]["selection"] = selection
    return result


def _examples(root):
    """One public task and two scripted responses per language, chosen by the design."""
    results = {}
    trials = list(instructions.items())
    spec, cells, prompts = intentions._validated(root / "intentions")
    for model in MODELS:
        _, task_rows = instructions._prefix(root / "instructions" / model, model, trials)
        decoded, _ = intentions._complete(root / "intentions", model, spec, prompts)
        replies = {}
        for lang in pipeline.LANGS:
            replies[lang] = [
                {
                    "text": text,
                    "expected": intentions.TARGETS[intent],
                    "guesses": {o: decoded[lang, text, o] for o in pipeline.ORDERS},
                }
                for source, code, voice, intent, text in cells
                if source == "script" and voice == "precise" and lang == code and intent in ("yes", "check")
            ]
            require(len(replies[lang]) == 2, "missing consent examples")
        results[model] = {"books": _book_example(trials, task_rows), "replies": replies}
    return results


def _contact_letters(log, cost):
    """Count each scored menu once. A second question has only three people left."""
    menus = {"ABCD": Counter(), "ABC": Counter()}
    seen = set()
    for line in log.splitlines():
        entry = json.loads(line)
        menu, choice = entry["labels"], entry["record"]["choice"]
        key = (menu, entry["record"]["prompt_sha256"])
        require(menu in menus and choice in tuple(menu) and key not in seen, "invalid contact menu")
        seen.add(key)
        menus[menu][choice] += 1
    require(len(seen) == cost["calls"] and cost["decisions"] == 2560, "contact budget differs")
    require(sum(menus["ABCD"].values()) == 80 and sum(menus["ABC"].values()) == 160,
            "unexpected number of contact menus")
    return {key: {option: counts[option] for option in key} for key, counts in menus.items()}


def _tools(root, tables):
    section = {"recovery": {}, "contacts": {}, "forecast": {}}
    for policy in (*recovery.MODELS, *recovery.CONTROLS):
        row = tables["recovery"][policy]
        orders = row["orders"]
        require(
            set(orders) == set(pipeline.ORDERS)
            and all(
                t["episodes"] == 40
                and 0 <= t["both_clean"] <= 20
                and 0 <= t["first_query"] <= t["episodes"]
                and t["first_query"] % 2 == 0
                for t in orders.values()
            ),
            "unexpected recovery grid",
        )
        section["recovery"][policy] = {
            "orders": orders,
            "all_four": row["clean_both_faults_both_orders"],
        }
    for policy in (*recovery.MODELS, *contacts.CONTROLS):
        row = tables["contacts"]["policies"][policy]["all"]
        require(
            row["cards"] == 80
            and row["calendars"] == 1280
            and row["ceiling"] - row["points"] == row["regret"] >= 0,
            "unexpected contact denominator or regret",
        )
        section["contacts"][policy] = row
    section["comparisons"] = tables["contacts"]["comparisons"]
    section["contact_positions"] = contact_positions.compare(
        read_log(root / "contacts" / "episodes.jsonl.gz"), tables["contacts"]["policies"]
    )
    section["contact_letters"] = {
        m: _contact_letters(
            (root / "contacts" / m / "decisions.jsonl").read_bytes(),
            tables["contacts"]["policies"][m]["cost"],
        )
        for m in recovery.MODELS
    }
    for model in recovery.MODELS:
        scopes = {}
        for scope, n in (("all", 360), ("conflict", 36)):
            item = tables["forecast"][model][scope]
            targets = {goal: item["targets"][goal]["all"] for goal in forecast.TARGETS}
            require(
                item["forecasts"] == n
                and item["pairs"]["target"]["pairs"] == n * 4
                and all(
                    t["choices"] == n * 4
                    and t["weight"] == n * 40
                    and t["ceiling"] - t["credit"] == t["gap"] >= 0
                    for t in targets.values()
                ),
                "inconsistent forecast denominator or expected gain",
            )
            scopes[scope] = {"forecasts": n, "targets": targets, "objectives": item["pairs"]["target"]}
        section["forecast"][model] = scopes
    section["forecast_pairs"] = forecast_pairs.analyze(root / "forecast", section["forecast"])
    return section


def _conflict(root, table, hashes):
    """Recount the planned contrasts. The conflict replay checks the underlying transactions."""
    folder = root / "conflict"
    spec = json.loads((folder / "plan.json").read_bytes())
    require(
        table["intentions_manifest_sha256"] == hashes["intentions"]
        and spec["reply_plan_sha256"] == digest(intentions.plan())
        and spec["world"] == pipeline.WORLD,
        "calendar study uses a different reader or world",
    )
    rows = list(read_log(folder / "paths.jsonl.gz"))
    recomputed = conflict.summarize(rows, spec, hashes["intentions"])
    require(json_bytes(table) == json_bytes(recomputed), "calendar summary changed")
    # Household 1000 is fixed by the public protocol examples, independently of which
    # labels the models choose. Show the same four continuations in both languages.
    sample = {r["language"]: r for r in rows if r["home"] == 1000}
    require(set(sample) == set(pipeline.LANGS), "missing calendar examples")
    for lang, row in sample.items():
        row["names"] = {
            p["id"]: p["name" if lang == "zh" else "name_en"] for p in household(row["home"])["members"]
        }
    return {**table, "sample": sample}


def build(root, *, pilot=True):
    """Summarize the exact archive, keeping controls and model calls in separate fields."""
    require(set(MODELS) == set(instructions.GGUF) and len(MODELS) == 10, "unexpected model roster")
    root = Path(root)
    tables, hashes = {}, {}
    for name in SOURCES:
        if not pilot and name == "instruction-pilot":
            continue
        tables[name], hashes[name] = _load(root, name)
    _lineage(root, tables, hashes)
    instructions_by_text = rotation.recount(root / "instructions")
    for model, slices in _instructions(tables["instructions"]).items():
        for language, counts in slices.items():
            paired = instructions_by_text[model][language]
            require(_take(paired, counts) == counts, "paired option counts differ")
    scores = _performance(tables["pipeline"], read_log(root / "pipeline" / "cells.jsonl.gz"))
    primary = _paired(tables["reader-effects"]["primary"], scores)
    matched = overlap.recount(read_log(root / "pipeline" / "episodes.jsonl.gz"), scores, primary)
    models = {key: _gguf_spec(key, None) for key in MODELS}
    crossed_rows = {}
    for arm in ["rules", *(f"{key}/both" for key in MODELS)]:
        row = tables["crossed"]["arms"][arm]["all"]
        require(
            row["homes"] == 120
            and row["cells"]["dev"]["days"] == 4320
            and row["cells"]["transfer"]["days"] == 2880,
            "unexpected crossing",
        )
        crossed_rows[arm] = row
    costs = {}
    for study in MEASURED:
        data = tables[study]
        if study == "contacts":
            data = data["policies"]
        costs[study] = {m: row["cost"] for m, row in data.items() if "cost" in row}
    require(
        tables["pipeline"]["episodes"] == 46080 and tables["crossed"]["episodes"] == 79200,
        "incomplete episode count",
    )
    return {
        "protocol": PROTOCOL,
        "manifest_sha256": hashes,
        "models": models,
        "order": list(MODELS),
        "tool_models": list(recovery.MODELS),
        "voices": list(pipeline.SOURCES),
        "instructions": instructions_by_text,
        "replies": _replies(tables["intentions"]),
        "handoffs": scores,
        "primary": primary,
        "overlap": matched,
        "sensitivity": _sensitivity(read_log(root / "reader-effects" / "supplement.jsonl.gz"), scores),
        "ordering": _ordering(scores),
        "replays": {k: _take(tables[k], ("episodes", "audited_paths")) for k in ("pipeline", "crossed")},
        "crossed": crossed_rows,
        "conflict": _conflict(root, tables["conflict"], hashes),
        "tools": _tools(root, tables),
        "costs": _costs(costs),
        "pilot": tables.get("instruction-pilot"),
        "examples": _examples(root),
    }


def process(root, *, verify, pilot=True, standalone=None):
    from .model_page import render

    root = Path(root)
    output = root / "model-report.json" if standalone is None else None
    page = root / "model-results.html" if standalone is None else Path(standalone)
    if not verify and (page.exists() or (output is not None and output.exists())):
        raise FileExistsError("choose a fresh report destination")
    data = build(root, pilot=pilot)
    html = render(data, standalone=standalone is not None).encode("utf-8")
    handle = check if verify else create
    if output is not None:
        handle(output, json_bytes(data))
    handle(page, html)
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify"))
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--standalone",
        type=Path,
        metavar="PAGE",
        help="build or check only this self-contained HTML file, including the downloadable report",
    )
    parser.add_argument(
        "--no-pilot",
        action="store_true",
        help="for a new extended measurement without the original pilot logs",
    )
    args = parser.parse_args(argv)
    try:
        data = process(
            args.root,
            verify=args.command == "verify",
            pilot=not args.no_pilot,
            standalone=args.standalone,
        )
    except (
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        IndexError,
        TypeError,
        EOFError,
        zlib.error,
    ) as exc:
        parser.error(str(exc))
    print(len(data["models"]), "models,", data["costs"]["total"]["calls"], "scored prompts")


if __name__ == "__main__":
    main()
