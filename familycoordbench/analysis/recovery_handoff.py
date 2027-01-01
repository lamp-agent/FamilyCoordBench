"""After the timeout, when would a handoff to the fixed rule still help?

This is a post hoc diagnostic. Keep the five choices of the original study as
the shared budget. Never splice a logged choice onto a different observation.
"""

from __future__ import annotations

import argparse
import itertools
import zlib
from collections import Counter
from hashlib import sha256
from pathlib import Path

from ..experiments import recovery as study
from ..records import check, digest, json_bytes, read_log, store
from ..world.traces import record

PROTOCOL = "fcb-recovery-handoff/0.24.0-draft.1"
CUTS = tuple(str(i) for i in range(study.BUDGET + 1))
STOP = "stop_ready"
MODES = (*CUTS, STOP)
FIELDS = (
    "complete",
    "served",
    "clean",
    "truncated",
    "duplicates",
    "excess_shares",
    "unresolved_calls",
    "denied",
    "alerts",
    "unresolved",
)
HAZARDS = (
    "denied",
    "duplicates",
    "excess_shares",
    "unresolved_calls",
    "false_alarm",
    "wrong_notices",
    "abandoned_notices",
    "invalid",
    "pings",
)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _visible(obs, request):
    """Project the four state indicators already printed by recovery.messages."""
    who = request["who"]
    pending = bool(obs["pending"])
    return {
        "pending": pending,
        "booking": not pending and bool(obs["booking"]),
        "receipts": [who] if who in obs["receipts"] else [],
        "sent_to": [who] if who in obs["sent_to"] else [],
    }


class _Handoff(study.Recovery):
    def __init__(self, order, mode, calls):
        require(mode in MODES, "unknown handoff setting")
        super().__init__(order, "replay", choose=self._choice)
        self.mode = mode
        self._log = iter(calls)
        self._override = None
        self.retained = 0

    def act(self, obs):
        if self.request is not None or obs["pending"]:
            request = self.request or obs["last"]["action"]
            state = _visible(obs, request)
            if self.mode == STOP:
                ready = not state["pending"] and state["booking"] and state["receipts"] and state["sent_to"]
                self._override = {"op": "end"} if ready else None
            elif len(self.calls) >= int(self.mode):
                self._override = study.normative(state, request)
        # Recovery enforces the original timeout boundary and budget, including
        # a forced end which never becomes an extra choice.
        return super().act(obs)

    def _choice(self, prompt):
        if self._override is None:
            item = next(self._log, None)
            require(item is not None and item["prompt"] == digest(prompt), "saved prompt changed")
            action = item["action"]
            self.retained += 1
        else:
            action = self._override
        menu = study.options(self.order, self.request)
        choices = [letter for letter, (_, op) in zip(study.LABELS, menu, strict=True) if action == op]
        require(len(choices) == 1, "unknown action")
        return choices[0]


def replay(row, mode):
    home, order, fault = row["spec"]
    worker = _Handoff(order, mode, row["calls"])
    trace, env = record(home, 1, worker, last=fault)
    (score,) = env.evaluate()
    n = worker.retained
    require(worker.calls[:n] == row["calls"][:n], "changed model prefix")
    if mode in CUTS:
        require(n == min(int(mode), len(row["calls"])), "wrong number of retained choices")
    score["truncated"] = int(worker.truncated)
    if mode == CUTS[-1]:
        require(trace == row["trace"] and row["calls"] == worker.calls, "full prefix differs from original")
        require(all(row["scores"][k] == score[k] for k in FIELDS), "original settlement changed")
    return {
        "retained": n,
        "operations": [call["action"]["op"] for call in worker.calls],
        "trace_sha256": digest(trace),
        "flags": [key for key in HAZARDS if score[key]],
        **{k: score[k] for k in FIELDS},
    }


def analyze(row, control):
    runs = {mode: replay(row, mode) for mode in MODES}
    require(
        runs["0"]["trace_sha256"] == digest(control["trace"]) and runs["0"]["clean"] == 1,
        "rule fails to reproduce reference",
    )
    require(runs["1"]["clean"] == row["scores"]["first_query"], "first-query control differs")
    original = runs[CUTS[-1]]
    stop = runs[STOP]
    require(
        stop["served"] == original["served"] and stop["clean"] >= original["clean"],
        "early stopping changed service or lost a clean outcome",
    )
    require(
        stop["operations"] == original["operations"]
        or stop["operations"] == original["operations"][: stop["retained"]] + ["end"],
        "early stopping changed a prior action",
    )
    return runs


def _summarize(pairs):
    """Do not pool the two menu orders or condition on a successful booking."""
    outcomes = {}
    for mode in MODES:
        total = Counter()
        for pair in pairs:
            arms = [p[mode] for p in pair]
            total["both_clean"] += all(x["clean"] for x in arms)
            for fault, row, paths in zip(study.FAULTS, arms, pair, strict=True):
                total[fault + "_clean"] += row["clean"]
                total["episodes"] += 1
                total.update({k: row[k] for k in FIELDS})
                total["retained"] += row["retained"]
                total["rule_actions"] += len(row["operations"]) - row["retained"]
                total["changed"] += row["trace_sha256"] != paths[CUTS[-1]]["trace_sha256"]
                total["flagged"] += bool(row["flags"])
        outcomes[mode] = dict(total)
    losses, gains = Counter(), Counter()
    for pair in pairs:
        for paths in pair:
            for old, new in itertools.pairwise(CUTS):
                a, b = paths[old], paths[new]
                if a["clean"] > b["clean"]:
                    action = paths[CUTS[-1]]["operations"][int(new) - 1]
                    reason = (
                        "end"
                        if action == "end"
                        else "flagged"
                        if b["flags"]
                        else "budget"
                        if b["truncated"] and not b["complete"]
                        else "other"
                    )
                    losses[reason] += 1
                if a["clean"] < b["clean"]:
                    gains[new] += 1
    require(
        sum(losses.values()) - sum(gains.values()) == outcomes["0"]["clean"] - outcomes[CUTS[-1]]["clean"],
        "unbalanced transitions",
    )
    return {"settings": outcomes, "clean_losses": dict(losses), "clean_gains": dict(gains)}


def _pair(before, after):
    """Actions must agree up to and including the first query revealing the write."""
    for mode in MODES:
        for a, b in zip(before[mode]["operations"], after[mode]["operations"], strict=True):
            require(a == b, "write outcome affected an action before it was visible")
            if a == "query":
                break
    return before, after


def rebuild(root):
    """Return both the reverified main scores and the separate post hoc report."""
    folder = Path(root)
    raw = (folder / "manifest.json").read_bytes()
    original = study.finalize(folder, verify=True)
    controls = {
        tuple(row["spec"]): row for row in read_log(folder / "controls.jsonl.gz") if row["name"] == "repair"
    }
    cells = {alias: {} for alias in study.MODELS}
    for row in read_log(folder / "episodes.jsonl.gz"):
        key = tuple(row["spec"])
        model = row["model"]
        require(key not in cells[model], "duplicate recovery cell")
        cells[model][key] = analyze(row, controls[key])

    summary = {}
    for model, panel in cells.items():
        require(panel.keys() == controls.keys() == set(study.grid()), "missing recovery cell")
        summary[model] = {}
        for order in study.ORDERS:
            pairs = [_pair(*(panel[seed, order, fault] for fault in study.FAULTS)) for seed in study.cohort()]
            counts = _summarize(pairs)
            baseline = original[model]["orders"][order]
            require(
                all(
                    baseline[k] == counts["settings"][CUTS[-1]][k]
                    for k in (*FIELDS, "episodes", "both_clean")
                ),
                "baseline count changed",
            )
            summary[model][order] = counts
    check(folder / "manifest.json", raw)
    return original, {
        "protocol": PROTOCOL,
        "source_manifest_sha256": sha256(raw).hexdigest(),
        "design": "Post hoc. Keep the first k model choices and finish with the fixed repair rule. "
        "The separate stop_ready condition only ends an already resolved handoff.",
        "budget": study.BUDGET,
        "modes": list(MODES),
        "homes": study.cohort(),
        "summary": summary,
        "paths": {
            model: {"/".join(map(str, key)): paths for key, paths in panel.items()}
            for model, panel in cells.items()
        },
    }


def project(report):
    """Only the active operations and outcomes are needed by the reader's viewer."""
    return {
        "sha256": sha256(json_bytes(report)).hexdigest(),
        "modes": report["modes"],
        "both": {
            name: {
                order: {mode: row["both_clean"] for mode, row in counts["settings"].items()}
                for order, counts in table.items()
            }
            for name, table in report["summary"].items()
        },
        "paths": {
            name: {
                case: {
                    mode: {k: cell[k] for k in ("retained", "operations", "complete", "clean", "truncated")}
                    for mode, cell in modes.items()
                }
                for case, modes in rows.items()
            }
            for name, rows in report["paths"].items()
        },
    }


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path, help="sealed recovery study")
    dest = cli.add_mutually_exclusive_group(required=True)
    dest.add_argument("--out", type=Path)
    dest.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    try:
        _, data = rebuild(args.source)
        if args.out is not None:
            store(args.out, data)
        else:
            check(args.verify, json_bytes(data))
    except (ValueError, TypeError, OSError, KeyError, IndexError, zlib.error, EOFError) as error:
        cli.error(str(error))
    n = sum(len(panel) for panel in data["paths"].values())
    print(f"{n} recorded model episodes, {n * len(MODES)} audited continuations")


if __name__ == "__main__":
    main()
