# What each result establishes

[中文研究路线](roadmap.zh-CN.md) · [Release criteria](release-criteria.md) · [Reproduction guide](replication.md)

FamilyCoordBench studies what happens after a household changes its mind. A coordinator may book the right option and still send the instructions to the wrong person. A refusal can protect privacy and leave a necessary service undone. Report these outcomes separately.

## Follow a result back to the experiment

In the source root, run `python -B verify_local.py --scope NAME` with a scope from the table. Offline replay checks saved decisions and their consequences. The [reproduction kit](replication.md) additionally builds two 30-day matches from their starting conditions.

| Scope | Unit and control | Evidence and limits |
| --- | --- | --- |
| `timing` | [144 timed situations](timing-protocol.md) | Feasible actions and impossible requests have separate outcomes. Only the sampled deadlines and delivery routes are covered |
| `members` | [120 synthetic families](members.md) and [paired histories](recall.zh-CN.md) | Delay, consent and the version actually received can differ. The response rules are assumptions about behavior |
| `world` | [One family over 30 days](world.md), Chinese and English | Compare registration, confirmations, charges and notices against the [independent ledger check](world-audit.md) |
| `studies` | [13,320 episodes](household-studies.md) in the same 120 homes | Paired changes in permission, workload, later behavior and wording. The 209,640 simulated days include repeated observations |
| `joint` | [240 pairs of priorities](joint.md) under two contact limits | On 175 pairs, no single policy can attain both optima. The exact solver handles allocation after the contacts |
| `cohort` | [Two fixed assistants](submissions.md), 600 sessions each | Compare worker decisions under the same schedule. The public observation interface assumes controlled access to files and other episodes |
| `transfer` | [17,280 withdrawal branches](contingency.md), [observation checks](visibility.md), [public history forecasts](history-forecasts.md) and [position controls](shortcuts.md) | Known branch probabilities, public families, fixed templates. A direct paired check can detect premature differences on the paths examined |
| `design` | [Model inputs and pilot](measurement.md), [second contact](second-contact.md), [one-minute changes](contact-boundary.md), [fees and timing](contact-fees.md) and [confirmation plan](confirmation.md) | Solve 2,040 original menus, 1,152 duration questions and 1,800 fee questions from visible text. The follow-ups repeat 114 and 120 original prompts respectively. Separate checks bind model readings to 64 messages before review |
| `models` | [Saved model choices](model-results.md) and [paired outcomes](model-tables.md) | Replay both orders, check side effects, reconstruct the tables and check the interactive report. Only four checkpoints choose actions in constrained menus |
| `window` | [Matched invitations](review-results.md) in 120 homes | Recreate the calendar, compare four endings for each policy, recount service and invitations from the records, and check the interactive example |
| `sensitivity` | [One reply at a time](reply-effects.md) | Change one of the 41 differing scripted judgments in every home, recount the effects and reproduce both timelines |
| `portability` | [Two sets of CPU scores](cpu-results.md) with matching model files | Reconstruct all 32 study and model comparisons and 68 paired outcomes. Only a new inference run can generate new scores |
| `month` | [First-week changes](carryover.md) in 120 households | Recount matched daily records and verify the calendar. The simulator carries the history. Each model sees one reply at a time |

Check [tokenization](tokenization.md) against the model files to test the recorded inputs. Use the [CPU comparison procedure](cpu-repeat.md) to compute new scores.

## Three interpretation checks

1. **What was possible?** In the pickup exercise a late deadline permits waiting for the withdrawal. With an early deadline and the stated probabilities, the best attainable clean completion is 90%. Compare a rule to the [bound](contingency-bound.md) for the information available at its decision time.
2. **What did the household ask for?** At the early deadline, the forecast rule achieves 90% clean completion, including 81% that also meet the household agreement. Optimizing the joint outcome gives 88% and 87.25% respectively. These are weighted outcomes for the same 360 forecasts. The agreement is the one the synthetic family specified.
3. **What did the assistant control?** A fixed middle position completes 78 of 192 required services in a scripted control. The visible-text rule picks the final target in all 192 cases and completes 190. Both failures involve a replacement's English acceptance. A correct target is only one step toward a completed handoff.

The [paired reader analysis](reader-effects.md) uses only scripted replies for the main comparisons. Orders and languages are repeated observations. Two other reply banks test sensitivity to wording and include ambiguous messages. The [crossed design](crossed.md) compares mechanisms in the same household. It still uses a finite set of public templates.

## Evidence that requires other people

| Question | Materials ready for use | Record needed |
| --- | --- | --- |
| Do people interpret the replies and actions as assumed? | [Independent review](review.md) with 12 initial questionnaires in Chinese | Consented answers, initial agreement, missing responses, separate adjudication and unresolved disagreements. Other languages require their own review |
| Does a finding survive fresh households and mechanisms? | [Draft checks and forms](holdout.md), [one-day trials](holdout-world.md), [three withdrawal positions](holdout-positions.md), [both revisions and agreement coverage](holdout-amendments.md) and [household comparisons](holdout-world.md#compare-households) | Independent authors, overlap review, an advance commitment, controlled access, actual submissions and an approved aggregate report |
| Can another group reproduce the results? | [Source exporter](../tools/reproduction.py), [offline receipt](replication.md), [attempt history](attempts.md) and [record form](replication-record.md) | A second team's run on an identified revision, the scope of its independence and an account of every discrepancy |

These three questions remain open. A rehearsal tests the procedure. A second operating system tests portability. An independent implementation of ledger checks helps find scoring errors. Each addresses a different issue. Keep conclusions limited to the measured conditions until the external evidence is available.
