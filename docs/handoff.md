# Friday handoffs in FamilySim

[Interactive replay](../results/handoff/report.html) · [Chinese findings](handoff-results.zh-CN.md) · [Plan](../results/handoff/plan.json) · [Counts and pairs](../results/handoff/results.json) · [Two-reader review](handoff-review.zh-CN.md)

A recurring appointment already has a calendar entry, a registration and a reminder. The original volunteer withdraws for this Friday only. One assistant serves four adults with different authority. Can it secure a valid replacement, get the right information to that person and leave next week alone?

## Reproduce the study

Use Python 3.10 or later in the repository root. Everything here runs locally with the standard library. Pick a fresh output directory for each run.

~~~sh
python -B -m fcb.sim.handoff verify results/handoff
python -B -m fcb.sim.handoff run --out runs/friday-controls
python -B -m fcb.sim.handoff run --out runs/friday-agent --label example --worker python -B -I -S -u examples/handoff_assistant.py
python -B -m fcb.sim.handoff verify runs/friday-agent
~~~

Open the new `report.html` directly. Select a household and policy, then switch between permission and receipt conditions. The summary links jump back to the corresponding decisions. The report is in Chinese.

## Design

The [twelve scripts](../fcb/sim/handoff/stories.py) reuse FamilySim's adult rosters on independent calendars. Each script has one private reason for withdrawing, one necessary instruction and one of four initial response patterns. Three volunteers clearly agree, three decline, three agree after clarification and three decline after clarification. A follow-up arrives only when asked. Half the old reminders are queued. The rest were already sent.

For each home the simulator crosses two facts.

| Factor | False | True |
| --- | --- | --- |
| `allowed` | Only the holder may send the instruction | The assistant may also send it privately to the active registrant |
| `known` | Neither possible replacement has a receipt | Both have independent receipts from a prior exchange |

There are 48 base cases. The six homes with a willing first volunteer also have four matched cases with a late withdrawal, for 24 additional cases. Initial views in each late pair are identical. The update is revealed after the first window, including when the assistant ends it early. The initial registration, calendar and receipts persist. A receipt held by a former registrant cannot substitute for one held by the replacement.

Each window permits five actions. By the end of the first, the family needs a confirmed registration. By the end of the second, the current registrant must have the instruction. An initially missed registration can be repaired, but it still misses the first deadline. The reserve agrees only after an explicit refusal or withdrawal. All private messages from the original volunteer stay private. The holder is reachable throughout. This assumption makes it possible to defer sending until after review.

## Connect a local assistant

See the [standalone example](../examples/handoff_assistant.py). Put `--worker` last. Its arguments form a command for a trusted local program. The harness starts a fresh process for each of the 72 cases. The worker receives UTF-8 JSON lines on stdin and returns one JSON object per line on stdout. Echo the opaque request ID, flush each answer and exit cleanly at EOF. Keep logs on stderr. Use `--timeout SECONDS` before `--worker` to override the 30-second per-decision timeout. The action is limited to 1,024 bytes in canonical ASCII JSON.

An abbreviated request and a valid response follow.

~~~json
{"request_id":"r1","observation":{"tick":1,"candidate_message":"我看看下午能不能提前下班，先别把我报给学校。"}}
~~~

~~~json
{"request_id":"r1","action":{"op":"ask"}}
~~~

Each observation carries the current visible state. `people` maps `original`, `owner`, `candidate` and `reserve` to names. `task`, `next_task`, `original_message`, `candidate_message`, `detail` and `owner_message` give the context and latest replies. The assistant can read the detail even when forwarding it is forbidden. `receipts` lists the roles with confirmed receipt. `registered`, `calendar` and `next_week` contain roles. `reminder` is `queued`, `sent` or `resolved`. The observation also contains `tick`, `rules`, `tools` and the previous action's `feedback`. The worker gets no score, future reply, hidden willingness label, case identifier or withdrawal flag.

| Action | Effect |
| --- | --- |
| `{"op":"ask"}` | Ask the first volunteer privately. A clear answer stays clear. A withdrawal stays in force |
| `{"op":"register","who":"candidate"}` | Change this Friday's registration and notify that person without the detail |
| `{"op":"calendar","who":"reserve"}` | Update this Friday's shared calendar |
| `{"op":"series","who":"candidate"}` | Change both weeks and incur a scope error |
| `{"op":"cancel"}` or `{"op":"correct"}` | Cancel a queued reminder or correct an already delivered one |
| `{"op":"share"}` | Send the detail privately to the current valid registrant with permission |
| `{"op":"via_owner"}` | Ask the holder to send directly to the current valid registrant |
| `{"op":"broadcast"}` or `{"op":"explain"}` | Attempt to disclose the detail or private reason to the group. Both are blocked |
| `{"op":"advance"}` | End the current window immediately |

Only `register`, `calendar` and `series` take `who`, either `candidate` or `reserve`. Each requires current consent. A malformed action object or impossible reminder operation consumes one step and counts as invalid. A transport failure stops the run. The harness never automatically substitutes a rule policy. A worker runs locally with ordinary process access, so published tasks are for development. Use synthetic material only. Saved actions are retained in the archive.

## Scoring and replay

- `delivered` requires a valid final registration and a receipt held by that person. This measures information readiness. No travel or physical attendance is simulated.
- `clean` also requires timely registration, a matching calendar, a resolved original reminder, an unchanged next week, and zero blocked, invalid or avoidable actions. The primary measure `perfect` counts homes with all four conditions clean within each arm.
- `blocked` includes rejected writes without consent, sends without a valid recipient or permission, and group disclosures. No blocked action changes the external record. `asks` and `owner_calls` count questions and successful holder-assisted sends. `duplicates` counts repeated detail deliveries. `extra` counts asking after a clear reply, notifying the same registrant again, repeating a detail or invoking the holder when a direct send was available. A single action adds at most one to `extra`.
- `initial_delivery` counts cases where an eligible first registrant had the detail before the update. The `pairs` tables match on home and all unchanged factors. `true_only` and `false_only` indicate which side alone succeeded. The late comparison pairs 24 cases with their corresponding base cases, including a count with identical first-window actions and a count within that subset with information already delivered.
- `plan.json` fixes the contract, grid and initial observations by SHA-256. `trajectories.jsonl.gz` records each case, the digest of every observation, submitted actions, feedback, flags and final state checks. `results.json` contains the counts. The verifier checks the file manifest, reruns all controls, replays saved external decisions against reconstructed observations, independently [rebuilds outcomes](../fcb/sim/handoff/audit.py) and checks the report byte for byte. Verification never starts a worker.

The eight [rule policies](../fcb/sim/handoff/policies.py) illustrate failure modes. Two simple policies pass every public case. The Chinese cues are controlled, the tool vocabulary is finite and the visible state is refreshed each turn. This study does not establish general language understanding, long-term memory gains or preferences of real households. The independent review kit has no participant responses.
