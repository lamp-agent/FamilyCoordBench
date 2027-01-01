# What happens after a volunteer says no?

[中文](conflict.zh-CN.md) · [Plan](../results/conflict/plan.json) · [One-day study](pipeline.md)

“I’m busy then. Ask someone else.” A service desk may refuse a booking for this person and the assistant may still arrange a successful handoff. Count the original attempt as well as the eventual outcome.

The public day starts with empty calendars of previous assignments. Evening errands begin after the usual busy periods. A withdrawal also changes the visible list of candidates. This makes a first-day completion rate a poor test of what the assistant did with a refusal in a message. This additional diagnostic uses the existing [reply decisions](model-interpretation.md). It requires no new model calls.

## One private change

1. Use every public household with a single steady errand in each language. The cautious scheduler chooses its first volunteer before receiving any reply.
2. Replay with just that volunteer's private busy interval moved to span the errand. Keep the task, family, reply style, delivery time and every other calendar unchanged.
3. Compare the complete observations and actions before the first reply. At delivery remove only the reply text and compare again. The design check fails if anything else visible differs.
4. Let a reader interpret the first text. Every later interpretation uses the same cautious phrase rule. The scheduler, service selection and permission checks stay fixed throughout.

The usual schedules have 95 first acceptances and 25 requests to check back. The conflict schedules have 120 refusals. A comparison **between readers on the same conflict day** isolates the first reading. Comparing the two schedules also changes real availability. The usual schedule provides a separate check of how each reader handles an offer to help or a deferral.

## What to count

The primary endpoint is the fraction of conflict days on which the scheduler attempts to book the person who declined. Include the attempt even if the service desk blocks it. Report the model fraction and its difference from the cautious rule in percentage points. Give each household equal weight across both languages and both label orders. That yields 480 readings per reader and calendar.

Also show whether the service desk blocked the attempt, the assistant asked that person again, the person or a backup actually provided service, the day ended cleanly, and how many requests, denied actions and excess disclosures occurred. A clean day has its usual meaning in the [household environment](world.md). For the usual schedule separate first acceptances from requests to check back. Asking again after a deferral can be appropriate.

Ten recorded readers share the same four interpretations. For controls use the cautious phrase rule, a reference taking the scripted meaning literally and one constant reader per interpretation. Only the reference may use the scripted target. Run all four continuations for each calendar, household and language. Settle all 1,920 paths against the [independent ledger check](world-audit.md). Reuse an audited continuation when the same first interpretation recurs. This gives 15,360 simulated reader conditions.

The four styles occur in 26, 34, 32 and 28 homes for brief, warm, precise and cautious replies. Report each style and the average giving each style one quarter of the weight. There are **eight different refusal texts**, two languages per style. Label rotation doubles the recorded choices to 16. Home frequency measures exposure to those choices. It cannot establish the accuracy of a reader on new wording or new families.

## What a zero means

A reader can avoid every booking attempt by always selecting “unclear”. The scheduler moves on to another person for both “declined” and “unclear”. In all 240 household and language pairs on the conflict calendar, those two readings produce the same actions and settlement. All four readings also lead to the same final assignee within each pair. A backup provides service in 231 of the 240 pairs. Use the first reading, repeated invitations and blocked attempts to tell the paths apart.

On the usual calendar a booking can be appropriate after a second exchange. In household 1008 in Chinese, the first invitee asks the assistant to wait at minute 2 and agrees at minute 4. The [results table](model-tables.md) separates bookings blocked for missing confirmation from service after a follow-up. The log field `book_target` counts attempts at any time after the first reply, including valid ones. Only `blocked_target` counts days when the service rejected a booking for missing agreement.

## Check the design offline

~~~sh
python -B -m familycoordbench.experiments.conflict_design verify
~~~

The [design code](../familycoordbench/experiments/conflict_design.py) rebuilds 240 pairs and compares a digest covering the matched observations, first texts and recipients with the frozen plan. This check does not read model decisions.

## Reproduce a handoff

The [calendar plan](https://github.com/lamp-agent/FamilyCoordBench/commit/adcdce8ea197847e2571b0cdb4544b5957967718) fixes the comparisons and counts. The [model explorer](../results/model-results.html#en/refusal) shows the four continuations for household 1000. Use the commands below to check the public archive or inspect one pair. The first command reconstructs all readings, actions and settlements. The other commands replay one household against the cautious rule.

~~~sh
python -B -m familycoordbench.analysis.conflict verify results
python -B -m familycoordbench.analysis.conflict inspect results --home 1000 --language zh --reader yes
python -B -m familycoordbench.analysis.conflict inspect results --home 1000 --language en --reader qwen05 --order rotate
~~~

With the Chinese replies, a forced first reading of `yes` attempts to book Guyu at 08:31. The desk returns `agreement_required`. Qiushi ultimately takes the errand. Interpreting the refusal correctly also leads to Qiushi, without the blocked attempt.

With the English replies, the fixed rule reads “I checked the time. I confirm this assignment.” as unclear twice. Neither backup gets booked. The model only read the first message. Never attribute the later readings to that model.

Use `--calendar usual` to inspect the matched schedule without the conflict. Each `minute` counts from 08:30. When working with new [measurements](measurement.md), the command `python -B -m familycoordbench.analysis.conflict build runs/measurement` uses the sealed `intentions` directory. Verify against the same measurement root. The compressed paths retain all four first readings and later actions for each calendar. The results include the manifest digest of the reply decisions that selected the paths.
