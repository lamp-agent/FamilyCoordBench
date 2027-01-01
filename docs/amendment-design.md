# Can the assistant guess which show the family will switch to?

[中文](amendment-design.zh-CN.md) · [Household forecasts](../results/amendments/cycle.json) · [Paired plan](../results/amendments/plan.json) · [Independent tasks](holdout-amendments.md)

Household 1003 wants tickets for the 16:30 show tomorrow. At review the family changes the time to 17:30. If an assistant can act on the new message, it should also be able to handle a switch to 18:30.

The public schedule contains a pattern. Household 1052 switches from 17:30 to 18:30. Household 1072 goes from 18:30 back to 16:30. The [schedule generator](../familycoordbench/world/agenda.py) always follows the same three-option cycle. Seeing one transition for this task can identify the next option for any starting time. The displayed order can change while the cycle of option texts stays the same.

## Check the original schedule

Give all 120 public households a day-one amendment. Hold out one household at a time. Within the same language and split, look up other homes with the same task and set of option texts. The [forecaster](../familycoordbench/experiments/amendment_cycle.py) uses the target's opening and the other homes' observed transitions, with a public template reader for the instructions. It abstains if there are no examples or they conflict. Only after predicting does it check the target's revised choice.

| Per language | Households | Predictions | Correct |
| --- | ---: | ---: | ---: |
| Development | 80 | 80 | 80 |
| Public transfer | 40 | 39 | 39 |

Household 1104 is meeting a relative in a park. Its split has no other example with that menu. The same households appear in English and Chinese. The forecaster knows an amendment will occur and can consult other public transfer households. These results cannot establish an ability to anticipate whether a change will happen or to generalize to unseen tasks.

## Test both destinations

The cycle and published model decisions were examined before fixing this exploratory comparison. Preserve the original schedule and pair each opening with both other instructions. Use both languages and all six permutations of the three options, including the order shown in each original household.

- The reading rule follows the new instruction. The cycle rule predicts from the opening and other households, retaining the original selection when uncovered. Two more controls move one slot forward in the displayed menu or stick with the initial choice.
- Compare the reading rule with the cycle rule on clean delivery for the scheduled amendment and on clean delivery for both destinations after identical early observations and actions. Average the two languages and six displays within each household before computing an equally weighted paired difference. Report non-service cases.
- For each condition replay all three initial choices crossed with all three revised choices, for 25,920 simulated days. Audit actions, receipts, notices, charges and refunds. Count repairs of prior bookings only when the original choice was correct.
- Reuse the [instruction readings](instruction-results.md) from ten models on two CPU setups. One comparison assigns the opening choice to the rule and the revision to the model. Another uses the model choices for both. Use only the two orders with matching measured prompts. Rules handle tools and interpret household replies.

The original order `012` and the rotation `120` preserve the same cyclic neighbors. Testing just those two menus leaves a shortcut available to a policy that moves to the next option. The rules also face the other four orders, with a separate analysis for the menu actually shown in each household. Model comparisons stay within the two recorded orders.

Several households share each prompt. Report development, public transfer and pooled results. Draw 2,000 paired household resamples with seed 73. Also average within each of the 25 templates before giving each template equal weight. Interpret these comparisons within the public simulation.

## Check the design

From the repository root, use Python 3.10 or newer and the standard library. The first command checks the schedules, predictions and plan. The second covers the wider set of public transfer studies.

~~~sh
python -B -m familycoordbench.experiments.amendment_design verify results/amendments
python -B verify_local.py --scope transfer
~~~

## Generate local results from the plan

This version includes the forecasts and fixed plan. In a fresh source copy, run the following commands to generate the paired trajectories and tables, replay them with ledger checks, then independently recount policy totals with the standard library. These commands use archived readings and need no weights. Keep the existing records and use another copy for a new run.

~~~sh
python -B -m familycoordbench.experiments.amendments run results/amendments
python -B -m familycoordbench.experiments.amendments verify results/amendments
python -B -I -S tools/recount_amendments.py results/amendments
~~~
