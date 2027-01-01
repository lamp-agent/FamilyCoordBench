"""Export a local FamilyCoordBench commit as a reproducible offline source ZIP."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
PREFIX = "FamilyCoordBench/"
PROTOCOL = "fcb-reproduction/1"
# Keep the exporter independent of the working copy and the selected commit's Python code.
REQUIRED = {
    "verify_local.py", "study/__init__.py", "study/replication.py", "familycoordbench/__init__.py",
    "familycoordbench/world/__main__.py", "familycoordbench/world/match.py",
    "results/interpretation/manifest.json",
    *(f"results/{name}/{file}" for name in ("world", "world-en")
      for file in ("match.json", "episodes.jsonl.gz", "results.json", "report.html", "manifest.json")),
}
PUBLIC = set("""
.gitattributes .gitignore .dockerignore CONTRIBUTING.md demo.html familycoord.py index.html
LICENSE LICENSE-DATA LICENSING.md make_demo.py MANIFEST.in PILOT.md PILOT.zh-CN.md
pyproject.toml README.md README.zh-CN.md run.py test_contract.py test_metrics.py verify_local.py
Dockerfile CITATION.cff archive.html docs/FamilyTalk.html docs/familytalk-preview.png fcb/arena/practice.html fcb/relay/voices.json
results/try-joint.html results/model-results.html results/withdrawal.html results/recovery.html results/month.html
results/confirmation-plan.json results/second-contact.html results/contact-patterns.json results/contact-boundary.html
results/contact-heuristics.json results/contact-fees.html
results/history-forecasts.json results/review-window/plan.json
results/amendments/cycle.json results/amendments/plan.json
results/review-window/manifest.json results/review-window/results.json
results/review-window/episodes.jsonl.gz results/review-window.html
results/cpu-replies/plan.json results/cpu-replies/manifest.json results/cpu-replies/results.json
results/cpu-replies/episodes.jsonl.gz results/cpu-replies.html
docs/overview-en.png docs/overview-zh.png
examples/README.md examples/core-summary.json examples/extended-summary.json examples/forgetful-seed3.json
study/form.html study/handoff-form.html study/language-form.html study/practice.jsonl study/practice-key.jsonl
study/device-check.zh-CN.html study/briefing-editor.zh-CN.html
results/handoff-demo/A.html results/language-demo/A.html results/review-demo/review-A.html
results/review-demo/review-B.html results/review-demo/blank-A.jsonl results/review-demo/blank-B.jsonl
""".split())
SOURCES = {"examples", "familycoordbench", "fcb", "study", "tests", "tools"}
SENSITIVE = re.compile(
    r"(?:^|[./_-])(?:admin|private|participants?|respondents?|humans?|ratings?|submissions?|answers?|"
    r"reviewers?|annotators?|contacts?|confirmations?|secrets?|credentials?|weights?|keys?|holdout)(?:[./_-]|$)", re.I)


READERS = {"smol360", "qwen2_05", "qwen05", "qwen3_06", "qwen15", "smol17",
           "qwen3_17", "phi3mini", "qwen3b", "qwen3_4"}
ACTORS = {"smol360", "qwen05", "qwen15", "qwen3b"}
MEASURED = {
    "instructions": set(), "intentions": set(),
    "contacts": {"episodes.jsonl.gz"},
    "recovery": {"episodes.jsonl.gz", "controls.jsonl.gz"},
    "forecast": {"menus.jsonl", "selections.jsonl.gz", "branches.jsonl.gz"},
    "pipeline": {"sources.json", "cells.jsonl.gz", "episodes.jsonl.gz", "households.jsonl.gz"},
}


def _measurement(parts):
    """Only the named protocols and checkpoints can carry individual decision logs."""
    if len(parts) not in (2, 3) or parts[0] not in MEASURED:
        return False
    study = parts[0]
    if len(parts) == 2:
        return parts[1] in ({"plan.json", "manifest.json", "results.json"} | MEASURED[study])
    if study == "pipeline":
        return False
    if study in ("instructions", "intentions"):
        return parts[1] in READERS and parts[2] in {"metadata.json", "responses.jsonl"}
    return parts[1] in ACTORS and parts[2] in {"metadata.json", "decisions.jsonl"}


def _public(name):
    if name in PUBLIC:
        return True
    top, *parts = name.split("/")
    if not parts:
        return False
    for part in parts:
        if (not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", part) or part.endswith(".")
                or re.fullmatch(r"(aux|con|nul|prn|lpt[0-9]|com[0-9])(?:\..*)?", part, re.I)
                or part == "__pycache__"):
            return False
    if top == ".github":
        return name.startswith(".github/workflows/") and name.endswith((".yml", ".yaml"))
    if top == "docs":
        return name.endswith(".md")
    if top in SOURCES:
        return name.endswith(".py")
    if top == "results":
        if parts[0].startswith(("review-window", "history-forecasts", "cpu-replies", "amendments")):
            return False  # Only the exact files in PUBLIC are distributed.
        if parts[0] in {"second-contact", "contact-boundary", "contact-fees"}:
            return len(parts) == 2 and parts[1] in {
                "plan.json", "menus.jsonl.gz", "paths.jsonl.gz", "controls.json"}
        if parts[0] == "linux-cpu":
            return _measurement(parts[1:])
        if parts[0] in MEASURED:
            return _measurement(parts)
        if parts[0] == "instruction-pilot":
            return ((len(parts) == 2 and parts[1] in {"binding.json", "manifest.json", "results.json"}) or
                    (len(parts) == 3 and parts[1] in {"qwen05", "qwen2_05", "smol360"}
                     and parts[2] in {"metadata.json", "responses.jsonl"}))
        if parts[0] == "cpu-comparison":
            return len(parts) == 2 and parts[1] in {
                "windows.json", "linux.json", "windows-tokens.json", "linux-tokens.json", "comparison.json"}
    if top != "results" or SENSITIVE.search(name):
        return False
    if name.endswith(".jsonl"):
        return (parts[-1] in {"actions.jsonl", "dialogues.jsonl", "measurements.jsonl", "readings.jsonl",
                             "rule.jsonl", "scores.jsonl", "timings.jsonl", "turns.jsonl", "utterances.jsonl"}
                or bool(re.fullmatch(r"results/(arena90|forks|forks-screen)/inputs/[A-H]\.jsonl", name)))
    return name.endswith((".json", ".jsonl.gz")) or parts[-1] == "report.html" or (
        len(parts) == 1 and name.endswith(("-practice.html", "-case.html", "households.html")))


def _git(repo, *args, objects=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM="1",
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="",
               GIT_TERMINAL_PROMPT="0")
    if objects:
        env["GIT_OBJECT_DIRECTORY"] = str(objects)
    result = subprocess.run(["git", *args], cwd=repo, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False)
    if result.returncode:
        raise ValueError(f"local git {args[0]} failed")
    return result.stdout.strip()


def _archive(repo, revision, temp):
    top = Path(os.fsdecode(_git(repo, "rev-parse", "--show-toplevel"))).resolve()
    if top != repo:
        raise ValueError("use the FamilyCoordBench Git root")
    if revision is None:
        revision = _git(repo, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii")
    if not re.fullmatch("[0-9a-fA-F]{40}", revision):
        raise ValueError("provide a full 40-character commit ID or omit --commit to use HEAD")
    revision = revision.lower()
    objects = repo / os.fsdecode(_git(repo, "rev-parse", "--git-path", "objects"))
    # A bare reader ignores the checkout, its filters and mutable info/attributes.
    _git(temp, "init", "--quiet", "--bare", "--template=")
    if _git(temp, "cat-file", "-t", revision, objects=objects) != b"commit":
        raise ValueError("a local commit is required")
    tree = _git(temp, "ls-tree", "-r", "-z", revision, objects=objects)
    if any(entry.startswith(b"160000 ") for entry in tree.split(b"\0")):
        raise ValueError("a source ZIP cannot contain submodules")
    _git(temp, "archive", "--format=tar", "--output=source.tar", revision, objects=objects)
    return revision


def _blank_demo(name, data):
    """Only the checked-in empty practice sheets belong in a public bundle."""
    for line in data.splitlines():
        row = json.loads(line)
        if (type(row) is not dict or set(row) != {"mode", "role", "review_id", "ratings"}
                or row["mode"] != "demo" or row["role"] != Path(name).stem[-1]
                or not re.fullmatch("[a-f0-9]{24}", str(row["review_id"]))
                or type(row["ratings"]) is not dict
                or set(row["ratings"]) != {"acceptable_options", "action_ok", "burden", "realism",
                                           "withhold_from_group"}
                or any(v is not None for v in row["ratings"].values())):
            raise ValueError("only blank public demo sheets may be packaged")


def _write(archive, name, data, executable=False):
    info = ZipInfo(PREFIX + name, date_time=(1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = (0o100755 if executable else 0o100644) << 16
    archive.writestr(info, data, compress_type=ZIP_STORED if name.endswith(".gz") else ZIP_DEFLATED)


def _convert(temp, revision):
    files = {}
    with tarfile.open(temp / "source.tar", "r:") as source, ZipFile(temp / "source.zip", "x") as output:
        members = sorted((m for m in source if not m.isdir()), key=lambda m: m.name)
        if source.pax_headers.get("comment") != revision:
            raise ValueError("archive does not name the selected commit")
        names = {m.name.lower() for m in members}
        if len(names) != len(members) or any(not m.isfile() or not _public(m.name) for m in members):
            raise ValueError("unexpected, nonregular or private file in the source export")
        if not REQUIRED <= {m.name for m in members}:
            raise ValueError("the selected commit lacks required reproduction files")
        for member in members:
            name = member.name
            with source.extractfile(member) as stream:
                data = stream.read()
            if name == "familycoordbench/__init__.py":
                values = re.findall(rb"""^__version__\s*=\s*["']([0-9][a-zA-Z0-9.+_-]*)["']\s*$""", data, re.M)
                if len(values) != 1:
                    raise ValueError("missing or ambiguous package version")
                version = values[0].decode("ascii")
            if name.startswith("results/review-demo/blank-"):
                _blank_demo(name, data)
            files[name] = sha256(data).hexdigest()
            _write(output, name, data, bool(member.mode & 0o111))
        manifest = dict(protocol=PROTOCOL, commit=revision, sha256=files)
        data = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8")
        _write(output, "REPRODUCTION.json", data)
    return version, len(files), sha256(data).hexdigest()


def build(out, *, commit=None, repo=ROOT):
    """Package only git archive bytes and never replace an existing output."""
    out = Path(out)
    if out.exists():
        raise FileExistsError("choose a new ZIP filename")
    with TemporaryDirectory(prefix="fcb-export-") as work:
        temp = Path(work).resolve()
        revision = _archive(Path(repo).resolve(), commit, temp)
        version, count, package_sha256 = _convert(temp, revision)
        out.parent.mkdir(parents=True, exist_ok=True)
        digest = sha256()
        with (temp / "source.zip").open("rb") as source, out.open("xb") as target:
            while chunk := source.read(1 << 20):
                target.write(chunk)
                digest.update(chunk)
    return dict(protocol=PROTOCOL, version=version, commit=revision, files=count,
                sha256=digest.hexdigest(), package_sha256=package_sha256)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", help="full local commit SHA (default HEAD)")
    parser.add_argument("--out", required=True, type=Path, help="new reproduction ZIP filename")
    args = parser.parse_args(argv)
    try:
        summary = build(args.out, commit=args.commit)
    except (ValueError, OSError, tarfile.TarError) as exc:
        parser.error(str(exc))
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
