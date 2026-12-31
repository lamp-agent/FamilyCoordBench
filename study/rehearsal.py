"""Check the two public practice groups from blank forms through day-by-day replay."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from familycoordbench.records import check, digest, json_bytes, store
from . import holdout, holdout_world as world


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


def rehearse(root, *, verify=False):
    """Only the built-in practice items and fixed worker can be used here."""
    root = Path(root)
    bundle, returned = root / "round", root / "returned"
    source = holdout.rehearsal()
    if not verify:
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
        summary = _summary(choices, report)
        check(root / "practice.json", json_bytes(summary))
    else:
        store(root / "plan.json", plan)
        report = world.run(bundle, root / "plan.json", root / "days", **pins, worker=_END)
        summary = _summary(choices, report)
        store(root / "practice.json", summary)
    return summary


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("run", "verify"))
    cli.add_argument("root", type=Path)
    args = cli.parse_args(argv)
    try:
        data = rehearse(args.root, verify=args.command == "verify")
    except (ValueError, OSError, RuntimeError, KeyError, IndexError, TypeError, EOFError) as error:
        cli.error(str(error))
    print("Public rehearsal", data["counts"])
    print("Report SHA256", data["report_sha256"])


if __name__ == "__main__":
    main()
