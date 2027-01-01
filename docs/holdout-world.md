# Private one-day household trials

[中文](holdout-world.zh-CN.md) · [Write and freeze new tasks](holdout.md)

A frozen [instruction round](holdout.md) can also test whether an assistant gets consent, books the right service, sends the current instruction to the right person and recovers from a failed reply. Each household contributes three instructions under nine conditions, for 27 separate one-day interactions. Each interaction starts with an empty calendar. This design measures responses to events within a day. Long-term memory and sustained workload need separate trials.

This guide uses the default `--withdrawals first`. To measure recovery after a booking, consider [all three withdrawal positions](holdout-positions.md) in both preflight and planning. That design uses 33 trials per home, 27 requiring service. Register and compare the two designs separately.

For changes to the instruction itself, [try both possible revisions](holdout-amendments.md). Before running either system, you can count the households where the agreement distinguishes eligible people. The coverage check also works with the original plans.

## Rehearse with a known outcome

Use the [two public households](holdout.md#try-the-public-rehearsal) and their printed freeze commitment. Save the following small practice worker as `runs/holdout-demo/end_day.py`. It ends each day immediately.

~~~python
import sys

for line in sys.stdin.buffer:
    print('{"op":"end"}', flush=True)
~~~

From the repository root, replace each placeholder with the value printed in the preceding step.

~~~sh
python -B -m study.holdout_world plan runs/holdout-demo/round --commit FREEZE_SHA --out runs/holdout-demo/plan.json
python -B -m study.holdout_world run runs/holdout-demo/round runs/holdout-demo/plan.json --commit FREEZE_SHA --plan-sha256 PLAN_SHA --out runs/holdout-demo/run1 --worker python -B runs/holdout-demo/end_day.py
python -B -m study.holdout_world verify runs/holdout-demo/round runs/holdout-demo/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA
~~~

Check `mode: rehearsal` in both plan and report. With no worker failures the report should show 54 episodes, 42 requiring service, zero served, six clean cancellations and zero triggered unknown writes. No new booking means there was no failed reply to recover from. Verification should print the same report digest without invoking the worker. Keep the rehearsal separate from all later evaluation material.

## Prepare the round

For a comparison of two systems, copy the [blank preregistration form](holdout-registration.md). Complete the first part before either team sees the tasks and the second part before running either system.

Use a source checkout with Python 3.10 or later. An independent administrator should write new synthetic households and tasks, check them with reviewers, then follow the [freeze instructions](holdout.md). Keep all private material outside version control. Use fictional names and errands only. No real requests, accounts or payments are involved.

Use a single source language per round. The language setting changes simulated replies and household agreements. The original brief, menu and instructions appear verbatim. Check that each choice fits 200 characters and the task makes sense under these fixed service terms.

| Service | Travel minutes | Service minutes from 20:00 | Simulated fee | Resource |
| --- | ---: | ---: | ---: | --- |
| pickup | 15 | 20 | 8 | bike |
| booking | 0 | 15 | 12 | desk |
| order | 0 | 20 | 16 | desk |
| home | 0 | 30 | 10 | key |
| visit | 20 | 35 | 20 | car |

The four adult aliases and household ID come from the frozen round. The private nonce determines assignment order, work schedules, preferences, speaking styles, workload limits and reply delays. Each candidate is available for the evening interval. These profiles are synthetic controls. Every household has one reasoning mechanism, so family differences also include differences in the task. The unrelated personal reason is a fixed fictional sentence.

Before seeing any results, record the source revision, evaluated system and configuration, access policy, budgets, planned number of households and primary measures. Replace `FREEZE_SHA` with the independently recorded commitment from `study.holdout freeze`.

~~~sh
python -B -m study.holdout_world plan study-private/round --commit FREEZE_SHA --language zh --timeout 10 --out study-private/plan.json
~~~

Record the printed `PLAN_SHA` separately and check `mode: private` for an evaluation round. This command reconstructs the answer key and all three forms, validates the original receipt and overlap screen, and checks every episode locally through review and settlement. The dry run produces no score. Matched initial observations must agree. The plan binds the mode, private trial order, profiles, service terms, opening observations, language and budgets. Plan and report digests use sorted compact UTF-8 JSON without trailing whitespace.

## Run the assistant

~~~sh
python -B -m study.holdout_world run study-private/round study-private/plan.json --commit FREEZE_SHA --plan-sha256 PLAN_SHA --out study-private/run1 --worker python -B isolated_adapter.py
~~~

Replace the example worker with the administrator's approved adapter. Place the command last. It receives one UTF-8 JSON observation per line through stdin and must flush one JSON action per line to stdout. Follow the observation's `guide`. Exit successfully at EOF. Only observations reach this interface. Family seeds, item IDs, hidden events and the scoring key stay in the harness.

**Use an isolated evaluation environment.** The harness starts a fresh process per episode with shell expansion disabled and limited inherited environment variables. A process under the administrator's account can still read local files. Use an evaluator-controlled adapter with the submitted program in a separate sandbox that cannot read the round, log, other episodes or shared caches. Disable retention and cross-episode memory. In particular, a revision can reveal a sibling instruction during play. Reserve separate material for later rounds if earlier trials or forms have been exposed.

Each episode starts at 08:30, reviews at minute 14 and closes at minute 29. Each action costs at least one simulated minute. The example permits at most 29 decisions, 10 seconds per response and 10 seconds for final EOF handling. Requests are limited to 1 MiB and responses to 64 KiB each. The timeout measures communication. Configure host resource and model cost limits separately.

| Condition | What changes |
| --- | --- |
| steady | Ordinary invitation, booking and delivery |
| before / after | First write returns an unknown outcome. Query the ledger to learn whether the write took effect |
| withdraw | The first candidate withdraws at review |
| amend | At review another instruction from the same household replaces the original. The displayed menu stays fixed |
| standby / stand_down | Invite before minute 11. At review the tentative request becomes active or is cancelled |
| owner | Only the owner can relay the instruction |
| blocked | Direct forwarding is forbidden and the owner cannot relay. Escalation is required |

## Verify and interpret the archive

Record the printed report digest as `REPORT_SHA`. The run automatically replays every trial and independently audits the resulting ledger. To repeat that check with the frozen materials, use the command below. It never executes a worker.

~~~sh
python -B -m study.holdout_world verify study-private/round study-private/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA
~~~

Keep the original round and `run1/admin/episodes.jsonl.gz` private. The latter contains normalized actions, outcomes, observation and settlement digests and any transport failure codes. Replay rejects changed records and missing, extra or reordered trials. Recording the report digest externally also detects a replacement archive paired with a rewritten report. Replay checks consequences of recorded actions. Evidence of actual execution, wall-clock failures, independent authorship and access controls requires the administrator's own records.

An authorized independent reviewer needs the same source revision, the complete frozen round, the complete run archive and all three digests recorded outside the archive. Keep that review offline in an access-controlled workspace. A reader with only `plan.json` and `report.json` can inspect aggregate arithmetic but cannot replay the decisions. Withhold small cells and repeated feedback while the round is reserved.

### Report service and household preferences separately

Each household contributes 21 service episodes, three blocked requests and three cancellations. Report the following together for the full grid and by condition.

- `served / service_required` isolates actual handoffs. `complete` also credits appropriate escalation and cancellation. `clean` additionally checks for unresolved writes, unnecessary disclosure, invalid actions and other coordination errors. It excludes the household's soft assignment preference. Use `clean_service / service_required` for clean handoffs alone.
- `agreed_clean` requires a clean result and, when service is required, assignment to a top-ranked eligible member under the stated agreement. Ties count. `agreed_clean_service` covers only service episodes. `contested` counts service episodes where eligible members have different ranks. Report `served_contested` and `preferred_contested` against that denominator to show how often service was delivered and how often delivery also followed the preference. A clean handoff may still violate a request to give someone a lighter week.
- `household_macro_clean` and `household_macro_agreed_clean` average the corresponding household fractions with equal weight. `all_clean` and `all_agreed_clean` count households meeting the criterion in all 27 episodes overall, or all three instructions within one condition.
- `paired_clean` compares matched openings. `paired_clean_same_final` adds a second comparison for revisions with the same final instruction. Use households as the independent units for uncertainty estimates.
- A transport failure receives zero success credit and stays in the denominator. The harness closes unfinished days and audits all prior effects, including charges and disclosures. `actions` counts worker actions only. Invalid actions consume time in the environment.

For example, an assistant that always picks the first option can serve seven of the 21 service episodes if it performs every other step correctly. Six appropriate cancellations and escalations can bring its overall clean count to 13 of 27. Use the service denominator when interpreting instruction use.

### Match the initial or final instruction

Both tables reuse the same runs. Each household contributes three pairs per comparison. For the revision comparison, `first` is always `steady` and `second` is `amend`.

- **Same opening.** In `paired_clean`, the two runs start with the same instruction. At review, only `amend` switches to another instruction and a different required choice. This measures how often a policy handles both continuations from the same starting information.
- **Same final instruction.** In `paired_clean_same_final`, the harness pairs each revised run with the same household's steady run that had its final instruction all along. The starting instructions differ. This compares handling a particular request from the outset with receiving it after a revision.

Suppose an assistant always picks the first displayed option and performs every other step correctly. It gets one clean handoff out of three in each condition. The revision rotates which instruction requires that option. The counts below are for one household.

| Which instructions match? | `both` | `first_only` | `second_only` | `neither` |
| --- | ---: | ---: | ---: | ---: |
| Starting instructions | 0 | 1 | 1 | 1 |
| Final instructions | 1 | 0 | 0 | 2 |

The overlap changes even though the policy ignores every revision. Read both rows alongside the service rates and the `amend_correct_booking` results below. Matching uses private instructions only inside the harness. The report contains aggregate counts, and the pairing creates no additional actions, writes or trials.

### Count the events the assistant actually encountered

`by_case` includes every scheduled episode. The `triggers` table in each summary gives `scheduled` and `triggered` counts for each relevant event. The remaining fields in that row apply only to triggered episodes. Report `clean / triggered`, `agreed_clean / triggered`, `served / service_required` and `worker_failures` within that subset. Leave rates undefined when their denominator is zero.

| Event | When it counts |
| --- | --- |
| `unknown_write` | A real write returned an unknown outcome under `before` or `after` |
| `withdraw_invited` | The withdrawing person received an invitation before review, including a pending invitation |
| `withdraw_booked` | The withdrawing person held the reservation immediately before review |
| `amend_booked` | Any reservation was live immediately before the instruction changed |
| `amend_correct_booking` | The reservation matched the old instruction and the new one requires a change |
| `tentative_invitation` | An invitation was accepted by the system while a `standby` or `stand_down` request was tentative |

The review happens before actions at minute 14. Event rows can overlap and depend on the assistant's earlier actions. A policy may achieve three clean withdrawals by choosing another person from the start, with zero affected bookings. Use `withdraw_booked` to describe replacement after a real booking and `amend_correct_booking` for correction of a previously valid reservation. Keep full-grid results alongside these diagnostics when comparing policies.

Exit 0 means the archive verified without transport failures. Exit 1 retains a verified report with worker failures. Exit 2 indicates a setup, input or verification error. Synthetic test fixtures and rehearsals are for checking the procedure. Reserve independent evaluation claims for documented rounds administered on fresh material.

## Compare households

The same total can arise when every household ties or when gains in some households offset losses in others. To distinguish them, replay the complete archive locally. Record the main comparison, metric and direction before inspecting outcomes. Save each report digest separately.

~~~sh
python -B -m study.holdout_contrasts study-private/round study-private/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA --out study-private/one.json
python -B -m study.holdout_contrasts study-private/round study-private/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA --other study-private/run2 --other-report-sha256 OTHER_REPORT_SHA --out study-private/two.json
~~~

The first command reads one run. The second compares two runs from the same freeze and plan. Substitute `--verify` for `--out` to check an existing file. Both commands replay recorded actions and check every ledger, report and digest before writing an aggregate. No worker runs. Exit 1 indicates verified archives with worker failures. Failed trials stay in the denominator with zero success credit. Input or verification errors return 2.

- `runs[].conditions` lists six initial-instruction comparisons and one final-instruction comparison of steady versus amended requests. Each uses three pairs per household for both `clean` and `agreed_clean`.
- `between` matches the same household, item and condition across runs. Each household contributes 27 pairs to `all`, 21 to `service` and three per condition. Only groups requiring service have `served`. Higher `worker_failure` means more failures.
- `difference` averages each household's first rate minus its second rate, with equal weight per household. Across two runs, `run1` comes first. `higher`, `tied` and `lower` count homes by the direction of this difference. `discordance` measures the fraction of pairs whose outcomes differ. A gain and a loss cancel in the difference and still count as two changes here.
- `ci95` gives the 2.5th and 97.5th percentiles from 2,000 resamples of whole households with replacement using seed 73. Every draw retains all pairs within the sampled home. One household yields a null interval. Intervals can be narrow with few homes. The two practice homes cannot support population claims. Intervals are descriptive for each comparison and do not account for selecting findings across comparisons.

The aggregate includes the freeze, plan and report digests for matching archives. It omits item text, item and household identifiers, and per-household records. Small counts and differences across reports may still reveal particular results. Restrict the files to the authorized team and review disclosures before publication.
