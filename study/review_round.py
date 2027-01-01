"""Reconcile a complete offline review round and replay it from its original returns."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from familycoordbench.records import check, create, json_bytes
from . import distribution, resident_review as members, timing_review as timing, world_review as world
from .review import ReviewParser, MODES, compact, load_rows, object_pairs


VERSION = "fcb-review-round/1"
STUDIES = {"timing": ("timing-01",), "members": tuple(f"members-{i:02d}" for i in members.GROUPS),
           "world": ("world-01",)}
TOOLS = {"timing": timing, "members": members, "world": world}
STATUSES = ("agreed", "adjudicated", "unresolved", "skipped", "unclear")


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _judge_files(inbox):
    """Index only directly supplied JSON objects, never paths from a submission."""
    returns = {}
    if inbox is None:
        return returns
    root = Path(inbox)
    for name in root.iterdir():
        if name.suffix.lower() != ".json":
            continue
        path = distribution._file(root, name.name)
        _require(path.stat().st_size <= 1_048_576, "adjudication too large")
        data = timing._load(path)
        form = data.get("form")
        code = form.get("code") if isinstance(form, dict) else None
        _require(set(data) == {"form", "consent", "votes"} and data["consent"] is True
                 and isinstance(code, str) and re.fullmatch("[0-9a-f]{16}", code)
                 and code not in returns, "wrong, duplicate or unconsented adjudication")
        returns[code] = data
    _require(returns, "no adjudications supplied")
    return returns


def _judge_page(tool, path):
    """Use only a freshly generated local scorer page. Never evaluate submitted HTML."""
    html = path.read_text(encoding="utf-8")
    _, marker, tail = html.partition("const form=")
    _require(marker, "unexpected adjudication template")
    form, end = json.JSONDecoder(object_pairs_hook=object_pairs).raw_decode(tail)
    _require(tail[end:].startswith(", votes=[]") and re.fullmatch("[0-9a-f]{16}", form["code"]),
             "unexpected adjudication form")
    if tool is timing:
        # The original arbitration form already has per-row codes and no role label.
        public = dict(form, format=distribution.FORMAT)
        page = timing._judge_page(public)
    else:
        public, page = distribution._participant_page(tool, form, None)
    _require(not {"role", "group", "version"} & public.keys(), "unexpected reviewer metadata")
    return form, public, page


def _evaluate(source, stage, group, mode, submissions, dispatch, original_member_order):
    tool = TOOLS[group.split("-")[0]]
    order = dict(original_member_order=original_member_order) if tool is members else {}
    admin = stage / "admin"
    forms = admin / "restored" / group
    origin = (source / group, forms / "A.json", forms / "B.json")
    initial = admin / "initial" / group
    summary = tool.score(*origin, initial, mode=mode, **order)
    _require(summary["mode"] == mode and summary["verified_human_participation"] is False,
             "unexpected study mode")
    if not summary["judge_items"]:
        return summary, initial
    original, public, page = _judge_page(tool, initial / "J.html")
    code = original["code"]
    _require(code not in dispatch and original["mode"] == mode
             and len(public["cards"]) == summary["judge_items"], "incorrect judge assignment")
    response = submissions.pop(code, None)
    dispatch[code] = dict(group=group, cards=summary["judge_items"], returned=response is not None,
                          keep_until=public["keep_until"])
    if response is None:
        folder = stage / "judges" / code
        folder.mkdir(mode=0o700, parents=True)
        create(folder / "J.html", page)
        return summary, initial

    _require(compact(response["form"]) == compact(public), "changed or stale judge form")
    judge = forms / "J.json"
    create(judge, json_bytes(dict(response, form=original)))
    current = admin / "adjudicated" / group
    final = tool.score(*origin, current, mode=mode, judge=judge, **order)
    _require(final["judge_returned"] and final["pre_adjudication"] == summary["pre_adjudication"],
             "initial reader agreement changed")
    return final, current


def _field(summaries, field):
    """Pool item counts. Different pairs of readers have distinct chance baselines."""
    first = [s["pre_adjudication"][field] for s in summaries]
    counts = {status: sum(s["decisions"][field].get(status, 0) for s in summaries)
              for status in STATUSES}
    total = sum(row["total"] for row in first)
    compared = sum(row["compared"] for row in first)
    missing = counts["skipped"] + counts["unclear"]
    _require(sum(counts.values()) == total == compared + missing, "judgment count mismatch")
    stats = dict(total=total, compared=compared, missing=missing, decisions=counts,
                 initial_disagreements=counts["adjudicated"] + counts["unresolved"],
                 initial_agreement=counts["agreed"] / compared if compared else None)
    if field == "actions":
        weighted = sum(row["compared"] * (row["mean_jaccard"] or 0) for row in first)
        stats["initial_mean_jaccard"] = weighted / compared if compared else None
    elif len(first) == 1:
        stats["initial_kappa"] = first[0]["kappa"]
    return stats


def _coverage(results, fields):
    summaries = [r[0] for r in results]
    stats = {field: _field(summaries, field) for field in fields}
    if fields == ("actions",):
        unresolved = stats["actions"]["decisions"]["unresolved"]
        missing = stats["actions"]["missing"]
    else:
        statuses = [{v["status"] for v in row["verdict"].values()}
                    for _, folder in results for row in load_rows(folder / "items.jsonl")]
        _require(len(statuses) == stats["actions"]["total"], "wrong number of study items")
        unresolved = sum("unresolved" in states for states in statuses)
        missing = sum(bool(states & {"skipped", "unclear"}) for states in statuses)
    return dict(fields=stats, review_needed=sum(r["review_needed"] for r in summaries),
                items_missing_any_field=missing, items_unresolved=unresolved,
                items_for_adjudication=sum(r["judge_items"] for r in summaries),
                items_awaiting_adjudication=sum(r["judge_items"] for r in summaries if not r["judge_returned"]))


def _timing(results):
    report = _coverage(results, ("actions",))
    changes = timing._load(results[0][1] / "changes.json")
    # Each reader can make one change comparison within each of five matched pairs.
    observed = [item[role] for item in changes.values() for role in distribution.ROLES]
    known = [c for c in observed if c is not None]
    report.update(scenarios=report["fields"]["actions"]["total"], pairs=len(changes),
                  within_reader=dict(possible=len(observed), compared=len(known),
                                     changed=sum(bool(c["added"] or c["removed"]) for c in known)))
    return report


def _members(results):
    report = _coverage(results, tuple(members.OPTIONS))
    report.update(messages=sum(s["messages"] for s, _ in results), slots=sum(s["slots"] for s, _ in results),
                  comparison={})
    for stage in ("initial", "current"):
        sources = [values for s, _ in results for values in s["by_source"][stage].values()]
        counts = {}
        for unit, fields in (("messages", ("ambiguous_origin", "compared", "matches")),
                             ("slots", ("total", "compared", "matches")),
                             ("realism", ("natural", "revise", "unlikely"))):
            counts[unit] = {k: sum(row[unit][k] for row in sources) for k in fields}
        _require(sum(r["distinct_messages"] for r in sources) == report["messages"]
                 and counts["slots"]["total"] == report["slots"], "wrong message denominator")
        report["comparison"][stage] = counts
    return report


def _world(results):
    report = _coverage(results, world.FIELDS)
    summary = results[0][0]
    report.update(cards=summary["cards"], proposals=summary["simulation"]["proposals"],
                  simulated_paths=summary["simulation"]["runs"], comparison={})
    for stage in ("initial", "current"):
        raw = summary["comparison"][stage]
        # Do not put any of the original response labels into the report.
        ratings = {}
        for field, labels in (("realism", ("plausible", "revise", "unlikely")),
                              ("burden", ("acceptable", "excessive"))):
            ratings[field] = {label: raw["ratings"][field][text]
                              for label, text in zip(labels, world.OPTIONS[field], strict=True)}
        report["comparison"][stage] = dict(
            ratings=ratings, cards_with_action_judgment=raw["cards_with_action_judgment"],
            by_simulated_outcome=raw["by_simulated_outcome"])
    return report


def _report(results, dispatch, mode):
    studies = {"timing": _timing(results["timing"]), "members": _members(results["members"]),
               "world": _world(results["world"])}
    t, m, w = (studies[k] for k in ("timing", "members", "world"))
    _require((t["scenarios"], t["pairs"], m["messages"], m["slots"], w["cards"], w["proposals"],
              w["simulated_paths"]) == (10, 5, 64, 72, 7, 28, 32), "unexpected study design")
    adjudicated = sum(e["returned"] for e in dispatch.values())
    if all(summary["status"] == "empty" for pairs in results.values() for summary, _ in pairs):
        status = "empty"
    elif mode == "demo":
        status = "demonstration_only"
    elif not any(f["compared"] for study in studies.values() for f in study["fields"].values()):
        status = "no_comparable_pairs"
    else:
        status = "operator_declared_human_participation_unverified"
    return dict(version=VERSION, mode=mode, status=status, verified_human_participation=False,
                primary_forms=12, primary_pairs=6, studies=studies,
                judge_forms=dict(required=len(dispatch), returned=adjudicated,
                                 awaiting=len(dispatch) - adjudicated))


def _build(stage, source, package, inbox, mode, expected_digest, judges, *, original_member_order=False):
    admin = stage / "admin"
    admin.mkdir(mode=0o700, parents=True)
    restored = distribution.restore(source, package, inbox, admin / "restored",
                                    mode=mode, expected_digest=expected_digest)
    _require(distribution.FORMAT == 2 and restored["restored"] == 12
             and restored["complete_pairs"] == 6, "need all twelve bound primary forms")
    submissions, dispatch = _judge_files(judges), {}
    studies = {kind: [_evaluate(source, stage, group, mode, submissions, dispatch, original_member_order)
                      for group in groups]
               for kind, groups in STUDIES.items()}
    _require(not submissions, "unknown or unnecessary adjudication")
    report = _report(studies, dispatch, mode)
    create(stage / "report.json", json_bytes(report))
    create(admin / "dispatch.json", json_bytes(dispatch))
    files = {p.relative_to(stage).as_posix(): sha256(p.read_bytes()).hexdigest()
             for p in stage.rglob("*") if p.is_file()}
    record = dict(version=VERSION, distribution_digest=expected_digest, files=files)
    if not original_member_order:
        record["member_judge_order"] = members.JUDGE_ORDER
    manifest = json_bytes(record)
    create(admin / "manifest.json", manifest)
    return report, sha256(manifest).hexdigest()


def _compare(expected, actual):
    """Follow only the paths generated in the fresh reconstruction."""
    _require(actual.is_dir() and not actual.is_symlink(), "missing round directory")
    _require({p.name for p in expected.iterdir()} == {p.name for p in actual.iterdir()},
             "missing or unexpected round files")
    for entry in expected.iterdir():
        path = actual / entry.name
        _require(not path.is_symlink() and path.resolve() == actual.resolve() / entry.name,
                 "external round entry")
        if entry.is_dir():
            _compare(entry, path)
        else:
            _require(path.is_file() and path.stat().st_size == entry.stat().st_size,
                     "round file changed")
            check(path, entry.read_bytes())


def _original_order(archive):
    """Select only a known presentation order. Rebuild and check the entire archive afterwards."""
    _require(archive.is_dir() and not archive.is_symlink(), "missing round archive")
    path = distribution._file(archive, "admin/manifest.json")
    _require(path.stat().st_size <= 1_048_576, "unexpected round manifest")
    saved = timing._load(path)
    _require(saved.get("version") == VERSION, "unknown round format")
    if "member_judge_order" not in saved:
        return True
    _require(saved["member_judge_order"] == members.JUDGE_ORDER, "unknown member judge order")
    return False


def _process(source, package, inbox, out, mode, expected_digest, judges, replay, expected_round_digest,
             *, original_member_order=False):
    members._private(mode, source, package, inbox, out, judges)
    _require(isinstance(expected_digest, str) and re.fullmatch("[a-f0-9]{64}", expected_digest),
             "record the distribution digest first")
    out = Path(out)
    inputs = [source, package, inbox] + ([] if judges is None else [judges])
    if replay:
        original_member_order = _original_order(out)
    else:
        distribution._new(out, *inputs)
        out.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    # Keep private scratch files beside the destination and on the same volume.
    # Failed validation leaves the caller's destination untouched.
    members._private(mode, out.parent)
    with TemporaryDirectory(prefix=".review-", dir=out.parent) as work:
        stage = Path(work) / "round"
        report, receipt = _build(stage, Path(source), Path(package), Path(inbox), mode,
                                 expected_digest, judges, original_member_order=original_member_order)
        if replay:
            _require(expected_round_digest is None or receipt == expected_round_digest,
                     "saved round digest differs from replay")
            _compare(stage, out)
        else:
            distribution._new(out, *inputs)
            stage.rename(out)
    return report


def score(source, package, inbox, out, *, expected_digest, mode="demo", judges=None,
          original_member_order=False):
    """Write a complete reconstruction to a new local directory."""
    return _process(source, package, inbox, out, mode, expected_digest, judges, False, None,
                    original_member_order=original_member_order)


def verify(source, package, inbox, out, *, expected_digest, mode="demo", judges=None,
           expected_round_digest=None):
    """Recompute from original packets and returns without modifying the saved round."""
    return _process(source, package, inbox, out, mode, expected_digest, judges, True,
                    expected_round_digest)


def main(argv=None):
    cli = ReviewParser(description=__doc__)
    tasks = cli.add_subparsers(dest="task", required=True)
    for name in ("score", "verify"):
        sub = tasks.add_parser(name)
        for argument in ("source", "package", "inbox", "out"):
            sub.add_argument(argument, type=Path)
        sub.add_argument("--mode", choices=MODES, default="demo")
        sub.add_argument("--digest", dest="expected_digest", required=True,
                         help="recorded review distribution digest")
        sub.add_argument("--judges", type=Path, help="directory of returned arbitration JSON files")
        if name == "verify":
            sub.add_argument("--round-digest", dest="expected_round_digest",
                             help="independently recorded digest of this round")
        else:
            sub.add_argument("--original-member-order", action="store_true",
                             help="continue a round whose member judge pages used the original order")
    options = vars(cli.parse_args(argv))
    task = options.pop("task")
    try:
        result = (verify if task == "verify" else score)(**options)
        manifest = options["out"] / "admin" / "manifest.json"
        print(compact(dict(mode=result["mode"], status=result["status"],
                           judge_forms=result["judge_forms"],
                           round_digest=sha256(manifest.read_bytes()).hexdigest())))
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, IndexError) as error:
        # No response fields, filenames or email addresses in terminal output.
        if isinstance(error, ValueError) and str(error) in (
            "need all twelve bound primary forms", "unknown or unnecessary adjudication",
            "wrong, duplicate or unconsented adjudication", "changed or stale judge form",
            "distribution digest mismatch", "saved round digest differs from replay",
            "use a new output directory", "no adjudications supplied",
        ):
            cli.error(str(error))
        cli.error("Check the review mode, dates, digests, storage paths, returns and round archive.")


if __name__ == "__main__":
    main()
