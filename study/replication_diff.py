"""Inspect a local trace comparison without executing either match."""

from __future__ import annotations

import gzip
import io
import json
import zlib
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path

from . import replication as rep
from .review import ReviewParser

PROTOCOL = "fcb-replication-trace-diff/1"
# Fixed public 30-day matches, with at most 29 decisions per day.
DAYS, ACTIONS = 30, 29
COORDINATES = {
    0: ("unreadable", "structure", "serialization"),
    1: ("configuration", "scores"),
    2: ("opening", "observations", "settlement"),
    3: ("action",),
}


def _require(condition):
    if not condition:
        raise ValueError("invalid trace comparison")


def _summary(match):
    sides = (match["published"], match["rebuilt"])
    raw = [s["trace"] for s in sides]
    decoded = [s["decoded_trace"] for s in sides]
    status = match["status"]
    if status == "generated":
        if None in raw or None in decoded:
            status = "unavailable"
        elif decoded[0] != decoded[1]:
            status = "different"
        else:
            status = "identical" if raw[0] == raw[1] else "compression_only"
    return {"trace": raw, "decoded_trace": decoded, "status": status, "first": None}


def _read(folder, snapshot):
    # Only caller-selected match directories and the fixed public trace filename.
    path = Path(folder) / rep.FILES["trace"]
    _require(path.is_file() and not path.is_symlink())
    raw = rep._read_bytes(path)
    _require(sha256(raw).hexdigest() == snapshot["trace"])
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        data = stream.read(len(rep.RULES) * 1_048_576 + 1)
    _require(sha256(data).hexdigest() == snapshot["decoded_trace"])
    return data.removesuffix(b"\n").split(b"\n", len(rep.RULES))


def _record(line, rule):
    row = rep._decode(line)
    _require(type(row) is dict and set(row) == {"arm", "record"} and row["arm"] == rule)
    record = row["record"]
    _require(
        type(record) is dict
        and set(record)
        == {
            "protocol",
            "home",
            "days",
            "last",
            "language",
            "feedback",
            "voice",
            "turns",
            "scores",
        }
    )
    turns, scores = record.pop("turns"), record.pop("scores")
    _require(type(turns) is list and len(turns) == DAYS and rep._hex(scores))
    for turn in turns:
        _require(
            type(turn) is dict
            and set(turn) == {"first", "actions", "observed", "settled"}
        )
        _require(all(rep._hex(turn[k]) for k in ("first", "observed", "settled")))
        actions = turn["actions"]
        _require(
            type(actions) is list
            and 1 <= len(actions) <= ACTIONS
            and all(type(a) is dict for a in actions)
        )
    return record, turns, scores


def _first(left, right):
    """Visit rules in publication order. Daily digests cannot locate a minute."""
    for lines in (left, right):
        _require(
            len(lines) == len(rep.RULES) and all(len(x) < 1_048_576 for x in lines)
        )
    for rule, a, b in zip(rep.RULES, left, right, strict=True):
        header, days, scores = _record(a, rule)
        other, later, totals = _record(b, rule)
        if rep._encoded(header) != rep._encoded(other):
            return {"kind": "configuration", "rule": rule}
        for day, (x, y) in enumerate(zip(days, later, strict=True), 1):
            if x["first"] != y["first"]:
                return {"kind": "opening", "rule": rule, "day": day}
            # Only actions have per-step records. Prefer that coordinate when
            # the day's aggregate observation digest also changed.
            for step, (u, v) in enumerate(zip_longest(x["actions"], y["actions"]), 1):
                if rep._encoded(u) != rep._encoded(v):
                    return {"kind": "action", "rule": rule, "day": day, "action": step}
            if x["observed"] != y["observed"]:
                return {"kind": "observations", "rule": rule, "day": day}
            if x["settled"] != y["settled"]:
                return {"kind": "settlement", "rule": rule, "day": day}
        if scores != totals:
            return {"kind": "scores", "rule": rule}
    return {"kind": "serialization"}


def capture(match, published_dir, rebuilt_dir):
    """Call while both original snapshots still exist. Never retain raw actions."""
    summary = _summary(match)
    if summary["status"] == "different":
        try:
            left = _read(published_dir, match["published"])
            right = _read(rebuilt_dir, match["rebuilt"])
        except (OSError, ValueError, EOFError, zlib.error):
            summary["first"] = {"kind": "unreadable"}
        else:
            try:
                summary["first"] = _first(left, right)
            except (ValueError, TypeError, LookupError, RecursionError, OverflowError):
                summary["first"] = {"kind": "structure"}
    return summary


def _validate(raw, data):
    receipt = rep._decode_receipt(raw)
    _require(
        type(data) is dict and set(data) == {"protocol", "receipt_sha256", "matches"}
    )
    _require(
        data["protocol"] == PROTOCOL
        and data["receipt_sha256"] == sha256(raw).hexdigest()
    )
    matches = data["matches"]
    _require(type(matches) is dict and set(matches) == set(rep.LANGUAGES))
    for language, row in matches.items():
        expected = _summary(receipt["matches"][language])
        _require(type(row) is dict)
        if expected["status"] == "different":
            first = row.get("first")
            _require(type(first) is dict)
            keys = ("kind", "rule", "day", "action")
            _require(
                any(
                    first.get("kind") in kinds and set(first) == set(keys[: n + 1])
                    for n, kinds in COORDINATES.items()
                )
            )
            if "rule" in first:
                _require(first["rule"] in rep.RULES)
            for key, limit in (("day", DAYS), ("action", ACTIONS)):
                if key in first:
                    _require(type(first[key]) is int and 1 <= first[key] <= limit)
            expected["first"] = first
        _require(row == expected)
    return receipt


def write(path, raw_receipt, matches):
    """Create the optional attachment and return its digest for a separate record."""
    data = {
        "protocol": PROTOCOL,
        "receipt_sha256": sha256(raw_receipt).hexdigest(),
        "matches": matches,
    }
    _validate(raw_receipt, data)
    raw = rep._encoded(data)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
    return sha256(raw).hexdigest()


def details(receipt, attachment, *, expected_sha256=None):
    """Check the binding and summary. A separate digest pins the reported coordinates."""
    raw = rep._read_bytes(Path(attachment))
    actual = sha256(raw).hexdigest()
    _require(expected_sha256 is None or expected_sha256 == actual)
    data = rep._decode(raw)
    row = _validate(rep._read_bytes(Path(receipt)), data)
    return {
        **data,
        "trace_diff_sha256": actual,
        "differences": row["diagnosis"]["differences"],
    }


def main(argv=None):
    parser = ReviewParser(
        prog="python -B -m study.replication_diff",
        description=__doc__,
        epilog="Use --sha256 to check the original attachment digest. Exit 1 for recorded "
        "differences and 2 for invalid inputs. This check cannot replay discarded traces.",
    )
    parser.add_argument("receipt", type=Path)
    parser.add_argument("attachment", type=Path)
    parser.add_argument("--sha256", help="separately recorded trace_diff_sha256")
    args = parser.parse_args(argv)
    try:
        result = details(args.receipt, args.attachment, expected_sha256=args.sha256)
    except (OSError, ValueError, TypeError, LookupError, RuntimeError, OverflowError):
        parser.error(
            "Check the receipt, trace comparison and recorded digest. Input values are hidden."
        )
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(bool(result["differences"]))


if __name__ == "__main__":
    raise SystemExit(main())
