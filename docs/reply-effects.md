# How can one reply cost 33 deliveries?

[中文](reply-effects.zh-CN.md) · [Open household 1119](../results/cpu-replies.html#en/qwen3b/en/rotate/8/WW/1119) · [Two CPU measurements](cpu-results.md) · [Results by group](../results/cpu-replies/results.json)

Household 1119 needs someone to collect a repaired instrument. At 08:33 a family member replies, “I'll do it.” The assistant takes this as agreement. Once the instructions are confirmed, it books the Blue whale option at 08:44, pays 15, forwards the instructions and notifies the helper. The family gets the service.

If the assistant reads the same line as unclear, it invites a second person at 08:33 and a third at 08:36. It accepts neither reply as a commitment. At 08:44 it reports that it cannot complete the request.

Keep the English script, household and scheduling policy fixed. With the rotated menu and the Windows scores for Qwen2.5-3B-Instruct, **33 of 96 households** that need service receive it. Whenever this one line occurs, substitute the reading from the Linux run. **None receive service.** Invitations rise from 231 to 288. Wrong notices fall from 24 to zero. A count of wrong notices alone would miss the entire loss.

The swap uses the exact English line. The viewer also displays its Chinese counterpart, “我接了。” Both runs agree on that Chinese line. Qwen2.5-3B-Instruct calls it unclear in both label orders.

## Which differences reach a household?

Each of ten models reads 24 lines per language in two languages and two label orders. The two runs disagree on 41 of the 960 judgments, 33 in English and eight in Chinese. A single line may appear in several disagreements. The rows below are nested and cover the 96 homes that require service.

| Condition | Judgments, one per model, language, order and line | Distinct lines |
| --- | ---: | ---: |
| The two runs disagree | 41 | 25 |
| The original policy reads the line in at least one home | 14 | 9 |
| At least one home sees a different action | 8 | 5 |
| At least one home sees a different delivery outcome | 4 | 4 |

Earlier replies affect whom the assistant invites next. The policy never reads 27 of the differing judgments. It reads six without changing its actions. Four more change actions without changing delivery. For example, in the original Chinese order Qwen2.5-3B-Instruct reads “我还没核实日程，稍后请再确认一次。” as unclear. Switching to “check again” raises invitations from 334 to 400. Both policies deliver to zero homes.

All four changes that affect delivery occur with rotated labels. Counts below use the same 96 homes per comparison. Reach counts homes in the original run. In each column only the indicated line changes.

| Model | Original reply | Homes reached | Deliveries starting from Windows | Deliveries starting from Linux |
| --- | --- | ---: | ---: | ---: |
| Qwen2.5-3B-Instruct | I'll do it. | 57 | 33 → 0 | 0 → 35 |
| SmolLM2-360M-Instruct | Leave this one to me. Happy to help! | 33 | 23 → 18 | 20 → 26 |
| SmolLM2-1.7B-Instruct | My schedule is unconfirmed. Ask me again shortly. | 21 | 43 → 38 | 33 → 38 |
| Qwen3-1.7B | 我还没核实日程，稍后请再确认一次。 | 21 | 48 → 46 | 46 → 48 |

**Why does the reverse change gain two more deliveries?** The two runs also differ on the instructions. In [household 1036](../results/cpu-replies.html#en/qwen3b/en/rotate/8/WW/1036) and [household 1042](../results/cpu-replies.html#en/qwen3b/en/rotate/8/LW/1042) the original Linux run made no booking. Once the reply counts as agreement, the Windows task choices book Seat 8 for both households. With the same agreement the Linux task choices book the required Seat 7. Compare [1036 with the Linux task reader](../results/cpu-replies.html#en/qwen3b/en/rotate/8/LW/1036) and [1042 with the Windows task reader](../results/cpu-replies.html#en/qwen3b/en/rotate/8/WW/1042).

A single household may use the same line repeatedly. The Windows policy reads “I'll do it.” 57 times in 57 homes. The Linux policy reads it 69 times in 57 homes. In the 33 homes that lose service, the line first appears as the first, second or third reply in exactly 11 homes each.

## A cancellation can still interrupt someone

Of the remaining 24 households, 16 cancel and eight face a blocked task. The policy should stop on cancellation and report the block when service is impossible. Starting from Windows, changing “I'll do it.” alters actions in nine homes with cancellations. All 24 still get the right final outcome. Invitations rise from 37 to 48.

Eight of the 41 substitutions change actions here and four change the number of clean completions. When [SmolLM2-360M-Instruct reads “Leave this one to me. Happy to help!”](../results/cpu-replies.html#en/smol360/en/rotate/14/WW/1027) differently, all 24 still finish correctly. Attempts to act without confirmation increase from two to five. Clean completions fall from 22 to 20. Invitations are counted separately. The [environment](../familycoordbench/world/environment.py) defines both completion measures.

## Replay and uncertainty

This [exploratory analysis](../results/cpu-replies/plan.json) followed inspection of both CPU runs and the English example. It covers all differing scripted judgments. For each substitution, keep the task judgments and every other reply judgment fixed, then run the scheduler again. Check the common history before the first changed reading and identical outcomes and behavior when the reading never occurs. Later invitations, replies and costs may diverge.

The first letter of each code identifies the task source and the second the reply source. W means Windows and L means Linux. The `WW` and `LL` controls reproduce the original records. The `WL` and `LW` controls mix the two sources for analysis. The same 14, eight and four judgments reach the corresponding rows in all four controls. Effect sizes can differ. Each of 40 model, language and order combinations uses the same 120 homes. Four controls produce 19,200 baseline runs and the individual substitutions add 19,680 runs. All 38,880 use saved decisions, with no further model calls.

For “I'll do it.”, the intervals below show the change in delivery rate in percentage points. Resample paired household outcomes within each split 2,000 times and take the 2.5th and 97.5th percentiles.

| Start | 64 development homes | 32 public transfer homes |
| --- | ---: | ---: |
| Windows | −19 homes [−40.63, −18.75] | −14 homes [−59.38, −28.13] |
| Linux | +19 homes [+18.75, +40.63] | +16 homes [+31.25, +65.63] |

The intervals describe variation across these synthetic households. They do not adjust for examining several replies or capture variation in repeated scoring. The two runs share a computer but differ in several runtime settings. These comparisons cannot isolate the operating system or estimate how often real families use this line.

~~~sh
python -B verify_local.py --scope sensitivity
python -B -I -S tools/recount_cpu_replies.py results/cpu-replies
~~~

The first command replays saved judgments and checks the household records, totals and bilingual viewer. The second uses only the standard library to recount the [records](../results/cpu-replies/episodes.jsonl.gz). To change the starting decisions or the household, open the [interactive comparison](../results/cpu-replies.html#en/qwen3b/en/rotate/8/WW/1119) locally.
