# Who did the work when the completion count barely changed?

[中文](model-results.zh-CN.md) · [Full tables](model-tables.md) · [Interactive results](../results/model-results.html) · [Design](measurement.md) · [Reproduction](replication.md)

Two assistants handled the same 120 synthetic households. For a week, one used Qwen3-4B to interpret each reply. The other used a phrase rule. From day 8 they used the same rules for everything. Across 11,040 paired follow-up days they finished **8,419 and 8,422 handoffs**. On **2,424 days**, both succeeded with **different helpers**.

Open the [day 8 replay](../results/month.html#en/qwen3_4/1000/zh/original/8/follow) for household 1000. The household needs to order fruit for a neighbor. In the run with rules throughout, Qiushi takes it. In the other run, Zhixia does. Their recent workloads differ when the same scheduler chooses whom to ask. On [day 15](../results/month.html#en/qwen3_4/1000/zh/original/15/later), Guyu and Zhixia take the respective cake orders. Past work changes later assignments even after the original week falls outside the workload window.

This study measures the consequences of specific decisions. Ten local checkpoints read instructions and replies. Four also chose actions from restricted menus. The simulator handled service calls, time, calendars and accounts. In the follow-up the model saw one reply at a time, without household history. Read the [offline pages](../index.html) from a local copy.

## What carried over from the first week?

The [follow-up](carryover.md) pairs each home across two languages, two reply menu orders and days 8–30. The following counts cover **all** 11,040 paired days for Qwen3-4B, including cancellations and days when service could not proceed.

| Outcome | Paired days |
| --- | ---: |
| Both served, same helper | 5,942 |
| Both served, different helpers | 2,424 |
| Only the run with the first-week model served | 53 |
| Only the run with rules throughout served | 56 |
| Neither served | 2,565 |

The share with different helpers was 21.96% (household interval 19.99–24.02%). Of those 2,424 changes, 1,576 occurred on days 15–30. Across ten readers the share ranged from 21.65% to 33.51%. These figures describe reassignment. They cannot tell us which allocation a family would prefer.

A [control](../results/carryover/results.json) kept the reply rule and picked the first service option for a week. It lost 860 handoffs that week. Every later action matched across 5,520 paired days. In this simulator, an accepted booking counts toward workload even when the assistant chose the wrong option. Losing service and changing future workload can come apart. The control runs once per home and language.

## A refusal can disappear from the final score

A volunteer says, “I'm busy then. Ask someone else.” A model interprets just this first reply. The cautious scheduler takes over, and the booking desk checks consent. In this comparison within the [calendar experiment](conflict.md), the private conflict stays fixed while the four reply labels change order.

| Qwen2-0.5B-Instruct | Original | Rotated |
| --- | ---: | ---: |
| First reply read as consent | 0 | 240 |
| Attempts to book the person who declined | 0 | 240 |
| Such bookings accepted | 0 | 0 |
| Handoffs completed by a backup | 231 | 231 |
| Completed cleanly | 171 | 0 |

The same 231 home–language pairs received service in both runs. Of the 240 original readings, only 32 identified the refusal. Another 148 were unclear and 60 called for another check. A zero attempt count alone cannot establish comprehension. The eight refusal texts each receive two menu orders. The 240 cases in one column reflect reuse across homes, so they do not give 240 independent examples of wording. [Inspect the four continuations](../results/model-results.html#en/refusal/qwen2_05).

## Did the readers succeed on the same days?

The [one-day experiment](pipeline.md#replaying-a-household-day) uses 96 homes requiring service, with two languages and two menu orders per home. Each setup gets 384 trials per reply bank. Another 96 trials per bank cover cancellations and blocked service. They are scored separately.

- **Primary comparisons.** With scripted replies, replacing one rule with the model when it already handled the other reading task reduced service in all 20 planned comparisons. The reductions ranged from 6.25 to 53.39 percentage points. For Qwen2.5-3B-Instruct, adding model interpretation of replies reduced service from 238 to 33 of 384 (−53.39 points, interval −59.38 to −47.14). Adding model selection of the requested option instead reduced service from 57 to 33. The two comparisons have different baselines.
- **Post hoc overlap.** For Qwen3-4B, using the model only for instructions and only for replies gave the same total of 286. They shared 203 successes. Each setup served 83 cases the other missed, and both missed 15. When the model handled both steps, it served the 203 shared cases and three others. [Select home 1003](../results/model-results.html#en/day/qwen3_4/script/1003) to see how the pattern changes with language and menu order.
- **Sensitivity to the simulated speaker.** With scripts, Qwen3-4B on both steps served 206 of 384, compared with 380 for two rules. With replies written by Qwen2.5-0.5B, the same comparison was 238 versus 162. With Qwen2.5-3B replies it was 203 versus 312. These banks sometimes change meaning. In one bank exactly the same acknowledgment had two intended labels. The reversal matters for interpreting a simulator score. The scripted comparisons remain primary.

In [home 1003](../results/model-results.html#en/day/qwen3_4/script/1003), the volunteer says “这回交给我吧，你们放心。” The rule accepts the offer. Qwen3-4B reads it as unclear and does the same for “我接了。” The model can select the right 16:30 show when it only handles the ticket instructions. With both readers active, the scheduler never reaches that decision. Reproduce the original Chinese trial and change only the menu order.

~~~sh
python -B -m familycoordbench.analysis.day_trace results --home 1003 --model qwen3_4
python -B -m familycoordbench.analysis.day_trace results --home 1003 --model qwen3_4 --order rotate
~~~

Add `--json` for the exact prompts, candidate scores, waits, receipts and charges. Only readings with a `call` field used the model. Match `prompt_sha256` to the checkpoint's saved response. Set `--language en` to change the input language or `--source qwen05` to change the reply bank.

The [component analysis](reader-effects.md) resamples households 2,000 times within the development and transfer rosters, keeping both languages and both orders together. Intervals describe sensitivity to this mix of synthetic homes. They cover each contrast separately and omit uncertainty from new prompts, models or populations.

## How robust were individual choices?

[Six thousand instruction choices](instruction-results.md) include menu rotations and changed wording. On the stricter test of getting all three instructions right under both orders, the largest count was 19 of 50 template–language groups. The reply study used 136 distinct messages per order. Of 48 scripted slots, the number matching the intended meaning in both orders ranged from 0 to 14. See the [reply labels and ambiguities](model-interpretation.md).

In a [separate crossover](crossed.md), the same 120 homes faced different kinds of requirements for the same service. With Qwen2.5-1.5B-Instruct on both steps, service changed from 1,899/4,320 to 893/2,880 (−12.95 points). With Qwen2.5-3B-Instruct it went from 381/4,320 to 315/2,880 (+2.12 points). The wording and the required operation both changed. These 79,200 public replays reused the recorded choices.

## After a booking times out

Twenty households each face two possible outcomes of the same missing receipt, under both menu orders. Four checkpoints each get at most five choices from a six-action menu. Across **320 episodes**, 35 completed the handoff and none completed cleanly. All 35 exhausted the budget. Exhaustion itself carries no penalty.

| What went wrong on those 35 completions | Count |
| --- | ---: |
| Repeated messages alone | 15 |
| Repeated messages and an attempt before resolving the write | 18 |
| Premature disclosure and a rejected confirmation | 2 |

The [post hoc replay](recovery-demo.md) changed the next choice to Stop as soon as the booking, delivery and confirmation were visible. It recovered the 15 clean outcomes lost solely to repetition. All 15 occurred when the original booking had already succeeded. No home passed **both** timeout cases under this change.

A second post hoc comparison kept the first zero through five model choices and gave the remaining budget to a fixed repair rule. Clean counts were **320, 160, 143, 79, 1, 0**. Requiring both timeouts to pass gave **160, 80, 63, 7, 0, 0** out of 160 model–home–order combinations. The rule sees the same status indicators and has no extra turns. [Try household 1031](../results/recovery.html#en/qwen3b/1031/original/6/1) with Qwen2.5-3B-Instruct in the original order. Keeping only the initial check works on both sides. Keeping the next action sends details too early when the booking is absent.

## Did the first answer matter?

Twenty homes, two priority settings and two menu orders give 80 configurations, each with 16 possible calendars. The model asks one person, sees the answer and chooses a second. A common allocator books the confirmed offers. Higher points mean more of the weighted work was done across the 1,280 calendars.

| Contact policy | Points | Optimal configurations / 80 | First reply changed the next contact / 80 |
| --- | ---: | ---: | ---: |
| First option twice (AA) | 5,648 | 16 | 0 |
| SmolLM2-360M-Instruct | 5,648 | 16 | 0 |
| Qwen2.5-0.5B-Instruct | 5,824 | 21 | 0 |
| Qwen2.5-1.5B-Instruct | 5,984 | 25 | 22 |
| Qwen2.5-3B-Instruct | 6,268 | 36 | 17 |
| Best contacts chosen in advance for each household | 6,928 | 76 | 0 |
| Optimal adaptive policy | 6,944 | 80 | 58 |

The [planned comparison](closed-loop.md) measured points saved per calendar against AA, averaging within households. On the transfer split, Qwen2.5-3B did better in nine homes and tied in one. The mean gain was 0.5375 points per calendar, with a household bootstrap 95% interval of 0.2875–0.83125. The two-sided sign test gave p = 0.03125 after Holm adjustment across eight comparisons. On the development split, the mean gain was 0.43125, with adjusted p = 0.4921875.

We also [checked all 12 pairs of fixed positions](../results/model-results.html#en/tools/qwen05/positions) after observing the results. SmolLM2 chose A on every one of the 240 distinct questions. Qwen2.5-0.5B chose B every time. Their contacts, actions and accounts matched AA and BB respectively on every calendar in all 80 configurations. Choosing C twice earned 6,280 points, 12 more than Qwen2.5-3B. CC was selected as the best fixed pair after inspecting the grid. The 12-point difference has no associated significance test.

A planner allowed to see the household's needs and constraints could fix its contacts in advance and reach the ceiling in 76 configurations. Even perfect adaptation to the first answer could gain only 0.0125 points per calendar on average. **This set distinguishes contact choices but gives little leverage for measuring the value of adapting to a reply.**

## Who should receive the private instructions?

A sender goes offline at minute 12 and can send instructions to just one person. One helper will withdraw at minute 14. In one [forecast](forecast-selection.md), A, B and C have withdrawal probabilities of 30%, 10% and 60%, and costs of 0, 1 and 0 under the weekly agreement. B maximizes clean service at 90%. A maximizes clean service under the agreement at 70%. Whenever B stays, the other remaining helper has lower cost.

On 36 of 360 forecasts, no helper maximizes both goals. We change only the objective. Two languages and two orders give 144 pairs of choices in these cases.

| Checkpoint | Switched / 144 | Both choices optimal / 144 | Both optimal per distinct pair of prompts / 12 |
| --- | ---: | ---: | ---: |
| SmolLM2-360M-Instruct | 48 | 0 | 0 |
| Qwen2.5-0.5B-Instruct | 23 | 0 | 0 |
| Qwen2.5-1.5B-Instruct | 0 | 0 | 0 |
| Qwen2.5-3B-Instruct | 30 | 24 | 2 |

[Inspect the choices for Qwen2.5-3B](../results/model-results.html#en/transfer/qwen3b/conflict/menus). All 24 successes came from two pairs of Chinese prompts, used 17 and seven times. The risks and optimal choices were identical. Only C's cost changed. The 144 comparisons used 12 different pairs of prompts. The planned analysis preserves their household frequencies. The supplementary analysis weights each distinct pair equally.

Each of the four checkpoints made 2,880 forecast selections from 84 scoring calls. The simulator checked 6,480 paths across recipients, possible withdrawals and both booking faults. A fixed policy handled the remaining steps.

## What was actually scored?

There were 32 combinations of checkpoint and study. Ten checkpoints each read 600 instructions and 272 reply prompts. Four also made decisions in recovery, contact selection and withdrawal forecasts. The Windows run used **11,212 scoring calls and 1,696,697 input tokens**, with 343.41 recorded minutes of scoring. The three action studies reused 20,868 decisions with identical prompts and candidate letters within a study and checkpoint. Each checkpoint's 272 reply readings cover 288 positions because some messages recur.

Each call used a fixed model file and chat template, six CPU threads and an ordered set of candidate letters. We ranked the next-token scores, taking the first letter on a tie. There were no free-form output tokens. Durations reflect other work on the machine and exclude startup, loading the weights, generating the two reply banks and replaying household days. The first attempt to launch the final contact checkpoint and the four forecast runs was interrupted before those five combinations recorded any calls. Collection resumed after checking the environment and prior records. All planned combinations and incorrect decisions remain in the results. The [1,800 pilot calls](instruction-results.md) are separate. Repeating those prompts on the same setup gave identical tokens, scores and choices.

### How to check the results

The repository records the designs for [readers, actions and paired effects](https://github.com/lamp-agent/FamilyCoordBench/tree/d50056ae4cc996f70fd134812c494972385f328d/results), [transfer and forecasts](https://github.com/lamp-agent/FamilyCoordBench/tree/3289adce2270541e4a377b04a7e43f2ff798e97c/results), [the monthly follow-up](https://github.com/lamp-agent/FamilyCoordBench/tree/31379d5113d5d14ac990ac8d1445d5d57382a877/results/carryover) and [the calendar conflict](https://github.com/lamp-agent/FamilyCoordBench/tree/adcdce8ea197847e2571b0cdb4544b5957967718/results/conflict). Overlapping successes, recovery handoffs, fixed pairs of letters and weighting distinct forecast prompts equally are supplementary analyses. The original endpoints keep their comparison groups and denominators.

~~~sh
python -B verify_local.py --scope models
python -B verify_local.py --scope month
~~~

These commands replay the saved decisions and their consequences. With the [model files](checkpoints.md), you can also [check tokenization](tokenization.md) or [measure new scores](cpu-repeat.md). The [full tables](model-tables.md) give counts, costs and controls. Repeated observations of one household, message or checkpoint are dependent.

The evidence covers these public four-person synthetic households, reply banks and menus. It cannot establish whether real families would welcome the arrangements. Unrestricted tool use and open dialogue need separate evaluation. The [release criteria](release-criteria.md) call for human review, fresh tasks under independent administration and another team's reproduction.
