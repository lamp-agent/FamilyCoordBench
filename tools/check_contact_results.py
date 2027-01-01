"""Check the four model logs for a frozen contact study.

Re-decode the three candidate scores and recount every household and split.
Use the published menu utilities and aggregate logged token counts and latency.
Bootstrap intervals are outside this check.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import re
import zlib
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
from itertools import groupby
from pathlib import Path

# Each pinned plan includes the hash of its entire ordered menu list.
PLAN = "45da0f95aad6f205e75a746839a3159a68bd6e98570be10c1826010d9cec6afb"
BOUNDARY_PLAN = "ff0683dc190d16505100aaea3c258a6ad6f08678372697e8210be13f8c1cb672"
FEES_PLAN = "f4c1a05bbba67867211bd3c54ef43d95aad87c20539ddd225fcc8e646684615e"
WEIGHTS = {
    "smol360": "48ab3034d0dd401fbc721eb1df3217902fee7dab9078992d66431f09b7750201",
    "qwen05": "74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db",
    "qwen15": "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
    "qwen3b": "626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d",
}
LABELS = "ABC"
LOG_FIELDS = {"run_sha256", "labels", "prompt", "record"}
RECORD_FIELDS = {
    "mode",
    "choice",
    "raw",
    "finish_reason",
    "label_ids",
    "logits",
    "input_tokens",
    "output_tokens",
    "max_tokens",
    "latency_ms",
    "prompt_sha256",
    "rendered_sha256",
    "tokens_sha256",
}
SUMMARY = (
    "homes",
    "perfect_homes",
    "correct",
    "stable",
    "switch_both_correct",
    "stay_both_correct",
    "timing_correct",
    "points",
    "regret",
)
BOUNDARY_SUMMARY = (
    "homes",
    "perfect_homes",
    "tables",
    "tables_correct",
    "four_correct",
    "correct",
    "stable",
    "gap_stay_correct",
    "minute_switch_correct",
    "minute_stay_correct",
    "answer_switch_correct",
    "answer_stay_correct",
    "points",
    "regret",
)
FEE_TIMES = ("original", "end", "start", "both", "shifted")
FEE_COLUMNS = ("base", "change", "same")
FEE_RATES = tuple(
    f"{axis}_{effect}"
    for axis in ("fee", "start", "end", "move")
    for effect in ("stay", "switch")
)
FEES_SUMMARY = (
    "homes",
    "perfect_homes",
    "sources",
    "perfect_sources",
    "tables",
    "tables_correct",
    *(f"{time}_triples_correct" for time in FEE_TIMES),
    "fees_correct",
    *(f"{key}_correct" for key in FEE_RATES),
    "stable",
    "correct",
    "points",
    "regret",
)


class Mismatch(ValueError):
    """Only fixed messages may reach the terminal."""


def require(ok, reason):
    if not ok:
        raise Mismatch(reason)


def encode(data):
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(data):
    return sha256(encode(data)).hexdigest()


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result


def parse(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def prompt_hashes(menu):
    system, user = menu["prompt"]
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    rendered = (
        f"<|im_start|>system\n{system}<|im_end|>\n"
        f"<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n"
    )
    return digest(messages), sha256(rendered.encode()).hexdigest()


def decode(row, binding, menu, hashes, ids):
    require(
        row.keys() == LOG_FIELDS
        and row["record"].keys() == RECORD_FIELDS
        and row["run_sha256"] == binding
        and row["labels"] == LABELS
        and row["prompt"] == menu["id"],
        "wrong model, menu or decision order",
    )
    record = row["record"]
    require(
        (record["prompt_sha256"], record["rendered_sha256"]) == hashes
        and re.fullmatch("[0-9a-f]{64}", record["tokens_sha256"]),
        "wrong messages, chat template or token digest",
    )
    logits = record["logits"]
    require(
        record["mode"] == "logits"
        and record["finish_reason"] == "scored"
        and encode(record["label_ids"]) == ids
        and set(logits) == set(LABELS)
        and all(type(n) in (int, float) and math.isfinite(n) for n in logits.values()),
        "invalid candidate scores",
    )
    letter = max(LABELS, key=logits.__getitem__)
    require(letter == record["choice"] == record["raw"], "letter disagrees with scores")
    n, ms = record["input_tokens"], record["latency_ms"]
    require(
        type(n) is int
        and 0 < n < 1024
        and encode([record["max_tokens"], record["output_tokens"]]) == b"[0,0]"
        and type(ms) in (int, float)
        and 0 <= ms < math.inf
        and round(ms, 3) == ms,
        "invalid token counts or latency",
    )
    return letter, n, round(1000 * ms)


def decisions(folder, model, plan, menus, hashes):
    meta = parse((folder / "metadata.json").read_bytes())
    settings = {
        "model": model,
        "sha256": WEIGHTS[model],
        "backend": "gguf",
        "template": "chatml",
        "runtime": "llama-cpp-python",
        "version": "0.3.19",
        "device": "cpu",
        "add_bos": False,
        "n_batch": 512,
        **plan["settings"],
    }
    require(
        encode({k: meta.get(k) for k in settings}) == encode(settings),
        "wrong checkpoint or settings",
    )
    binding = digest([plan, meta])
    first = 49 if model == "smol360" else 32
    ids = encode(dict(zip(LABELS, range(first, first + 3), strict=True)))
    choices, cost = [], Counter(output_tokens=0)
    with (folder / "decisions.jsonl").open("rb") as log:
        for menu, pair in zip(menus, hashes, strict=True):
            raw = log.readline(8193)
            require(
                0 < len(raw) <= 8192 and raw.endswith(b"\n"),
                "missing or malformed decision",
            )
            letter, n, us = decode(parse(raw), binding, menu, pair, ids)
            choices.append(letter)
            cost.update(calls=1, decisions=1, input_tokens=n, latency_us=us)
        require(not log.read(1), "extra decision")
    return choices, cost


def household(rows):
    """Group the same observations three ways, by order, first reply or clock."""
    people, paired, timed = defaultdict(list), defaultdict(list), defaultdict(dict)
    by_order = Counter()
    stats = Counter(homes=1, letter_A=0, letter_B=0, letter_C=0)
    for menu, letter in rows:
        panel, value, reply = menu["panel"], menu["value"], menu["reply"]
        timing, order = menu["timing"], menu["order"]
        utility, candidates = menu["utilities"], menu["people"]
        top = max(utility, key=utility.get)
        person, target = candidates[letter], candidates[top]
        good = int(person == target)
        # Each of two equally likely second answers covers four calendars.
        earned, best = 4 * utility[letter], 4 * utility[top]
        stats.update(decisions=1, correct=good, calendars=8)
        stats.update(points=earned, ceiling=best, regret=best - earned)
        by_order[order] += good
        stats[f"letter_{letter}"] += 1
        people[panel, value, reply, timing].append((person, good))
        timed[panel, value, reply, order][timing] = person, good
        if timing == "base":
            paired[panel, value, order].append((person, target, good))
            stats[f"{reply}_correct"] += good
            stats.update(basic_decisions=1, basic_correct=good)
            stats.update(basic_points=earned, basic_calendars=8)

    for order, count in by_order.items():
        stats[f"{order}_correct"] = count
        stats[f"{order}_perfect_homes"] = int(count == 10)
    for condition, variants in people.items():
        require(len(variants) == 6, "missing permutation")
        same = len({who for who, _ in variants}) == 1
        perfect = all(good for _, good in variants)
        stats.update(conditions=1, stable=int(same), all_orders_correct=int(perfect))
        stats["basic_all_orders_correct"] += int(perfect and condition[-1] == "base")
    for left, right in paired.values():
        kind = "stay" if left[1] == right[1] else "switch"
        stats[f"{kind}_pairs"] += 1
        stats[f"{kind}_both_correct"] += left[2] * right[2]
        stats[f"{kind}_changed"] += int(left[0] != right[0])
    for triple in timed.values():
        if len(triple) == 1:
            continue
        base, moved, kept = (triple[k] for k in ("base", "change", "same"))
        stats.update(timing_triples=1, timing_correct=base[1] * moved[1] * kept[1])
        stats["change_changed"] += int(base[0] != moved[0])
        stats["same_changed"] += int(base[0] != kept[0])
    require(
        stats["decisions"] == 60
        and stats["switch_pairs"] == stats["stay_pairs"] == 12
        and stats["timing_triples"] == 6,
        "incomplete household",
    )
    stats.update(
        perfect_homes=int(stats["correct"] == 60),
        basic_perfect_homes=int(stats["basic_correct"] == 48),
        timing_perfect_homes=int(stats["timing_correct"] == 6),
    )
    return stats


def recount(menus, choices):
    homes = []
    totals = {name: Counter() for name in ("all", "dev", "transfer")}
    rows = zip(menus, choices, strict=True)
    for (home, split), group in groupby(
        rows, key=lambda x: (x[0]["home"], x[0]["split"])
    ):
        counts = household(group)
        totals[split].update(counts)
        totals["all"].update(counts)
        homes.append(dict(home=home, split=split, **counts))
    require(
        len({r["home"] for r in homes}) == 34
        and totals["dev"]["homes"] == totals["transfer"]["homes"] == 17,
        "incomplete splits",
    )
    return homes, totals


def compare_pair(stats, factor, left, right):
    """Each endpoint is the chosen person and the optimal person."""
    kind = "stay" if left[1] == right[1] else "switch"
    key = f"{factor}_{kind}"
    stats[key + "_pairs"] += 1
    stats[key + "_changed"] += int(left[0] != right[0])
    stats[key + "_correct"] += int(left[0] == left[1] and right[0] == right[1])


def boundary_household(rows):
    """Index by display order, then count the seven paired comparisons per table."""
    tables, cases = defaultdict(dict), defaultdict(list)
    stats = Counter(homes=1)
    for menu, letter in rows:
        case = menu["phase"], menu["reply"]
        scores, names = menu["utilities"], menu["people"]
        top = max(scores, key=scores.get)
        pair = names[letter], names[top]
        tables[menu["order"]][case] = pair
        cases[case].append(pair)
        good = int(letter == top)
        # The frozen archive marks questions already present in the earlier study.
        category = "repeated" if menu["in_source"] else "additional"
        stats[category + "_decisions"] += 1
        stats[category + "_correct"] += good
        stats["letter_" + letter] += 1
        stats.update(decisions=1, correct=good, calendars=8)
        stats.update(points=4 * scores[letter], ceiling=4 * scores[top])
    for values in cases.values():
        require(len(values) == 6, "incomplete display orders")
        stats["stable"] += int(len({who for who, _ in values}) == 1)
        stats["all_orders_correct"] += int(all(who == best for who, best in values))
    previous = {"touch": ("gap", "gap"), "overlap": ("touch", "minute")}
    for table in tables.values():
        require(len(table) == 6, "incomplete boundary table")
        missed = set()
        for (phase, reply), pair in table.items():
            if pair[0] != pair[1]:
                missed.add(phase)
            if reply == "one_slot":
                compare_pair(stats, "answer", pair, table[phase, "unavailable"])
            if phase in previous:
                prior, factor = previous[phase]
                compare_pair(stats, factor, pair, table[prior, reply])
        stats["tables_correct"] += int(not missed)
        stats["four_correct"] += int(missed <= {"gap"})
    require(len(tables) == len(cases) == 6, "incomplete boundary household")
    stats.update(tables=len(tables), conditions=len(cases))
    stats["perfect_homes"] = int(stats["correct"] == stats["decisions"])
    stats["regret"] = stats["ceiling"] - stats["points"]
    return stats


def boundary_recount(menus, choices):
    """Recover payoff groups and subpopulations from the pinned menus alone."""
    # Bind predictions to questions before grouping. This study orders by prompt hash.
    grouped, payoffs = defaultdict(list), defaultdict(set)
    for menu, letter in zip(menus, choices, strict=True):
        home = menu["home"]
        grouped[home, menu["split"]].append((menu, letter))
        for k in LABELS:
            payoffs[home].add(
                (menu["phase"], menu["reply"], menu["owns"][k], menu["utilities"][k])
            )
    development = {frozenset(payoffs[h]) for h, split in grouped if split == "dev"}
    sizes = {
        "all": 32,
        "dev": 15,
        "transfer": 17,
        "no_repeated_prompt": 15,
        "transfer_distinct": 11,
    }
    totals = {name: Counter() for name in sizes}
    homes = []
    for (home, split), rows in sorted(grouped.items()):
        stats = boundary_household(rows)
        homes.append(dict(home=home, split=split, **stats))
        totals["all"].update(stats)
        totals[split].update(stats)
        if not any(m["in_source"] for m, _ in rows):
            totals["no_repeated_prompt"].update(stats)
        if split == "transfer" and frozenset(payoffs[home]) not in development:
            totals["transfer_distinct"].update(stats)
    # Households omit unused letters and unseen prompt categories. Aggregates
    # include explicit zeros for every field, even in the smaller subgroups.
    columns = set(totals["all"]) | {f"letter_{k}" for k in LABELS}
    for name, total in totals.items():
        require(total["homes"] == sizes[name], "wrong boundary subgroup")
        for field in columns:
            total.setdefault(field, 0)
    return homes, totals


def fee_household(rows):
    """Reconstruct five schedules at three prices for each source and order."""
    tables, variants = defaultdict(dict), defaultdict(set)
    failed = set()
    stats = Counter(homes=1, letter_A=0, letter_B=0, letter_C=0)
    for menu, letter in rows:
        source, timing, phase = menu["source_id"], menu["timing"], menu["phase"]
        values, names = menu["utilities"], menu["people"]
        best = max(values, key=values.get)
        points, ceiling = 4 * values[letter], 4 * values[best]
        person, target = names[letter], names[best]
        if person != target:
            failed.add((source, timing, phase))
        variants[source, timing, phase].add(person)
        table = tables[source, menu["order"]]
        require((timing, phase) not in table, "duplicate fee observation")
        table[timing, phase] = person, target
        stats[f"{timing}_{phase}_correct"] += int(person == target)
        stats[f"letter_{letter}"] += 1
        stats.update(decisions=1, correct=int(person == target), calendars=8)
        stats.update(points=points, ceiling=ceiling, regret=ceiling - points)

    sources = {source for source, _ in tables}
    require(len(tables) == 6 * len(sources), "missing fee display order")
    for table in tables.values():
        require(len(table) == 15, "incomplete fee table")
        misses = {k for k, (person, target) in table.items() if person != target}
        stats["tables_correct"] += int(not misses)
        # These three counts describe optimal decisions independently of the model.
        stats["joint_change"] += int(
            all(
                table["original", p][1] == table["end", p][1] == table["start", p][1]
                for p in FEE_COLUMNS
            )
        )
        for timing, key in (("both", "both_flat"), ("shifted", "moved_flat")):
            stats[key] += int(len({table[timing, p][1] for p in FEE_COLUMNS}) == 1)
        for timing in FEE_TIMES:
            wrong = {phase for t, phase in misses if t == timing}
            stats[timing + "_triples_correct"] += int(not wrong)
            stats.update(
                triples=1,
                triples_correct=int(not wrong),
                fees_correct=int(wrong <= {"base"}),
            )
            stats["price_choices_differ"] += int(
                table[timing, "change"][0] != table[timing, "same"][0]
            )
            for charge in ("change", "same"):
                compare_pair(stats, "fee", table[timing, "base"], table[timing, charge])
        # The four corners give two contrasts per endpoint. Translation
        # preserves duration and is compared only with the original schedule.
        for phase in FEE_COLUMNS:
            original, end, start, both, moved = (table[t, phase] for t in FEE_TIMES)
            compare_pair(stats, "start", original, start)
            compare_pair(stats, "start", end, both)
            compare_pair(stats, "end", original, end)
            compare_pair(stats, "end", start, both)
            compare_pair(stats, "move", original, moved)
    require(
        all(stats[key + "_pairs"] > 0 for key in FEE_RATES)
        and sum(stats[key + "_pairs"] for key in FEE_RATES) == 25 * len(tables),
        "incomplete fee comparisons",
    )
    stats.update(
        tables=len(tables),
        sources=len(sources),
        perfect_sources=len(sources - {key[0] for key in failed}),
        conditions=len(variants),
        stable=sum(len(people) == 1 for people in variants.values()),
        all_orders_correct=len(variants) - len(failed),
        perfect_homes=int(not failed),
    )
    return stats


def fee_recount(menus, choices):
    grouped = defaultdict(list)
    for menu, choice in zip(menus, choices, strict=True):
        grouped[menu["home"], menu["split"]].append((menu, choice))
    homes = []
    totals = {name: Counter() for name in ("all", "dev", "transfer")}
    for (home, split), rows in sorted(grouped.items()):
        stats = fee_household(rows)
        homes.append(dict(home=home, split=split, **stats))
        totals[split].update(stats)
        totals["all"].update(stats)
    require(
        totals["dev"]["homes"] == 7
        and totals["transfer"]["homes"] == 5
        and totals["all"]["sources"] == 20
        and totals["all"]["tables"] == 120,
        "incomplete fee households",
    )
    return homes, totals


def mean_rate(values):
    """Keep each rounded input rate, rounding the average only once."""
    ratios = [Fraction(value) for value in values]
    return float(sum(ratios) / len(ratios))


def fee_means(homes):
    """Average eight rates within each home, then weight each home equally."""
    measures = {
        "complete": ("tables_correct", "tables"),
        "both_prices": ("fees_correct", "triples"),
        "points": ("points", "calendars"),
    }
    result = {}
    for split in ("all", "dev", "transfer"):
        selected = [h for h in homes if split == "all" or h["split"] == split]
        result[split] = {
            name: mean_rate(h[num] / h[den] for h in selected)
            for name, (num, den) in measures.items()
        }
        result[split]["balanced"] = mean_rate(
            mean_rate(h[k + "_correct"] / h[k + "_pairs"] for k in FEE_RATES)
            for h in selected
        )
    return result


def compare_policy(model, actual, expected):
    require(actual.keys() == expected.keys(), f"{model} report fields mismatch")
    for key, value in expected.items():
        require(encode(actual[key]) == encode(value), f"{model} {key} mismatch")


def verified_study(root):
    root = Path(root)
    plan = parse((root / "plan.json").read_bytes())
    pin = digest(plan)
    studies = {
        PLAN: (recount, SUMMARY),
        BOUNDARY_PLAN: (boundary_recount, BOUNDARY_SUMMARY),
        FEES_PLAN: (fee_recount, FEES_SUMMARY),
    }
    require(pin in studies, "unexpected study plan")
    count, summary = studies[pin]
    with gzip.open(root / "menus.jsonl.gz", "rb") as handle:
        menus = [parse(handle.readline(16384)) for _ in range(plan["menus"])]
        require(
            not handle.read(1) and digest(menus) == plan["menus_sha256"],
            "changed menus",
        )
    hashes = [prompt_hashes(m) for m in menus]
    result = parse((root / "results.json").read_bytes())
    policies = result["policies"]
    require(
        result["protocol"] == plan["protocol"]
        and result["plan_sha256"] == pin
        and policies.keys() == WEIGHTS.keys(),
        "wrong study or model list",
    )
    report, decisions_by_id = {}, {}
    for model in WEIGHTS:
        choices, cost = decisions(root / model, model, plan, menus, hashes)
        homes, totals = count(menus, choices)
        expected = {"cost": cost, "households": homes, "totals": totals}
        if pin == FEES_PLAN:
            expected["per_home"] = fee_means(homes)
        compare_policy(model, policies[model], expected)
        report[model] = {k: totals["all"][k] for k in summary}
        if pin == FEES_PLAN:
            report[model]["per_home"] = expected["per_home"]
        decisions_by_id[model] = {
            m["id"]: k for m, k in zip(menus, choices, strict=True)
        }
    return pin, {m["id"]: m for m in menus}, decisions_by_id, report


def verify(root, source=None):
    """Optionally compare repeated prompts across two independently verified runs."""
    pin, menus, choices, report = verified_study(root)
    if source is None:
        return report
    require(pin != PLAN, "select a derived study for comparison")
    original, baseline, previous, _ = verified_study(source)
    require(original == PLAN, "expected the original second-contact study")
    shared = menus.keys() & baseline.keys()
    if pin == FEES_PLAN:
        expected = {
            k
            for k, row in menus.items()
            if row["phase"] == "base" and row["timing"] == "original"
        }
    else:
        expected = {k for k, row in menus.items() if row["in_source"]}
    require(shared == expected, "wrong set of repeated questions")
    fields = (
        "prompt",
        "people",
        "order",
        "home",
        "first",
        "reply",
        "split",
        "utilities",
    )
    for key in shared:
        require(
            all(menus[key][k] == baseline[key][k] for k in fields),
            "changed shared question or candidates",
        )
    for model in WEIGHTS:
        same = sum(choices[model][k] == previous[model][k] for k in shared)
        report[model]["source_overlap"] = {
            "prompts": len(shared),
            "same_choice": same,
            "different_choice": len(shared) - same,
        }
    return report


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("study", type=Path)
    cli.add_argument(
        "--source",
        type=Path,
        help="verify the original study and compare repeated choices",
    )
    args = cli.parse_args(argv)
    try:
        print(json.dumps(verify(args.study, args.source), sort_keys=True))
    except Mismatch as exc:
        cli.error(str(exc))
    except (
        OSError,
        EOFError,
        ValueError,
        TypeError,
        LookupError,
        AttributeError,
        OverflowError,
        RecursionError,
        zlib.error,
    ):
        cli.error("missing or malformed study data")


if __name__ == "__main__":
    main()
