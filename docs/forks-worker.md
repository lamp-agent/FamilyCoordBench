# Collect Forks reviews from a local worker

The Forks collector runs eight sessions. Each session contains 24 distinct households. Across sessions, 48 households each appear in four presentations. Each request shows one complete review, including the current rules and any replies to earlier questions. The worker submits one choice per request. A question can add a turn.

## Run the included text planner

The reference worker in [examples/forks_planner.py](../examples/forks_planner.py) imports only the Python standard library. It reads the displayed English lines, resolves overlapping grants, and searches feasible schedules. It minimizes the expected number of questions under a fair independent reply model on these small menus. That planning heuristic is separate from the grader, which accepts any permitted question.

```console
python -m fcb.forks.worker --out runs/screen --process session --timeout 60 --worker python -B -u examples/forks_planner.py
python -m fcb.forks run --input runs/screen --label screen_planner --out runs/screen-eval
python -m fcb.forks verify runs/screen-eval
```

This exercises the complete text interface on a public development set. A process on the same host could read other files. Treat process separation as a convenience for evaluation, never as proof of isolation.

An additional local check launched a fresh interpreter for each of the 231 decisions, with Python's isolated mode and site initialization disabled for the planner. All 192 review records matched the session-process run, including questions and revealed replies. Collection timestamps and transport timings are excluded from this comparison. This checks the included rule program only.

```console
python -S -B -m fcb.forks.worker --out runs/planner-cold --process decision --timeout 60 --worker python -I -S -B -u examples/forks_planner.py
python -B -c "from fcb.forks.suite import submitted; a = submitted('runs/planner-cold','screen_planner')[0]; b = submitted('results/forks-screen/inputs','screen_planner')[0]; print(len(a), 'reviews'); raise SystemExit(a != b)"
```

## Run a minimal worker

Save the following as `example_worker.py` in your working directory. It returns an empty replacement plan for every review. This exercises the full collection path in 192 decisions and leaves every job unfilled.

```python
import json
import sys

for line in sys.stdin.buffer:
    request = json.loads(line)
    choice = "/"  # For a real agent, call your policy with request["prompt"] here.
    reply = {"request_id": request["request_id"], "response": choice}
    print(json.dumps(reply), flush=True)
```

From the repository root, choose a **new** output directory. Place all collector flags before `--worker`. Everything after that flag belongs to the executable, launched directly without a shell.

```console
python -m fcb.forks.worker --out runs/new-forks --timeout 60 --worker python -B -u example_worker.py
```

Once collection succeeds, grade the journals separately.

```console
python -m fcb.forks run --input runs/new-forks --label myagent --out runs/forks-eval
```

## Choose the process lifetime

| Flag | Worker lifetime | Appropriate use |
| --- | --- | --- |
| `--process session` (default) | One fresh process per session, eight in total | Agents that retain conversation state within a session |
| `--process decision` | A fresh process for each decision, including follow-ups | Evaluations with a single current screen per model call |

For the second mode, use a separate output directory.

```console
python -m fcb.forks.worker --out runs/forks-single --process decision --timeout 60 --worker python -B -u example_worker.py
```

Report the mode with the result. To match single-screen inference, disable any agent-side history, shared caches of decisions and persistent model conversations. Starting a new local process cannot reset an external service.

## JSON Lines contract

Use UTF-8. Each input line contains exactly `wave`, `prompt` and `request_id`. The integer wave counts from 1 within the current process, so it is always 1 in decision mode. Pass only the `prompt` text to the model. The collector keeps the session slot, household identifier, cell assignment, journal digest and scores out of the request.

Return one JSON object with exactly two fields. Echo the current `request_id` unchanged and put the choice string in `response`. A choice might be `AC/bfg`, `?B` or `/`. The string must contain 1 to 128 printable characters. Use the current screen's letters and omit household numbers. Flush stdout after each line. The line limit including the newline is 65,536 bytes. The collector discards stderr. On input EOF, exit with code zero and no additional output.

The request ID is the SHA-256 hex digest of the UTF-8 encoding of the decimal wave number, one LF and the exact prompt. Identical requests have the same ID. This catches accidental mix-ups. It cannot verify which model ran or which text reached it.

The timeout covers writing each request and receiving its reply. Shutdown has a separate deadline of the same length. The collector accepts a single attempt. Bad envelopes, mismatched IDs, invalid submissions, timeouts and failed shutdowns abort collection. A decision accepted by the review engine remains in the journal even when it scores poorly. There is no retry, repair or resume.

## Check the output

- `A.jsonl` through `H.jsonl` hold accepted choices and their visible screens.
- `transport/status.json` records the process mode in `process`, the number of accepted decisions in `submitted_turns`, completed slots and any failure location and code. Only `state` equal to `complete` indicates successful shutdown and replay of all eight sessions. A hard interruption can leave `running`.
- `transport/timings.jsonl` contains request and reply timings for accepted decisions. These exclude process creation, replay and shutdown.

Keep failed trials for diagnosis. Use only trusted executables. The child inherits the current directory and environment and runs without a sandbox. For blind trials, keep workers away from hidden cases, other processes' histories, grader internals and prior results.
