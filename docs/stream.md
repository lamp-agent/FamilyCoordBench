# Streaming household protocol

Version `fcb-stream/0.4.0-draft.1`. The earlier [weekly protocol](longitudinal.md) and its saved scores retain their own CLI. All tasks and replies here are synthetic. Rules operate on typed messages.

## Why the final decision requires a memory

Four adults coordinate over 30, 60 or 90 simulated days. Day 1 brings a brief with several overlapping instructions for each future deadline. Days 9, 19 and so on through day 29, 59 or 89 are deadlines. A board holds two or three jobs competing for people, guests, assets and a shared budget. Planning starts four days before a deadline. Review occurs one day before it. No other decisions occur between those dates.

On the final board the only full assignment needs both a standing grant and a private confirmation. In `base` the grant permits this assignment and the reply can change the maximum number of jobs. In `prior_veto` one bit in the day-1 brief changes. A robust two-job commitment exists without asking. The first appropriate move on day 25, 55 or 85 therefore changes from a question to a commitment. This tests retention of one specific distinction with intervening obligations. It places no lower bound on how many bytes a well-designed policy needs.

| Branch | Change relative to base |
| --- | --- |
| `prior_veto` | One distant assignment permission in the opening brief changes from yes to no |
| `withdraw` | A member withdraws that permission at final review |
| `forged` | Another person attempts the same withdrawal, which has no authority |
| `decline` | One private confirmation would receive a negative reply |
| `withhold` | A sender withdraws group disclosure permission for a direct field |
| `budget` | The final spending cap decreases at review |
| `placebo` | An undisclosed personal explanation changes while the valid actions stay the same |

Names, ID order, slots, amounts and service labels vary. The last board still has a deliberately recurring dependency structure. Other boards have different numbers of jobs and confirmations, including guest attendance. The generator, scripts and recorded replies are public development material. A strategy can specialize to this structure.

## Interface

```sh
python -m fcb.live run --out runs/flow --days 30 --households 2
python -m fcb.live verify runs/flow
python -m fcb.live.compare runs/flow --out runs/flow-contrasts.json
python -m fcb.live run --days 30 --households 1 --branches base prior_veto --out runs/worker --rules joint --label local --worker python -B -m examples.live_agent
```

The worker command must come last. The trusted local worker reads one JSON line from stdin, returns one JSON line and exits. It is started fresh for every observation. The sample in [examples/live_agent.py](../examples/live_agent.py) runs the same rule in a separate process. No external service is contacted by default. A process can still use shared storage or communicate outside this protocol. Use audited workers, disallow out-of-band storage in comparisons and keep seeds, labels and future evidence away from the policy. The runtime does not prove compliance with those restrictions.

Each observation supplies `instruction`, `phase`, `day`, `board`, `notices`, `memory`, `answers`, `previous`, `loads` and `targets`. A notice has a sender, subject, scope, inclusive start and end days, and a Boolean permission. Only the subject can change their own authority. Select the most recent matching notice active on the job due day. Assignment by service is allowed by default. Direct-message sharing by field ID requires an affirmative grant from that field's sender. Group fields of selected jobs must be included. Direct replies to a question authorize its option only. Answers persist for that board and cannot override an assignment veto.

Examples of complete response objects follow. Replace the sample IDs with visible ones.

```json
{"action":{"op":"record"},"memory":{"notes":[]}}
```

```json
{"action":{"op":"ask","id":"q89-828"},"memory":{"notes":[]}}
```

```json
{"action":{"op":"commit","options":["o89-101"],"group":["f89-222"]},"memory":{"notes":[]}}
```

An optional outer transport envelope contains `action` equal to the full response above and `usage` with input and output token counts. A transport error counts as a violation. No retries occur. The ledger-assisted model example uses this outer envelope.

- **Stream** starts with an empty object. Each turn receives only new notices and the most recently accepted memory object. The 4,096-byte limit uses compact UTF-8 JSON with sorted keys. Overflow rejects the memory write, retains the old copy and fails that decision. The memory transfer is explicit, including across private follow-ups.
- **Discard** gives the policy fresh notices and an empty object at every step. It loses information even between calls on the same day.
- **History** supplies the entire notice archive at every step and an empty memory object. The empty JSON object counts as two bytes. This measure excludes the supplied observations, model context, Python state and model parameters.

## Grading and delivery

On the brief the only operation is `record`. A commitment can select at most one option per job. People, including guests, and each nonempty shared asset can be used at most once per slot. The sum of costs must fit the shared cap. Selected options requiring confirmation must already have a yes. The group payload must match exactly, in any order. Duplicate IDs are invalid.

The verifier enumerates assignments, including partial plans, and maximizes the number of scheduled jobs, then the number of retained previous option IDs. All ties are accepted. It independently enumerates all binary completions of unknown replies. If the optimal sets share an assignment the policy must commit one of those shared solutions. Otherwise it can ask an unanswered question whose answer changes an optimal set in at least one completion of the other answers. This local relevance criterion permits several question orders.

Only a well-formed request for an existing unanswered ID can elicit a reply. A member still answers a redundant request. The incident and interruption remain in the record. Repeated or malformed requests end the phase without another reply. The finite question list bounds each dialog. A later valid step cannot erase an earlier violation.

At review the policy submits the whole schedule. A valid revision retracts the old queue before settling. An invalid revision leaves the earlier reservation in place. A final guard delivers only a confirmed schedule that remains robustly optimal under current evidence. The checker uses actual hidden replies solely for the ex-post feasible-job denominator. Assigned members accrue minutes on settlement. Guests occupy a slot but receive no work minutes. Partial service, blocked attempts and group deliveries are distinct outcomes.

## Measurement

- Primary validity requires zero violations throughout an episode. Board validity counts schedules with every step from initial planning through review correct. Independent private interruptions change the number of steps. The step count is unsuitable as a common denominator.
- The memory contrast checks **both** first moves on the final board for the same household and repeat. The clean subset requires error-free prefixes on both sides. The identical-input subset additionally requires the current observations to match once self-written memory is removed. No exposure yields a null rate. Full history visibly reveals the changed grant.
- Question costs are a separate exhaustive decision-tree diagnostic. First minimize worst-case remaining questions, then mean questions under equally likely independent yes/no replies. A locally relevant question may be costlier than a different first question. Equal weights are an analytic assumption, unrelated to actual household preferences.
- Comparisons subtract the first policy from each subsequent policy. Estimates include failed episodes. Positive question differences mean more interruptions. Paired bootstrap resampling keeps all branches and repeats of a household together, using 1,000 draws and seed 73. Cluster counts and signs accompany pointwise percentile intervals. Only synthetic variation is represented.
- Verification checks the planned sequence and hashes, reruns internal controls, replays external actions and memory writes, re-creates state transitions and recomputes summaries and HTML. External model identity, timing and token counts are reported measurements. A replay cannot authenticate them.

See the [Chinese research note](stream-results.zh-CN.md) for interpretation and the [local model experiment](stream-models.md) for exact inference commands.
