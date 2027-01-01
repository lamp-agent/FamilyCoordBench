"""Record a local offline reproduction and compare receipts without calling any worker."""
from __future__ import annotations

import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import zlib


ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = "fcb-local-replication/1"
SCOPES = ("world", "members", "models", "month", "all")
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


def _read(path):
    with path.open("rb") as stream:
        raw = stream.read(4_000_001)
    _require(len(raw) <= 4_000_000)
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_object)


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


def _verify(scope, tmp, *, progress=False):
    expected = _checks(scope)
    report = tmp / "status.json"
    code = _launch("verify_local.py", "--scope", scope, "--json", str(report), progress=progress)
    try:
        data = _read(report)
        rows = data["checks"]
        _require(data["scope"] == scope and len(rows) == len(expected))
        checks = {r["name"]: r["status"] for r in rows}
        _require(set(checks) == set(expected))
        for row in rows:
            exit_code, status = row["exit_code"], row["status"]
            _require(exit_code is None or type(exit_code) is int)
            _require((status == "passed" and exit_code == 0)
                     or (status == "missing" and exit_code is None)
                     or (status == "failed" and exit_code != 0))
        passed = all(status == "passed" for status in checks.values())
        _require(data["ok"] is passed and type(code) is int and code == (0 if passed else 1))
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


def run(out, *, scope="world", progress=False):
    """Use only built-in commands. Save evidence even when a comparison fails."""
    out = Path(out)
    _require(scope in SCOPES and not out.exists())
    package, runnable = _package()
    receipt = dict(protocol=PROTOCOL, scope=scope, **package, matches={})
    with TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        receipt["checks"] = _verify(scope, tmp, progress=progress) if runnable else {}
        for lang, archive in LANGUAGES.items():
            target = tmp / lang
            status = "skipped"
            if runnable:
                if progress:
                    print("Rebuilding 30-day match", lang, file=sys.stderr, flush=True)
                code = _launch("-m", "familycoordbench.world", "run", "--home", "1000", "--days", "30",
                               "--language", lang, "--policies", *RULES, "--out", str(target))
                status = "generated" if code == 0 else "failed"
            receipt["matches"][lang] = dict(status=status, published=_snapshot(ROOT / "results" / archive),
                                             rebuilt=_snapshot(target))
    receipt["diagnosis"] = _issues(receipt)
    out.parent.mkdir(exist_ok=True, parents=True)
    with out.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(receipt, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    return receipt


def _receipt(path):
    """Only fixed vocabulary, digests and counts may reach a comparison."""
    row = _read(Path(path))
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
    _require(row["diagnosis"] == _issues(row))
    return row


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


def compare(first, second):
    """Compare data only. Even two identical receipts make no independence claim."""
    return _summary(_receipt(first), _receipt(second))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("run", help="check a clean offline source bundle")
    collect.add_argument("--scope", choices=SCOPES, default="world")
    collect.add_argument("--progress", action="store_true", help="show archive progress on stderr")
    collect.add_argument("--out", type=Path, required=True)
    diff = commands.add_parser("compare", help="compare two local receipts")
    diff.add_argument("first", type=Path)
    diff.add_argument("second", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            result = _summary(run(args.out, scope=args.scope, progress=args.progress))
        else:
            result = compare(args.first, args.second)
    except IncompatibleChecks:
        parser.error("the receipt check list is incomplete or belongs to another release. "
                     "Compare complete receipts with the same release of the evaluation tools.")
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        if args.command == "run":
            parser.error("use a fresh source ZIP containing REPRODUCTION.json and a new output file")
        parser.error("expected two complete local receipts with a consistent diagnosis")
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(bool(result["differences"]))


if __name__ == "__main__":
    sys.exit(main())
