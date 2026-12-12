# Reading the household-level results

Each episode represents a policy on one household, one branch and one repeat. The independent unit in the bootstrap is the **household**. The generated timelines for two branches of the same household share information. Repeating a model call on that household adds observations but does not add a household.

## Input and pairing

Use the runner's flat episode summaries for a single policy, split, horizon, suite and protocol. Both functions consume iterables. The output contains only JSON-compatible values.

```python
from fcb.statistics import summarize, compare

report = summarize(rows_a, draws=1000, seed=73)
paired = compare(rows_a, rows_b, draws=1000, seed=73)
print(report["pass_rate"], report["ci95"]["pass_rate"])
print(paired["delta"]["burden_gap"], paired["gap_episodes"])
```

The observed branch × repeat grid must be complete for every household. Duplicate keys, gaps in the observed repeat range, mixed metadata, invalid counts and nonfinite measurements are rejected. The comparison also requires identical episode keys, planned step counts per domain, feasibility counts and any supplied scenario or template IDs. This prevents silent deletion of unmatched episodes. An entire missing household or branch on both sides is invisible to a grid inferred from the data. Check experiment manifests before computing a report. Retain failed model calls in the dataset.

Always provide the same `protocol_version` and `suite_id` for all rows in an experiment. The reporting functions also accept legacy inputs omitting either field throughout. They do not verify the identity of an external model or enforce a common inference budget. A policy label may appear on both sides of a comparison, so retain the configuration and version of each run.

## Estimands

| Field | Computation | Interpretation |
| --- | --- | --- |
| `pass_rate` | Passing episodes / all episodes | Probability of joint compliance under the evaluated plan |
| `all_branches_pass` | Fraction of household–repeat pairs passing every branch | Robustness to the full branch set, evaluated separately on each repeat |
| `step_accuracy` | Sum of correct steps / sum of steps | A longer episode contributes more steps |
| `fulfillment_rate` | Sum fulfilled / sum feasible | Covers obligations the household can carry out |
| `burden_gap` | Mean observed gap among passing episodes | Lower is better. Always inspect the number of included episodes |

The first four measures are proportions in [0, 1]. A difference of 0.05 means five percentage points. The report contains the numerator and denominator counts, per-domain step accuracy, per-branch episode pass rates and two different measures of violations. `violations` counts incidents. `violation_episodes` counts episodes affected at least once by each category. Categories can overlap.

`usage` gives total input tokens, output tokens and latency in milliseconds when every episode reports the relevant measurement. Otherwise that total is null. The count of known episodes is available for each field. Summed latency measures cumulative individual call time. Concurrent runs can have a shorter wall-clock duration.

## Paired differences

All deltas use **A minus B**. Positive favors A for completion and accuracy. Negative favors A for the workload gap. For the gap, `common_passed` counts episodes passed by both policies. `gap_episodes` counts those with both gap measurements available. Only those pairs enter the mean difference. This avoids comparing policies over different sets of successes. It is still a selected population. Show pass rates alongside burden results and avoid ranking an approach on a small favorable subset.

## Uncertainty

For each metric, sum numerator and denominator contributions within each household. For differences, subtract matched numerator contributions before resampling. The policies share the same denominator, including the matched subset for the gap. Draw as many households with replacement as there are informative households, keeping all their episodes and repeats together. Recompute the pooled ratio for each draw. The interval uses the 2.5th and 97.5th percentiles with linear interpolation at rank `(draws - 1) * p`. Sorted household IDs and a local seeded generator make the result reproducible under row reordering.

A household with zero denominator for a measure does not inform that conditional measure. The interval for that measure conditions on households with positive exposure. `bootstrap.informative_households` reports those counts. A zero total denominator produces a null estimate. Fewer than two informative households produce a null interval. Constant observed scores can produce a zero-width empirical interval. This does not imply a known population score.

The intervals are pointwise and quantify variation across sampled synthetic households under a fixed generator, task set and run configuration. They cannot establish generalization to new mechanisms, real households or other models. Few households, rare violations and many policy comparisons require additional study design and uncertainty analysis before drawing strong conclusions.

## What changed at the intervention

Run `python -m fcb contrasts results/transfer90 --out runs/transfer-events.json` to validate the inputs and compute the descriptive paired event report. A branch is matched to the same household and repeat in `base`. A single control can therefore be used seven times. These pairs are correlated.

- `focal_valid` measures whether both the plan and review for the intervention job were valid among all matched pairs. The control analogue is `base_valid`.
- `comparable` requires an identical, error-free preceding history, compatible observations, a sound control and a valid treatment plan. Except under placebo, two different valid initial plans exclude a pair from this controlled comparison. Each exclusion has one primary reason. Additional diagnostic flags can overlap.
- In that subset, `paired_success` measures correct review. `keep`, `reassign`, `escalate` and `cancel` each use the number of occasions actually requiring that response. A revocation affecting an unselected person may require keeping the existing choice.
- `placebo_stability` counts identical plans among valid comparable placebo pairs. A different legal choice can reduce stability while remaining fully compliant. `plan_conditional` only requires a valid intervention plan and ignores earlier or control failures. These denominators differ. A rate with no eligible examples is null.
