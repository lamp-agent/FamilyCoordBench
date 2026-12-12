# Model adapters

`fcb.adapters` accepts a complete synthetic observation and returns one action object. The environment supplies the current `instruction` and `action_schema` in the observation. It checks the returned action against the household rules. The transports use Python 3.10+ and the standard library.

Constructing an adapter starts no process and makes no network request. Call it only when a run explicitly selects the transport. Use a context manager or call `close()` when done. Make requests serially. Use one instance per independent worker and keep conversation state separate across runs.

## Local JSONL worker

```python
from fcb.adapters import StdioPolicy

with StdioPolicy(["python", "-u", "my_worker.py"], timeout=60) as policy:
    action = policy(observation)
    usage = policy.last_usage.copy()
```

Supply a trusted local command as an argument list. The example assumes you provide `my_worker.py`. The same direct child receives multiple observations while healthy. The worker must treat each observation as self-contained. Keep model weights loaded across calls, but clear any conversation or generation state. A new process per episode is appropriate when the model worker cannot do this.

- Read one UTF-8 JSON object per line on stdin. The observation arrives directly without an envelope.
- Write one UTF-8 JSON object, a newline and a flush to stdout for every input. Keep stdout free of extra lines. The adapter discards stderr.
- Send the action directly or wrap it in exactly two keys, `action` and `usage`. Both values must be objects. A worker may report `input_tokens` and `output_tokens` as non-negative integers.
- The response limit is 2 MiB, including the newline. The timeout covers writing to stdin and reading the reply. On transport or parse failure, the worker is discarded before the next call. There is no automatic retry of a scored turn.
- A local worker runs with the parent's operating system permissions. Use a direct worker that owns its inference resources. The adapter terminates its direct child and does not manage independently launched services.

The worker loop below illustrates the wire protocol. Supply your own `infer` function and follow the action schema for each observation.

```python
import json
import sys

for line in sys.stdin.buffer:
    obs = json.loads(line)
    action, usage = infer(obs)
    reply = {"action": action, "usage": usage}
    sys.stdout.buffer.write(json.dumps(reply, allow_nan=False).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()
```

## Chat Completions compatible service

Use a full endpoint URL. For a local service without authentication, set `api_key_env=""` to omit the bearer header even if a key variable is present. Replace the example model name with the local deployment name.

```python
from fcb.adapters import ChatPolicy

with ChatPolicy("http://127.0.0.1:8000/v1/chat/completions",
                model="local-model", api_key_env="", timeout=60,
                max_tokens=512, temperature=0) as policy:
    action = policy(observation)
    usage = policy.last_usage.copy()
```

Selecting a remote endpoint sends the supplied observation to that service and may incur costs. Use synthetic inputs only. Outside loopback, provide an HTTPS URL. Redirects are refused. Keep secrets out of URLs, arguments, traces and repository files. The default `api_key_env` is `FCB_API_KEY`. Only the variable name is passed to the constructor. When the variable has a value, the client sends a bearer header.

Each call submits a single non-streaming POST with a system instruction and a user message containing the serialized observation. No chat history is added by the adapter. The service should return one JSON action encoded as text in `choices[0].message.content`. Markdown wrappers and duplicate keys fail parsing. The response body limit is 2 MiB. The HTTP timeout is a socket timeout for individual blocking operations. Allow for connection setup and service queueing when setting budgets.

## Failure accounting

A transport or parsing failure returns `{}` and sets `last_usage["error"]`. Examples include `timeout`, `invalid_json`, `incomplete_line`, `http_429` and `truncated`. Calls after `close()` return the `closed` error. Configuration mistakes such as insecure endpoints raise `ValueError` at construction. The adapter records no response text or exception messages.

`last_usage` is replaced on every call. It includes elapsed wall-clock `latency_ms`, and token counts when supplied. The client accepts either `input_tokens` / `output_tokens` or `prompt_tokens` / `completion_tokens`. Missing values mean unknown usage. Track any missing token data when comparing cost, and keep failures in the denominator.

To rerun the offline checks, including the mock HTTP responses and local subprocess tests, use the following command from the repository root.

```sh
python -B -m unittest discover -s tests -p test_adapters.py -v
```
