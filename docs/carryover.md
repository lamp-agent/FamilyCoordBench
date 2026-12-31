# Can a first-week decision change who does the work later?

[简体中文](carryover.zh-CN.md) · [Design](../results/carryover/plan.json) · [One-day study](pipeline.md)

A resident replies “Let me check.” One reader waits for confirmation. Another tries the next person. Even if both assistants follow identical rules tomorrow, one family member may have an extra booking on their calendar. That appointment affects both workload and availability.

This study changes **only the interpretation of family replies for the first seven days**. From day 8 onward all assistants apply the same cautious rules. The comparison measures the consequences of earlier assignments in the simulator. The model never reads a calendar or a chat history.

## Design

Run 30 days for each of 120 synthetic households. Keep the same tasks, unforeseen events, owners and members. Each home uses two languages and the scripted [reply bank](model-interpretation.md). Each home and language has 22 conditions.

| Days 1–7 | Days 8–30 | Conditions |
| --- | --- | ---: |
| Cautious reading and task selection by public rules | Same rules | 1 |
| Fixed first task option, cautious reply reading | Same public rules as the reference | 1 |
| One of 10 frozen readers interprets replies, with the original or rotated labels. Public rules select task options | Same public rules as the reference | 20 |

There are 5,280 logical 30-day runs, or 158,400 simulated days. A model looks up the stored choice for the exact reply text, language and menu order. The order applies to reply labels. Task options and speaking style stay matched. No new model calls are needed. All conditions keep the scheduler and the simulated household running across day 8.

Each valid booking approved by the assignee contributes to work history, even if the wrong service option was booked. Recently accepted jobs affect the next choice and can fill a seven-day capacity limit. Repeated interruptions can also affect replies for a day. A job on day 7 can still fall in the rolling window on day 14 because travel start times differ. Changes on days 15–30 require later differences to carry them forward. The standard agenda includes no long-term permission override.

## Primary comparison

For each reader, count days on which **both sides successfully provide service and the assignees differ**. Divide by all 11,040 matched follow-up days, including cancellations, blocked days and missed service. Each household contributes 23 days × 2 languages × 2 label orders. The reference for a language is shared across label orders.

A high value means that first-week choices often changed who later handled the work. It can be a helpful change or an unwelcome one. A low value can also arise when one side fails to serve. Read the five mutually exclusive outcomes together.

| Field | Outcome |
| --- | --- |
| `same_person` | Both serve with the same person |
| `different_person` | Both serve with different people |
| `reader_only` | Only the household with the first-week reader receives service |
| `rules_only` | Only the reference household receives service |
| `neither` | Neither side provides service. This includes correct cancellations and escalations |

The set of people who have enough capacity can change after day 1. Filtering on later eligibility would select different days in the two arms. As a result, the denominator is fixed before the first reply. Report `clean`, `agreed_clean`, contact counts, attempted violations, disclosures and approved booking minutes separately. An agreement may favor different residents under different histories. The reference also uses an imperfect public text rule.

Average the four paired cells within each home. Resample whole homes 2,000 times within the development and transfer groups at their original sizes of 80 and 40. All readers share the same draws. The 2.5th and 97.5th percentiles describe sensitivity to the household mix. The intervals are marginal, without adjustment across readers. All 120 households are public. Days and messages within a household are dependent.

## Checks and records

- The first-option control must change some first-week service outcomes while preserving first-week replies as read, invitations per person, eligibility, assignees and approved labor. Its 5,520 later day pairs must match on all observations, actions and settlements.
- For every post-switch action, a fresh reference scheduler sees the same observations starting on day 8. It must make the same decisions as the continuing scheduler. The original readers' call logs must stop growing.
- Conditions share a simulation path only if each independently selects every action on it. A divergent condition starts again from the original agenda. Each unique path goes through the [independent accounting check](world-audit.md).
- `paths.jsonl.gz` keeps the action sequences, observations and settlement digests, daily counts and member loads per home and language. `homes.jsonl.gz` keeps paired totals for days 1–7, 8–14, 15–30 and 8–30. A member pair lists the intervention first, reference second. Contacts are successful invitations. Approved minutes are time reserved, without evidence of physical attendance.

## Reproduce from a sealed reply study

For a new full experiment, add `--follow-up` to each [measurement](measurement.md) command. This can be combined with `--transfer`. It prepares, seals and replays the extra month with no new model inputs.

Run in the source tree with a complete, sealed `intentions/` in the parent directory of the new experiment. Choose an unused output directory. For a different parent use `--sources PATH` on both `seal` and `verify`.

~~~sh
python -B -m familycoordbench.experiments.carryover prepare runs/measurement/carryover
python -B -m familycoordbench.experiments.carryover seal runs/measurement/carryover
python -B -m familycoordbench.experiments.carryover verify runs/measurement/carryover
~~~

Verification checks the source manifest and regenerates every recorded choice, action and day from the sealed decisions. See [measurement](measurement.md) for collecting those decisions.

For a faster count, `python -B tools/recount_carryover.py runs/measurement/carryover` reads the daily records and reconstructs the paired results and intervals using only the Python standard library. It checks the files in that directory. Use the full replay above to verify the source decisions in `intentions/` and the transition from each action to its consequences.
