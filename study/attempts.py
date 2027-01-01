"""Keep every offline replay attempt and export one reviewable result file."""

from __future__ import annotations

import json
import struct
import sys
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from time import monotonic_ns

from . import attempt_report as report
from . import replication as rep
from .attempt_report import require
from .review import ReviewParser

START = "fcb-attempt-start/1"
FINISH = "fcb-attempt-finish/1"
DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
ARTIFACTS = {k: k + ".json" for k in report.RECORDS}
# Multiple receipts can be larger than the existing per-attachment limit.
MAX_REPORT = 64 * 1024 * 1024


def _utc():
    return datetime.now(timezone.utc).strftime(DATE_FORMAT)


def _time(value):
    require(type(value) is str)
    require(
        datetime.strptime(value, DATE_FORMAT)
        .replace(tzinfo=timezone.utc)
        .strftime(DATE_FORMAT)
        == value
    )


def _runtime():
    systems = {"win32": "Windows", "darwin": "Darwin", "linux": "Linux"}
    return {
        "system": systems.get(sys.platform, "other"),
        "bits": struct.calcsize("P") * 8,
        "python": list(sys.version_info[:3]),
    }


def _put(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)


def _load(path):
    require(path.is_file() and not path.is_symlink())
    raw = rep._read_bytes(path)
    data = rep._decode(raw)
    require(rep._encoded(data) == raw)
    return data


def _origin(scope, expect):
    if expect is None:
        raw = rep._read_bytes(rep.ROOT / "REPRODUCTION.json")
        expect = (rep._decode(raw)["commit"], sha256(raw).hexdigest())
    rep._expect([], expect)
    return report.target(
        {
            "scope": scope,
            "commit": expect[0].lower(),
            "package_sha256": expect[1].lower(),
        }
    )


def _entry(folder, start, status, elapsed):
    records = hashes = None
    if status in report.CONCLUDED:
        records = {k: _load(folder / v) for k, v in ARTIFACTS.items()}
        hashes = {k: report.digest(v) for k, v in records.items()}
    item = {
        "number": start["number"],
        "status": status,
        "exit_code": report.RETURNS[status],
        "elapsed_ms": elapsed,
        "runtime": start["runtime"],
        "records": records,
        "sha256": hashes,
    }
    report.validate_entry(item, start["number"], start["target"])
    return item


def _files(folder):
    # A file manager may add display preferences. These never enter the export.
    incidental = {".DS_Store", "Thumbs.db", "desktop.ini"}
    return {
        p.name for p in folder.iterdir() if p.name not in incidental or not p.is_file()
    }


def _read_attempt(folder, number, goal):
    require(not folder.is_symlink() and folder.is_dir())
    names = _files(folder)
    require(names <= {"start.json", "finish.json", *ARTIFACTS.values()})
    start = _load(folder / "start.json")
    require(
        type(start) is dict
        and set(start) == {"protocol", "number", "target", "started_utc", "runtime"}
        and start["protocol"] == START
        and type(start["number"]) is int
        and start["number"] == number
    )
    _time(start["started_utc"])
    actual = report.target(start["target"])
    require(goal is None or actual == goal)
    if "finish.json" not in names:
        return actual, _entry(folder, start, "unfinished", None)

    finish = _load(folder / "finish.json")
    require(
        type(finish) is dict
        and set(finish)
        == {
            "protocol",
            "finished_utc",
            "elapsed_ms",
            "status",
            "start_sha256",
            "entry_sha256",
        }
        and finish["protocol"] == FINISH
        and finish["start_sha256"] == report.digest(start)
        and finish["status"] != "unfinished"
    )
    _time(finish["finished_utc"])
    entry = _entry(folder, start, finish["status"], finish["elapsed_ms"])
    require(report.digest(entry) == finish["entry_sha256"])
    return actual, entry


def _history(folder, goal=None):
    require(folder.is_dir() and not folder.is_symlink())
    paths = _files(folder)
    require(paths == {f"{i:04d}" for i in range(1, len(paths) + 1)})
    entries = []
    for i in range(1, len(paths) + 1):
        goal, entry = _read_attempt(folder / f"{i:04d}", i, goal)
        entries.append(entry)
    data = {"protocol": report.PROTOCOL, "target": goal, "attempts": entries}
    if entries:
        report.validate(data)
    return data


def run(folder, *, scope="world", expect=None, progress=False):
    """Record the intended version and scope before verifying the source."""
    folder = Path(folder)
    goal = _origin(scope, expect)
    folder.mkdir(parents=True, exist_ok=True)
    history = _history(folder, goal)
    number = len(history["attempts"]) + 1
    dest = folder / f"{number:04d}"
    dest.mkdir()
    start = {
        "protocol": START,
        "number": number,
        "target": goal,
        "runtime": _runtime(),
        "started_utc": _utc(),
    }
    _put(dest / "start.json", rep._encoded(start))
    then = monotonic_ns()
    try:
        record = rep.run(
            dest / ARTIFACTS["receipt"],
            scope=scope,
            expect=(goal["commit"], goal["package_sha256"]),
            progress=progress,
            exit_codes=dest / ARTIFACTS["codes"],
            trace_diff=dest / ARTIFACTS["traces"],
        )
        status = "differences" if record["diagnosis"]["differences"] else "matched"
    except KeyboardInterrupt:
        status = "interrupted"
    except rep.WrongRelease:
        status = "wrong_release"
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        status = "error"
    elapsed = (monotonic_ns() - then) // 1_000_000
    entry = _entry(dest, start, status, elapsed)
    finish = {
        "protocol": FINISH,
        "finished_utc": _utc(),
        "elapsed_ms": elapsed,
        "status": status,
        "start_sha256": report.digest(start),
        "entry_sha256": report.digest(entry),
    }
    _put(dest / "finish.json", rep._encoded(finish))
    history["attempts"].append(entry)
    return report.validate(history)


def export(folder, out):
    """Include all numbered attempts, excluding local timestamps and partial files."""
    folder, out = Path(folder), Path(out)
    require(not out.resolve().is_relative_to(folder.resolve()))
    data = _history(folder)
    summary = report.validate(data)
    raw = rep._encoded(data)
    require(len(raw) <= MAX_REPORT)
    out.parent.mkdir(parents=True, exist_ok=True)
    _put(out, raw)
    return {**summary, "report_sha256": sha256(raw).hexdigest()}


def check(path, *, scope=None, expect=None, sha=None, reference=None):
    """Validate submitted data without running any of its experiments."""
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_REPORT + 1)
    require(len(raw) <= MAX_REPORT)
    actual = sha256(raw).hexdigest()
    require(sha is None or actual == sha.lower())
    data = rep._decode(raw)
    require(rep._encoded(data) == raw)
    comparison = rep._receipt(Path(reference)) if reference is not None else None
    summary = report.validate(data, scope=scope, expect=expect, reference=comparison)
    return {**summary, "report_sha256": actual}


def main(argv=None):
    cli = ReviewParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    replay = commands.add_parser(
        "run", help="record a new attempt in a local directory"
    )
    replay.add_argument("folder", type=Path)
    replay.add_argument("--scope", choices=rep.SCOPES, default="world")
    replay.add_argument("--progress", action="store_true")
    collect = commands.add_parser("export", help="collect the full local history")
    collect.add_argument("folder", type=Path)
    collect.add_argument("--out", type=Path, required=True)
    verify = commands.add_parser(
        "check", help="read one report without running a model or worker"
    )
    verify.add_argument("file", type=Path)
    verify.add_argument("--scope", choices=rep.SCOPES)
    verify.add_argument("--sha256", help="expected SHA-256 of the shared report")
    verify.add_argument(
        "--reference", type=Path, help="reference receipt for the same scope"
    )
    for cmd in (replay, verify):
        cmd.add_argument("--expect", nargs=2, metavar=("COMMIT", "MANIFEST_SHA256"))
    args = cli.parse_args(argv)
    try:
        if args.command == "run":
            summary = run(
                args.folder,
                scope=args.scope,
                expect=args.expect,
                progress=args.progress,
            )
            code = summary["attempts"][-1]["exit_code"]
        elif args.command == "export":
            summary = export(args.folder, args.out)
            code = 0
        else:
            summary = check(
                args.file,
                expect=args.expect,
                scope=args.scope,
                sha=args.sha256,
                reference=args.reference,
            )
            code = int(not summary["all_matched"])
    except rep.WrongRelease:
        cli.error("check the expected commit and SHA-256 of REPRODUCTION.json")
    except rep.IncompatibleChecks:
        cli.error("use the matching source release to check this report")
    except FileExistsError:
        cli.error("choose a new output or check for a simultaneous attempt")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, OverflowError):
        if args.command == "check":
            cli.error("check the report, digest, scope, release and reference receipt")
        if args.command == "export":
            cli.error(
                "check all numbered attempts and choose a new file outside the folder"
            )
        cli.error("check the release, planned scope and local attempt folder")
    print(json.dumps(summary, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
