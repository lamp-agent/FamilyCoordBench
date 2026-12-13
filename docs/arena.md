# Direct scheduling in a household conversation

[Trial design](arena-plan.md) · [Interactive results](../results/arena90/report.html) · [Findings](arena-results.zh-CN.md) · [Play a separate example](../results/arena-practice.html) · [Worker contract](arena-worker.md)

This trial asks an assistant to choose an action from a household conversation, receive private answers, then act again. A synthetic service checks the actual booking and queued group messages. The assistant decides which options, questions and fields to use. All commands below work from the project root with Python 3.10+ and the standard library.

## Run, replay or inspect

```sh
python -m fcb.arena verify results/arena90
python -m fcb.arena run --input results/arena90/inputs --label session --out runs/arena-copy
python -m fcb.arena inspect results/arena90 --seed 300 --branch base --due 29 --out runs/one-board.json
python -m fcb.arena.alternatives results/arena90 --verify results/arena-alternatives.json
python -m fcb.arena.practice --out runs/play.html
```

Pick a fresh output path each time. To evaluate your own program, follow [the JSONL worker example](arena-worker.md). Use a distinct label such as `myagent`. The label `session` requires the eight original inputs and [sealed receipt](../results/arena-session-receipt.json).

The verifier checks the artifact manifest, frozen worlds, instructions, allocation and observed messages. It replays each accepted submission through the simulator, checks action validity using a second implementation, and regenerates the controls, comparisons, presentation and outcome tables. Replay uses earlier [permission measurements](relay.md) in the repository. It never contacts a model. The separate alternatives check uses verified traces to count the valid choices lost under a single reference. It does not change the simulator.

## What each participant saw

In commit [`39c5943`](https://github.com/lamp-agent/FamilyCoordBench/commit/39c59438043723a8672f3671a04dfe5ce05637f1) we fixed the design, allocation, synthetic worlds, rendered prompts, legality checks and metric definitions. The 24 seeds 300–323 map to the 24 public English styles from the [previous pilot](relay-plan.md). Each synthetic household has four adults, two timelines and nine planning boards with deadlines 9, 19, …, 89. Each timeline includes a plan four days before each deadline and a review one day before it. The day-one inbox is filed automatically. The assistant can interrupt a household member with a private question, see the reply, then decide again. Previously retained options are visible as `old` at review. An empty value can indirectly reveal that a plan was rejected.

The history service returns every received notice whose effective interval intersects the five-day window ending on the due day, in arrival order. This retains expired, conflicting and proxy instructions. The participant must work out which notice is authoritative on the exact due day. Text represents assignment consent, direct-field sharing permission and booking confirmation. IDs are shortened to local letters. Workload minutes and targets are omitted. This measures retrieval-assisted scheduling. Use [the separate streaming protocol](stream.md) for bounded memory.

Each of the eight fresh AI contexts handled a fixed numbered list of six households, three base and three variant timelines. Every intervention type is represented once in each context. Both sides of the same household go to different contexts. At each wave the assistant acts once for each still-open timeline. The first wave contains the common instructions. Later waves present the complete current boards with the same local numbering. Members in different households may have the same name.

The pilot used fresh assistant sessions in the host runtime, instructed to use only the local play command, make decisions directly, avoid external solvers, other files and other sessions, and continue until completion. These are procedural instructions. They provide no technical sandbox or independent model attestation. No explicit grades or error descriptions were supplied during decision making. All eight slots finished. Their journals contain accepted answers and UTC acceptance times, excluding private reasoning. There is no evidence of the backend version, exact token budget or user-perceived latency. Manual collection and the JSONL collector share the same screens and action parser.

## Rehearse one slot by hand

```sh
python -m fcb.arena.play runs/rehearsal A
```

Read the wave and 12-character tag. Append that tag and a quoted response to the same command. Each response must have one numbered token for every displayed household. For example, `1:BC/bf` commits options B and C and forwards fields b and f, `2:?D` asks the member associated with option D, and `3:/` submits an empty plan. Omit numbers no longer displayed. Supply all pending numbers in a wave. Reopening the same slot without a tag returns the pending view. Do not run two writers on one slot. Complete A through H to produce a scoreable set. A malformed numbering envelope can be fixed before acceptance. A decision error after acceptance stays in the trajectory.

## Outcomes and comparisons

- **Primary** requires both full timelines to pass, including the automatic opening action. Every decision and settlement must comply. See [full action rules](stream.md). All legal choices are accepted, including different task assignments and different informative questions. Obligatory delivery of every authorized field for a selected job is a design assumption.
- **Other views** include single-timeline success, valid boards, first eight and final boards, actual fulfillment, attempted disclosures and unnecessary interruptions. Count each accepted reply, even after an unnecessary question. A blocked attempt need not have caused a delivery. One rejected review can still leave a valid reservation intact.
- **Counterfactuals** change an early veto, a real withdrawal, a third-party withdrawal, one private answer, permission to share a field or the budget. Only four households per intervention are available. The first eight boards have matching initial household screens after normalizing the household number. Neighbouring screens, slot and previous dialogue can differ. The subsequent replies and old plans depend on actions. Cross-session differences alone cannot identify intervention effects.
- **Uncertainty** uses 1,000 bootstrap draws, seed 73, resampling households within intervention strata and retaining both sides. Differences use primary minus reference, with both systems paired on worlds. Dropping one session removes all six households it touches, including counterparts in other sessions. The resulting eight values are a sensitivity check. Neither these ranges nor household bootstrap intervals resolve within-session dependence.
- **Controls** include a typed-permission lookahead planner, an eager question strategy, a keyword reader and the three fixed dual-mapping readers from the previous pilot. The last four pass predicted permissions to the lookahead planner. No fresh language-model trials are counted for them. The controls have structured metadata, with workload tie-breakers neutralized. They are diagnostic comparisons and cannot establish an equal-budget model ranking.

## Materials

- [Plan](../results/arena90/plan.json) and [receipt](../results/arena-session-receipt.json) bind the task and accepted pilot files. The receipt was committed after collection and before computing the aggregate pilot outcomes. It includes an external-to-the-journal digest covering the final response. The records support consistency checks. They are not independently signed or timestamped.
- [Slot A journal](../results/arena90/inputs/A.jsonl) illustrates the per-wave evidence. The linked digest binds the previous accepted response and current prompt. Journals include multiple concurrent households. Never supply an entire journal as input to a new agent.
- [Complete episodes](../results/arena90/episodes.jsonl.gz) are newline-delimited JSON. Every record contains typed evaluator observations, decision actions, effects, private replies and final settlement. Use `inspect` to separate the participant-visible household from grader-only alternatives.
- [Results](../results/arena90/results.json) include individual household counts, agreement, sensitivity and action audits. [Comparisons](../results/arena90/comparisons.json) include paired intervals. [Single-reference audit](../results/arena-alternatives.json) orders legal commitments by their sorted internal option IDs, or questions by ID. Counts are conditional on states actually reached. This diagnostic and the prefix sequence comparison were added after fixing the primary design.

The project ships development worlds and logs. The separate candidate pool remains unused and outside the archive. A high score on these materials cannot establish performance on unseen households or perceived acceptability to real family members.
