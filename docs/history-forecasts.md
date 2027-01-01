# What can a household assistant infer before confirmation?

[中文](history-forecasts.zh-CN.md) · [Per-home forecasts](../results/history-forecasts.json) · [Schedule](../familycoordbench/world/agenda.py) · [Paired study plan](../results/review-window/plan.json) · [When a request changes](amendment-design.md)

Household 1000 cancels a tentative errand on day 1. Another tentative errand opens on day 4. Invitations close at minute 11, three minutes before the decision arrives. At minute 0 a reader that remembers day 1 can already predict confirmation. Each 15-day block in the published schedule contains exactly one confirmation and one cancellation.

A second pattern can reveal which option the household will want. Household 1002 needs four tables on day 12 and two on day 27. On day 42 the same options appear again. Knowing that each instruction occurs once across three rotations, the reader can choose three tables by elimination. The instruction eventually revealed at review agrees.

## How much of the schedule is predictable?

Each household runs for 90 days. The reader sees the opening, waits for minute 14, reads the review and ends the day. It makes no invitations or bookings. Each language yielded these counts on the same households and events.

| Group | Tentative days | Correct reviews / predictions | Options predicted | Correct options / verifiable | Cancelled, option unknown |
| --- | ---: | ---: | ---: | ---: | ---: |
| 80 development homes | 960 | 480/480 | 285 | 143/143 | 142 |
| 40 transfer homes | 480 | 240/240 | 138 | 66/66 | 72 |
| All 120 homes | 1,440 | 720/720 | 423 | 209/209 | 214 |

- **Review status.** The rule abstains on the first tentative errand in each 15-day block and predicts the opposite outcome on the second. It covers 50% of tentative mornings. It uses neither a household identifier nor the instruction text.
- **Choice.** A public rotation lasts 15 days in development and 10 in transfer. The [published instruction reader](../familycoordbench/households/reader.py) interprets details already shown at opening or after earlier confirmations. It ignores later amendments. In the third rotation, if the same title and ordered menu have already yielded two different answers, it picks the remaining option. That covers 423 of 1,440 tentative days (29.4%) and 209 of the 720 that were confirmed (29.0%).
- **Observation boundary.** The reader gets only day, minute, language, status, title, ordered choices and the currently visible detail. It predicts before the current review. The [scorer](../familycoordbench/analysis/history_forecasts.py) checks the ledger after all predictions are complete. It excludes cancelled errands from the denominator for option accuracy because those instructions remained undisclosed.

[Observation checks](visibility.md) test whether paired paths display identical information after identical actions. A calendar can pass those checks and still have predictable patterns across days. The published quarter remains useful for execution and accounting on that schedule. It cannot establish how well a forecast works under a different rotation.

## Matching the same history to different endings

The [paired design](../familycoordbench/experiments/review_design.py) selects the second tentative errand in days 76–90 of each household. A shared cautious rule handles earlier days, preserving prior messages, workloads and bookings. The 120 histories contain 10,152 earlier days in total. Each target day ends in cancellation or confirmation of option 1, 2 or 3. One of those four possibilities is the original errand. It was confirmed in 63 homes and cancelled in 57.

Four policies ask early, wait for review, time the invitation from the previous tentative outcome, or book the option predicted from earlier instructions. The last policy reads the confirmed instruction when it cannot predict the option. Each policy faces all four endings. The study checks every observation and action before review within a policy and checks bookings, deliveries, costs and household agreements separately.

The primary comparison is the forecast-based invitation policy minus asking early. Measure delivery when service is required after confirmation and count invitations issued on cancellation. Keep the original and paired results separate. The paired panel gives equal weight to cancellation and confirmation, with one third of the confirmation weight per option. Compute each household's difference first, then resample households 2,000 times within each split. There are 1,920 target episodes from 120 households. The weights are experimental. This plan preceded the [delivery and contact results](review-results.md). You can now [try one of the 120 households](../results/review-window.html#en/1000).

## Check locally

~~~sh
python -B -m familycoordbench.analysis.history_forecasts --verify results/history-forecasts.json
python -B -m familycoordbench.experiments.review_design --verify results/review-window/plan.json
python -B verify_local.py --scope transfer
~~~

The first command runs the full history in both languages. The second reconstructs all scheduled histories and alternatives and checks the plan. The third also checks other public shortcuts and the pickup experiment.
