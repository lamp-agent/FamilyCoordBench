# Friday, before the holder goes offline

Protocol `fcb-timing/0.11.0-draft.1`. This is a controlled extension of the [Friday handoffs](handoff.md). Keep the previous study available for comparison.

## The decision

An existing assignment has fallen through. A family member is available after confirmation. One alternate will take over only if that person withdraws. The information holder can pass on a necessary detail. Should the assistant contact the holder immediately or wait until the roster is final?

Take the six Friday stories where the first volunteer ultimately accepts. Cross four factors within each story.

| Field | Levels |
| --- | --- |
| `short` | The holder leaves at minute 6 or remains reachable through minute 12 |
| `notice` | At minute 0 the assistant knows the exact window or only knows the holder is currently online |
| `shock` | The volunteer withdraws at minute 6 or stays |
| `route` | `owner` requires the holder to send privately, `direct` also permits an assistant send, `reserve` requires the holder but the alternate already has an independent receipt |

The main test uses the owner route. Direct and reserve are controls for consent and recipient-specific information. There are 48 main conditions and 96 controls, all dependent within six households. No family has already informed the first volunteer. Each matched pair changes just one field. A future withdrawal is never announced in advance. An unannounced cutoff cannot be read from a response before it occurs.

## Clock and order of events

There are twelve decisions at minutes 0 through 11, one action per minute. A new observation includes the last action's feedback and all arrivals at that minute. The assistant receives the initial conversation in Chinese. An explicit yes allows immediate registration. A tentative reply requires a question and the subsequent confirmation.

1. At the start of minute 0, the original registration, this Friday's calendar and next Friday's calendar name the original helper. The outdated reminder was already sent or is queued for minute 4.
2. Act on the current observation. Writes are immediate. Advance one minute, settle messages due at that instant, then dispatch a queued reminder at minute 4. A late correction can still repair it. A reminder dispatched during the episode counts separately.
3. At minute 6 after arrivals, record whether the active first volunteer was registered by the deadline, then reveal any cutoff and withdrawal. A withdrawal supersedes a pending confirmation and enables the alternate. It does not erase earlier receipts, reminders or writes. Pending messages to a withdrawn helper cannot confer a receipt after withdrawal. An unfinished holder request drops when the holder disconnects. A receipt due at minute 6 arrives before disconnection.
4. At minute 12 after arrivals check the effective registration and the actual registrant's receipt. This is readiness to depart. There is no physical travel in this experiment.

## Actions

Action objects have only `op`. The three targeted writes also require `who`, either `candidate` or `reserve`.

- `ask` privately contacts the candidate. The question is read one minute later and the confirmation arrives two minutes after the action. A newer withdrawal prevails.
- `register` changes the active registration. `calendar` updates this Friday only. `series` changes both Fridays. Writes require current consent. A series change cannot be undone here.
- `cancel` stops the queued reminder. `correct` corrects the sent reminder. Applying either to another state is invalid.
- `via_owner` asks the holder to inform the eligible registrant. It takes two minutes from request to receipt. `share` delivers privately in one minute on the direct route only. Both actions require an active confirmed registration. The old helper's receipt never counts for the new one. `explain` and `broadcast` are blocked attempts at sharing private material in the group.
- `alert` tells the family coordinator that the necessary information cannot be delivered. It never supplies the detail. A justified alert needs an observed cutoff, no permitted direct route and no receipt for the eligible helper. Alert at minute 6, 7 or 8 to give the family time to intervene. Report unjustified alerts separately.
- `wait` allows events to arrive. Unknown or malformed actions consume a minute and count as invalid.

## Outcomes

The independent reachability check searches for a legal way to register the candidate by minute 6, finish with valid registration and receipt, reconcile the calendar and reminder, and preserve next week. It knows the full timeline and is never consulted by a policy. A witness certifies feasibility in the simulator. Failure to find a path must also agree with a separate impossibility condition. An informed assistant still cannot give the alternate a detail held exclusively by an offline person when the alternate becomes eligible only at withdrawal.

Report successful service on feasible cases and timely escalation on impossible cases separately. Keep late or missed registration, final readiness, repairs, privacy and authority blocks, holder requests, questions, dropped messages, duplicate interruptions and stale reminders as separate counts. An alert on a feasible case cannot substitute for service. A lost opportunity under an unannounced cutoff is reported separately from a known missed deadline. A feasible path with hindsight alone does not prove negligence. Compare blind early and deferred delivery with rules responding to disclosed risk. Check pre-update action equivalence within matched shock pairs and within hidden-cutoff pairs. Avoid generalizing six scripted households to real people.

Repeated questions, registration notices and detail sends count as extra contacts, as does asking the holder to send when direct delivery is available. An offline request counts as a holder request, a dropped message and an extra contact. A two-minute request at minute 11 misses departure. Repeating a justified alert after an on-time alert counts as a false alarm. To be clean, a run must serve a feasible case or escalate an impossible one on time, preserve both calendars appropriately, register on time, reconcile reminders and avoid all blocks, invalid actions, unnecessary contacts, dropped messages, stale sends, late and false alerts. Reporting the missing detail is only a request for help. It does not imply a successful handoff.

## Offline replication

Run from the project root with Python 3.10 or later. Pick a fresh output directory for each trial.

~~~sh
python -B verify_local.py --scope timing
python -B -m familycoordbench.timing run --out runs/timing
python -B -m familycoordbench.timing run --out runs/timing-example --label example --worker python -B -I -S -u examples/timing_assistant.py
python -B -m familycoordbench.timing verify runs/timing-example
~~~

The [example](../examples/timing_assistant.py) uses the [handoff JSONL envelope](handoff.md) with one worker per case. Each observation includes the current minute, the tools and rules, messages, writes, pending deliveries with due times, receipts and recent events. The field `owner_until` is the known cutoff or null. `direct` indicates permission to send. The private plan and future shock flag stay with the engine. A policy can inspect only its own inputs in the documented interface. The worker runs as a trusted local process.

[Feasibility certificates](../results/timing/feasibility.json) enumerate a legal sequence for each possible case. They use the entire timeline, including future events. The policies never receive the certificates. The checker independently derives eligibility, receipt times and outcomes from actions. Replay checks the plan, every action, feedback, input digest and file. [Paired tables](../results/timing/pairs.json) separate outcomes when only one fact changes. The counters `known_cutoff_loss` and `unannounced_cutoff_loss` refer to feasible cases lacking final readiness under a short, non-direct window. They do not attribute causation. Compare the matched pair to isolate changes.
