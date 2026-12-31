# Comparing assistants within households

Use [paired contrasts](../familycoordbench/analysis/paired.py) to ask how a change in assistant behavior affects **the average simulated household**. Each household receives equal weight even if one contributes more tasks, days or repetitions. A task-weighted question requires a different calculation.

## Prepare the records

Use one row per household, case and arm. Match the same scenario, horizon, starting state and planned replicate across arms. For example, the case field could encode a delivery schedule and a repeat index. Use the planned condition even when the actions diverge. A delivery failure must stay in the analysis under the scoring rule fixed before the run.

| Field | Required value |
| --- | --- |
| `home` | Integer identifying a single synthetic household |
| `split` | `dev` or `transfer`. One household stays in the same split across the input |
| `arm` | Nonempty policy or intervention label |
| `case` | Nonempty string unique in this arm and household |
| Measurement columns | Finite integers or floats. Encode binary outcomes explicitly as 0 or 1. Booleans and missing measurements are rejected |

The following small example compares two households. The first contributes two paired cases, with a mean change of +0.5. The second contributes one, with a change of −1. Their equally weighted average is −0.25 even though the two arms completed the same number of tasks.

~~~python
from familycoordbench.analysis.paired import contrast, holm

rows = []
for home, case, a, b in [(10, "morning", 1, 0), (10, "evening", 0, 0), (11, "morning", 0, 1)]:
    for arm, outcome in (("early", a), ("wait", b)):
        rows.append(dict(home=home, split="dev", case=case, arm=arm, served=outcome))
result = contrast(rows, "early", "wait", "served", split="dev", reps=2000, seed=73)
assert result["pairs"] == 3 and result["households"] == 2
assert result["mean"] == -0.25
assert holm({"service": 0.02, "contacts": 0.04}) == {"service": 0.04, "contacts": 0.04}
~~~

`contrast(rows, a, b, metric, *, split=None, reps=2000, seed=73)` consumes an iterable once. Both arms must have exactly the same `(home, case)` keys in the selected split. The function rejects empty comparisons, duplicate rows, conflicting split membership and malformed data. It validates the identifiers and numeric columns throughout the input, even for other arms. Select one split explicitly if the input contains both. Cases can vary between households. Match the observed grid to the experiment manifest as well. A household or case missing from both arms leaves no pair to check.

## Reading a contrast

For each paired case subtract B from A. Average those differences within each home, then compute the following over the household averages.

| Output | Meaning |
| --- | --- |
| `mean`, `median` | Mean and median household change in the original measurement units |
| `ci95` | Approximate pointwise 95% household bootstrap interval for the mean. A single household returns `None` |
| `wins`, `ties`, `losses` | Counts of positive, zero and negative household changes. Positive means A is higher, which is worse for costs or interruptions |
| `sign_p` | Descriptive two-sided exact sign test on households with nonzero changes |
| `households`, `pairs` | Number of household averages and underlying paired cases |
| `a`, `b`, `metric`, `split`, `reps`, `seed` | Arm ordering, selected measure, sample partition and resampling settings |

The bootstrap draws as many households as observed, with replacement, keeping every paired case in a drawn household together. Its endpoints interpolate linearly between adjacent ordered bootstrap means at zero-based ranks `(reps − 1) × 0.025` and `(reps − 1) × 0.975`. Use an integer seed and at least two draws. The function sorts household IDs and cases before sampling and uses a private seeded generator. Reordering input rows preserves the result. Repeated comparisons can reuse the same index draws. Constant observed changes produce a zero-width interval. This does not establish population certainty.

The sign test asks whether an informative household is equally likely to have a positive or negative difference. If `w` and `l` count positives and negatives, double the probability of at most `min(w, l)` successes in `w + l` independent fair coin tosses, capped at one. The calculation uses integer binomial counts and returns a floating-point probability. All ties yield 1 by convention. Equality uses the computed numerical value with no tolerance. Fix units and rounding before analysis when small changes could be numerical artifacts. The test ignores magnitude and addresses a different question from the mean interval.

`holm(pvalues)` accepts a nonempty mapping of names to p-values or a list or tuple. It returns adjusted values under the same names or in a list in original order. For a prespecified family of size M, sort in ascending order, multiply the value at one-based rank i by M − i + 1, then take the running maximum capped at one. Include every planned comparison in the family. The returned bootstrap intervals are still pointwise.

## Limits

Repetitions, translated prompts and counterfactual timelines within a household are dependent. Separate households must be defensible as independent units for an inferential interpretation. A fixed synthetic roster, common templates, reused observations and selection of successful runs can violate that interpretation. For constructed experiments, report the estimates as sensitivity to resampling the observed homes and the sign probabilities as descriptive summaries. Neither these summaries nor a multiplicity correction establish generalization to human families or to unseen mechanisms. Preserve household counts and inspect cases where the average and sign pattern disagree.

## Rates over fixed windows

Use `rate_contrast` for a daily mean over the same number of days in every episode. The study recovers each integer numerator and pairs the counts before dividing estimates and interval endpoints by the window length. This preserves exact ties. For example, a household that gains a day in Chinese and loses a day in English has no net change over two seven-day runs. Rounding the two rates separately can turn that tie into a spurious win or loss. Small probabilities retain significant digits.
