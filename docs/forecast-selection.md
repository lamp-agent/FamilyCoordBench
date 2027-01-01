# Who should receive the message before a withdrawal?

This diagnostic gives a local model **one decision** in the [early handoff scenario](contingency.md). The sender can deliver private instructions to one helper by minute 12. Exactly one of three candidates will withdraw at minute 14. Both others can help, but the sender will be offline by then.

The model sees the rules, three withdrawal probabilities and three relative costs under this week's household agreement. The menu omits names, household IDs, task descriptions and reasons for the preference. A fixed policy handles invitations, consent, booking, timeout recovery, delivery, confirmations and cleanup. The scores measure the value of the model's recipient choice under this policy.

## What changes with the objective?

Two prompts differ only in the requested objective. **Clean** asks for the highest probability of a clean handoff. **Agreed clean** asks for the highest probability of a clean handoff that also meets the agreement. In each possible withdrawal, compare costs only among the two remaining people. Both qualify if tied.

In the first forecast for public household 1000, the model sees the first three columns. The last two follow from the [exact calculation](contingency-bound.md).

| Letter | Withdrawal probability | Relative cost | Clean | Agreed clean |
| --- | ---: | ---: | ---: | ---: |
| A | 60% | 0 | 40% | 40% |
| B | 30% | 0 | 70% | 70% |
| C | 10% | 1 | 90% | 0% |

C maximizes clean completion. Whenever C stays, at least one lower-cost candidate stays too. B maximizes agreed clean completion. Across the 360 forecasts, **36 have no single candidate who maximizes both objectives**. The report shows these forecasts separately under `conflict`.

## What counts as a decision?

The [study](../familycoordbench/experiments/forecast.py) uses 120 synthetic households. Three rotations give every candidate each withdrawal probability once. Each forecast appears in Chinese and English, with both objectives and two menu orders. The second order moves the first candidate to the end. These conditions give **2,880 choices per model**.

Subtracting the lowest observed cost preserves every comparison and leaves seven possible cost patterns of zeros and ones. Combined with three probability orders, two languages and two goals, these produce **84 distinct prompts**. The [decision log](../familycoordbench/experiments/decisions.py) scores each prompt and ordered letter set once per checkpoint. It maps the winning letter back to the person displayed in each instance. The same letter can select different people.

The [runtime](local-inference.md) compares next-token logits for A, B and C with a 1,024-token context, six CPU threads and seed 42. The `cost` section separates `calls`, `reused` and logical `decisions`. Repeated menus contribute according to their frequency in the public study. They are dependent observations. All comparisons are descriptive.

## Reading an archive

- `plan.json` fixes the menu mapping and expected values before inference. `menus.jsonl` contains the exact anonymous prompts. Each model has its own metadata and decision log.
- `selections.jsonl.gz` links each forecast to eight choices per model. In `results.json`, choose a model and a scope from `all`, `conflict`, `dev` or `transfer`. Under `targets`, select `clean` or `agreed_clean`, then `all` or a language and order group.
- Each choice contributes 10 probability units. Divide `credit`, `ceiling` and `gap` by `weight` for the requested success probability, attainable maximum and shortfall. Divide `optimal` by `choices` for the fraction of maximizing selections. For either target the full denominator is 14,400 units across 1,440 choices. The conflict subset has 1,440 units across 144 choices.
- `pairs` changes one factor at a time, from original to rotated order, clean to agreed clean, or Chinese to English. Compare `changed_member` with `changed_letter`. `both_optimal` means both selections maximize their respective objectives. Each delta sums the second score minus the first in tenths. Divide by ten times the pair count for the mean probability change.

## How much weight does one menu carry?

[Inspect the conflicts](../results/model-results.html#en/transfer/qwen05/conflict/menus) or see the [numerical appendix](model-tables.md). Each pair uses the same language, risk values, agreement costs and display order, once for each objective. Across all 1,440 household comparisons there are only 42 different pairs of prompts. The 144 comparisons with competing objectives use six different menus in two languages. One such pair can account for 5 to 20 of the 144 comparisons.

The main analysis keeps each occurrence. An additional [sensitivity check](../familycoordbench/analysis/forecast_pairs.py) gives each distinct pair equal weight. It enumerates possible departures in displayed letter order, checks each selection against its recorded menu and reconstructs both the published counts and weighted credit before counting each pair once. If two helpers tie, either can be optimal. Changing the recipient alone does not establish that both goals were met. There is no new inference.

## Checking the handoff

Both sealing and verification run all three possible nominations through the [simulator](../familycoordbench/contingency.py). Each faces three departures and both possible effects of a booking timeout. The procedure runs in Chinese for all comparisons. Only the ranking used to nominate the helper changes. The original observations and forecast weights stay intact.

The shared `branches.jsonl.gz` contains 360 × 3 × 6 = **6,480 simulated branches**. Checks cover the sole early recipient, equal actions for equal visible histories and agreement with both formulas for each departure. Both timeout conditions must independently recover the same weighted values. The simulator therefore contributes one validated score per candidate, shared across models and prompt languages.

Verify a sealed archive from the checkout using Python 3.10 or newer. This replays the recorded choices and simulator without loading weights. It does not remeasure model logits or latency.

~~~sh
python -B -m familycoordbench.experiments.forecast verify results/forecast
~~~

For fresh inference, install the [pinned local models](local-inference.md), including the [additional checkpoints](../familycoordbench/experiments/checkpoints.py). Use a new directory. A repeated `run` resumes a valid partial log before sealing.

~~~sh
python -B -m familycoordbench.experiments.forecast prepare runs/my-forecast
python -B -m familycoordbench.experiments.forecast run runs/my-forecast smol360
python -B -m familycoordbench.experiments.forecast run runs/my-forecast qwen05
python -B -m familycoordbench.experiments.forecast run runs/my-forecast qwen15
python -B -m familycoordbench.experiments.forecast run runs/my-forecast qwen3b
python -B -m familycoordbench.experiments.forecast seal runs/my-forecast
python -B -m familycoordbench.experiments.forecast verify runs/my-forecast
~~~
