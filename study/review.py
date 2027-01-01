"""Prepare and score two independent local reviews of synthetic observations."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean

CHOICES = {
    "realism": ("plausible", "revise", "implausible"),
    "acceptable_options": "options",
    "withhold_from_group": "fields",
    "action_ok": ("yes", "no"),
    "burden": ("reasonable", "excessive"),
}
UNKNOWN = "unknown"
PROHIBITED = {"seed", "policy", "variant", "branch", "eligible", "violations",
              "ground_truth", "passed", "model", "grader", "reference_answer"}
MODES = ("demo", "human")


class ReviewParser(argparse.ArgumentParser):
    """Do not echo a pasted path or participant detail when argument parsing fails."""

    _parsed = False

    def parse_args(self, args=None, namespace=None):
        self._parsed = False
        options = super().parse_args(args, namespace)
        self._parsed = True
        return options

    def error(self, message):
        # argparse uses this class for each subcommand as well. Only the
        # top-level caller may provide a diagnostic after successful parsing.
        if not self._parsed:
            message = "Check the arguments with --help. Input values are hidden."
        super().error(message)


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


def digest(obj):
    return sha256(compact(obj).encode()).hexdigest()


def object_pairs(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate JSON key")
    return data


def load_rows(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        for n, text in enumerate(stream, 1):
            if not text.strip():
                continue
            try:
                obj = json.loads(text, object_pairs_hook=object_pairs)
                if not isinstance(obj, dict):
                    raise ValueError("expected object")
                compact(obj)  # reject NaN and infinities
            except ValueError as error:
                raise ValueError(f"invalid JSON object on line {n}") from error
            yield obj


def valid_id(value):
    return isinstance(value, str) and bool(value.strip())


def read_cases(path):
    cases = {}
    for item in load_rows(path):
        if set(item) != {"case_id", "observation", "action"}:
            raise ValueError("use only case_id, observation and action")
        cid, obs = item["case_id"], item["observation"]
        if not valid_id(cid) or cid in cases:
            raise ValueError("missing or duplicate case_id")
        if not isinstance(obs, dict) or not isinstance(item["action"], dict):
            raise ValueError("observation and action must be objects")
        if any(PROHIBITED.intersection(o) for o in (obs, item["action"])):
            raise ValueError("remove evaluator metadata before preparing reviews")
        for key in ("options", "fields"):
            rows = obs.get(key)
            if not isinstance(rows, list) or not all(
                isinstance(row, dict) and valid_id(row.get("id")) for row in rows
            ) or len({row["id"] for row in rows}) != len(rows):
                raise ValueError(f"{key} must contain distinct string IDs")
        cases[cid] = item
    if not cases:
        raise ValueError("empty case file")
    return cases


def packet(cases, role, mode, disputed=None):
    """Role-specific keys and order hide source IDs. The operator stores the cases."""
    if role not in ("A", "B", "J") or mode not in MODES:
        raise ValueError("unknown role or mode")
    packet_id = digest(["fcb-review-v1", mode, role, cases, disputed])
    records, keys = [], {}
    for cid, item in cases.items():
        columns = list(CHOICES) if disputed is None else disputed.get(cid, [])
        if not columns:
            continue
        code = digest([packet_id, cid])[:24]
        if code in keys:
            raise ValueError("review ID collision")
        keys[code] = cid
        template = {"mode": mode, "role": role, "review_id": code,
                    "ratings": dict.fromkeys(columns)}
        records.append({"template": template, "observation": item["observation"],
                        "action": item["action"]})
    records.sort(key=lambda r: r["template"]["review_id"])
    return records, keys


def write_jsonl(path, records):
    with path.open("x", encoding="utf-8", newline="\n") as out:
        for row in records:
            out.write(compact(row) + "\n")


def forms(out, cases, mode, role, disputed=None):
    records, _ = packet(cases, role, mode, disputed)
    html = Path(__file__).with_name("form.html").read_text(encoding="utf-8")
    data = compact(records).replace("<", "\\u003c")
    (out / f"review-{role}.html").write_text(html.replace("__PACKET__", data), encoding="utf-8")
    write_jsonl(out / f"blank-{role}.jsonl", (r["template"] for r in records))


def prepare(cases, out, mode="demo"):
    out.mkdir(parents=True, exist_ok=False)
    for role in ("A", "B"):
        forms(out, cases, mode, role)


def normalize(name, value, obs):
    if value is None or value == UNKNOWN:
        return value
    rule = CHOICES[name]
    if isinstance(rule, str):
        ids = {item["id"] for item in obs[rule]}
        if (isinstance(value, list) and all(isinstance(x, str) and x in ids for x in value)
                and len(value) == len(set(value))):
            return tuple(sorted(value))
    elif value in rule:
        return value
    raise ValueError(f"invalid rating for {name}")


def read_ballots(path, cases, role, mode, disputed=None):
    records, lookup = packet(cases, role, mode, disputed)
    expected = {r["template"]["review_id"]: r["template"]["ratings"] for r in records}
    ballots = {}
    for item in load_rows(path):
        if set(item) != {"review_id", "ratings", "mode", "role"}:
            raise ValueError("unexpected ballot fields")
        key = item["review_id"]
        if (item["role"] != role or item["mode"] != mode or not valid_id(key) or key not in lookup):
            raise ValueError("mismatched mode, role, case file or adjudication sheet")
        cid = lookup[key]
        if cid in ballots:
            raise ValueError("duplicate review")
        votes = item["ratings"]
        if not isinstance(votes, dict) or set(votes) != set(expected[key]):
            raise ValueError("wrong rating columns, use null for skipped questions")
        ballots[cid] = {name: normalize(name, value, cases[cid]["observation"])
                        for name, value in votes.items()}
    return ballots


def known(v):
    return v is not None and v != UNKNOWN


def summarize(values, multi):
    pairs = [(a, b) for a, b in values if known(a) and known(b)]
    n = len(pairs)
    stats = {"total": len(values), "compared": n,
             "skipped_or_absent": sum(None in pair for pair in values),
             "unknown": sum(UNKNOWN in pair for pair in values),
             "agreement": sum(a == b for a, b in pairs) / n if n else None}
    if multi:
        stats["mean_jaccard"] = mean(
            len(set(a) & set(b)) / len(set(a) | set(b)) if a or b else 1.0
            for a, b in pairs
        ) if n else None
    else:
        # Unweighted Cohen's kappa. A constant label from both reviewers has zero denominator.
        left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
        expected = sum(count * right[label] for label, count in left.items())
        stats["kappa"] = ((sum(a == b for a, b in pairs) * n - expected) / (n*n - expected)
                          if n*n != expected else None)
    return stats


def read_key(path, cases):
    """Validation labels stay with the administrator and only enter the final comparison."""
    columns = ("acceptable_options", "withhold_from_group", "action_ok")
    labels = {}
    for row in load_rows(path):
        cid = row.get("case_id")
        if (set(row) != {"case_id", *columns} or not valid_id(cid) or
                cid not in cases or cid in labels or not all(known(row[k]) for k in columns)):
            raise ValueError("invalid or duplicate program key")
        labels[cid] = {k: normalize(k, row[k], cases[cid]["observation"]) for k in columns}
    if labels.keys() != cases.keys():
        raise ValueError("program key must cover every case")
    return labels


def score(cases, a, b, out, mode="demo", judge=None, key=None):
    first = read_ballots(a, cases, "A", mode)
    second = read_ballots(b, cases, "B", mode)
    pairs = {cid: {k: (first.get(cid, {}).get(k), second.get(cid, {}).get(k))
                   for k in CHOICES} for cid in cases}
    disputes = {}
    for cid, fields in pairs.items():
        for name, (x, y) in fields.items():
            if known(x) and known(y) and x != y:
                disputes.setdefault(cid, []).append(name)
    if judge and not disputes:
        raise ValueError("no disagreements to adjudicate")
    decisions = read_ballots(judge, cases, "J", mode, disputes) if judge else {}
    report = {
        "mode": mode, "provenance": "synthetic demonstration" if mode == "demo"
        else "human review declared by operator, participation not verified",
        "case_count": len(cases), "absent_rows": {"A": len(cases)-len(first), "B": len(cases)-len(second)},
        "disputed_cases": len(disputes), "disputed_cells": sum(map(len, disputes.values())),
        "pre_adjudication": {k: summarize([p[k] for p in pairs.values()], isinstance(v, str))
                             for k, v in CHOICES.items()},
    }
    labels = read_key(key, cases) if key else {}
    statuses, verdicts = Counter(), []
    for cid, fields in pairs.items():
        result = {}
        for name, (x, y) in fields.items():
            value = None
            if None in (x, y):
                status = "missing"
            elif UNKNOWN in (x, y):
                status = "unknown"
            elif x == y:
                status, value = "agreed", x
            else:
                answer = decisions.get(cid, {}).get(name)
                status = "unresolved"
                if known(answer):
                    status, value = "adjudicated", answer
            result[name] = {"status": status, "value": value}
            if name in labels.get(cid, {}):
                result[name]["matches_program"] = value == labels[cid][name] if known(value) else None
            statuses[status] += 1
        verdicts.append({"mode": mode, "case_id": cid, "verdicts": result})
    report["cell_counts"] = {k: statuses[k] for k in
                             ("agreed", "adjudicated", "missing", "unknown", "unresolved")}
    if labels:
        report["program_comparison"] = {}
        for column in next(iter(labels.values())):
            flags = [v["verdicts"][column]["matches_program"] for v in verdicts]
            compared = len(flags) - flags.count(None)
            report["program_comparison"][column] = {
                "compared": compared, "unrated": len(flags) - compared,
                "mismatches": flags.count(False),
                "agreement": sum(x is True for x in flags) / compared if compared else None,
            }
    out.mkdir(parents=True, exist_ok=False)
    if disputes and not judge:
        forms(out, cases, mode, "J", disputes)
    write_jsonl(out / "verdicts.jsonl", verdicts)
    (out / "summary.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    return report


def main(argv=None):
    parser = ReviewParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("prepare", "score"):
        sub = commands.add_parser(command)
        sub.add_argument("cases", type=Path)
        if command == "score":
            sub.add_argument("a", type=Path)
            sub.add_argument("b", type=Path)
            sub.add_argument("--judge", type=Path)
            sub.add_argument("--key", type=Path, help="administrator's program labels, never shared with raters")
        sub.add_argument("out", type=Path, help="new output directory")
        sub.add_argument("--mode", choices=MODES, default="demo")
    args = parser.parse_args(argv)
    try:
        cases = read_cases(args.cases)
        if args.command == "prepare":
            prepare(cases, args.out, args.mode)
            print(f"{args.mode}: created two independent forms for {len(cases)} cases")
        else:
            result = score(cases, args.a, args.b, args.out, args.mode, args.judge, args.key)
            print(json.dumps({"mode": args.mode, **result["cell_counts"]}))
    except (ValueError, TypeError, OSError, LookupError, AttributeError, RuntimeError, OverflowError):
        parser.error("Check the review inputs, mode and output directory. Input values are hidden.")


if __name__ == "__main__":
    main()
