"""Direct scheduling with a frozen local CPU backend and syntax-only decoding."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import math
import re
import sys
import time

from ..relay import infer
from ..relay.protocol import MODELS
from ..world import fingerprint


TEMPLATE = "<|im_start|>user\n{prompt}<|im_end|>\n<|im_start|>assistant\n"
GRAMMAR = 'root ::= "?" [A-Z] | [A-Z]{0,4} "/" [a-z]{0,20}\n'
_PATTERN = re.compile(r"\?[A-Z]|[A-Z]{0,4}/[a-z]{0,20}")
_CONTEXT, _LIMIT, _BATCH, _SEED = 2048, 32, 512, 42
_VERSION = "0.3.19"
_FIELDS = {"choice", "raw", "finish_reason", "input_tokens", "reused_tokens",
           "output_tokens", "latency_ms", "tokens_sha256"}


def _backend():
    packages = str(infer.LOCAL / "packages")
    sys.path.insert(0, packages)
    try:
        import llama_cpp
    finally:
        sys.path.remove(packages)
    if llama_cpp.__version__ != _VERSION:
        raise RuntimeError(f"expected llama-cpp-python {_VERSION}")
    return llama_cpp


def _weights(model_id):
    path = infer.LOCAL / MODELS[model_id]["file"]
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != MODELS[model_id]["sha256"]:
        raise ValueError("GGUF fingerprint mismatch")
    return path


def _choice(raw, finish_reason):
    return raw if finish_reason == "stop" and _PATTERN.fullmatch(raw) else "invalid"


def _metadata(model_id):
    if not isinstance(model_id, str) or model_id not in MODELS:
        raise ValueError("unknown GGUF model")
    info = MODELS[model_id]
    return dict(model=model_id, name=info["name"], revision=info["revision"],
                sha256=info["sha256"], quantization="Q4_K_M", llama_cpp=_VERSION,
                device="cpu", threads=4, n_threads_batch=4, n_batch=_BATCH,
                context=_CONTEXT, seed=_SEED, temperature=0.0, repeat_penalty=1.0,
                max_tokens=_LIMIT, chat="ChatML", add_bos=False, special=True,
                template=TEMPLATE, grammar=GRAMMAR,
                prefix_rule="first prompt through first blank line, exact token match")


def verify_metadata(metadata, model_id):
    """Verify the complete public configuration without importing llama_cpp."""
    expected = _metadata(model_id)
    if (type(metadata) is not dict or metadata.keys() != expected.keys()
            or any(type(metadata[k]) is not type(v) or metadata[k] != v for k, v in expected.items())):
        raise ValueError("GGUF configuration mismatch")
    return metadata


def validate(row):
    """Check one recorded answer. Token identity requires a separate tokenizer replay."""
    if type(row) is not dict or row.keys() != _FIELDS:
        raise ValueError("unexpected GGUF reading fields")
    size, reused, output = row["input_tokens"], row["reused_tokens"], row["output_tokens"]
    if (type(size) is not int or type(reused) is not int or type(output) is not int
            or not 0 <= reused < size <= _CONTEXT - _LIMIT or not 0 <= output <= _LIMIT):
        raise ValueError("invalid GGUF token counts")
    ms = row["latency_ms"]
    if type(ms) not in (int, float) or not 0 <= ms < math.inf or round(ms, 3) != ms:
        raise ValueError("invalid GGUF latency")
    digest = row["tokens_sha256"]
    if type(digest) is not str or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("invalid GGUF input token digest")
    raw, reason = row["raw"], row["finish_reason"]
    if (type(raw) is not str or reason != ("length" if output == _LIMIT else "stop")
            or (output == 0 and raw) or row["choice"] != _choice(raw, reason)):
        raise ValueError("GGUF answer disagrees with completion")
    raw.encode("utf-8")  # Reject unpaired surrogate escapes in JSON.
    if row["choice"] != "invalid" and output > len(raw):
        raise ValueError("too many output tokens for an ASCII action")
    return row


class _Session:
    def __init__(self, model_id, llm, grammar):
        self._llm = llm
        self._grammar = grammar
        self._prefix = None
        self.metadata = _metadata(model_id)

    def _tokens(self, text):
        return self._llm.tokenize(text.encode("utf-8"), add_bos=False, special=True)

    def infer(self, prompt: str) -> dict:
        if not isinstance(prompt, str) or not prompt.strip() or "<|" in prompt:
            raise ValueError("expected a nonempty plain-text prompt")
        start = time.perf_counter()
        llm = self._llm
        ids = self._tokens(TEMPLATE.format(prompt=prompt))
        if not ids or len(ids) + _LIMIT > _CONTEXT:
            raise ValueError("prompt does not fit with the full generation budget")
        if self._prefix is None:
            rules, sep, _ = prompt.partition("\n\n")
            fixed = TEMPLATE.partition("{prompt}")[0] + rules + sep
            self._prefix = self._tokens(fixed) if sep else []

        # Cap the visible history *before* llama.cpp searches for a matching
        # prefix. generate() discards its KV suffix or falls back to a full eval.
        n = len(self._prefix)
        retain = n if 0 < n < len(ids) and ids[:n] == list(llm.eval_tokens)[:n] == self._prefix else 0
        llm.n_tokens = retain
        llm.first_eval_position = None
        result = llm.create_completion(prompt=ids, max_tokens=_LIMIT, temperature=0.0,
                                       seed=_SEED, repeat_penalty=1.0, grammar=self._grammar)
        ms = round((time.perf_counter() - start) * 1000, 3)
        reused = llm.first_eval_position
        usage = result["usage"]
        if (reused not in (0, retain) or usage["prompt_tokens"] != len(ids)
                or list(llm.eval_tokens)[:len(ids)] != ids):
            raise RuntimeError("backend prompt or prefix accounting mismatch")
        response = result["choices"][0]
        raw, reason = response["text"], response["finish_reason"]
        row = dict(choice=_choice(raw, reason), input_tokens=len(ids), reused_tokens=reused,
                   output_tokens=usage["completion_tokens"], latency_ms=ms,
                   tokens_sha256=fingerprint(ids), finish_reason=reason, raw=raw)
        return validate(row)


@contextmanager
def open_model(model_id, threads=4):
    """Load one pinned GGUF. Close it on ordinary exit and on exceptions."""
    if model_id not in MODELS or type(threads) is not int or threads != 4:
        raise ValueError("expected a known model and four CPU threads")
    path = _weights(model_id)
    lib = _backend()

    class MeasuredLlama(lib.Llama):
        # Observe actual reuse, which can be zero even on a prefix match.
        def eval(self, tokens):
            if self.first_eval_position is None:
                self.first_eval_position = self.n_tokens
            return super().eval(tokens)

    grammar = lib.LlamaGrammar.from_string(GRAMMAR, verbose=False)
    llm = MeasuredLlama(model_path=str(path), n_ctx=_CONTEXT, n_batch=_BATCH,
                        n_threads=threads, n_threads_batch=threads, n_gpu_layers=0,
                        chat_format="chatml", seed=_SEED, verbose=False)
    try:
        yield _Session(model_id, llm, grammar)
    finally:
        llm.close()
