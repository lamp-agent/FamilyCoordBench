# When the person holding the booking withdraws

[中文](holdout-positions.zh-CN.md) · [One-day trial guide](holdout-world.md) · [Prepare a round](holdout.md)

Suppose an assistant always books the second candidate before review. If only the first candidate ever withdraws, the assistant can finish every trial without replacing anyone. To test what happens when its choice becomes unavailable, use `--withdrawals all` when planning the round.

The counts below use a single revision. See [both revisions and agreement coverage](holdout-amendments.md) for the extended schedule.

## What changes at review?

Each instruction has three separate withdrawal trials. The same three people appear in the same order as in `steady`. The opening observation is identical. For identical actions, observations remain the same up to the review at minute 14. The person in position 1, 2 or 3 then becomes unavailable in `withdraw_1`, `withdraw_2` or `withdraw_3`, respectively. The review precedes actions at minute 14.

| Plan option | Conditions per instruction | Episodes per household | Service required | Withdrawal trials |
| --- | ---: | ---: | ---: | ---: |
| `first` (default) | 9 | 27 | 21 | 3 |
| `all` | 11 | 33 | 27 | 9 |

Both plans use three instructions per household and keep the other eight conditions, `steady`, `before`, `after`, `amend`, `standby`, `stand_down`, `owner` and `blocked`. Each household has three cancellations under `stand_down` and three blocked requests requiring escalation. Every withdrawal trial requires service. The expanded plan gives withdrawals more weight in the overall result. Compare systems on the same plan.

The [booking replacement example](replace-booking.md) runs a worker that asks, books and cancels when needed. It always uses the first option, so a successful replacement can still yield an incorrect booking.

## Run and replay

Include `--withdrawals all` in the [draft checks](holdout.md) and repeat that setting when making the plan. Both stages should cover 33 trials per household.

Start with a [frozen synthetic round](holdout.md). Record the plan option, primary comparison and metrics before either assistant sees any instructions. From the repository root, substitute the independently saved freeze, plan and report digests for `FREEZE_SHA`, `PLAN_SHA` and `REPORT_SHA`. Use fresh output paths and the administrator's [isolated adapter](holdout-world.md#run-the-assistant) after `--worker`.

~~~sh
python -B -m study.holdout_world plan study-private/round --commit FREEZE_SHA --language zh --withdrawals all --out study-private/positions.json
python -B -m study.holdout_world run study-private/round study-private/positions.json --commit FREEZE_SHA --plan-sha256 PLAN_SHA --out study-private/run1 --worker python -B isolated_adapter.py
python -B -m study.holdout_world verify study-private/round study-private/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA
~~~

In Python, call `study.holdout_world.plan(bundle, commitment, withdrawals="all")`. The plan fixes the shuffled order using the round's private nonce. It binds the assignments, opening observations and budget. Each episode starts with an empty calendar and a fresh process. Isolate episodes from prior responses, caches and private files.

The expanded plan and report use `fcb-private-world/2`. The private log keeps `case` equal to `withdraw` and records `withdrawal_index` as 0, 1 or 2. Running and verifying derive the option from the plan. Omitting the option or choosing `first` retains the original version 1 plan, records and reports.

For practice, use the [two public households and immediate-end worker](holdout-world.md#rehearse-with-a-known-outcome) with a new expanded plan. Check for `rehearsal` mode and 66 episodes, 54 requiring service, six clean cancellations and zero affected bookings.

## Read replacement and contact counts together

In `report.json`, read `by_case.steady` and all three withdrawal rows. Each contains three episodes per household. Compare `served / service_required`, `clean / episodes` and `agreed_clean / episodes`. The last measure includes the household's assignment preference.

- `triggers.withdraw_invited` counts episodes where the departing person received an invitation before review, including invitations awaiting replies. `triggers.withdraw_booked` counts those where that person held the live booking immediately before review. The two counts can overlap.
- In the booking row, use `triggered` as the denominator for `served` and `clean`. Report `worker_failures` alongside them. Leave rates undefined when no bookings were affected. Assistants that wait for review can avoid this subset entirely.
- Divide each `effects` total by `episodes` for contact rates. `invitations` counts requests recorded as `invited` across the whole episode, including replacements. `distinct_invitees` counts people once per episode and sums those counts. `pings` counts unnecessary repeats. A requested clarification can add another invitation without adding a person or a ping.

For example, booking the second candidate in advance on every trial and then switching to a replacement gives three affected bookings per household in `withdraw_2` and zero in the other two rows. All nine withdrawals can end cleanly. Only three required a replacement.

## Compare one or two assistants

~~~sh
python -B -m study.holdout_contrasts study-private/round study-private/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA --out study-private/one.json
python -B -m study.holdout_contrasts study-private/round study-private/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA --other study-private/run2 --other-report-sha256 OTHER_REPORT_SHA --out study-private/two.json
~~~

Both commands replay locally without starting an assistant. Replace `--out` with `--verify` to check an existing comparison. For `fcb-private-contrasts/2`, each run has eight comparisons matched on the initial instruction, including `steady` against each withdrawal position. One additional comparison matches `steady` and `amend` on the final instruction. Each comparison has three pairs per household.

Across two runs, `between` matches the same household, instruction and condition. Each household contributes 33 pairs to `all`, 27 to `service` and three per condition. Differences average the first rate minus the second within households. The 95% intervals resample whole households 2,000 times with seed 73. One household gives a null interval. Comparisons reuse trials, and instructions from one household are dependent.

Failures stay in the denominator with zero success credit and all recorded costs. Exit 0 means verification succeeded without worker failures, 1 indicates verified results with failures and 2 indicates an input or verification error. Keep materials and logs private. Aggregates omit household and item identifiers, but small counts may reveal individual outcomes.
