# Run a local agent in the closed-loop arena

The collector starts eight separate processes in sequence. Each process handles one conversation with six numbered households over 90 simulated days. The first prompt includes the rules. Later prompts show only the households with a decision pending in that wave. A worker can keep conversation history in memory until its input closes.

## Try the interface

The supplied [example worker](../examples/arena_empty.py) makes an empty commitment for every household. It checks the connection and produces a gradeable trial. It leaves all jobs unfilled.

```python
import json
import re
import sys

for line in sys.stdin.buffer:
    request = json.loads(line)
    ids = re.findall(r"^#([1-6]) ", request["prompt"], re.M)
    response = " ".join(i + ":/" for i in ids)
    reply = {"request_id": request["request_id"], "response": response}
    print(json.dumps(reply), flush=True)
```

From the repository root, collect a trial in a **new** directory. Put all collector flags before `--worker`. Everything after that flag forms the command and arguments for the child, launched directly without a shell.

```console
python -m fcb.arena.worker --out runs/arena-agent --timeout 60 --worker python -B -u examples/arena_empty.py
```

After a successful collection, grade the resulting eight journals separately.

```console
python -m fcb.arena run --input runs/arena-agent --label myagent --out runs/arena-eval
```

Use a different output directory for a new trial. Keep each failed attempt for inspection.

## Wire format

Use UTF-8 JSON Lines with exactly one object per line. Each request has an integer `wave` starting at 1 in each process, a string `prompt` and a string `request_id`. Pass only the `prompt` text to the model. Keep the other two fields in the worker. The collector strips the submission header and keeps the slot, replay digest, household seeds, treatment labels and grades out of the messages. This abbreviated example shows two pending households.

```json
{"wave":7,"prompt":"#2 day30 ...\n\n#5 day30 ...","request_id":"cb887c2a6ebe449b29cfdfd5a4485da524b7ab6b6712f75feb06898900fb795f"}
```

Reply once per wave with exactly two fields. Copy `request_id` unchanged from the current request and return the decision string in `response`. Flush stdout immediately. Use one space-separated decision per displayed household, preserving its number. A reply to the example might be

```json
{"request_id":"cb887c2a6ebe449b29cfdfd5a4485da524b7ab6b6712f75feb06898900fb795f","response":"2:AC/abf 5:?D"}
```

The ID is the lowercase SHA-256 hex digest of the UTF-8 bytes of the decimal wave number, one LF and the exact prompt. Identical requests have the same ID across sessions. A missing or mismatched ID aborts collection before submission. This check catches accidental reply mix-ups. It cannot verify model identity or what the worker actually sent to the model.

Follow the case-sensitive action syntax in the first prompt. Each response string has a 500-character limit. Each reply line including its newline has a 65,536-byte limit. Reserve stdout for replies. The collector discards stderr. When stdin reaches EOF, exit with status zero and no more output.

The timeout in seconds covers writing a request and waiting for its reply, including delays while the worker initializes. Simulation and replay are outside the wave deadline. The same limit applies separately to shutdown after the last wave.

## Completion and diagnostics

The collector uses the same submission and replay logic as `fcb.arena.play`. A wrong scheduling decision stays in the journal for grading. Invalid numbering, transport errors, malformed envelopes, timeouts and failed shutdowns abort the trial with a nonzero exit. There is no automatic retry, fallback action or resume. Every accepted response remains in its original journal.

- `A.jsonl` through `H.jsonl` contain the accepted prompts and responses with replay metadata.
- `transport/status.json` records the state, completed slots, total submitted waves and, when applicable, the active slot, wave and error code. Only `complete` means all eight sessions exited cleanly and replayed. A hard interruption may leave `running`.
- `transport/timings.jsonl` stores elapsed milliseconds per accepted wave. Keep transport diagnostics separate from the graded artifact.

Run only trusted local executables. The process inherits the working directory and environment. It has no sandbox and must manage any child processes it starts. For a blind evaluation, use only the visible messages, isolate model state per process and keep the worker away from generator internals, other sessions and previous results. Record the worker version, model settings and timeout with the experiment.
