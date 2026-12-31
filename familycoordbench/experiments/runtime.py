"""Optional measured inference. No third-party imports or model IO at import time."""
from __future__ import annotations

from contextlib import closing, contextmanager
from hashlib import sha256
from http.client import HTTPConnection
import json
import math
from pathlib import Path, PurePosixPath
import platform
import re
import sys
from time import perf_counter

from fcb.relay.protocol import MODELS
from ..records import digest, encode
from .checkpoints import EXTRA

LOCAL = Path(__file__).resolve().parents[2] / ".local"
OLLAMA_TAG = "qwen3.8:27b"
OLLAMA_DIGEST = "aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813"
_SOURCES = {
    "qwen05": "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
    "smol17": "HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF",
    "qwen3b": "Qwen/Qwen2.5-3B-Instruct-GGUF",
}
_TEMPLATES = ("chatml", "qwen3-no-think", "phi3")
_SHA = r"[0-9a-f]{64}"


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _integer(n, low, high):
    return type(n) is int and low <= n <= high


def _gguf_spec(model, spec):
    if model in _SOURCES:
        _require(spec is None, "cannot override a pinned model")
        return dict(MODELS[model], source=_SOURCES[model], template="chatml")
    if model in EXTRA:
        _require(spec is None or spec == EXTRA[model], "cannot override a pinned model")
        spec = EXTRA[model]
    _require(isinstance(model, str) and re.fullmatch("[A-Za-z0-9][A-Za-z0-9._-]{0,63}", model)
             and model != "ollama", "invalid model alias")
    _require(isinstance(spec, dict) and set(spec) == {
        "name", "file", "sha256", "source", "revision", "template"
    } and all(isinstance(v, str) for v in spec.values()), "invalid external model specification")
    path = PurePosixPath(spec["file"])
    _require(not path.is_absolute() and ".." not in path.parts and path.suffix == ".gguf"
             and all(re.fullmatch("[A-Za-z0-9._+-]+", p) for p in path.parts),
             "expected a relative GGUF file under the weights directory")
    _require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._+-]{0,95}", spec["name"])
             and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*", spec["source"])
             and re.fullmatch(r"[0-9a-f]{40}", spec["revision"])
             and re.fullmatch(_SHA, spec["sha256"]) and spec["template"] in _TEMPLATES,
             "supply a name, source repo, pinned revision, SHA-256 and supported template")
    return dict(spec)


def _messages(system, user):
    _require(all(isinstance(s, str) and s.strip() and "<|" not in s for s in (system, user)),
             "expected two nonempty messages without role delimiters")
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def prompt_sha256(system, user):
    """Canonical role messages before the backend applies its template."""
    return digest(_messages(system, user))


def render_prompt(system, user, template):
    _messages(system, user)
    _require(template in _TEMPLATES, "unknown prompt template")
    if template == "phi3":
        return f"<|system|>\n{system}<|end|>\n<|user|>\n{user}<|end|>\n<|assistant|>\n"
    prompt = (f"<|im_start|>system\n{system}<|im_end|>\n"
              f"<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n")
    if template == "qwen3-no-think":
        prompt += "<think>\n\n</think>\n\n"
    return prompt


def _letters(labels):
    _require(isinstance(labels, str) and re.fullmatch("[A-Z]{2,26}", labels)
             and len(set(labels)) == len(labels), "labels must be distinct capital letters")


def _label(raw, labels):
    # Count an exact single letter. Preserve even a space or a newline as a miss.
    return raw if labels is not None and len(raw) == 1 and raw in labels else None


def _positive_finite(n):
    return type(n) in (int, float) and math.isfinite(n) and n > 0


def validate_metadata(metadata, *, spec=None):
    """Compare the public config with an independently supplied model pin, offline."""
    _require(isinstance(metadata, dict) and isinstance(metadata.get("model"), str),
             "expected model metadata")
    model = metadata["model"]
    expected = dict(runtime="llama-cpp-python", expected_version="0.3.19", device="cpu",
                    backend="gguf")
    n = metadata.get("n_ctx")
    _require(_integer(n, 128, 32768) and _integer(metadata.get("threads"), 1, 256)
             and _integer(metadata.get("seed"), 0, 2**31 - 1)
             and isinstance(metadata.get("template_sha256"), str)
             and re.fullmatch(_SHA, metadata["template_sha256"])
             and all(isinstance(metadata.get(k), str)
                     and re.fullmatch(r"[A-Za-z0-9._+-]{1,80}", metadata[k])
                     for k in ("version", "python", "platform")), "invalid runtime metadata")
    if model == "ollama":
        _require(spec is None, "cannot override the installed Ollama model")
        expected = dict(runtime="ollama", expected_version="0.40.24", device="server",
                        backend="ollama", name=OLLAMA_TAG, source="local-ollama",
                        revision=OLLAMA_DIGEST, sha256=OLLAMA_DIGEST, template="ollama-chat",
                        think=False)
    else:
        pin = _gguf_spec(model, spec)
        pin.pop("file")
        bos = metadata.get("add_bos")
        _require(type(bos) is bool and (pin["template"] == "phi3" or not bos), "invalid BOS")
        expected.update(pin, add_bos=bos, n_batch=min(n, 512))
    expected.update(temperature=0.0, repeat_penalty=1.0)
    common = {"model", "n_ctx", "threads", "seed", "template_sha256", "version", "python", "platform"}
    _require(metadata.keys() == common | expected.keys() and
             encode({k: metadata[k] for k in expected}) == encode(expected),
             "metadata differs from pinned model")


def validate_study(metadata, model, settings):
    """Require the frozen CPU environment before writing or continuing a measurement."""
    validate_metadata(metadata)
    expected = dict(model=model, backend="gguf", version=metadata["expected_version"], **settings)
    _require(all(metadata.get(k) == v for k, v in expected.items()), "model, runtime or budget changed")


def validate_record(record, system, user, *, metadata, labels=None, max_tokens=64):
    """Replay the prompt and decision contract without contacting a model."""
    expected_keys = {
        "mode", "raw", "choice", "logits", "label_ids", "input_tokens", "output_tokens",
        "max_tokens", "latency_ms", "prompt_sha256", "tokens_sha256", "rendered_sha256",
        "finish_reason",
    }
    _require(isinstance(record, dict) and set(record) == expected_keys, "invalid inference record")
    _require(metadata["backend"] in ("gguf", "ollama"), "unknown backend")
    gguf = metadata["backend"] == "gguf"
    if labels is not None:
        _letters(labels)
    mode = "generate" if labels is None else "logits" if gguf else "letter"
    budget = max_tokens if mode == "generate" else int(not gguf)
    _require(_integer(budget, int(mode != "logits"), metadata["n_ctx"] - 1)
             and record["mode"] == mode and type(record["max_tokens"]) is int
             and record["max_tokens"] == budget, "wrong decoding contract")
    _require(record["prompt_sha256"] == prompt_sha256(system, user), "wrong role messages")
    if gguf:
        rendered = render_prompt(system, user, metadata["template"]).encode("utf-8")
        _require(record["rendered_sha256"] == sha256(rendered).hexdigest()
                 and isinstance(record["tokens_sha256"], str)
                 and re.fullmatch(_SHA, record["tokens_sha256"]), "wrong prompt or token digest")
    else:
        _require(record["rendered_sha256"] is None and record["tokens_sha256"] is None,
                 "server did not expose token IDs or a rendered prompt")
    raw, reason, ms = record["raw"], record["finish_reason"], record["latency_ms"]
    n, m = record["input_tokens"], record["output_tokens"]
    _require(isinstance(raw, str) and _integer(n, 1, metadata["n_ctx"] - max(1, budget))
             and _integer(m, 0, budget) and type(ms) in (float, int) and 0 <= ms < math.inf
             and round(ms, 3) == ms, "invalid text, counts or elapsed time")
    raw.encode("utf-8")
    logits, ids = record["logits"], record["label_ids"]
    if mode == "logits":
        _require(isinstance(ids, dict) and isinstance(logits, dict)
                 and set(ids) == set(logits) == set(labels)
                 and all(_integer(i, 0, 2**31 - 1) for i in ids.values())
                 and len(set(ids.values())) == len(labels)
                 and all(type(v) in (float, int) and math.isfinite(v) for v in logits.values()),
                 "invalid single-token candidates")
        _require(raw == max(labels, key=logits.get) and reason == "scored", "wrong logit decision")
    else:
        _require(logits is None and ids is None and reason in ("length", "stop")
                 and (reason != "length" or m == budget) and (not raw or m > 0),
                 "invalid generation or stop reason")
    _require(record["choice"] == _label(raw, labels), "wrong response label")


def _request(path, data=None, *, timeout):
    # HTTPConnection connects directly. No environment proxy, redirects, CLI or model pull.
    _require(path in ("version", "tags", "show", "chat"), "unsupported local operation")
    with closing(HTTPConnection("127.0.0.1", 11434, timeout=timeout)) as conn:
        conn.request("POST" if data else "GET", "/api/" + path, encode(data) if data else None,
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        _require(response.status == 200, f"local inference HTTP {response.status}")
        payload = response.read(4 * 1024 * 1024 + 1)
    _require(len(payload) <= 4 * 1024 * 1024, "oversized local reply")
    obj = json.loads(payload)
    _require(isinstance(obj, dict) and "error" not in obj, "invalid local reply")
    return obj


def _check_local(record):
    details = record.get("details", {})
    _require(isinstance(details, dict) and details.get("format") == "gguf"
             and details.get("family") == "qwen35" and details.get("runner") == "llamacpp"
             and not any(container.get(k) for container in (record, details)
                         for k in ("remote", "remote_model", "remote_host", "cloud")),
             "expected a local GGUF served by llama.cpp")


def _check_installed(timeout):
    tags = _request("tags", timeout=timeout)
    rows = [r for r in tags["models"] if r.get("name") == OLLAMA_TAG]
    _require(len(rows) == 1 and rows[0].get("model") == OLLAMA_TAG
             and rows[0].get("digest") == OLLAMA_DIGEST, "pinned local Ollama model unavailable")
    _check_local(rows[0])


def _ollama_meta(timeout):
    _check_installed(timeout)
    show = _request("show", {"model": OLLAMA_TAG}, timeout=timeout)
    _check_local(show)
    _require(not show.get("system") and not show.get("messages"), "unexpected conversation history")
    version = _request("version", timeout=timeout)["version"]
    _require(isinstance(version, str) and re.fullmatch(r"\d+\.\d+\.\d+", version),
             "invalid local runtime version")
    return dict(backend="ollama", name=OLLAMA_TAG, source="local-ollama", revision=OLLAMA_DIGEST,
                sha256=OLLAMA_DIGEST, template="ollama-chat", runtime="ollama",
                expected_version="0.40.24", version=version, think=False,
                template_sha256=digest([show.get(k) for k in ("renderer", "parser", "template")]),
                device="server")


def _load_gguf(info, root, settings):
    path = (root / info["file"]).resolve()
    _require(path.is_relative_to(root) and path.is_file(), "missing local GGUF")
    h = sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    _require(h.hexdigest() == info["sha256"], "GGUF checksum mismatch")
    packages = LOCAL / "packages"
    add_packages = packages.is_dir()
    if add_packages:
        sys.path.insert(0, str(packages))
    try:
        import llama_cpp
    finally:
        if add_packages:
            sys.path.remove(str(packages))
    model = llama_cpp.Llama(model_path=str(path), n_ctx=settings["n_ctx"],
                            n_threads=settings["threads"], n_threads_batch=settings["threads"],
                            n_gpu_layers=0, n_batch=512, seed=settings["seed"], logits_all=False,
                            chat_format="chatml", verbose=False)
    return model, llama_cpp


class _Runtime:
    def __init__(self, metadata, *, model=None, lib=None, timeout=None):
        self.metadata, self.model, self.lib, self.timeout = metadata, model, lib, timeout
        self.closed = False

    def generate(self, system, user, *, max_tokens=64):
        _require(_integer(max_tokens, 1, self.metadata["n_ctx"] - 1), "invalid generation budget")
        return self._run(system, user, None, max_tokens)

    def choose(self, system, user, *, labels="ABC"):
        _letters(labels)
        return self._run(system, user, labels, int(self.model is None))

    def _run(self, system, user, labels, budget):
        _require(not self.closed, "runtime has closed")
        key = prompt_sha256(system, user)
        start = perf_counter()
        if self.model is None:
            row = self._ollama(system, user, budget)
        else:
            row = self._gguf(system, user, labels, budget)
        ms = round(1000 * (perf_counter() - start), 3)
        row.update(latency_ms=ms, max_tokens=budget, choice=_label(row["raw"], labels),
                   prompt_sha256=key, mode="generate" if labels is None else
                   "letter" if self.model is None else "logits")
        validate_record(row, system, user, metadata=self.metadata, labels=labels, max_tokens=budget)
        return row

    def _gguf(self, system, user, labels, budget):
        llm = self.model
        rendered = render_prompt(system, user, self.metadata["template"]).encode("utf-8")

        def tokens(raw):
            return llm.tokenize(raw, add_bos=self.metadata["add_bos"], special=True)

        prefix = tokens(rendered)
        _require(0 < len(prefix) <= self.metadata["n_ctx"] - max(budget, 1),
                 "prompt and reserved answer exceed context")
        llm.reset()
        values = ids = None
        if labels is not None:
            ids = {}
            for label in labels:
                whole = tokens(rendered + label.encode("ascii"))
                _require(whole[:-1] == prefix and whole[-1] not in ids.values(),
                         "each label must add exactly one distinct token in this context")
                ids[label] = whole[-1]
            llm.eval(prefix)
            logits = self.lib.llama_get_logits_ith(llm.ctx, -1)
            _require(bool(logits), "missing final-token logits")
            values = {label: float(logits[index]) for label, index in ids.items()}
            raw, reason, length = max(labels, key=values.get), "scored", 0
        else:
            reply = llm.create_completion(prompt=prefix.copy(), max_tokens=budget, temperature=0.0,
                                          repeat_penalty=1.0, seed=self.metadata["seed"],
                                          grammar=None, stream=False)
            choice, = reply["choices"]
            _require(reply["usage"]["prompt_tokens"] == len(prefix), "input token count mismatch")
            raw, reason = choice["text"], choice["finish_reason"]
            length = reply["usage"]["completion_tokens"]
        _require(list(llm.eval_tokens)[:len(prefix)] == prefix, "input tokens differ from prompt")
        return dict(raw=raw, logits=values, label_ids=ids, input_tokens=len(prefix),
                    output_tokens=length, tokens_sha256=digest(prefix),
                    rendered_sha256=sha256(rendered).hexdigest(), finish_reason=reason)

    def _ollama(self, system, user, budget):
        meta = self.metadata
        _check_installed(self.timeout)
        # Reserve extra space for chat framing. The service does not expose a tokenizer.
        _require(len(system.encode()) + len(user.encode()) + 128 + budget <= meta["n_ctx"],
                 "prompt bytes and reserved answer exceed conservative context budget")
        reply = _request("chat", dict(
            model=OLLAMA_TAG, messages=_messages(system, user), stream=False, think=False,
            options=dict(num_ctx=meta["n_ctx"], num_thread=meta["threads"], temperature=0.0,
                         repeat_penalty=1.0, seed=meta["seed"], num_predict=budget),
        ), timeout=self.timeout)
        _require(reply.get("model") == OLLAMA_TAG and reply.get("done") is True
                 and reply["message"].get("role") == "assistant"
                 and not reply["message"].get("thinking") and not reply["message"].get("tool_calls"),
                 "missing or unexpected local response")
        _check_installed(self.timeout)
        return dict(raw=reply["message"]["content"], logits=None, label_ids=None,
                    input_tokens=reply["prompt_eval_count"], output_tokens=reply["eval_count"],
                    tokens_sha256=None, rendered_sha256=None, finish_reason=reply["done_reason"])


@contextmanager
def open_runtime(model, *, weights=None, threads=6, n_ctx=4096, seed=42, timeout=120, spec=None):
    """Open one explicit backend. No auto-pull, remote fallback, or persistent chat state."""
    _require(isinstance(model, str) and _integer(threads, 1, 256) and _integer(n_ctx, 128, 32768)
             and _integer(seed, 0, 2**31 - 1) and _positive_finite(timeout),
             "invalid local model settings")
    settings = dict(model=model, n_ctx=n_ctx, threads=threads, seed=seed, temperature=0.0,
                    repeat_penalty=1.0, python=platform.python_version(), platform=platform.system())
    if model == "ollama":
        _require(spec is None, "cannot override the installed Ollama model")
        runtime = _Runtime(dict(settings, **_ollama_meta(timeout)), timeout=timeout)
        validate_metadata(runtime.metadata)
        try:
            yield runtime
        finally:
            runtime.closed = True
        return
    info = _gguf_spec(model, spec)
    root = (LOCAL if weights is None else Path(weights)).resolve()
    llm, lib = _load_gguf(info, root, settings)
    with closing(llm):
        _require(llm.n_ctx() >= n_ctx, "backend reduced context size")
        info.pop("file")
        source_template = llm.metadata.get("tokenizer.chat_template")
        add_bos = info["template"] == "phi3" and str(
            llm.metadata.get("tokenizer.ggml.add_bos_token", "true")).lower() == "true"
        settings.update(info, backend="gguf", runtime="llama-cpp-python", version=lib.__version__,
                        expected_version="0.3.19", device="cpu", add_bos=add_bos,
                        template_sha256=digest(source_template), n_batch=min(n_ctx, 512))
        validate_metadata(settings, spec=spec)
        runtime = _Runtime(settings, model=llm, lib=lib)
        try:
            yield runtime
        finally:
            runtime.closed = True
