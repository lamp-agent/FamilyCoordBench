"""Re-tokenize every Relay prompt with the local GGUFs, without scoring logits."""
from __future__ import annotations

import argparse
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

from . import infer
from .protocol import MODELS
from .readers import load_scores
from ..suite import encode
from ..world import fingerprint


def _audit(model, rows):
    llm, _ = infer.load(model, threads=4)
    previous = []
    total = reused = 0
    try:
        for index, row in enumerate(rows, 1):
            prompt = row["prompt"]
            ids, labels = infer.tokenize(llm, prompt)
            # The reusable prefix ends at the colon, before the member's text.
            shared = prompt.partition("\nMember: ")[0] + "\nMember:"
            prefix = llm.tokenize(shared.encode("utf-8"), add_bos=False, special=True)
            n = len(prefix)
            retain = n if previous[:n] == prefix == ids[:n] else 0
            expected = dict(tokens_sha256=fingerprint(ids), label_ids=labels,
                            input_tokens=len(ids), reused_tokens=retain)
            for field, value in expected.items():
                if row[field] != value:
                    raise ValueError(f"{model} row {index}: {field} mismatch")
            total += len(ids)
            reused += retain
            previous = ids
    finally:
        llm.close()
    return dict(trials=len(rows), input_tokens=total, reused_tokens=reused)


def verify(evidence_folder):
    """Check the full ordered evidence grids, loading one model at a time."""
    grids = {m: load_scores(evidence_folder, m)[0] for m in MODELS}
    models = {m: _audit(m, rows) for m, rows in grids.items()}
    return dict(models=models, trials=sum(item["trials"] for item in models.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence", required=True, type=Path)
    args = cli.parse_args()
    # Some llama.cpp builds log model details even with verbose=False.
    with redirect_stderr(StringIO()):
        summary = verify(args.evidence)
    print(encode(summary))
