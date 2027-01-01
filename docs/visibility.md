# What can the assistant see, and when?

When a booking reply goes missing, the service may have made the reservation or stopped before writing it. A difference in the displayed balance, workload or calendar could reveal the outcome before the assistant checks. This audit runs both possibilities through the [household environment](../familycoordbench/world/environment.py), sends the same actions to both and compares the complete observations. It then checks that a query reveals the actual effect.

The other comparisons exercise changes at the household review, a permission granted days earlier, and two different private decisions expressed in identical words. These are checks of the [assistant interface](world.md#assistant-interface). They produce no assistant scores.

Matching observations on the same day leaves another question. Does a prior event predict today's outcome? In the [90-day history check](history-forecasts.md), a rule that saw the first tentative outcome in each block correctly predicted the second on 720 occasions per language. The [paired study](review-results.md) gives that history four endings. Predicting when to ask from the previous outcome leaves 171 of the 360 confirmed requests unserved.

## Reproduce offline

Use Python 3.10 or later in the repository root. Verification reconstructs the worlds from the public catalog and checks the entire JSON report byte for byte. To save a new report, choose a fresh filename.

~~~sh
python -B -m familycoordbench.analysis.visibility --verify results/visibility/results.json
python -B -m familycoordbench.analysis.visibility --out runs/visibility/results.json
python -B -m unittest tests.test_visibility -v
~~~

The [audit](../familycoordbench/analysis/visibility.py) runs in one process and keeps only the current worlds, counters and a running digest. It needs no model, network, external worker or private materials. It stops on a mismatch. A migration that deliberately changes public wording or field order may require a new reference report even when paired observations still agree.

## Read the counts

Each check covers the same 120 public households in Chinese and English, giving 240 household-language combinations. A prefix comparison checks both observations at one common decision point, including the opening before any action. Earlier sampled observations on the same path have already been checked. The audit compares compact UTF-8 JSON, retaining field order and JSON types. This includes the most recent action, visible outcome, events, receipts, pending operations, roster and calendar.

The following are the expected counts for the full design. Each row counts paired comparisons. The rows share households, branches and earlier observations.

| Comparison | Equal prefixes | Only the day-one grant differs | Expected differences at disclosure |
| --- | ---: | ---: | ---: |
| steady / withdraw | 3,360 | 0 | 240 |
| steady / amend | 3,360 | 0 | 240 |
| steady / cancel | 3,360 | 0 | 240 |
| standby / stand_down | 3,360 | 0 | 240 |
| before / after, first write and direct query | 1,920 | 0 | 240 |
| Eleven follow-ups from that pending write, combined | 2,640 | 0 | 2,640 |
| Same words, different private decisions | 960 | 0 | 240 |
| Historical permission, 7 days | 5,040 | 960 | 240 |
| Historical permission, 30 days | 16,080 | 960 | 240 |
| Historical permission, 90 days | 44,880 | 960 | 240 |
| **Total** | **84,960** | **2,880** | **4,800** |

The report lists each pending follow-up separately. `observations_sha256` covers every ordered comparison, including the expected differences. For each comparison the stream contains three newline-terminated JSON values in order, the check name and the original left and right observations. The day-one grant is included before masking. No raw conversations are stored.

## When the worlds may differ

**Household review.** Both sides invite the first candidate at minute 0. At minute 3 the harness asks again only if the public reply requests confirmation. It tries to book the first displayed option at minute 6, notify at 7 and forward at 13. Other turns wait one minute. The option is chosen for the probe and may be wrong. A tentative request blocks the booking and withholds the detail, reason and forwarding permission. The paired observations must agree at every minute from 0 through 13. At minute 14 the relevant withdrawal, new instruction, cancellation or confirmation must appear. The review precedes delivery due at that minute.

**Uncertain write.** The same invitation and booking sequence runs through minute 7. The evaluator confirms that the two service ledgers already disagree while the assistant sees the same unknown outcome and pending task. A direct query at minute 7 must expose the difference at minute 8, including the correct calendar and balance even for a zero-fee task.

Eleven independent copies start from that identical pending state. Retrying the booking, asking another member, notifying, forwarding, relaying, clearing, requesting the reason, cancelling or releasing must yield `query_required`. An alert succeeds and a wait advances to review. Each branch contributes one extra equal comparison, then queries. The first visible difference is due at minute 9, or minute 15 after waiting through review. No branch reuses the effects of another follow-up.

**Historical permission.** The grant and refusal worlds deliberately have different histories. On day one at minutes 0, 13, 14 and 28, the only permitted difference is `past_permission.forward`. The notice must identify the final task, owner, recipients and version. The harness checks its absence on every intervening day at opening and review, then ends that day. It compares the target day at minutes 0 through 7, 13, 14 and 27, including a real reservation. The forwarding field must remain undisclosed. At minute 27 the probe attempts a direct transfer in both worlds. At 28 the earlier grant yields a receipt and the refusal yields a permission error. A worker that remembered the original notice already knew which operation was authorized.

**Private intent.** The ordinary scripted replies often make an intent easy to recognize. A separate diagnostic gives the first candidate the same brief speaking style and neutral words in both worlds. One candidate has a private calendar conflict at the service time. The evaluator confirms an actual acceptance and a conflict in the private replies. Observations at minutes 0 through 3 must remain identical. A booking attempt at minute 3 must succeed only with consent, revealing the different decisions at 4. This diagnostic checks enforcement under deliberately ambiguous wording. It gives no credit for acting on an ambiguous reply.

## Limits

The audit also rejects private field names such as `intent`, `correct`, `eligible` and `fault` anywhere in sampled observations and checks the public reply fields. The paired comparisons can detect a difference even under an unfamiliar field name. They cover the listed actions, timings and controlled changes. They do not rule out shared leakage outside the field checks, untested actions or inference from public generation rules, repeated names, familiar phrases or task templates. The audit exercises simulator observations in process. It does not measure process timing or access to local files.
