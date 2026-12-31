# Run a household through MCP

The [practice server](../familycoordbench/mcp.py) gives a developer's MCP client one local, synthetic household. It uses the same visible observations and action semantics as `HouseholdEnv`. This is a practice session. No score is submitted or accepted as an official result.

## Start locally

From a checkout with Python 3.10 or newer, run the following command. The server uses the standard library, prints no banner and waits for an MCP client on stdin. It does not open a network port, start a model or write a session archive.

~~~sh
python -B -m familycoordbench.mcp --seed 1010 --days 7 --language zh
~~~

Select one public development household at launch. The defaults are shown above. Supported horizons are 1, 7, 30 and 90 days. Use `en` for English or `zh` for Chinese scenario text. The action names stay the same. To find other public development seeds, run this command at the repository root.

~~~sh
python -B -c "from familycoordbench.households.catalog import seeds; print(seeds('dev'))"
~~~

For clients that use an `mcpServers` configuration, the following entry runs an English one-day exercise. Set `command` to the Python executable on your machine. The client needs to launch in the repository root or use an interpreter where FamilyCoordBench is installed. The configuration format depends on the client.

~~~json
{
  "mcpServers": {
    "family-practice": {
      "command": "python",
      "args": ["-B", "-m", "familycoordbench.mcp", "--seed", "1010", "--days", "1", "--language", "en"]
    }
  }
}
~~~

The server stays local. A connected client might forward observations to its model provider. Use only synthetic examples and check the client's settings before connecting. The server does not configure the client.

## Try one session

Ask your assistant to call `practice_start` once. Have it use the current `observation.guide` to choose one action at a time. In particular, the `end` action skips all remaining minutes in the current day, including later changes. Stop stepping when `done` is true, then request `practice_score`.

| Tool | Arguments | Effect |
| --- | --- | --- |
| `practice_start` | `{}` | Reset the fixed household once and return its first observation |
| `practice_observe` | `{}` | Read the current observation without advancing time |
| `practice_step` | `{"action":{"op":"wait","minutes":2}}` | Submit one action and return the next observation and completion flag |
| `practice_score` | `{}` | After the last day, return aggregate counters only |

The assistant sees the information that the fictional family shared with it. This can include an instruction or reason meant only for the assistant. Permission to see a message does not grant permission to relay it. The server exposes no scenario selection tool, private score ledger, answer key or unrevealed future decisions. The final score consists of the day count and totals for `complete`, `clean`, `served`, `denied`, `invalid`, `asks`, `owner_calls` and `actions`. Start a fresh process for another session.

## Wire example

The implementation targets the [MCP 2025-11-25 lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle). It supports this one protocol revision. If a client offers a different revision, check the server's proposed revision before continuing. Send `notifications/initialized` after a successful handshake. The server advertises only a fixed list of tools. It also responds to [ping](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/ping).

The [stdio transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) uses one UTF-8 JSON object per line. This server accepts up to 65,536 bytes per input line including its line ending. Use a fresh string or integer [request ID](https://modelcontextprotocol.io/specification/2025-11-25/basic) each time. Notifications have no ID and receive no reply. Close stdin to end the session.

These requests show a one-day connectivity check. In a client, wait for the reply to each request before deciding what to do next. The end action here deliberately skips the task.

~~~jsonl
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"practice-client","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"practice_start","arguments":{}}}
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"practice_step","arguments":{"action":{"op":"end"}}}}
{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"practice_score","arguments":{}}}
~~~

As described in the [MCP tools specification](https://modelcontextprotocol.io/specification/2025-11-25/server/tools), tools are discovered via `tools/list` and invoked via `tools/call`. Success responses include both `structuredContent` and matching JSON text. Unknown tools and malformed RPC parameters produce JSON-RPC errors. Invalid action shapes or premature score queries return `isError: true` without advancing time. A well-formed action can still be denied by the simulator and cost time. Review the returned observation before trying again.

Run `python -B -m unittest tests.test_mcp_practice` for the local protocol tests. The separate [assistant bridge](assistant-bridge.md) runs a worker from Python and uses a different wire format.

## 中文速查

在项目根目录运行开头的命令，由 MCP 客户端通过标准输入输出连接。进程启动时固定家庭、天数与语言。每次练习只允许开局一次，助手只能读取当前可见信息。先调用 `practice_start`，再逐次调用 `practice_step`。若只想查看当前状态，调用 `practice_observe`。最后一天结束后才能用 `practice_score` 读取汇总。再次练习需要启动新进程。

练习不会提交成绩。服务端只在本地运行，所连接的客户端可能会把观察内容送往模型服务。请仅使用合成材料。
