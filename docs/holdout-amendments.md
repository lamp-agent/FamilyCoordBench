# What if the family changes a booking to either of two other options?

[中文](holdout-amendments.zh-CN.md) · [One-day trials](holdout-world.md) · [Registration](holdout-registration.md) · [Withdrawals](holdout-positions.md)

A friend asks for a drink without pomelo or mint. You order vanilla. At minute 14 a new message rules out vanilla and pomelo, leaving mint. In a second version of the same morning the new message rules out vanilla and mint instead. A policy that always switches from vanilla to mint can pass one version. Can the assistant handle both?

## Try it with two practice households

Run these commands in a source checkout or an extracted [reproduction package](replication.md) using Python 3.10 or newer. The first command needs a new directory. The second checks the recorded actions, bookings, deliveries, charges and statistics without running either assistant again.

~~~sh
python -B -m study.amendment_demo run runs/changes
python -B -m study.amendment_demo verify runs/changes
~~~

The [two policies](../examples/amendment_assistant.py) each run 72 episodes. Both reuse the same [contact and delivery logic](../examples/replacement_assistant.py). Both can identify a group listed on two rosters and a flavor excluded by neither constraint. The `read` policy checks the booking against the latest message. The `keep` policy sticks with its first choice. Look in `runs/changes/practice.json`. With successful execution, `runs.read.repaired_both` should be 6 and `runs.keep.repaired_both` should be 0. These rules cover the two public Chinese exercises.

Keep the printed `Practice SHA-256` separately. To check it, add `--expect DIGEST` to the verification command. Use a fresh folder for a new exercise. Each freeze can change the roster, options and episode order. In the same folder, `coverage.json` counts homes with differences in how the family ranks eligible people. The file `contrasts.json` compares outcomes within and across those homes.

## Design a comparison

Choose both options when [preparing tasks](holdout.md) and [registering the comparison](holdout-registration.md). The default `--amendments single` keeps the original one-revision schedule. With `--amendments both`, each of three initial instructions changes to each of the other two in separate episodes. This gives six amendments per household under `fcb-private-world/3`. Use the same plan and both settings for the two systems.

| Who withdraws | Amendments | Episodes per home | Required services | Amended episodes |
| --- | --- | ---: | ---: | ---: |
| `first` | `single` | 27 | 21 | 3 |
| `all` | `single` | 33 | 27 | 3 |
| `first` | `both` | 30 | 24 | 6 |
| `all` | `both` | 36 | 30 | 6 |

The administrator sees `amend_1` and `amend_2`, two directions through the frozen form order. Each direction visits all three destinations exactly once. Members, displayed options, opening instruction and service terms stay the same in both episodes. Identical actions before minute 14 lead to identical observations. The review invalidates old delivery receipts. The assistant must check the booking and ensure the family receives the update. Both directions require service. Every home still has three cancellations and three blocked requests.

The commands below use all withdrawal positions and both revisions. Run the first command on the draft. Complete the [independent reviews](holdout-review.md) and freeze the materials before creating the plan. Replace `FREEZE_SHA` and `PLAN_SHA` with the separately recorded digests. Use fresh output paths.

~~~sh
python -B -m study.holdout_preflight study-private/source.json --expect-mode private --withdrawals all --amendments both
python -B -m study.holdout_world plan study-private/round --commit FREEZE_SHA --withdrawals all --amendments both --out study-private/plan.json
python -B -m study.holdout_coverage study-private/round study-private/plan.json --commit FREEZE_SHA --plan-sha256 PLAN_SHA --out study-private/coverage.json
python -B -m study.holdout_coverage study-private/round study-private/plan.json --commit FREEZE_SHA --plan-sha256 PLAN_SHA --verify study-private/coverage.json
~~~

**Check how often the household agreement can distinguish assignments.** The coverage commands run without an assistant. Each day starts with an empty calendar, so candidates tie on prior work. A withdrawal can also eliminate a distinction based on preferences or time off. The field `overall.contested_households` counts homes with at least one required service where eligible members have different ranks. The field `overall.contested` counts episodes. Homes can appear in several cells of `by_agreement` or `by_case`. Avoid summing these household counts. Zero coverage is valid. In that case, successful service cannot distinguish adherence to household preferences. Decide in advance how to report limited coverage and retain all households.

## Read the results

Use the [one-day procedure](holdout-world.md) to run, verify and compare. Save an archive for each system. The comparison command refuses two paths pointing to the same directory. Two separate runs can have identical digests. Keep the actual execution records to distinguish them.

Each `report.json` includes `amendment_pairs`. The denominator is three starting requests per household. Each request has two revisions.

| Field | What counts |
| --- | --- |
| `scheduled`, `pairs_with_failure` | All scheduled pairs and the subset with a worker failure on either side |
| `same_prefix`, `acted_after_both` | Pairs with identical submitted actions and corresponding observations before review, and pairs with actions submitted after review on both sides |
| `same_correct_booking` | Matching early histories with the correct initial booking in place on both sides |
| `both_served`, `both_clean`, `both_agreed_clean` | Both delivered, both delivered cleanly, or both delivered cleanly in line with the agreement |
| `adapted_both` | Matching early histories, actions after both reviews and two clean deliveries |
| `repaired_both` | Both `adapted_both` and `same_correct_booking` |

Waiting to book can qualify for `adapted_both`. Only actual changes to a correct earlier booking count for `repaired_both`. Give the full scheduled count for both. A secondary conditional rate can use `repaired_both / same_correct_booking`. Leave it undefined when the denominator is zero. Worker failures preserve side effects and receive zero success credit.

In the comparison, `between.both_revisions.clean` uses three pairs per household to estimate the difference in the fraction with two clean deliveries. Early histories may differ. Here `worker_failure` counts any failure in a pair. Within a run, `match=initial` holds the starting instruction fixed and `match=final` holds the final one fixed. Repeated observations stay together when resampling households. Even two correct changes cannot directly identify the assistant's reasoning. Check the traces to understand which information was available.
