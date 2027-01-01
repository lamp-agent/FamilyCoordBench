"""Check a private briefing draft against a verified version 2 distribution, without writing files."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import briefing, distribution
from .resident_review import _private
from .review import ReviewParser, compact
from .timing_review import _load


def _require(ok):
    if not ok:
        raise ValueError("invalid briefing input")


def _structure(settings, template):
    """Unknown or absent keys indicate a different schema. Never report keys from the file."""
    _require(isinstance(settings, dict) and settings.keys() == template.keys())
    for key, expected in template.items():
        if isinstance(expected, dict):
            _structure(settings[key], expected)


def _empty(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _issues(settings, collection, now):
    missing, invalid = [], []

    def record(field, value, valid):
        if _empty(value):
            missing.append(field)
        elif not valid:
            invalid.append(field)

    def text(field, value):
        try:
            briefing._text(value, field)
        except briefing.BriefingError:
            record(field, value, False)

    if _empty(settings["distribution_digest"]):
        missing.append("distribution_digest")
    for key in briefing._FIELDS:
        text(key, settings[key])
    for key in briefing._PAY:
        text("compensation." + key, settings["compensation"][key])

    for name in distribution.GROUPS:
        forms = [entry.public for entry in collection.values() if entry.group == name]
        _require(len(forms) == 2 and forms[0]["keep_until"] == forms[1]["keep_until"])
        deletion = forms[0]["keep_until"]
        last = (date.fromisoformat(deletion) - timedelta(days=1)).isoformat()
        prefix = f"groups.{name}."
        row = settings["groups"][name]
        minutes = row["minutes"]
        record(prefix + "minutes", minutes, type(minutes) is int and minutes > 0)
        # Isolate the deadline check from missing minutes and conflicting dates.
        # This probe stays in memory. Only the original draft can pass _validate.
        probe = {
            "minutes": 1,
            "return_by": row["return_by"],
            "withdraw_through": last,
            "delete_on": deletion,
        }
        try:
            briefing._schedule(name, probe, deletion, now)
        except (OSError, OverflowError, ValueError):
            record(prefix + "return_by", row["return_by"], False)
        record(
            prefix + "withdraw_through",
            row["withdraw_through"],
            row["withdraw_through"] == last,
        )
        record(prefix + "delete_on", row["delete_on"], row["delete_on"] == deletion)
    return missing, invalid


def _check(source, package, config, *, expected_digest):
    """Only template field names may appear in the result."""
    source, package, config = map(Path, (source, package, config))
    _private("human", source, package, config)
    _require(
        config.is_file() and not config.is_symlink() and config.stat().st_size <= 65536
    )
    _require(
        not any(
            config.resolve().is_relative_to(base.resolve())
            for base in (source, package)
        )
    )
    _require(
        isinstance(expected_digest, str)
        and re.fullmatch("[0-9a-f]{64}", expected_digest)
    )
    settings = _load(config)
    compact(settings)  # Reject non-finite JSON numbers.
    _structure(settings, briefing.template())
    _require(settings["version"] == briefing.VERSION)
    digest = settings["distribution_digest"]
    _require(_empty(digest) or digest == expected_digest)
    summary, collection = distribution._verified(
        source, package, "human", expected_digest
    )
    _require(
        summary["version"] == "fcb-review-distribution/2"
        and summary["mode"] == "human"
        and len(collection) == 12
    )
    now = datetime.now(timezone.utc)
    missing, invalid = _issues(settings, collection, now)
    if missing or invalid:
        return {"status": "incomplete", "missing": missing, "invalid": invalid}
    briefing._validate(settings, expected_digest, collection, now)
    return {"status": "valid", "missing": [], "invalid": []}


class _Parser(ReviewParser):
    def error(self, message):
        raise ValueError("invalid arguments")


def main(argv=None):
    parser = _Parser(
        prog="python -B -m study.briefing_check",
        description=__doc__,
        allow_abbrev=False,
        epilog="Exit 0 for a valid configuration, 1 for missing or invalid values, 2 for input errors. "
        "This check does not authorize distribution, record consent or verify identity.",
    )
    for key in ("source", "package", "config"):
        parser.add_argument(key, metavar=key.upper(), type=Path)
    parser.add_argument(
        "--digest",
        required=True,
        metavar="DIGEST",
        action="append",
        help="independently recorded distribution digest",
    )
    try:
        args = parser.parse_args(argv)
        _require(len(args.digest) == 1)
        report = _check(
            args.source, args.package, args.config, expected_digest=args.digest[0]
        )
    except (OSError, ValueError, TypeError, LookupError, RuntimeError, OverflowError):
        # Exceptions may contain personal details, paths, private codes or question text.
        print(compact({"status": "input_error", "missing": [], "invalid": []}))
        return 2
    print(compact(report))
    return 0 if report["status"] == "valid" else 1


if __name__ == "__main__":
    raise SystemExit(main())
