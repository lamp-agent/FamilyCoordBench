"""Check the two public practice groups from blank forms through day-by-day replay."""
from __future__ import annotations

from pathlib import Path
import sys
import zlib

from familycoordbench.records import check, digest, json_bytes, read_log, store
from . import holdout, holdout_world as world
from .holdout_contrasts import analyze
from .holdout_preflight import preflight
from .review import ReviewParser


# This adapter receives a single observation and ends each episode immediately.
_END = [sys.executable, "-I", "-B", "-S", "-u", "-c",
        "import sys\nfor _ in sys.stdin.buffer: print('{\"op\":\"end\"}',flush=True)"]


def _first(bundle, returned):
    returned.mkdir()
    for packet in ("A.json", "B.json", "C.json"):
        data = holdout._read(bundle / "forms" / packet)
        for item in data["items"]:
            item["selection"] = 0
        store(returned / packet, data)


def _summary(choices, report):
    day = report["overall"]
    scores = {k: choices[k] for k in ("questions", "correct", "all_three")}
    scores.update({k: day[k] for k in ("episodes", "worker_failures", "service_required", "served",
                                       "cancelled_cleanly")})
    scores["unknown_writes"] = day["triggers"]["unknown_write"]["triggered"]
    expected = dict(questions=6, correct=2, all_three=0, episodes=54, worker_failures=0,
                    service_required=42, served=0, cancelled_cleanly=6, unknown_writes=0)
    if scores != expected or choices["mode"] != "rehearsal" or report["mode"] != "rehearsal":
        raise ValueError("expected the known public rehearsal outcomes")
    return dict(mode="rehearsal", form_policy="first", world_policy="end", counts=scores,
                commitment=choices["commitment"], plan_sha256=report["plan_sha256"],
                report_sha256=digest(report))


def rehearse(root, *, verify=False, contrasts=False):
    """Only the built-in practice items and fixed worker can be used here."""
    root = Path(root)
    bundle, returned = root / "round", root / "returned"
    source = holdout.rehearsal()
    if not verify:
        if not preflight(source, expect_mode="rehearsal")["world_compatible"]:
            raise ValueError("expected compatible public rehearsal materials")
        root.mkdir(parents=True)
        receipt = holdout.freeze(source, bundle)
        _first(bundle, returned)
    else:
        vault = holdout._read(bundle / "admin" / "vault.json")
        if digest(vault["source"]) != digest(source):
            raise ValueError("expected the two public rehearsal groups")
        receipt = holdout._read(bundle / "commitment.json")
    commitment = receipt["commitment"]
    if receipt["mode"] != "rehearsal":
        raise ValueError("not a practice round")
    for packet in ("A.json", "B.json", "C.json"):
        prior = holdout._read(bundle / "forms" / packet)
        for item in prior["items"]:
            item["selection"] = 0
        check(returned / packet, json_bytes(prior))
    choices = holdout.score(bundle, returned, commitment)
    plan = world.plan(bundle, commitment)
    pins = dict(commitment=commitment, plan_sha256=digest(plan))
    if verify:
        check(root / "plan.json", json_bytes(plan))
        report = world.verify(bundle, root / "days", **pins)
    else:
        store(root / "plan.json", plan)
        report = world.run(bundle, root / "plan.json", root / "days", **pins, worker=_END)
    # Waiting until close has the same single-action totals as ending immediately.
    if any(r["actions"] != [{"op": "end"}] for r in read_log(root / "days" / world.LOG)):
        raise ValueError("expected one immediate end per trial")
    summary = _summary(choices, report)
    receipt_path = root / "practice.json"
    path = root / "contrasts.json"
    if contrasts or (verify and ("contrasts_sha256" in holdout._read(receipt_path) or path.exists())):
        result = analyze(bundle, root / "days", **pins, report_sha256=summary["report_sha256"])
        cancellations = [c["metrics"]["clean"]["counts"]["second_only"]
                         for c in result["runs"][0]["conditions"]
                         if (c["first"], c["second"]) == ("standby", "stand_down")]
        if cancellations != [6]:
            raise ValueError("expected six clean cancellations")
        summary["contrasts_sha256"] = digest(result)
        if verify:
            check(path, json_bytes(result))
        else:
            store(path, result)
    if verify:
        check(receipt_path, json_bytes(summary))
    else:
        store(receipt_path, summary)
    return summary


def main(argv=None):
    cli = ReviewParser(description=__doc__)
    cli.add_argument("command", choices=("run", "verify"))
    cli.add_argument("root", type=Path)
    cli.add_argument("--contrasts", action="store_true", help="write or require the household comparisons")
    args = cli.parse_args(argv)
    try:
        data = rehearse(args.root, verify=args.command == "verify", contrasts=args.contrasts)
    except (ValueError, OSError, RuntimeError, LookupError, TypeError, EOFError, OverflowError, zlib.error):
        cli.error("Use a new directory for a public rehearsal or verify its complete archive.")
    print("Public rehearsal", data["counts"])
    print("Report SHA256", data["report_sha256"])


if __name__ == "__main__":
    main()
