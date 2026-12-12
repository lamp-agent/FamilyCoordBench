"""Optional audit of every recorded token sequence with the pinned GGUF vocabulary."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .gguf import _backend, _weights, TEMPLATE
from .infer import load
from .protocol import MODELS
from ..world import fingerprint


def verifier(tokenize):
    """Bind requested input and any reused token prefix to the recorded digests."""
    prefix = None
    previous = []

    def check(prompt, row):
        nonlocal prefix, previous
        tokens = tokenize(TEMPLATE.format(prompt=prompt))
        if len(tokens) != row["input_tokens"] or fingerprint(tokens) != row["tokens_sha256"]:
            raise ValueError("input tokens do not match the actual vocabulary")
        rules, sep, _ = prompt.partition("\n\n")
        shared = tokenize(TEMPLATE.partition("{prompt}")[0]+rules+sep)
        if prefix is None:
            prefix = shared
        if prefix != shared:
            raise ValueError("instruction prefix changed")
        n = row["reused_tokens"]
        if n and not (n == len(prefix) and tokens[:n] == previous[:n] == prefix):
            raise ValueError("invalid shared prefix")
        previous = tokens

    return check


def audit(folder, model):
    lib = _backend()
    model_path = _weights(model)
    llm = lib.Llama(model_path=str(model_path), vocab_only=True, n_ctx=2048,
                    n_threads=1, n_gpu_layers=0, verbose=False)
    try:
        def tokenize(text):
            return llm.tokenize(text.encode("utf8"), add_bos=False, special=True)
        _, usage = load(model, Path(folder)/model, retokenize=verifier(tokenize))
        return {k: usage[k] for k in ("calls", "input_tokens", "reused_tokens")}
    finally:
        llm.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--model", choices=MODELS)
    args = cli.parse_args()
    models = [args.model] if args.model else MODELS
    result = {m: audit(args.folder, m) for m in models}
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
