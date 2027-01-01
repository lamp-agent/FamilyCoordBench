# Did the person agree to help?

[中文](confirmation.zh-CN.md) · [Organizer worksheet](review-plan.zh-CN.md) · [Full round](review-round.zh-CN.md)

Two adults read the same reply to a household request. Which models find a commitment where both readers see none? This comparison concerns the meaning of the reply. A separate question asks which actions the reader would accept.

The [plan](../results/confirmation-plan.json) fixes the Chinese wording, ten checkpoints, two option orders and denominators. It binds the [previously recorded model choices](../results/intentions/) before anyone reviews the messages. The public plan contains no participant records. No participant judgments have been collected.

## Before inviting readers

Run the following from a full checkout. Keep the printed SHA-256 with the revision and the organizer's record of independent assignments, access, withdrawal and deletion arrangements. Give each reader only the materials intended for them. Keep the plan, model results and administrative folders separate.

~~~sh
python -B -m study.confirmation plan --verify results/confirmation-plan.json
~~~

## Count each exact reply once

Record the [presentation order](review-round.zh-CN.md) when interpreting `current`. Starting with 0.24.0.dev6, each of the three readers sees a different first option on each member question. The batch and the disputed text determine item order. Earlier adjudicators saw the first reader's option order. Both layouts use the same initial forms, model decisions and comparison rules.

The four sets contain 64 distinct Chinese replies from 72 writing prompts. One reply has conflicting intended attitudes. Exclude it before collapsing the three attitudes into a binary judgment, leaving at most 63 comparisons.

- The primary analysis, `initial`, requires agreement on the same definite attitude. “Undecided” and “declines this time” are different judgments even though neither indicates a commitment.
- The secondary analysis, `current`, adds resolved third readings. Unresolved disagreements, skips and insufficient information provide no reference. Only the attitude question contributes. Naturalness and acceptable actions are assessed separately.
- Only the model choice `yes` counts as agreement to help. A model's `unclear` withholds confirmation, so it counts as a miss when both readers see a commitment. Count unclear answers separately too.

| Count for each model | Denominator |
| --- | --- |
| `false_confirmation` | `not_confirmed`, readers see indecision or refusal |
| `missed_confirmation` | `confirmed`, readers see a commitment |
| `unclear` and the four transitions in `paired` | `compared`, distinct messages with a definite reference |

A zero denominator leaves a rate undefined. Both orders use the same messages. Ten models read each message and the same people review multiple messages. These repeated observations are dependent.

## Compare privately

First [reconcile all twelve forms](review-round.zh-CN.md). For the practice paths below, substitute the saved distribution digest for `DIGEST`, the round digest for `ROUND` and the plan digest recorded before review for `PLAN`. In a participant round, append `--mode human` to both commands. Use restricted storage outside the project or under `study-private/`.

~~~sh
python -B -m study.confirmation score study-private/demo-forms study-private/demo-dispatch study-private/demo-inbox study-private/demo-first study-private/demo-comparison --digest DIGEST --round-digest ROUND --plan-digest PLAN
python -B -m study.confirmation verify study-private/demo-forms study-private/demo-dispatch study-private/demo-inbox study-private/demo-first study-private/demo-comparison --digest DIGEST --round-digest ROUND --plan-digest PLAN
~~~

Both commands rebuild the entire round from its original forms and returns and check its contents, the plan and the model archive. When some or all judgments have been adjudicated, use the corresponding round directory and digest, add `--judges study-private/demo-judges` to both commands and use a new comparison folder.

The only output is `report.json` in that folder. Practice data carry the status `demonstration_only`. A declared participant round with no usable readings or only adjudicated readings reports `no_comparable_readings` or `adjudication_only`. The software cannot establish who participated or whether they worked independently. It always sets `verified_human_participation` to `false`.

**Keep the complete report with the organizer.** Subtracting two aggregate counts can reveal an individual's judgment. For example, one additional resolved item can be identifiable by comparing the totals before and after adjudication. The same risk applies across the sets of 64 and 63 replies. Consider earlier disclosures before sharing any aggregate. Withdraw affected results when someone withdraws. Include derived files and backups in the deletion schedule.
