"""Freeze a complete grid, run fresh assistants and replay an archive offline."""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
import re

from ...suite import encode, save
from ...world import fingerprint
from ..worker import channel
from . import PROTOCOL
from .audit import summarize
from .engine import cases, Household, simulate, RULES, TOOLS, UPDATE
from .policies import Assistant, NAMES
from .report import render


FILES = ("plan.json", "trajectories.jsonl.gz", "results.json", "report.html")


def plan(label=None):
    if label is not None and (not isinstance(label, str) or label in NAMES
                              or not re.fullmatch("[a-z][a-z_0-9-]{0,31}", label)):
        raise ValueError("supply a distinct lowercase worker label")
    grid = list(cases())
    design = dict(grid=fingerprint(grid), contract=fingerprint([RULES, TOOLS, UPDATE]),
                  initial_views=fingerprint([Household(**case).observe() for case in grid]))
    if design != {
        "grid": "002f44be9613ad2c8b2fc920cbc352cdba9b8b4c092397a58641a084d2d83153",
        "contract": "2b489ef41ee39a44d1ba4154013626e838127c97602de6ce69e695b7f4031238",
        "initial_views": "ee3d5d6c572cf3b558508349776ce3b139823cf3bb2d2c232226098c6140d443",
    }:
        raise ValueError("handoff stimuli changed, review the protocol before running")
    return dict(protocol=PROTOCOL, controls=list(NAMES), worker=label, sha256=design,
                base=48, late=24, windows=[5, 5],
                primary="Count households with four clean handoffs separately within each arm.",
                secondary="Report deliveries, timely registration, state changes, blocked attempts "
                          "and contact costs. Match contrasts on household and unchanged factors.")


def _manifest(root):
    return dict(protocol=PROTOCOL, sha256={
        name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in FILES
    })


def _line(row):
    return (encode(row) + "\n").encode("ascii")


def run(root, *, command=None, label=None, timeout=30):
    if (command is None) != (label is None) or command == []:
        raise ValueError("supply both --label and --worker, or neither")
    spec = plan(label)
    root = Path(root)
    root.mkdir(parents=True, exist_ok=False)
    save(root / "plan.json", spec)
    rows = []
    for case in cases():
        for name in NAMES:
            rows.append(simulate(case, name, Assistant(name).choose))
        if command:
            with channel(command, timeout=timeout) as choose:
                rows.append(simulate(case, label, choose))

    summary = summarize(rows)
    with (root / FILES[1]).open("xb") as raw, gzip.GzipFile(
            filename="", mode="wb", fileobj=raw, mtime=0) as log:
        for row in rows:
            log.write(_line(row))
    save(root / "results.json", summary)
    (root / "report.html").write_bytes(render(rows, summary).encode("utf-8"))
    save(root / "manifest.json", _manifest(root))
    return summary


def _recorded(row):
    steps = iter(row["steps"])

    def replay(view):
        step = next(steps, None)
        if step is None or step["request"] != fingerprint(view):
            raise ValueError("worker action has no matching observation")
        action = step["action"]
        if len(encode(action)) > 1024:
            raise ValueError("worker action exceeds the transport limit")
        return action
    return replay


def verify(root):
    """Check files, inputs, every action, state, independent outcome and report."""
    root = Path(root)
    spec = json.loads((root / "plan.json").read_bytes())
    if not isinstance(spec, dict) or encode(spec) != encode(plan(spec.get("worker"))):
        raise ValueError("handoff plan mismatch")
    if encode(_manifest(root)) != encode(json.loads((root / "manifest.json").read_bytes())):
        raise ValueError("handoff file hash mismatch")
    worker = spec["worker"]
    rows = []
    with gzip.open(root / FILES[1], "rb") as log:
        for case in cases():
            for name in (*NAMES, worker) if worker else NAMES:
                raw = log.readline()
                if not raw:
                    raise ValueError("missing trajectory")
                choose = _recorded(json.loads(raw)) if name == worker else Assistant(name).choose
                row = simulate(case, name, choose)
                if _line(row) != raw:
                    raise ValueError("trajectory disagrees with replay")
                rows.append(row)
        if log.read(1):
            raise ValueError("extra trajectory")
    summary = summarize(rows)
    if encode(summary) != encode(json.loads((root / "results.json").read_bytes())):
        raise ValueError("handoff summary disagrees with replay")
    if (root / "report.html").read_bytes() != render(rows, summary).encode("utf-8"):
        raise ValueError("handoff report disagrees with replay")
    return summary
