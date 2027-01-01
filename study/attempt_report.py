"""Validate a portable history of offline replays using data alone."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256

from . import replication as rep
from . import replication_diff as traces

PROTOCOL = "fcb-reproduction-attempts/1"
CONCLUDED = {"matched": 0, "differences": 1}
RETURNS = {
    **CONCLUDED,
    "error": 2,
    "wrong_release": 2,
    "interrupted": 130,
    "unfinished": None,
}
RECORDS = ("receipt", "codes", "traces")


def require(valid):
    if not valid:
        raise ValueError("invalid replay history")


def digest(item):
    return sha256(rep._encoded(item)).hexdigest()


def target(value, *, scope=None, expect=None):
    require(type(value) is dict and set(value) == {"commit", "package_sha256", "scope"})
    require(rep._hex(value["commit"], 40) and rep._hex(value["package_sha256"]))
    require(value["scope"] in rep.SCOPES and scope in (None, value["scope"]))
    rep._expect([value], expect)
    return value


def validate_entry(attempt, index, goal):
    """Bind all three artifacts for this attempt, even for repeated failures."""
    require(
        type(attempt) is dict
        and set(attempt)
        == {
            "number",
            "status",
            "exit_code",
            "elapsed_ms",
            "records",
            "sha256",
            "runtime",
        }
    )
    require(type(attempt["number"]) is int and attempt["number"] == index)
    runtime = attempt["runtime"]
    require(type(runtime) is dict and set(runtime) == {"system", "python", "bits"})
    require(runtime["system"] in ("Windows", "Linux", "Darwin", "other"))
    require(runtime["bits"] in (32, 64) and type(runtime["bits"]) is int)
    version = runtime["python"]
    require(
        type(version) is list
        and len(version) == 3
        and all(type(n) is int and 0 <= n <= 999 for n in version)
    )
    status, code = attempt["status"], attempt["exit_code"]
    require(type(status) is str and status in RETURNS)
    require((code is None or type(code) is int) and code == RETURNS[status])
    ms = attempt["elapsed_ms"]
    if status == "unfinished":
        require(ms is None)
    else:
        require(type(ms) is int and 0 <= ms < 2**63)

    records, hashes = attempt["records"], attempt["sha256"]
    if status not in CONCLUDED:
        require(records is None and hashes is None)
        return None
    require(type(records) is dict and set(records) == set(RECORDS))
    require(hashes == {key: digest(records[key]) for key in RECORDS})
    raw = rep._encoded(records["receipt"])
    receipt = traces._validate(raw, records["traces"])
    rep._validate_codes(receipt, records["codes"])
    require(records["codes"]["receipt_sha256"] == hashes["receipt"])
    require(all(receipt[key] == value for key, value in goal.items()))
    require(bool(receipt["diagnosis"]["differences"]) == (status == "differences"))
    return receipt


def validate(data, *, scope=None, expect=None, reference=None):
    """Show every attempt in order. A later match cannot erase a failed start."""
    require(type(data) is dict and set(data) == {"protocol", "target", "attempts"})
    require(data["protocol"] == PROTOCOL)
    goal = target(data["target"], scope=scope, expect=expect)
    attempts = data["attempts"]
    require(type(attempts) is list and attempts)
    expected_counts = set()
    if reference is not None:
        reference = rep._decode_receipt(rep._encoded(reference))
        require(all(reference[k] == v for k, v in goal.items()))
        expected_counts.add(reference["files_checked"])
    summary = []
    for i, attempt in enumerate(attempts, 1):
        receipt = validate_entry(attempt, i, goal)
        item = {k: attempt[k] for k in ("number", "status", "exit_code")}
        if receipt:
            expected_counts.add(receipt["files_checked"])
            item["differences"] = receipt["diagnosis"]["differences"]
            item["checks"] = len(receipt["checks"])
            item["receipt_sha256"] = attempt["sha256"]["receipt"]
            if item["differences"]:
                codes = attempt["records"]["codes"]
                item["verifier_exit"] = codes["verifier"]
                item["other_exits"] = {
                    section: {k: n for k, n in codes[section].items() if n != 0}
                    for section in ("checks", "matches")
                }
                item["trace_details"] = {
                    lang: {"status": m["status"], "first": m["first"]}
                    for lang, m in attempt["records"]["traces"]["matches"].items()
                    if m["status"] != "identical"
                }
            if reference is not None:
                item["reference_differences"] = rep._summary(reference, receipt)[
                    "differences"
                ]
        summary.append(item)
    require(len(expected_counts) <= 1)
    return {
        "target": goal,
        "files_checked": next(iter(expected_counts), None)
        if any(a["status"] in CONCLUDED for a in attempts)
        else None,
        "attempts": summary,
        "counts": dict(Counter(a["status"] for a in attempts)),
        "all_matched": all(
            a["status"] == "matched" and not a.get("reference_differences")
            for a in summary
        ),
        "manual_review": rep.REVIEW,
    }
