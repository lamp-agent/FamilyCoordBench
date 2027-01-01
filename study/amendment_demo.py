"""Run two fixed assistants on the same revisions in the two public practice homes."""

from __future__ import annotations

import sys
import zlib
from pathlib import Path

from familycoordbench.records import check, digest, json_bytes, store

from . import holdout, holdout_contrasts, holdout_coverage
from . import holdout_world as world
from .holdout_preflight import preflight
from .review import ReviewParser

PROTOCOL = "fcb-amendment-practice/1"
SETTINGS = {"withdrawals": "all", "amendments": "both"}
AGENTS = ("read", "keep")


def _save(path, data, verify):
    if verify:
        check(path, json_bytes(data))
    else:
        store(path, data)


def practice(root, *, verify=False, expected=None):
    """No supplied source, command or executable from the archive is ever used."""
    path = Path(root)
    bundle, plan = path / "round", path / "plan.json"
    source = holdout.rehearsal()
    if verify:
        vault = holdout._read(bundle / "admin" / "vault.json")
        if digest(vault["source"]) != digest(source):
            raise ValueError("expected public practice tasks")
        commitment = holdout._read(bundle / "commitment.json")["commitment"]
    else:
        if expected is not None:
            raise ValueError("only verification accepts a practice receipt")
        if not preflight(source, expect_mode="rehearsal", **SETTINGS)[
            "world_compatible"
        ]:
            raise ValueError("invalid practice materials")
        path.mkdir(parents=True)
        commitment = holdout.freeze(source, bundle)["commitment"]
    spec = world.plan(bundle, commitment, **SETTINGS)
    _save(plan, spec, verify)
    pins = {"commitment": commitment, "plan_sha256": digest(spec)}
    coverage = holdout_coverage.analyze(bundle, plan, **pins)
    _save(path / "coverage.json", coverage, verify)

    reports = {}
    for name in AGENTS:
        folder = path / name
        if verify:
            reports[name] = world.verify(bundle, folder, **pins)
        else:
            worker = (
                Path(__file__).resolve().parents[1]
                / "examples"
                / "amendment_assistant.py"
            )
            command = [sys.executable, "-I", "-B", "-S", "-u", str(worker)]
            if name == "keep":
                command.append("--keep-first")
            reports[name] = world.run(bundle, plan, folder, worker=command, **pins)
        overall = reports[name]["overall"]
        for key in ("households", "service_required", "contested", "episodes"):
            if overall[key] != coverage["overall"][key]:
                raise ValueError("coverage changed after running the assistant")
    if (path / "read").samefile(path / "keep"):
        raise ValueError("expected separate archives")
    result = holdout_contrasts.analyze(
        bundle,
        path / "read",
        **pins,
        report_sha256=digest(reports["read"]),
        other=path / "keep",
        other_report_sha256=digest(reports["keep"]),
    )
    _save(path / "contrasts.json", result, verify)
    summary = {
        "protocol": PROTOCOL,
        "mode": "rehearsal",
        **pins,
        "coverage_sha256": digest(coverage),
        "contrasts_sha256": digest(result),
        "runs": {
            name: {
                "report_sha256": digest(report),
                "worker_failures": report["overall"]["worker_failures"],
                "episodes": report["overall"]["episodes"],
                **report["amendment_pairs"],
            }
            for name, report in reports.items()
        },
    }
    if expected is not None and digest(summary) != expected:
        raise ValueError("wrong practice receipt")
    _save(path / "practice.json", summary, verify)
    return summary


def main(argv=None):
    cli = ReviewParser(description=__doc__)
    cli.add_argument("command", choices=("run", "verify"))
    cli.add_argument("directory", type=Path)
    cli.add_argument("--expect", help="pin a practice receipt when verifying")
    args = cli.parse_args(argv)
    try:
        data = practice(
            args.directory, verify=args.command == "verify", expected=args.expect
        )
    except (
        ValueError,
        TypeError,
        OSError,
        RuntimeError,
        LookupError,
        EOFError,
        OverflowError,
        zlib.error,
    ):
        cli.error("Use a fresh directory or check the practice archive and receipt.")
    print("Mode", data["mode"])
    failures = 0
    for name, counts in data["runs"].items():
        failures += counts["worker_failures"]
        print(
            name,
            "paired clean revisions",
            counts["both_clean"],
            "/",
            counts["scheduled"],
            "repaired both",
            counts["repaired_both"],
            "worker failures",
            counts["worker_failures"],
        )
    print("Practice SHA-256", digest(data))
    return int(failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
