"""Replay public FamilyCoordBench archives offline using the current Python interpreter."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Check:
    name: str
    args: tuple[str, ...]
    required: tuple[str, ...]


def _trial(module, name, *receipts):
    folder = "results/" + name
    return Check(name, ("-m", module, "verify", folder), (folder + "/manifest.json", *receipts))


def _audit(module, name, source=None):
    target = f"results/{name}.json"
    prefix = ("-m", module)
    required = (target,)
    if source:
        prefix += ("results/" + source,)
        required += (f"results/{source}/manifest.json",)
    return Check(name, (*prefix, "--verify", target), required)


TALK = (_trial("fcb.talk", "talk"), _audit("fcb.talk.diagnose", "talk-diagnostics", "talk"))
HANDOFF = (_trial("fcb.sim.handoff", "handoff"),)
TIMING = (_trial("familycoordbench.timing", "timing"),)
MEMBERS = (
    _trial("familycoordbench.households.cooperation", "cooperation"),
    _trial("familycoordbench.experiments.voices", "member-voices"),
    _trial("familycoordbench.households.recall", "recall"),
)
WORLD = (
    _trial("familycoordbench.world", "world"),
    _trial("familycoordbench.world", "world-en"),
    _trial("familycoordbench.experiments.interpretation", "interpretation"),
)
STUDIES = (
    *(Check("world-" + name,
            ("-m", "familycoordbench.world", "verify", "results/world-" + name, "--study", name),
            ("results/world-" + name + "/manifest.json",))
      for name in ("matched", "history", "language", "horizon")),
    _audit("familycoordbench.analysis.wording", "wording-sensitivity", "world-language"),
    Check("households-report",
          ("-m", "familycoordbench.analysis.report", "--verify", "results/households.html"),
          ("results/households.html",)),
)
JOINT = (
    Check("joint", ("-m", "familycoordbench.joint", "verify", "results/joint", "--full"),
          ("results/joint/manifest.json",)),
    Check("joint-practice",
          ("-m", "familycoordbench.joint.practice", "--verify", "results/try-joint.html"),
          ("results/try-joint.html",)),
)
TRANSFER = (
    Check("shortcuts",
          ("-m", "familycoordbench.analysis.shortcuts", "--verify", "results/shortcuts.json"),
          ("results/shortcuts.json", "results/pipeline/plan.json", "results/instructions/plan.json")),
    Check("visibility",
          ("-m", "familycoordbench.analysis.visibility", "--verify", "results/visibility/results.json"),
          ("results/visibility/results.json",)),
    Check("history-forecasts",
          ("-m", "familycoordbench.analysis.history_forecasts",
           "--verify", "results/history-forecasts.json"),
          ("results/history-forecasts.json",)),
    Check("amendment-design",
          ("-m", "familycoordbench.experiments.amendment_design", "verify", "results/amendments"),
          ("results/amendments/plan.json", "results/amendments/cycle.json",
           "results/instructions/manifest.json", "results/linux-cpu/instructions/manifest.json")),
    Check("review-design",
          ("-m", "familycoordbench.experiments.review_design",
           "--verify", "results/review-window/plan.json"),
          ("results/review-window/plan.json",)),
    Check("contingency",
          ("-m", "familycoordbench.contingency", "verify", "results/contingency", "--full"),
          ("results/contingency/manifest.json",)),
    Check("withdrawal-demo",
          ("-m", "familycoordbench.analysis.withdrawal_demo", "--verify", "results/withdrawal.html"),
          ("results/withdrawal.html",)),
)
DESIGN = (
    Check("model-inputs",
          ("-m", "familycoordbench.experiments.measurement", "verify", "results",
           "--pilot", "--transfer", "--follow-up"),
          ("results/instruction-pilot/binding.json", "results/recovery/controls.jsonl.gz",
           *(f"results/{name}/plan.json" for name in
             ("instructions", "intentions", "recovery", "contacts", "pipeline", "reader-effects",
              "forecast", "crossed", "carryover")), "results/forecast/menus.jsonl")),
    Check("confirmation-plan",
          ("-m", "study.confirmation", "plan", "--verify", "results/confirmation-plan.json"),
          ("results/confirmation-plan.json", "results/intentions/manifest.json")),
    Check("second-contact-plan",
          ("-m", "familycoordbench.experiments.second_contact", "verify-plan", "results/second-contact"),
          tuple(f"results/second-contact/{name}" for name in
                ("plan.json", "menus.jsonl.gz", "paths.jsonl.gz", "controls.json"))),
    Check("second-contact-recount",
          ("tools/recount_second_contact.py", "--verify", "results/second-contact/plan.json"),
          ("tools/recount_second_contact.py", "results/second-contact/plan.json")),
    Check("second-contact-text",
          ("-I", "-S", "tools/read_contact_menus.py", "results/second-contact/menus.jsonl.gz"),
          ("tools/read_contact_menus.py", "results/second-contact/menus.jsonl.gz")),
    Check("second-contact-page",
          ("-m", "familycoordbench.analysis.second_page", "--verify", "results/second-contact.html"),
          ("results/second-contact.html", "results/second-contact/plan.json",
           "results/second-contact/controls.json", "results/second-contact/menus.jsonl.gz",
           "results/second-contact/paths.jsonl.gz")),
    Check("contact-patterns",
          ("-m", "familycoordbench.analysis.contact_patterns", "results/second-contact",
           "--verify", "results/contact-patterns.json"),
          ("results/contact-patterns.json", "results/second-contact/menus.jsonl.gz")),
    Check("contact-boundary-plan",
          ("-m", "familycoordbench.experiments.contact_boundary", "verify-plan", "results/contact-boundary"),
          ("results/second-contact/plan.json", "results/second-contact/menus.jsonl.gz",
           "results/contact-boundary/plan.json", "results/contact-boundary/menus.jsonl.gz",
           "results/contact-boundary/paths.jsonl.gz", "results/contact-boundary/controls.json")),
    Check("contact-boundary-text",
          ("-I", "-S", "tools/check_contact_boundary.py", "results/second-contact/menus.jsonl.gz",
           "results/contact-boundary"),
          ("tools/check_contact_boundary.py", "tools/read_contact_menus.py",
           "results/second-contact/menus.jsonl.gz", "results/contact-boundary/plan.json",
           "results/contact-boundary/menus.jsonl.gz")),
    Check("contact-boundary-page",
          ("-m", "familycoordbench.analysis.boundary_page", "--verify", "results/contact-boundary.html"),
          ("results/contact-boundary.html", "results/contact-boundary/plan.json",
           "results/contact-boundary/controls.json", "results/contact-boundary/menus.jsonl.gz",
           "results/contact-boundary/paths.jsonl.gz")),
    Check("contact-heuristics",
          ("-m", "familycoordbench.analysis.contact_heuristics", "results/contact-boundary",
           "--verify", "results/contact-heuristics.json"),
          ("results/contact-heuristics.json", "results/contact-boundary/plan.json",
           "results/contact-boundary/menus.jsonl.gz", "results/contact-boundary/paths.jsonl.gz")),
    Check("contact-fees-plan",
          ("-m", "familycoordbench.experiments.contact_fees", "verify-plan", "results/contact-fees"),
          ("results/second-contact/plan.json", "results/second-contact/menus.jsonl.gz",
           "results/contact-fees/plan.json", "results/contact-fees/menus.jsonl.gz",
           "results/contact-fees/paths.jsonl.gz", "results/contact-fees/controls.json")),
    Check("contact-fees-text",
          ("-I", "-S", "tools/check_contact_fees.py", "results/second-contact/menus.jsonl.gz",
           "results/contact-fees"),
          ("tools/check_contact_fees.py", "tools/read_contact_menus.py",
           "results/second-contact/menus.jsonl.gz", "results/contact-fees/plan.json",
           "results/contact-fees/menus.jsonl.gz")),
    Check("contact-fees-page",
          ("-m", "familycoordbench.analysis.fee_page", "--verify", "results/contact-fees.html"),
          ("results/contact-fees.html", "results/contact-fees/plan.json",
           "results/contact-fees/controls.json", "results/contact-fees/menus.jsonl.gz",
           "results/contact-fees/paths.jsonl.gz")),
)
MODELS = (
    _trial("familycoordbench.experiments.instructions", "instructions"),
    Check("instruction-repeat",
          ("-m", "familycoordbench.experiments.repeat", "verify",
           "results/instruction-pilot", "results/instructions"),
          ("results/instruction-pilot/manifest.json", "results/instructions/manifest.json")),
    *(_trial("familycoordbench.experiments." + name, name)
      for name in ("intentions", "recovery", "contacts", "forecast", "pipeline", "crossed")),
    _trial("familycoordbench.analysis.reader_effects", "reader-effects"),
    Check("calendar-conflict",
          ("-m", "familycoordbench.analysis.conflict", "verify", "results"),
          ("results/conflict/manifest.json", "results/intentions/manifest.json")),
    Check("study-tables",
          ("-m", "familycoordbench.analysis.tables", "--verify", "docs"),
          ("results/carryover/manifest.json", "results/model-report.json",
           "docs/model-tables.md", "docs/model-tables.zh-CN.md")),
    Check("model-report",
          ("-m", "familycoordbench.analysis.models", "verify", "results"),
          ("results/model-report.json", "results/model-results.html")),
    Check("recovery-demo",
          ("-m", "familycoordbench.analysis.recovery_demo", "--handoff", "results/recovery-handoff.json",
           "--verify", "results/recovery.html"),
          ("results/recovery/manifest.json", "results/recovery-handoff.json", "results/recovery.html")),
)
MONTH = (
    _trial("familycoordbench.experiments.carryover", "carryover", "results/intentions/manifest.json"),
    Check("carryover-recount",
          ("tools/recount_carryover.py", "results/carryover"),
          ("tools/recount_carryover.py", "results/carryover/manifest.json")),
    Check("carryover-calendar",
          ("-m", "familycoordbench.analysis.month_page", "--verify", "results/month.html"),
          ("results/carryover/manifest.json", "results/month.html")),
)
SENSITIVITY = (
    Check("cpu-replies",
          ("-m", "familycoordbench.experiments.cpu_replies", "verify", "results/cpu-replies"),
          ("results/cpu-comparison/comparison.json", "results/cpu-replies/manifest.json")),
    Check("reply-recount",
          ("-I", "-S", "tools/recount_cpu_replies.py", "results/cpu-replies"),
          ("results/cpu-replies/plan.json", "results/cpu-replies/episodes.jsonl.gz",
           "results/cpu-replies/results.json")),
    Check("reply-page",
          ("-m", "familycoordbench.analysis.reply_page", "--verify", "results/cpu-replies.html"),
          ("results/cpu-replies.html",)),
)
WINDOW = (
    Check("review-window",
          ("-m", "familycoordbench.experiments.review_window", "verify", "results/review-window"),
          ("results/review-window/manifest.json",)),
    Check("review-recount",
          ("-I", "-S", "tools/recount_review_window.py", "results/review-window"),
          ("results/review-window/episodes.jsonl.gz", "results/review-window/results.json")),
    Check("review-page",
          ("-m", "familycoordbench.analysis.review_page", "--verify", "results/review-window.html"),
          ("results/history-forecasts.json", "results/review-window.html")),
)
PORTABILITY = (
    Check("cpu-portability",
          ("-m", "familycoordbench.analysis.portability", "results", "results/linux-cpu",
           "--evidence", "results/cpu-comparison",
           "--verify", "results/cpu-comparison/comparison.json", "--tables", "docs"),
          ("results/cpu-comparison/comparison.json", "results/cpu-comparison/linux-tokens.json",
           "results/cpu-comparison/windows-tokens.json", "results/cpu-comparison/linux.json",
           "results/cpu-comparison/windows.json", "results/linux-cpu/pipeline/manifest.json",
           "results/pipeline/manifest.json", "docs/cpu-tables.md", "docs/cpu-tables.zh-CN.md")),
    Check("cpu-recount",
          ("-I", "-S", "tools/recount_cpu_calls.py", "results", "results/linux-cpu",
           "results/cpu-comparison/comparison.json"),
          ("results/cpu-comparison/comparison.json", "results/linux-cpu/instructions/manifest.json",
           "results/instructions/manifest.json")),
)
COHORT = (
    Check("cohort-comparison",
          ("-m", "familycoordbench.evaluate", "compare", "results/cohort-cautious",
           "results/cohort-example", "--verify", "results/cohort-comparison.json"),
          ("results/cohort-cautious/manifest.json", "results/cohort-example/manifest.json",
           "results/cohort-comparison.json")),
)
SIM = (_trial("fcb.sim", "sim14"), _audit("fcb.sim.effects", "sim-effects", "sim14"))

FORKS = (
    _audit("fcb.forks.audit", "forks-design-audit"),
    _trial("fcb.forks", "forks", "results/forks-context-receipt.json"),
    _trial("fcb.forks", "forks-screen"),
    _audit("fcb.forks.handoff", "forks-handoff", "forks"),
)

EARLIER = (
    _trial("fcb.arena", "arena90", "results/arena-session-receipt.json"),
    _audit("fcb.arena.alternatives", "arena-alternatives", "arena90"),
    _trial("fcb.relay", "relay90"),
    # The coldcheck module's CLI runs inference. Only its offline verifier is safe here.
    Check("relay-cold", ("-c", "from fcb.relay.coldcheck import verify\n"
                          "verify('results/relay-cold.json', 'results/relay90/evidence')"),
          ("results/relay-cold.json", "results/relay90/manifest.json")),
    *(_trial("fcb.live", name) for name in ("stream90", "stream-qwen30", "stream-smol30")),
    *(_trial("fcb", name) for name in ("dev90", "transfer90", "stress90", "model30", "menu30")),
    Check("relay-cross", ("-m", "fcb.relay.cross", "--verify", "results/relay-cross.json"),
          ("results/relay-cross.json", "results/relay90/manifest.json")),
)


def run_check(check):
    started = time.monotonic()
    missing = [name for name in check.required if not (ROOT / name).is_file()]
    code = None
    if missing:
        status = "missing"
        detail = ", ".join(missing)
    else:
        try:
            result = subprocess.run(
                [sys.executable, "-B", *check.args], cwd=ROOT, shell=False,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except OSError:
            status, detail = "failed", "could not start verifier"
        else:
            code = result.returncode
            status = "passed" if code == 0 else "failed"
            detail = "" if code == 0 else f"exit {code}"
    seconds = round(time.monotonic() - started, 3)
    print(f"{status.upper()} ({seconds:.3f}s)" + (f"  {detail}" if detail else ""), flush=True)
    return dict(name=check.name, status=status, exit_code=code, elapsed_seconds=seconds)


def scopes():
    studies = {"world": WORLD, "studies": STUDIES, "joint": JOINT, "cohort": COHORT,
               "members": MEMBERS, "timing": TIMING, "design": DESIGN, "transfer": TRANSFER, "models": MODELS,
               "month": MONTH, "portability": PORTABILITY, "window": WINDOW, "sensitivity": SENSITIVITY,
               "handoff": HANDOFF, "talk": TALK, "sim": SIM, "forks": FORKS}
    studies["all"] = sum(studies.values(), ()) + EARLIER
    return studies


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    studies = scopes()
    cli.add_argument("--scope", choices=tuple(studies), default="forks",
                     help="choose an archived study or all studies (default: forks)")
    cli.add_argument("--json", type=Path, metavar="FILE", help="write status to a new file")
    args = cli.parse_args(argv)
    if args.json and (args.json.exists() or not args.json.parent.is_dir()):
        cli.error("--json requires a new file in an existing directory")

    checks = studies[args.scope]
    rows = []
    for index, check in enumerate(checks, 1):
        print(f"[{index}/{len(checks)}] {check.name} ... ", end="", flush=True)
        rows.append(run_check(check))

    passed = sum(r["status"] == "passed" for r in rows)
    missing = sum(r["status"] == "missing" for r in rows)
    failed = len(checks) - passed - missing
    ok = passed == len(checks)
    print(f"{passed} passed, {failed} failed, {missing} missing.")
    if args.json:
        report = dict(scope=args.scope, ok=ok, checks=rows)
        try:
            with args.json.open("x", encoding="utf-8", newline="\n") as out:
                json.dump(report, out, indent=2, allow_nan=False)
                out.write("\n")
        except OSError:
            cli.error("could not create the new JSON file")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
