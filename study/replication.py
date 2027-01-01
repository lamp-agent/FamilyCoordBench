"""Record a local offline reproduction and compare receipts without calling any worker."""
from __future__ import annotations

import gzip
import json
import re
import subprocess
import sys
import zlib
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .review import ReviewParser

ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = "fcb-local-replication/1"
CODES_PROTOCOL = "fcb-replication-exit-codes/1"
SCOPES = (
    "world", "members", "design", "transfer", "models", "month", "portability",
    "window", "sensitivity", "all",
)
WORLD = ("world", "world-en", "interpretation")
MEMBERS = ("cooperation", "member-voices", "recall")
LANGUAGES = {"zh": "world", "en": "world-en"}
RULES = ("agreement", "reactive", "immediate", "no_repair")
FILES = {"configuration": "match.json", "trace": "episodes.jsonl.gz", "scores": "results.json",
         "report": "report.html", "manifest": "manifest.json"}
METRICS = ("days", "complete", "clean", "agreed_clean", "served", "asks", "owner_calls",
           "excess_shares", "superseded_shares", "duplicates", "priority_gap", "charged", "refunded",
           "wrong_notices", "abandoned_notices", "unresolved_calls", "denied_shares")
ROOT_FILES = set("""
.gitattributes .gitignore .dockerignore CONTRIBUTING.md demo.html familycoord.py index.html
LICENSE LICENSE-DATA LICENSING.md make_demo.py MANIFEST.in PILOT.md PILOT.zh-CN.md
pyproject.toml README.md README.zh-CN.md run.py test_contract.py test_metrics.py verify_local.py
Dockerfile CITATION.cff archive.html
""".split())
TREES = {".github", "docs", "examples", "familycoordbench", "fcb", "results", "study", "tests", "tools"}
REQUIRED = {
    "verify_local.py", "study/__init__.py", "study/replication.py", "familycoordbench/__init__.py",
    "familycoordbench/world/__main__.py", "familycoordbench/world/match.py",
    "results/interpretation/manifest.json",
    *(f"results/{name}/{file}" for name in LANGUAGES.values() for file in FILES.values()),
}
REVIEW = [
    "Confirm release provenance and a clean extraction with each operator.",
    "Establish who ran the checks and whether the teams worked independently.",
    "Review discrepancies and obtain permission before attributing a result.",
]


class IncompatibleChecks(ValueError):
    """The receipt has a different set of checks for this scope."""


def _require(condition):
    if not condition:
        raise ValueError("invalid reproduction data")


def _checks(scope):
    """Use the local release's check names, never commands from a receipt."""
    _require(type(scope) is str and scope in SCOPES)
    if scope in ("world", "members"):
        return WORLD if scope == "world" else MEMBERS
    from verify_local import scopes
    return tuple(c.name for c in scopes()[scope])


def _object(pairs):
    obj = dict(pairs)
    _require(len(pairs) == len(obj))
    return obj


def _read_bytes(path):
    with path.open("rb") as stream:
        raw = stream.read(4_000_001)
    _require(len(raw) <= 4_000_000)
    return raw


def _decode(raw):
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_object)


def _read(path):
    return _decode(_read_bytes(path))


def _encoded(data):
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


def _hex(value, size=64):
    return isinstance(value, str) and re.fullmatch(f"[a-f0-9]{{{size}}}", value) is not None


def _hash(path, *, unpack=False):
    try:
        digest = sha256()
        with (gzip.open(path, "rb") if unpack else path.open("rb")) as stream:
            for block in iter(lambda: stream.read(1 << 20), b""):
                digest.update(block)
        return digest.hexdigest()
    except (OSError, EOFError, zlib.error):
        return None


def _path(name):
    bits = name.split("/")
    if name not in ROOT_FILES:
        _require(len(bits) > 1 and bits[0] in TREES)
        for part in bits[1:]:
            _require(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", part) and not part.endswith("."))
            _require(not re.fullmatch(r"(aux|con|nul|prn|lpt[0-9]|com[0-9])(?:\..*)?", part, re.I))
            _require(part != "__pycache__")
    path = ROOT.joinpath(*bits)
    _require(path.resolve() == path)
    return path


def _package():
    """Check package data before starting the fixed verifier or either match."""
    source = ROOT / "REPRODUCTION.json"
    _require(source.resolve() == source)
    manifest = _read(source)
    _require(type(manifest) is dict and set(manifest) == {"protocol", "commit", "sha256"})
    _require(manifest["protocol"] == "fcb-reproduction/1" and _hex(manifest["commit"], 40))
    files = manifest["sha256"]
    _require(type(files) is dict and REQUIRED <= files.keys())
    _require(len({name.lower() for name in files}) == len(files))
    paths = {name: _path(name) for name in sorted(files)}
    _require(all(_hex(value) for value in files.values()))
    # The month checks also execute the independent recount in tools/.
    for folder in ("familycoordbench", "fcb", "study", "tools", "results"):
        for path in (ROOT / folder).rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                _require(path.relative_to(ROOT).as_posix() in files)
    changes, runnable = {}, True
    for i, (name, path) in enumerate(paths.items(), 1):
        observed = _hash(path)
        if files[name] != observed:
            changes[str(i)] = [files[name], observed]
            if name.endswith(".py"):
                runnable = False
    return dict(commit=manifest["commit"], package_sha256=_hash(source),
                files_checked=len(files), changes=changes), runnable


def _launch(*args, progress=False):
    # Only verify_local prints one public status line per archive. The matches
    # and their child processes never supply text for the shared receipt.
    show = progress and args[:1] == ("verify_local.py",)
    try:
        return subprocess.run([sys.executable, "-B", *args], cwd=ROOT, shell=False,
                              stdin=subprocess.DEVNULL, stdout=sys.stderr if show else subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode
    except OSError:
        return None


def _check_code(status, code):
    _require(code is None or type(code) is int)
    _require((status == "passed" and code == 0)
             or (status == "missing" and code is None)
             or (status == "failed" and code != 0))


def _verify(scope, tmp, *, progress=False, exit_codes=None):
    expected = _checks(scope)
    report = tmp / "status.json"
    code = _launch("verify_local.py", "--scope", scope, "--json", str(report), progress=progress)
    if exit_codes is not None:
        # Even if the report is absent or unusable, the process may have exited.
        exit_codes["verifier"] = code if type(code) is int else None
        exit_codes["checks"] = dict.fromkeys(expected)
    try:
        data = _read(report)
        rows = data["checks"]
        _require(data["scope"] == scope and len(rows) == len(expected))
        checks = {r["name"]: r["status"] for r in rows}
        _require(set(checks) == set(expected))
        for row in rows:
            _check_code(row["status"], row["exit_code"])
        passed = all(status == "passed" for status in checks.values())
        _require(data["ok"] is passed and type(code) is int and code == (0 if passed else 1))
        if exit_codes is not None:
            exit_codes["checks"] = {r["name"]: r["exit_code"] for r in rows}
        return checks
    except (OSError, ValueError, KeyError, TypeError):
        return dict.fromkeys(expected, "unavailable")


def _snapshot(folder):
    values = {key: _hash(folder / name) for key, name in FILES.items()}
    values["decoded_trace"] = _hash(folder / FILES["trace"], unpack=True)
    try:
        scores = _read(folder / FILES["scores"])
    except (OSError, ValueError):
        scores = {}
    for rule in RULES:
        row = scores.get(rule) if type(scores) is dict else None
        for name in METRICS:
            value = row.get(name) if type(row) is dict else None
            values[f"{rule}.{name}"] = value if type(value) is int else None
    return values


def _impossible(snapshot):
    """Equal totals still need to describe a possible thirty-day run."""
    bad = set()
    bounds = {"complete": "days", "clean": "complete", "agreed_clean": "clean",
              "served": "complete", "refunded": "charged"}
    for rule in RULES:
        for name in METRICS:
            key = f"{rule}.{name}"
            value = snapshot[key]
            if type(value) is not int or value < 0 or (name == "days" and value != 30):
                bad.add(key)
            elif name in bounds:
                limit = snapshot[f"{rule}.{bounds[name]}"]
                if type(limit) is int and value > limit:
                    bad.add(key)
    return bad


def _issues(record):
    differences, hints = {}, set()
    if record["changes"]:
        differences["package"] = record["changes"]
        hints.add("Check numbered entries in sorted release order and extract a fresh copy.")
    for name, status in record["checks"].items():
        if status != "passed":
            differences["archive." + name] = status
            hints.add("Check archive completeness and rerun the selected offline verification.")
    for language, run in record["matches"].items():
        if run["status"] != "generated":
            differences[language] = run["status"]
            hints.add("Check source integrity, interpreter compatibility and temporary disk space.")
            continue
        impossible = _impossible(run["published"]) | _impossible(run["rebuilt"])
        for key, a in run["published"].items():
            b = run["rebuilt"][key]
            if a is None or a != b or key in impossible:
                differences[f"{language}.{key}"] = [a, b]
                if key in impossible:
                    hints.add("Check nonnegative totals, success counts, refunds and the 30-day limit.")
                elif key == "trace" and run["published"]["decoded_trace"] and (
                        run["published"]["decoded_trace"] == run["rebuilt"]["decoded_trace"]):
                    hints.add("Compare gzip implementations when decoded traces agree.")
                elif key == "report":
                    hints.add("Compare report rendering and line endings.")
                elif key == "manifest":
                    hints.add("Check the manifest against the individual artifact hashes.")
                else:
                    hints.add("Compare the language, fixed four rules, 30-day configuration and replay.")
    return dict(differences=differences, hints=sorted(hints))


class WrongRelease(ValueError):
    """The selected release differs from a separately recorded revision or manifest."""


def _expect(records, expected):
    if expected is None:
        return
    if not isinstance(expected, (list, tuple)) or len(expected) != 2:
        raise WrongRelease
    if not all(isinstance(item, str) for item in expected):
        raise WrongRelease
    commit, package_sha256 = (item.lower() for item in expected)
    if not _hex(commit, 40) or not _hex(package_sha256):
        raise WrongRelease
    for row in records:
        if (row["commit"], row["package_sha256"]) != (commit, package_sha256):
            raise WrongRelease


def run(out, *, scope="world", progress=False, exit_codes=None, trace_diff=None, expect=None):
    """Use only built-in commands. Save evidence even when a comparison fails."""
    out = Path(out)
    _require(scope in SCOPES and not out.exists() and not out.is_symlink())
    codes = None
    if exit_codes is not None:
        exit_codes = Path(exit_codes)
        _require(not exit_codes.exists() and not exit_codes.is_symlink())
        first, second = out.resolve(), exit_codes.resolve()
        _require(not first.is_relative_to(second) and not second.is_relative_to(first))
        codes = {"protocol": CODES_PROTOCOL, "verifier": None, "checks": {}, "matches": {}}
    if trace_diff is not None:
        from . import replication_diff
        trace_diff = Path(trace_diff)
        _require(not trace_diff.exists() and not trace_diff.is_symlink())
        target_path = trace_diff.resolve()
        for output in (out, exit_codes):
            if output is not None:
                prior = output.resolve()
                _require(not prior.is_relative_to(target_path) and not target_path.is_relative_to(prior))
        comparisons = {}
    package, runnable = _package()
    _expect([package], expect)
    receipt = dict(protocol=PROTOCOL, scope=scope, **package, matches={})
    with TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        receipt["checks"] = _verify(scope, tmp, progress=progress, exit_codes=codes) if runnable else {}
        for lang, archive in LANGUAGES.items():
            target = tmp / lang
            status = "skipped"
            code = None
            if runnable:
                if progress:
                    print("Rebuilding 30-day match", lang, file=sys.stderr, flush=True)
                code = _launch("-m", "familycoordbench.world", "run", "--home", "1000", "--days", "30",
                               "--language", lang, "--policies", *RULES, "--out", str(target))
                status = "generated" if code == 0 else "failed"
            if codes is not None:
                codes["matches"][lang] = code
            published = ROOT / "results" / archive
            match = dict(status=status, published=_snapshot(published), rebuilt=_snapshot(target))
            receipt["matches"][lang] = match
            if trace_diff is not None:
                comparisons[lang] = replication_diff.capture(match, published, target)
    receipt["diagnosis"] = _issues(receipt)
    raw = _encoded(receipt)
    if codes is not None:
        codes["receipt_sha256"] = sha256(raw).hexdigest()
        _validate_codes(receipt, codes)
        exit_codes.parent.mkdir(exist_ok=True, parents=True)
    out.parent.mkdir(exist_ok=True, parents=True)
    with out.open("xb") as stream:
        stream.write(raw)
    if codes is not None:
        with exit_codes.open("xb") as stream:
            stream.write(_encoded(codes))
    if trace_diff is not None:
        replication_diff.write(trace_diff, raw, comparisons)
    return receipt


def _receipt(path):
    return _decode_receipt(_read_bytes(Path(path)))


def _decode_receipt(raw):
    """Only fixed vocabulary, digests and counts may reach a comparison."""
    row = _decode(raw)
    _require(type(row) is dict and set(row) == {"protocol", "scope", "commit", "package_sha256",
                                              "files_checked", "changes", "matches", "checks", "diagnosis"})
    _require(row["protocol"] == PROTOCOL and _hex(row["commit"], 40) and _hex(row["package_sha256"]))
    _require(type(row["files_checked"]) is int and row["files_checked"] >= len(REQUIRED))
    _require(type(row["changes"]) is dict)
    for index, values in row["changes"].items():
        _require(re.fullmatch("[1-9][0-9]{0,7}", index) and int(index) <= row["files_checked"])
        _require(type(values) is list and len(values) == 2 and _hex(values[0])
                 and (values[1] is None or _hex(values[1])) and values[0] != values[1])
    scope = row["scope"]
    _require(scope in SCOPES and type(row["checks"]) is dict)
    _require(type(row["matches"]) is dict and set(row["matches"]) == set(LANGUAGES))
    if row["checks"]:
        if set(row["checks"]) != set(_checks(scope)):
            raise IncompatibleChecks("the receipt and local release expect different checks")
        _require(all(s in ("passed", "missing", "failed", "unavailable") for s in row["checks"].values()))
    else:
        _require(row["changes"] and all(m["status"] == "skipped" for m in row["matches"].values()))
    hashes = set(FILES) | {"decoded_trace"}
    metrics = {f"{rule}.{name}" for name in METRICS for rule in RULES}
    for match in row["matches"].values():
        _require(type(match) is dict and set(match) == {"status", "published", "rebuilt"})
        _require(match["status"] in ("generated", "failed", "skipped"))
        for values in (match["published"], match["rebuilt"]):
            _require(type(values) is dict and set(values) == hashes | metrics)
            for key, value in values.items():
                _require(value is None or (_hex(value) if key in hashes else type(value) is int))
    # Compare JSON types too. A boolean cannot replace a count in a difference.
    _require(_encoded(row["diagnosis"]) == _encoded(_issues(row)))
    return row


def _validate_codes(receipt, codes):
    _require(type(codes) is dict and set(codes) == {
        "protocol", "receipt_sha256", "verifier", "checks", "matches"
    })
    _require(codes["protocol"] == CODES_PROTOCOL)
    checks, verifier, matches = codes["checks"], codes["verifier"], codes["matches"]
    statuses = receipt["checks"]
    _require(type(checks) is dict and set(checks) == set(statuses))
    _require(type(matches) is dict and set(matches) == set(LANGUAGES))
    _require(verifier is None or type(verifier) is int)
    if not statuses:
        _require(verifier is None)
    elif "unavailable" in statuses.values():
        # Invalid verifier reports are discarded as a whole. A process exit
        # alone cannot establish which individual checks completed.
        _require(all(status == "unavailable" for status in statuses.values()))
        _require(all(code is None for code in checks.values()))
    else:
        _require(verifier == int(any(status != "passed" for status in statuses.values())))
        for name, status in statuses.items():
            _check_code(status, checks[name])
    for language, code in matches.items():
        status = receipt["matches"][language]["status"]
        _require(code is None or type(code) is int)
        _require((not statuses and status == "skipped" and code is None)
                 or (statuses and status == "generated" and code == 0)
                 or (statuses and status == "failed" and code != 0))


def details(receipt, exit_codes):
    """Read a receipt and its optional attachment as data, without replaying checks."""
    raw = _read_bytes(Path(receipt))
    row = _decode_receipt(raw)
    codes = _read(Path(exit_codes))
    _validate_codes(row, codes)
    _require(codes["receipt_sha256"] == sha256(raw).hexdigest())
    return {"exit_codes": codes, "differences": row["diagnosis"]["differences"]}


def _between(a, b, prefix=""):
    different = {}
    for key in sorted(a.keys() | b.keys()):
        x, y = a.get(key), b.get(key)
        if type(x) is dict and type(y) is dict:
            different.update(_between(x, y, prefix + key + "."))
        elif x != y:
            different[prefix + key] = [x, y]
    return different


def _summary(*records):
    versions = [dict(commit=r["commit"], package_sha256=r["package_sha256"]) for r in records]
    differences = {name: r["diagnosis"] for name, r in zip(("first", "second"), records)
                   if r["diagnosis"]["differences"]}
    if len(records) == 2:
        delta = _between(*[{k: v for k, v in r.items() if k != "diagnosis"} for r in records])
        if delta:
            differences["between"] = delta
    return dict(versions=versions, scopes=[r["scope"] for r in records],
                differences=differences, manual_review=REVIEW)


def compare(first, second, *, expect=None):
    """Compare data only. Even two identical receipts make no independence claim."""
    records = _receipt(first), _receipt(second)
    _expect(records, expect)
    return _summary(*records)


def main(argv=None):
    parser = ReviewParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("run", help="check a clean offline source bundle")
    collect.add_argument("--scope", choices=SCOPES, default="world")
    collect.add_argument("--progress", action="store_true", help="show archive progress on stderr")
    collect.add_argument("--out", type=Path, required=True)
    collect.add_argument("--exit-codes", type=Path, metavar="PATH",
                         help="save process exit codes in a separate new file")
    collect.add_argument("--trace-diff", type=Path, metavar="PATH",
                         help="save first trace differences without action text in a new file")
    diff = commands.add_parser("compare", help="compare two local receipts")
    diff.add_argument("first", type=Path)
    diff.add_argument("second", type=Path)
    for command in (collect, diff):
        command.add_argument("--expect", nargs=2, metavar=("COMMIT", "MANIFEST_SHA256"),
                             help="require an exact revision and SHA-256 of REPRODUCTION.json")
    inspect = commands.add_parser("details", help="check and display exit codes without running checks",
                                  description="Exit 0 for agreement, 1 for recorded differences, "
                                              "2 for invalid input. A null code means no code was available.")
    inspect.add_argument("receipt", type=Path, metavar="RECEIPT")
    inspect.add_argument("codes", type=Path, metavar="CODES")
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            result = _summary(run(args.out, scope=args.scope, progress=args.progress,
                                  exit_codes=args.exit_codes, trace_diff=args.trace_diff,
                                  expect=args.expect))
            if args.trace_diff is not None:
                result["trace_diff_sha256"] = _hash(args.trace_diff)
                _require(result["trace_diff_sha256"] is not None)
        elif args.command == "details":
            result = details(args.receipt, args.codes)
        else:
            result = compare(args.first, args.second, expect=args.expect)
    except WrongRelease:
        parser.error("check the expected full commit and the SHA-256 of REPRODUCTION.json")
    except IncompatibleChecks:
        parser.error("the receipt check list is incomplete or belongs to another release. "
                     "Compare complete receipts with the same release of the evaluation tools.")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        if args.command == "run":
            if args.exit_codes is not None or args.trace_diff is not None:
                parser.error("use a fresh source ZIP containing REPRODUCTION.json and distinct new output files")
            parser.error("use a fresh source ZIP containing REPRODUCTION.json and a new output file")
        if args.command == "details":
            parser.error("expected a complete local receipt and its matching exit-code file")
        parser.error("expected two complete local receipts with a consistent diagnosis")
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(bool(result["differences"]))


if __name__ == "__main__":
    sys.exit(main())
