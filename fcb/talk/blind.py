"""Two-wave blind packets. Run at the study desk, never in a reviewer session."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

from . import PROTOCOL
from .generate import load, MODELS
from .protocol import cases, visible
from ..world import fingerprint
from ..suite import encode

GROUPS = {"panel_a": ("a1", "a2"), "panel_b": ("b1", "b2")}


def dialogues(folder):
    rows, usage = [], {}
    for model in MODELS:
        table, usage[model] = load(Path(folder)/model, model)
        for i, case in enumerate(cases()):
            first, second = table[2*i:2*i+2]
            rows.append(dict(case, id=model+"-"+case["id"], writer=model,
                             first=first["raw"], second=second["raw"]))
    return rows, usage


def requests(rows, turn, reader):
    """One occurrence of each visible text per wave. No row IDs in worker inputs."""
    unique = {fingerprint(v): v for v in (visible(d, turn) for d in rows)}
    return sorted(unique.values(), key=lambda item: fingerprint([PROTOCOL, reader, turn, item]))


def packets(rows, wave):
    for panel, groups in GROUPS.items():
        ordered = requests(rows, wave, panel)
        for index, group in enumerate(groups):
            yield group, ordered[index::len(groups)]


def _packet(items):
    return "".join(f"{i:02d} {json.dumps(v, ensure_ascii=False)}\n"
                   for i, v in enumerate(items, 1)).encode("utf8")


def _bytes(obj):
    return (encode(obj)+"\n").encode("ascii")


def prepare(rows, dest, wave):
    if wave == 2:
        inspect(rows, dest, 1)
    folder = Path(dest)/f"wave{wave}"
    folder.mkdir(parents=True, exist_ok=False)
    for group, items in packets(rows, wave):
        (folder/(group+".txt")).write_bytes(_packet(items))


def stamp(rows, wave, votes, previous):
    checks = {}
    for group, items in packets(rows, wave):
        labels = votes.get(group)
        if (not isinstance(labels, str) or len(labels) != len(items)
                or any(c not in "BNU" for c in labels)):
            raise ValueError(f"{group}: expected {len(items)} B/N/U choices")
        checks[group] = fingerprint(items)
    if votes.keys() != checks.keys():
        raise ValueError("unexpected panel")
    return dict(protocol=PROTOCOL, wave=wave, packets=checks, votes=votes,
                previous_sha256=fingerprint(previous) if previous else None)


def inspect(rows, dest, wave=2):
    """Rebuild the packets in memory and require an exact, chained receipt."""
    previous = None
    for t in range(1, wave+1):
        data = (Path(dest)/f"wave{t}.json").read_bytes()
        obj = json.loads(data)
        if not isinstance(obj, dict) or not isinstance(obj.get("votes"), dict):
            raise ValueError("missing votes")
        previous = stamp(rows, t, obj["votes"], previous)
        if _bytes(previous) != data:
            raise ValueError("different packets or previous votes")
    return previous


def seal(rows, dest, wave):
    previous = inspect(rows, dest, 1) if wave == 2 else None
    folder, votes = Path(dest)/f"wave{wave}", {}
    for group, items in packets(rows, wave):
        if (folder/(group+".txt")).read_bytes() != _packet(items):
            raise ValueError("changed reading packet")
        raw = (folder/(group+".answers")).read_text(encoding="utf8")
        votes[group] = re.sub("[ \r\n\t]", "", raw)
    receipt = stamp(rows, wave, votes, previous)
    with (Path(dest)/f"wave{wave}.json").open("xb") as out:
        out.write(_bytes(receipt))
    print("sealed", wave, fingerprint(receipt))


def expand(rows, dest):
    """Assign the same vote to all duplicates within each wave."""
    choices = {panel: {} for panel in GROUPS}
    for t in (1, 2):
        votes = inspect(rows, dest, t)["votes"]
        for group, items in packets(rows, t):
            panel = next(p for p, g in GROUPS.items() if group in g)
            for item, code in zip(items, votes[group], strict=True):
                choices[panel][t, fingerprint(item)] = code
    return {d["id"]: {panel: "".join(index[t, fingerprint(visible(d, t))] for t in (1, 2))
                      for panel, index in choices.items()} for d in rows}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("step", choices=("prepare", "seal"))
    cli.add_argument("wave", type=int, choices=(1, 2))
    cli.add_argument("voices", type=Path)
    cli.add_argument("dest", type=Path)
    args = cli.parse_args()
    rows, _ = dialogues(args.voices)
    (prepare if args.step == "prepare" else seal)(rows, args.dest, args.wave)
    print({g: len(items) for g, items in packets(rows, args.wave)})


if __name__ == "__main__":
    main()
