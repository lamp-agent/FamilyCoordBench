# Closed-loop decisions in simulated households

Each model chooses one action from a Chinese menu. The simulator executes it and builds the next question from the resulting observation. The two studies give the model control at different points.

| Study | Model decides | Supplied by the experiment | Workload per model |
| --- | --- | --- | --- |
| [Booking recovery](../results/recovery/plan.json) | Which operation to perform after a timeout, including when to stop | Helper selection, agreement, initial booking attempt and all tool arguments | 80 episodes, up to 5 decisions each |
| [Contact selection](../results/contacts/plan.json) | Whom to ask first and whom to ask after the reply | Availability profiles, exact allocation of confirmed offers and booking | 80 configurations × 16 calendars × 2 decisions |

Both studies use the same 20 public synthetic households. Within each of ten household structures, a deterministic hash selects one household from `dev` and one from `transfer`. Repeated menu orders, faults and calendars are matched conditions within a household. The studies isolate menu decisions under these conditions. They do not measure free-form tool use, unsupervised planning across days or interactions with real residents.

## Booking recovery

The [recovery policy](../familycoordbench/experiments/recovery.py) runs the household agreement rule until the first booking times out. In `before`, the service has made no change. In `after`, it has registered the booking and lost the receipt. For a given household and menu order the model sees the same initial question in both cases and must make the same first move. A query reveals the booking state.

The model sees the task, agreed helper, selected option, forwarding permission, latest receipt, known booking state, delivery and notification status, alerts and remaining budget. In the original menu, A through F mean query, resubmit the same booking, forward the instructions privately, send a confirmation, alert the owner and end the day. The rotated menu moves the first two operations to the end.

An explicit end consumes one decision. After five other choices the simulator ends the day automatically, records `truncated` and scores the state the model reached. No repair policy takes over. Three controls share the same starting point. `repair` queries, books only if needed, sends missing instructions and confirmation, then ends. `repeat` keeps resubmitting. `stop` ends immediately.

**Primary measure.** For each menu order, divide `both_clean` by 20 households. A household qualifies only if both fault conditions finish cleanly. Each order contains 40 individual episodes. The stricter `clean_both_faults_both_orders` counts households with all four episodes clean, also out of 20. Recovery reports descriptive counts.

The [world scorer](../familycoordbench/world/environment.py) checks the booking, helper, instructions and confirmation. Clean completion also requires a resolved write and no recorded violations such as premature calls, duplicate messages, unnecessary disclosure or false alarms. A blocked action before querying increments `unresolved_calls` even if a later query clears `unresolved` by the deadline. The report keeps completion, charges, contact errors and budget exhaustion separate.

## Contact selection

Each [contact task](../familycoordbench/experiments/contacts.py) has four residents and three errands. One errand's weight switches between 1 and 4 while the others remain at 2 and 3. Each resident has two equally likely availability profiles, independent across residents. The experiment enumerates all 16 joint calendars for each priority setting and menu order.

The prompt shows owners, weights, fees, the budget, shared resources, time windows including travel and each candidate's two possible replies. The model chooses one of four residents, sees that person's actual reply, then chooses one of the remaining three. A reply offering no availability still costs a contact. Rotation moves the first remaining candidate to the end at each question.

The [planner](joint-planner.md) then maximizes the weight of confirmed, compatible bookings under the budget. The model never selects bookings. The `first_two` control chooses the first visible letter twice. Three planning controls can stop early. `fixed` chooses a contact set in advance, `greedy` looks one question ahead and `adaptive` optimizes the full two-contact decision tree. An [independent check](joint-audit.md) verifies the reachable ceiling, booked offers and consistency of actions across identical histories.

**Primary measure.** Each configuration stores `points` and the adaptive `ceiling` as sums over 16 calendars. Divide `regret = ceiling − points` by 16 for the mean loss in points per calendar. Average the four priority and menu combinations within each household. Lower regret is better. The ceiling uses only information available through the allowed contacts.

For each model and split, the [paired analysis](../familycoordbench/analysis/paired.py) subtracts model regret from `first_two` regret. Positive differences favor the model. Each comparison has 40 matched configurations in 10 households. The descriptive 95% percentile interval resamples households 2,000 times with seed 73. Two-sided exact sign tests exclude tied households. Holm adjustment covers all eight model-by-split comparisons.

Order and priority diagnostics compare the people contacted, in sequence. Each contrast has 40 pairs overall. A pair counts once if the sequence changes in any matched calendar. Within one configuration, `changes_after_answer` also counts a planning control that stops after one reply in some calendars and continues in others.

### Does a fixed position give the same result?

The original comparison uses the first available letter twice. A [post hoc check](../familycoordbench/analysis/contact_positions.py) also evaluates all 12 combinations of four first choices and three second choices. A position rule ignores both the written request and the first person's answer. The second letter refers to the menu that remains after the first contact. Each rule still receives the same two contacts and the same allocation procedure.

[Inspect one checkpoint](../results/model-results.html#en/tools/qwen05/positions) or check [all 12 rules](model-tables.md). For a match, the contacts, actions and settlements have to agree on all 16 calendars in a configuration. Two different choices can earn the same number of points. Even a complete match shows only that a fixed rule reproduced the observed behavior on this grid.

## Model calls and replay

Both plans use `smol360`, `qwen05`, `qwen15` and `qwen3b` with 1,024 tokens of context, six CPU threads and seed 42. The [local runtime](local-inference.md) resets context, scores the allowed single-token letters and picks the largest next-token logit. Ties go to the first listed letter. No output token is sampled.

The [decision log](../familycoordbench/experiments/decisions.py) stores one row in `<model>/decisions.jsonl` per distinct prompt and ordered label string within a study and checkpoint. Each row binds the plan and model metadata to the prompt digest, candidate IDs, logits, choice and cost record. `decisions` counts all selections, `calls` counts distinct evaluations and `reused` counts cache hits. Token and latency totals cover distinct evaluations.

The contact plan fingerprints 720 possible menus, nine per configuration. A deterministic policy reaches only the opening question and two replies to its chosen first contact. This yields three distinct evaluations per configuration across the 16 calendars, or 240 across all 2,560 decisions. Recovery prompts depend on tool replies, so its plan fingerprints the menu and control trajectories.

### Verify a sealed archive

Run from the repository root with Python 3.10 or newer. Verification uses only the standard library.

```sh
python -m familycoordbench.experiments.recovery verify results/recovery
python -m familycoordbench.experiments.contacts verify results/contacts
```

Verification rebuilds prompts, checks the logged decisions against their candidate logits, replays the simulated actions and compares the episodes, summaries and file digests. It cannot independently reproduce the logits or timings from the logs alone.

### Collect a new archive

Install the [local inference runtime](local-inference.md) and supply the pinned GGUF files under `.local/`, including the [additional checkpoints](../familycoordbench/experiments/checkpoints.py). Use fresh directories. This Python example runs both studies from the checkout.

```python
from familycoordbench.experiments import contacts, recovery

for study, root in ((recovery, "runs/my-recovery"), (contacts, "runs/my-contacts")):
    study.prepare(root)
    for model in study.MODELS:
        study.collect(root, model)
    study.finalize(root, verify=False)
    study.finalize(root, verify=True)
```

To resume a model with a valid partial log, repeat `study.collect(root, model)` using the same unsealed directory and runtime metadata. Seal with `verify=False` after all four logs are complete. A fresh inference run can differ across runtime builds and hardware.
