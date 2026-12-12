"""CPU one-token forced choices. Requires a local GGUF and llama-cpp-python."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
import time

from .protocol import MODELS, probes, specification
from ..suite import encode, save
from ..world import fingerprint

LOCAL = Path(__file__).resolve().parents[2]/".local"


def load(model_id, threads):
    info = MODELS[model_id]
    path = LOCAL/info["file"]
    h = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024*1024), b""):
            h.update(chunk)
    if h.hexdigest() != info["sha256"]:
        raise ValueError("GGUF fingerprint mismatch")
    if (LOCAL/"packages").is_dir():
        sys.path.insert(0, str(LOCAL/"packages"))
    import llama_cpp
    model = llama_cpp.Llama(model_path=str(path), n_ctx=512, n_threads=threads, n_threads_batch=threads,
                            n_batch=512, n_gpu_layers=0, seed=42, verbose=False, chat_format="chatml")
    return model, llama_cpp


def tokenize(llm, prompt):
    def tokens(s):
        return llm.tokenize(s.encode("utf-8"), add_bos=False, special=True)
    prefix = tokens(prompt)
    ids = []
    for label in ("A", "B"):
        continuation = tokens(prompt+label)
        if continuation[:-1] != prefix:
            raise ValueError("candidate is not exactly one token in its actual ChatML context")
        ids.append(continuation[-1])
    if ids[0] == ids[1] or not 0 < len(prefix) < 512:
        raise ValueError("unsupported label encoding or context")
    return prefix, ids


def measure(llm, lib, token_ids, answer_ids, retain=0):
    # eval() drops every cached position at or after n_tokens. Never reuse the
    # previous response or any part of another member's utterance.
    llm.n_tokens = retain
    llm.eval(token_ids[retain:])
    values = lib.llama_get_logits_ith(llm.ctx, -1)
    a, b = [float(values[i]) for i in answer_ids]
    if not math.isfinite(a) or not math.isfinite(b):
        raise ValueError("non-finite logit")
    return a, b


def run(model_id, dest, threads=4):
    if threads != 4:
        raise ValueError("the frozen comparison uses four CPU threads")
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=False)
    trials = probes()
    llm, lib = load(model_id, threads)
    env = dict(model=model_id, metadata=MODELS[model_id], platform=platform.system(),
               python=platform.python_version(), llama_cpp=lib.__version__, spec=specification(),
               threads=threads, seed=42, device="cpu", add_bos=False)
    save(dest/"config.json", env)
    previous = []
    with (dest/"scores.jsonl").open("xb") as out:
        for index, trial in enumerate(trials):
            prompt = trial["prompt"]
            ids, labels = tokenize(llm, prompt)
            shared = prompt.partition("\nMember: ")[0]+"\nMember:"
            prefix = llm.tokenize(shared.encode("utf8"), add_bos=False, special=True)
            retain = len(prefix) if ids[:len(prefix)] == previous[:len(prefix)] == prefix else 0
            start = time.perf_counter()
            a, b = measure(llm, lib, ids, labels, retain)
            elapsed = round(1000*(time.perf_counter()-start), 3)
            record = dict(key=trial["key"], a=a, b=b, label_ids=labels, input_tokens=len(ids),
                          reused_tokens=retain, latency_ms=elapsed, tokens_sha256=fingerprint(ids))
            out.write((encode(record)+"\n").encode("ascii"))
            out.flush()
            previous = ids
            if (index+1) % 24 == 0:
                print(f"{model_id} {index+1}/{len(trials)}", flush=True)
    llm.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("model", choices=MODELS)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--threads", type=int, choices=[4], default=4)
    args = cli.parse_args()
    run(args.model, args.out, args.threads)
