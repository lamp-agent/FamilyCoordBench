"""Re-tokenize all three sealed contact questionnaires with four local GGUF vocabularies."""

from __future__ import annotations

import argparse
import json
import sys
import zlib
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from familycoordbench.analysis import boundary_view, fee_view, second_cards
from familycoordbench.experiments import (
    boundary_cards,
    contact_fees,
    contacts,
    runtime,
    second_contact,
)
from familycoordbench.records import check, create, digest, encode, json_bytes, read_log
from tools import check_tokenization as checker

PANELS = {
    "second-contact": (second_contact, second_cards.PLAN),
    "contact-boundary": (boundary_cards, boundary_view.PLAN),
    "contact-fees": (contact_fees, fee_view.PLAN),
}


def read_study(folder, study, pin):
    spec = json.loads((folder / "plan.json").read_bytes())
    if digest(spec) != pin or spec["protocol"] != study.PROTOCOL:
        raise ValueError("expected the published contact plan")
    check(folder / "plan.json", json_bytes(spec))
    menus = list(read_log(folder / "menus.jsonl.gz"))
    if (
        digest(menus) != spec["menus_sha256"]
        or len(menus) != spec["menus"]
        or any(digest(m["prompt"]) != m["id"] for m in menus)
        or len({m["id"] for m in menus}) != len(menus)
    ):
        raise ValueError("different prompt list")
    if not (folder / "manifest.json").is_file():
        raise ValueError("expected sealed measurements")
    return spec, menus


def inspect_panel(folder, model, study, vocab, version):
    spec, menus = read_study(folder, study, PANELS[folder.name][1])
    log = checker._Replay(folder, model, spec, contacts.CONFIG, vocab, version)
    try:
        for row in menus:
            log.choose(row["prompt"], spec["labels"])
    except checker._EndOfPrefix as error:
        raise ValueError("incomplete contact readings") from error
    log.complete()
    if log.audit.count != len(menus) or log.counts["reused"]:
        raise ValueError("expected a fresh choice for every question")
    return log.audit, True


def collect(root, weights_root=None):
    """Read only local weights. The output contains neither local paths nor prompts."""
    root = Path(root)
    directory = Path(weights_root) if weights_root is not None else runtime.LOCAL
    seals = {name: (root / name / "manifest.json").read_bytes() for name in PANELS}
    rows = []
    for model in contacts.MODELS:
        with checker.vocabulary(model, directory) as (vocab, version):
            studies = {
                name: checker.check_study(
                    root / name,
                    model,
                    study,
                    vocab,
                    version,
                    complete=True,
                    inspect=inspect_panel,
                )
                for name, (study, _) in PANELS.items()
            }
        if not all(s["sealed"] and s["complete"] for s in studies.values()):
            raise ValueError("expected complete sealed contact readings")
        rows.append({"model": model, "studies": studies})
    for name, raw in seals.items():
        check(root / name / "manifest.json", raw)
    return rows


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "root", type=Path, help="parent directory containing the three sealed studies"
    )
    cli.add_argument(
        "--weights", type=Path, help="local GGUF root used by tools/weights.py"
    )
    target = cli.add_mutually_exclusive_group(required=True)
    target.add_argument("--out", type=Path)
    target.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    try:
        rows = collect(args.root, args.weights)
        data = b"".join(encode(row) + b"\n" for row in rows)
        if args.out:
            create(args.out, data)
        else:
            check(args.verify, data)
    except (
        ImportError,
        OSError,
        ValueError,
        RuntimeError,
        TypeError,
        LookupError,
        EOFError,
        OverflowError,
        zlib.error,
    ) as error:
        cli.error(str(error) if isinstance(error, ValueError) else type(error).__name__)
    for row in rows:
        print(
            row["model"],
            sum(s["records"] for s in row["studies"].values()),
            "prompts",
            sum(s["input_tokens"] for s in row["studies"].values()),
            "input tokens",
        )


if __name__ == "__main__":
    main()
