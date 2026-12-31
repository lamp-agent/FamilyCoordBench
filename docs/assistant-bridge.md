# Connect a household assistant

The [worker bridge](../familycoordbench/bridge.py) accepts any trusted local program that reads and writes UTF-8 JSON Lines. One process serves one session and can remember earlier days. The bridge does not provide a sandbox. Give it only software you trust and synthetic observations you are allowed to share.

## Run an offline smoke test

Run this Python example at the repository root. It starts the [example assistant](../examples/compatible_assistant.py) without service flags. No model, API key or network access is needed. The example ends each day immediately, which tests the interface without trying to complete the task.

~~~python
import sys
from familycoordbench.bridge import Worker, WorkerError

argv = [sys.executable, "-B", "-I", "-S", "-u", "examples/compatible_assistant.py"]
try:
    with Worker(argv, timeout=10) as worker:
        for day in (1, 2):
            view = {"guide": "Use end to finish this day.", "day": day, "minute": 480, "events": []}
            assert worker.act(view) == {"op": "end"}
except WorkerError as exc:
    print(exc.code)
    raise
~~~

## Write a worker

1. Read one JSON object from stdin. A real observation includes the current instructions in `guide`, the day, the minute and visible events. Use only what the assistant is allowed to see.
2. Return one JSON object on stdout, terminated by LF or CRLF. Flush every reply. For example, `{"op":"end"}` ends this day. Keep the process alive for subsequent days.
3. When stdin closes, exit with status zero and no additional output. Write no progress messages to stdout. The bridge discards stderr.

This protocol sends the observation and action directly. It has no `request_id`, `observation` or `action` envelope. Use the original v0.10 [handoff interface](handoff.md) for workers that expect that older envelope. The new bridge validates the transport. The simulator checks the legality of each action.

~~~python
import json
import sys

for line in sys.stdin.buffer:
    view = json.loads(line)
    action = {"op": "end"}  # Replace this with your decision using view.
    sys.stdout.buffer.write(json.dumps(action, allow_nan=False).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()
~~~

`Worker(argv, timeout=10, max_input_bytes=1048576, max_output_bytes=65536, *, pass_env=())` takes a sequence of arguments. A path containing spaces is one argument. It starts a process directly, without shell interpolation. Use a separate worker for each session. Call `act` serially. Each decision has one wall-clock deadline covering the request write and response read, including when the program stops reading. The same timeout applies separately to graceful shutdown.

Both byte limits include line endings. JSON object keys must be strings. Use arrays for sequences, finite numbers, valid UTF-8, and one instance of each object key. Empty output, duplicate keys, incomplete lines, oversized replies and extra output fail the session. Without request IDs the bridge cannot authenticate which decision produced a reply. The worker must follow the one-request, one-reply order.

`WorkerError.code` is a short diagnostic such as `timeout`, `request_too_large`, `invalid_json`, `unexpected_output`, `early_exit` or `nonzero_exit`. A failed session is closed and the direct child is reaped. No action is retried or silently replaced. Record the failure in the evaluation. If the study allows recovery, open a fresh worker with the next authorized observation. Do not omit failed decisions from scores.

## Optional Chat Completions client

Only enable the service example after approving the destination and the cost. It sends the **entire observation** as one user message, including any private synthetic messages visible to the assistant. It sends a separate system instruction and no earlier conversation. The service may retain inputs and bill for failed or truncated requests. Keep consumer data, personal messages and real account access out of this experiment.

All of the following options are required to opt in. This example constructs an argument list without starting a client. It targets a hypothetical local server.

~~~python
remote_args = argv + [
    "--enable-network",
    "--endpoint", "http://127.0.0.1:8080/v1/chat/completions",
    "--model", "my-local-model",
    "--budget", "runs/approved-study.sqlite3",
    "--max-requests", "20",
    "--max-session-requests", "5",
    "--max-tokens", "128",
    "--max-request-bytes", "16384",
    "--timeout", "8",
]
~~~

- The full endpoint must end in `/chat/completions`. Use HTTPS outside loopback. Embedded credentials, query strings, redirects and environment proxies are not supported. The example makes at most one non-streaming request per observation. It expects exactly one completed choice with a JSON action in `message.content`.
- For a service that requires authentication, explicitly add `--use-key` and pass `pass_env=("FCB_COMPAT_API_KEY",)` to `Worker`. Supply the value separately in the parent process environment. Keep credentials out of arguments, traces and source files. The bridge normally inherits only basic OS path, temporary-directory and locale settings. Any trusted worker still has ordinary local file and network access.
- Use a dedicated SQLite file in an existing local directory. Reuse the **same file** across processes, days and restarts within one study. The example atomically reserves each call before transmission, including failed attempts. The file contains the three limits and an attempt count. Changing a stored limit is rejected. A different file starts a new budget. Keep the file outside shared archives.
- `--max-requests` caps total attempts. The optional `--max-session-requests` caps each process and defaults to the total. `--max-tokens` is the requested output limit per call. The example also checks the UTF-8 request body size before reserving a call (default 65,536 bytes). These controls do not cap a currency amount. Input tokens, hidden reasoning and provider-specific billing may differ. Set separate provider-side spending controls where available.
- The client timeout applies to individual network operations. Set the bridge's wall-clock timeout separately. If the client stops on bad configuration, exhausted budget, timeout, HTTP failure, truncation or a malformed reply, the parent records a transport failure. The client never substitutes a successful day-end action.

Run `python -B -m unittest tests.test_assistant_bridge` for local process and loopback-stub tests. They use no external service.

The compatible service example submits the current observation on each call. It retains no day-one memo for a later day. Report it as a current-observation baseline when comparing historical decisions. An entrant that keeps notes can retain the day-one permission locally in its own worker.

## 中文速查

每次会话使用一个独立进程。每轮读取一行原始观察，写回一行动作并立刻刷新。收到 `{"op":"end"}` 后环境会结束当天，会话还可以继续。子进程读到输入结束后应正常退出。传输失败会关闭进程，评分端要保留失败记录。

兼容服务示例每次只提交当前观察，没有保留首日授权。跨日对照时需要注明这一点。参赛者可以在自己的工作进程中维护分户记忆。

示例不带参数时只做离线连通性检查。启用服务后，整个观察都会发给指定服务。请只用合成材料，并先确认服务与预算。多个会话共用同一份本地计数文件，发送失败也计入次数。计数文件不会保存消息、响应或密钥。子进程沿用调用者的本地权限，请使用可信程序。
