"""Check the call portion of a frozen Windows/Linux CPU comparison.

Count distinct inference calls from the logs. Count decisions from the two
reader schedules, recovery episode call lists, the two contacts in each of
16 calendars per card, and the forecast schedule. Choosing a different first
contact can change the subsequent prompts. Reuse is decisions minus calls.
This check does not run models, re-tokenize prompts or replay task outcomes.
"""

import argparse
import gzip
import io
import json
import math
import re
import zlib
from collections import Counter
from hashlib import sha256
from pathlib import Path

# The published plans fix the model folder names, settings and schedules.
PLANS = {
    "instructions": "d673c9d00dc9052bb6cc9aa73cbc1b2311b0a18ee1f2dde95e54c51ee74b7a4f",
    "intentions": "5702c075cdf5f4bf43ad39c159a269e840c88f14855622893281c2b50fa3dc18",
    "recovery": "8eed9fbee15ee75534d6b54585c5efd5f9ee6266bb671176311a27e859a1f966",
    "contacts": "c71bbc5b3143fa1d90cd17ad8b5d0b22969789620c83bd117d11c0d12fad02a2",
    "forecast": "646638a937855aa7f5d2bfd1eaf022dcba0cb7d5d7a2744e5f694e455814dd65",
}
READERS = ("instructions", "intentions")
COUNTS = (
    "common",
    "left_only",
    "right_only",
    "choice_changed",
    "logits_changed",
    "tokenization_changed",
    "label_ids_changed",
)
MATCHED = (
    "same_tokens_and_ids",
    "identical_scores",
    "changed_scores",
    "changed_winners",
)


class Mismatch(ValueError):
    """Only report messages chosen by the checker."""


def require(ok, message):
    if not ok:
        raise Mismatch(message)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate key")
    return obj


def load(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def encode(obj):
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(obj):
    return sha256(encode(obj)).hexdigest()


def decode(record, labels, context):
    scores, ids = record["logits"], record["label_ids"]
    require(
        scores.keys() == ids.keys() == set(labels)
        and all(type(x) in (float, int) and math.isfinite(x) for x in scores.values())
        and all(type(i) is int and 0 <= i < 2**31 for i in ids.values())
        and len(set(ids.values())) == len(labels),
        "invalid candidates",
    )
    # A tie goes to the earliest displayed label, regardless of JSON key order.
    require(
        record["choice"] == record["raw"] == max(labels, key=scores.get)
        and record["mode"] == "logits"
        and record["finish_reason"] == "scored"
        and all(
            re.fullmatch("[0-9a-f]{64}", record[k])
            for k in ("prompt_sha256", "rendered_sha256", "tokens_sha256")
        ),
        "invalid decision",
    )
    n, ms = record["input_tokens"], record["latency_ms"]
    require(
        type(n) is int
        and 0 < n < context
        and encode([record["max_tokens"], record["output_tokens"]]) == b"[0,0]"
        and type(ms) in (int, float)
        and 0 <= ms < math.inf
        and round(ms, 3) == ms,
        "invalid call cost",
    )
    return n, round(1000 * ms)


def recovery_prompts(raw, plan):
    """Recover every reference to a call, including cache hits and early stops."""
    schedule = plan["schedule"]
    positions = Counter()
    prompts = {alias: [] for alias in plan["models"]}
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        for line in stream:
            entry = load(line)
            model, calls = entry["model"], entry["calls"]
            require(
                entry["spec"] == schedule[positions[model]]
                and 1 <= len(calls) <= plan["budget"],
                "wrong recovery episode",
            )
            positions[model] += 1
            prompts[model].extend(c["prompt"] for c in calls)
    require(all(positions[m] == len(schedule) for m in prompts), "incomplete recovery")
    return prompts


class Archive:
    def __init__(self, root, name):
        self.name = name
        self.folder = Path(root) / name
        seal = (self.folder / "manifest.json").read_bytes()
        self.manifest = sha256(seal).hexdigest()
        info = load(seal)
        self.hashes = info["sha256"]
        raw = self.read("plan.json")
        require(sha256(raw).hexdigest() == PLANS[name], "unexpected plan")
        self.plan = load(raw)
        require(info["protocol"] == self.plan["protocol"], "wrong study manifest")
        self.results = load(self.read("results.json"))
        if name == "contacts":
            self.results = self.results["policies"]
        if name == "recovery":
            self.schedule = recovery_prompts(self.read("episodes.jsonl.gz"), self.plan)

    def read(self, name):
        raw = (self.folder / name).read_bytes()
        require(sha256(raw).hexdigest() == self.hashes[name], "unsealed file")
        return raw

    def decisions(self, alias, log):
        if self.name in READERS:
            return self.plan["trials"]
        if self.name == "forecast":
            require(len(log) == self.plan["distinct_menus"], "incomplete forecasts")
            return self.plan["decisions_per_model"]
        if self.name == "contacts":
            n = len(self.plan["grid"]) * 16 * 2
            require(self.results[alias]["all"]["asks"] == n, "invalid contact schedule")
            return n
        prompts = self.schedule[alias]
        require(list(dict.fromkeys(prompts)) == log, "wrong recovery call order")
        return len(prompts)

    def index(self, alias):
        meta = load(self.read(alias + "/metadata.json"))
        require(
            meta["model"] == alias
            and meta["backend"] == "gguf"
            and re.fullmatch("[a-f0-9]{64}", meta["sha256"]),
            "incorrect checkpoint",
        )
        static = self.name in READERS
        filename = "responses.jsonl" if static else "decisions.jsonl"
        tag, expected = "run_sha256", digest([self.plan, meta])
        if self.name == "instructions":
            tag, expected = "metadata_sha256", digest(meta)
        records, log = {}, []
        cost = Counter(output_tokens=0)
        allowed = ("ABC", "ABCD") if self.name == "contacts" else (self.plan["labels"],)
        for line in self.read(alias + "/" + filename).splitlines():
            row = load(line)
            require(row[tag] == expected, "incorrect model binding")
            labels = self.plan["labels"] if static else row["labels"]
            require(labels in allowed, "wrong menu")
            if static:
                log.append(encode(row["key"]))
            else:
                require(
                    re.fullmatch("[a-f0-9]{64}", row["prompt"]), "invalid prompt digest"
                )
                log.append(
                    row["prompt"]
                    if self.name == "recovery"
                    else (row["prompt"], labels)
                )
            r = row["record"]
            n, micros = decode(r, labels, meta["n_ctx"])
            key = r["prompt_sha256"], labels
            require(key not in records, "duplicate prompt and menu")
            records[key] = r
            cost.update(calls=1, input_tokens=n, latency_us=micros)
        decisions = self.decisions(alias, log)
        require(
            0 < len(set(log)) == len(log) <= decisions
            and (not static or len(log) == decisions),
            "missing or excessive calls",
        )
        cost.update(decisions=decisions, reused=decisions - len(log))
        saved = self.results[alias]["cost"].copy()
        if static:
            saved.setdefault("decisions", len(log))
        if self.name == "instructions":
            require(encode(saved.pop("invalid")) == b"0", "unscored reader response")
        saved.setdefault("reused", 0)
        require(encode(saved) == encode(cost), "incorrect cost")
        return records, cost, meta


def maximum(items):
    return max((x for x in items if x is not None), default=None)


def coverage(counts):
    counts["same_choices"] = counts["common"] - counts["choice_changed"]
    counts["full_choice_match"] = bool(counts["common"]) and not any(
        counts[k] for k in ("choice_changed", "left_only", "right_only")
    )
    return counts


def winner(record):
    if record is None:
        return None
    scores = sorted(record["logits"].values())
    return {"letter": record["choice"], "margin": scores[-1] - scores[-2]}


def pair(left, right):
    """The raw and token-matched maxima have different denominators."""
    raw, matched = dict.fromkeys(COUNTS, 0), dict.fromkeys(MATCHED, 0)
    details, examples, all_gaps, comparable = [], [], [], []
    for key in sorted(left.keys() | right.keys()):
        prompt, labels = key
        a, b = left.get(key), right.get(key)
        if a is None or b is None:
            reason = "left_only" if b is None else "right_only"
            raw[reason] += 1
        else:
            raw["common"] += 1
            flipped = a["choice"] != b["choice"]
            raw["choice_changed"] += flipped
            if flipped and len(examples) < 3:
                examples.append(
                    {
                        "prompt_sha256": prompt,
                        "labels": labels,
                        "left": a["choice"],
                        "right": b["choice"],
                    }
                )
            gap = max(abs(a["logits"][k] - b["logits"][k]) for k in labels)
            all_gaps.append(gap)
            raw["logits_changed"] += gap != 0
            tokens = any(a[k] != b[k] for k in ("input_tokens", "tokens_sha256"))
            ids = a["label_ids"] != b["label_ids"]
            raw["tokenization_changed"] += tokens
            raw["label_ids_changed"] += ids
            if tokens or ids:
                reason = (
                    "tokens_and_labels"
                    if tokens and ids
                    else "tokens"
                    if tokens
                    else "labels"
                )
            else:
                comparable.append(gap)
                matched["same_tokens_and_ids"] += 1
                matched["changed_scores" if gap else "identical_scores"] += 1
                matched["changed_winners"] += flipped
                if not flipped:
                    continue
                reason = "winner"
        details.append(
            {
                "prompt_sha256": prompt,
                "labels": labels,
                "difference": reason,
                "left": winner(a),
                "right": winner(b),
            }
        )
    raw.update(max_abs_logit_change=maximum(all_gaps), choice_examples=examples)
    matched.update(max_abs_logit_change=maximum(comparable), details=details)
    return coverage(raw), matched


def totals(rows, fields):
    rows = list(rows)
    summary = {k: sum(r[k] for r in rows) for k in fields}
    summary["max_abs_logit_change"] = maximum(r["max_abs_logit_change"] for r in rows)
    if fields == COUNTS:
        for side in ("left_cost", "right_cost"):
            summary[side] = {k: sum(r[side][k] for r in rows) for k in rows[0][side]}
        coverage(summary)
    return summary


def study(left, right, name):
    a, b = Archive(left, name), Archive(right, name)
    models, diffs = {}, {}
    for model in a.plan["models"]:
        first, cost_a, meta_a = a.index(model)
        second, cost_b, meta_b = b.index(model)
        env = {
            k: {"left": meta_a.pop(k), "right": meta_b.pop(k)}
            for k in ("python", "platform")
        }
        require(
            encode(meta_a) == encode(meta_b)
            and env["platform"] == {"left": "Windows", "right": "Linux"},
            "different checkpoints or unexpected platforms",
        )
        counts, diffs[model] = pair(first, second)
        counts.update(
            left_cost=cost_a,
            right_cost=cost_b,
            model_sha256=meta_a["sha256"],
            environment=env,
            environment_changed=True,
            settings_sha256=digest(meta_a),
        )
        models[model] = counts
    return {
        "protocol": a.plan["protocol"],
        "plan_sha256": PLANS[name],
        "left_manifest_sha256": a.manifest,
        "right_manifest_sha256": b.manifest,
        "identical_manifest": a.manifest == b.manifest,
        "models": models,
        "totals": totals(models.values(), COUNTS),
    }, diffs


def verify(left, right, comparison):
    result = load(Path(comparison).read_bytes())
    calls, differences = result["calls"], result["differences"]
    require(
        result["protocol"] == "fcb-cpu-comparison/0.24.0-draft.1"
        and calls["protocol"] == "fcb-replicates/0.24.0-draft.1"
        and calls["studies"].keys() == differences.keys() == PLANS.keys(),
        "wrong comparison panel",
    )
    groups, details = [], []
    for name in PLANS:
        expected, changes = study(left, right, name)
        require(
            encode(calls["studies"][name]) == encode(expected),
            name + " call counts differ",
        )
        require(
            encode(differences[name]) == encode(changes), name + " paired scores differ"
        )
        groups.append(expected["totals"])
        details.extend(changes.values())
    summary, matched = totals(groups, COUNTS), totals(details, MATCHED)
    require(
        encode(calls["totals"]) == encode(summary)
        and encode(result["comparable_totals"]) == encode(matched),
        "wrong aggregate metrics",
    )
    return {
        "studies": len(groups),
        "model_pairs": len(details),
        "calls": summary,
        "comparable": matched,
    }


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("windows", "linux", "comparison"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args(argv)
    try:
        print(encode(verify(args.windows, args.linux, args.comparison)).decode())
    except Mismatch as error:
        cli.error(str(error))
    except (
        OSError,
        ValueError,
        TypeError,
        LookupError,
        AttributeError,
        ArithmeticError,
        EOFError,
        RecursionError,
        zlib.error,
    ):
        cli.error("missing or inconsistent CPU call evidence")


if __name__ == "__main__":
    main()
