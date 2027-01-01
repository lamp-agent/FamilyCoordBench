"""Validate ten vocabulary-check JSON lines against a complete five-study run.

Keep the actual per-checkpoint receipts. The action only collects and verifies
evidence produced by tools/check_tokenization.py or tools/cpu_run.py tokens.
"""

from __future__ import annotations

import argparse
import json
import zlib
from pathlib import Path

from ..experiments.recovery import MODELS as ACTORS
from ..records import check, json_bytes, store
from . import portability, replicates
from .models import MODELS


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate key in vocabulary receipt")
        obj[key] = value
    return obj


def _load(path):
    items = {}
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        row = json.loads(line, object_pairs_hook=_unique)
        if not isinstance(row, dict) or row.keys() != {"model", "studies"}:
            raise ValueError("expected model and studies on each line")
        alias, studies = row["model"], row["studies"]
        if alias not in MODELS or alias in items:
            raise ValueError("duplicate or unknown model")
        expected = set(replicates.STUDIES if alias in ACTORS else replicates.DEFAULT)
        if not isinstance(studies, dict) or studies.keys() != expected:
            raise ValueError(f"{alias} has the wrong set of studies")
        for name, evidence in studies.items():
            if (
                not isinstance(evidence, dict)
                or evidence.get("sealed") is not True
                or evidence.get("complete") is not True
            ):
                raise ValueError(
                    f"{alias}/{name} requires a complete and sealed vocabulary run"
                )
        items[alias] = studies
    if items.keys() != set(MODELS):
        raise ValueError("expected one vocabulary receipt per model")
    return items


def collect(root, source):
    """Recheck the study seals and the actual input digests before saving."""
    root = Path(root)
    receipts = _load(source)
    environments = set()
    for name in replicates.STUDIES:
        plan, _, digest, results = replicates._verified(root / name, name)
        aliases = {alias for alias, studies in receipts.items() if name in studies}
        if aliases != set(json.loads(plan)["models"]):
            raise ValueError(f"{name} roster differs from the plan")
        for alias in sorted(aliases):
            _, expected, environment = portability._archive_inputs(
                root, name, alias, digest, results[alias]["cost"]
            )
            if json_bytes(receipts[alias][name]) != json_bytes(expected):
                raise ValueError(
                    f"{alias}/{name} vocabulary receipt disagrees with the sealed run"
                )
            environments.add(environment)
    portability._single_environment(environments)
    return receipts


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "root", type=Path, help="directory containing the five sealed studies"
    )
    cli.add_argument(
        "receipts", type=Path, help="UTF-8 JSON Lines from a complete vocabulary check"
    )
    output = cli.add_mutually_exclusive_group(required=True)
    output.add_argument("--out", type=Path)
    output.add_argument("--verify", type=Path)
    args = cli.parse_args(argv)
    try:
        if args.out is not None and args.out.exists():
            raise FileExistsError("choose a new output file")
        data = collect(args.root, args.receipts)
        if args.out is not None:
            store(args.out, data)
        else:
            check(args.verify, json_bytes(data))
    except (ValueError, KeyError, TypeError, OSError, EOFError, zlib.error) as error:
        cli.error(str(error))
    print(f"{len(data)} models, {sum(map(len, data.values()))} verified study receipts")


if __name__ == "__main__":
    main()
