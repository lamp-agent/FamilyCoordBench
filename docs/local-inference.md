# Local inference records

The optional [runtime](../familycoordbench/experiments/runtime.py) measures an assistant or a simulated speaker against a pinned local model. Ordinary replay is offline and requires only Python 3.10+ and the repository. Model weights are excluded.

## Use a local GGUF

Choose the model before running an experiment. Supply a local installation of `llama-cpp-python` (reference version `0.3.19`) in your Python environment or in the checkout's `.local/packages`. The runtime expects weights under `.local/` by default. The `weights` argument changes only the weights root. A missing file or checksum mismatch stops the run.

~~~python
from familycoordbench.experiments.runtime import open_runtime, validate_metadata, validate_record

system = "Select A or B. Reply with a letter."
user = "Which number is larger? A. 9 B. 4"
with open_runtime("qwen05", weights=".local", threads=4, n_ctx=4096, seed=42) as runtime:
    meta = runtime.metadata
    scored = runtime.choose(system, user, labels="AB")
    generated = runtime.generate(system, user, max_tokens=8)

validate_metadata(meta)
validate_record(scored, system, user, labels="AB", metadata=meta)
validate_record(generated, system, user, max_tokens=8, metadata=meta)
~~~

The first three aliases reuse the [Relay pins](../fcb/relay/protocol.py). The [additional catalog](../familycoordbench/experiments/checkpoints.py) supplies repository names, immutable revisions, file names, byte counts, checksums and templates. Select a catalog alias in `open_runtime` to use its pinned settings.

| Alias | Source | Relative file |
| --- | --- | --- |
| `qwen05` | [Qwen2.5 0.5B](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67) | `model.gguf` |
| `smol17` | [SmolLM2 1.7B](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF/tree/2d4a76a30b4af41ecd395c35725ac11688d4cfe4) | `inference2/smollm2-1.7b-instruct-q4_k_m.gguf` |
| `qwen3b` | [Qwen2.5 3B](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/tree/7dabda4d13d513e3e842b20f0d435c732f172cbe) | `inference3/qwen2.5-3b-instruct-q4_k_m.gguf` |

For a new model, choose a fresh alias and pass a separate specification. Compare its checksum and source to the repository revision before use. A matching hash binds the bytes to the supplied specification. The source attribution is supplied by the study author.

~~~python
pin = dict(
    name="Qwen3-0.6B", source="Qwen/Qwen3-0.6B-GGUF",
    revision="23749fefcc72300e3a2ad315e1317431b06b590a",
    file="extra/Qwen3-0.6B-Q8_0.gguf",
    sha256="9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031",
    template="qwen3-no-think",
)
with open_runtime("custom06", spec=pin) as runtime:
    validate_metadata(runtime.metadata, spec=pin)
~~~

Each call uses precisely one nonempty system message and one nonempty user message. Pass the choices and their order in the text. The runtime does not insert them. `chatml` uses an explicit system message and no extra BOS token, as in the pinned Qwen2.5 and SmolLM2 files. `qwen3-no-think` appends `<think>\n\n</think>\n\n` after the ChatML assistant header. `phi3` separates the system and user sections with `<|end|>\n` and ends at `<|assistant|>\n`. Check [render_prompt](../familycoordbench/experiments/runtime.py) for the exact text. Special role delimiters in message content are rejected.

## What is measured

- **Generation.** `generate` requests a fixed maximum answer length at temperature zero with no grammar, automatic JSON conversion, trimming, retries or replacement policy. Preserve the model's returned text, including empty replies and replies cut off at the budget.
- **GGUF choice.** `choose` checks that each allowed uppercase letter appends exactly one distinct ID to the fully tokenized prompt. It reads the final next-token logits and selects the largest among these candidates. Exact ties go to the first letter in the supplied string. In `logits` mode, `raw` is that derived winner, `output_tokens` and `max_tokens` are zero and `finish_reason` is `scored`. No token was sampled. Keep the full `logits` and `label_ids` mappings. This measures a restricted comparison, so swap label assignments in matched trials.
- **GGUF accounting.** The runtime resets the context before every call and checks the evaluated prompt IDs. `input_tokens` counts this full prefix, including role delimiters. Generation records use the backend's `completion_tokens` count. Both CPU thread settings use `threads` and GPU offload is disabled. The requested context reserves space for the answer.
- **Local Ollama.** The `ollama` alias sends requests directly to a running IPv4 loopback service on port 11434. The [adapter](../familycoordbench/experiments/runtime.py) pins a local `qwen3.8:27b` manifest digest, checks the installed GGUF and runner, and checks the digest around each call. This is a local installation identifier. It does not establish an upstream weight revision. The adapter uses no proxies, redirects, cloud models, pulls, persistent chat history or service configuration changes. It sets `think=false` and records the server version against reference version `0.40.24`. The `timeout` in seconds applies to socket operations. Call this only on a trusted local server with the pinned tag.
- **Ollama accounting.** The `letter` mode requests one generated token without a grammar. Only a single exact allowed letter counts. All other text yields `choice=null`. The server supplies `prompt_eval_count` and `eval_count`. These counts may reflect server caching or model-specific control tokens. The adapter reserves the prompt's UTF-8 byte count plus 128 for framing and the answer budget, as the API does not expose the tokenizer. It cannot attest to server-side tokenization. Compare generation and candidate scoring separately.
- **Integrity.** `prompt_sha256` hashes the ordered role messages using [canonical JSON](../familycoordbench/records.py). For GGUF, `rendered_sha256` hashes exact UTF-8 prompt bytes, and `tokens_sha256` hashes the canonical JSON array of prefix IDs. Both are null for the server backend. The metadata's `template_sha256` fingerprints the model-declared template or server renderer configuration. `latency_ms` covers a decision including local tokenization or HTTP checks, excluding explicit context creation. It is diagnostic. Keep inference versions and settings together with every study.
- **Replay.** Run `validate_metadata` once per recorded configuration and `validate_record` against the reconstructed prompt for each decision. Also verify the study manifest, prescribed budget, alias and schedule. Offline checks reconstruct the prompt digest and decision from saved evidence. Confirming the token IDs needs the exact tokenizer. Repeating the numerical inference needs the original weights and runtime.

## 中文速查

在项目根目录运行上面的示例。离线重放无需模型。首次测量时要自行准备已核对的本地权重和可选推理库，程序不会下载模型。每次只传入当时可见的两条消息，换人或换案例时不继承聊天记录。

记录中的 `logits` 模式比较 GGUF 候选字母的下一词元分数，`letter` 模式检查本地服务生成的一个词元，`generate` 模式保留原始回答。三者分开报告。运行前固定模型、角色消息、选项顺序和预算。回放时按同一顺序重建输入并检查记录，另行复核原始来源与权重指纹。
