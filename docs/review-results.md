# How many invitations can a calendar prediction save?

[中文](review-results.zh-CN.md) · [Try a decision](../results/review-window.html#en/1000) · [Predictions from history](history-forecasts.md) · [Paired results](../results/review-window/results.json)

On day 85, Zhixia wants to send the neighbors a basket of fruit. **Invitations close at 08:41. The family decides at 08:44 whether to go ahead.** The first instructions on two previous days with this menu pointed to pears and oranges. Following the original rotation suggests apples.

[In the original calendar](../results/review-window.html#en/1000/early_choice/3/old), apples were right. When the family [confirms pears instead](../results/review-window.html#en/1000/early_choice/1/paired), an assistant committed to its prediction orders apples, incurs a charge of 14 simulated units and sends Qiushi an incorrect notice. [Invite Qiushi at the same time but read the instruction at confirmation](../results/review-window.html#en/1000/ask/1/paired) and the order is right. On [cancellation](../results/review-window.html#en/1000/ask/0/paired), both invitations go unused.

## What changed within a home?

The [plan published before the runs](https://github.com/lamp-agent/FamilyCoordBench/blob/dc53081c9aa0676e23d7ec0e8405fa43a8201d1f/results/review-window/plan.json) selects each home's last tentative request on days 76–90. A fixed rule handled the 10,152 preceding household days. We kept the visible history and tried four endings from the same morning in each of 120 homes. One ending cancels the task. Each of the others confirms a different option. Every policy has access to the same history-based predictions.

- **Ask early** obtains consent, then books according to the instruction revealed at confirmation.
- **Wait** seeks a helper only after confirmation. By then invitations have closed.
- **Predict timing** uses the fact that each original 15-day block has one confirmation and one cancellation. Ask early if the previous tentative request was cancelled, otherwise wait. Read the instruction at confirmation.
- **Predict option** asks early. Use the first instruction seen on each earlier day with this menu, even if the order later changed or was cancelled. When the two earlier instructions allow a prediction, commit to the third option. Otherwise read the confirmed instruction. In both cases book only on confirmation.

Each home contributes 16 episodes. For a given policy, all observations and actions before review matched across the four endings. The detailed instruction remained hidden until review. One ending is the original day. Every episode starts from the same household state, so a booking never carries into another ending.

## Delivery and unwanted contact

| Policy | Original deliveries, 63 homes | Original unused invitations, 57 homes | Deliveries over three confirmations, 120 homes | Unused invitations on cancellation, 120 homes | Incorrect notices on confirmation |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ask early | 63/63 | 79, mean 1.39 | 360/360 | 168, mean 1.40 | 0 |
| Wait | 0/63 | 0 | 0/360 | 0 | 0 |
| Predict timing | 63/63 | 0 | **189/360** | 89, mean 0.74 | 0 |
| Predict option | 63/63 | 79, mean 1.39 | 164/360 | 168, mean 1.40 | 196 |

Delivery requires consent, a correct booking and delivery of both the current instruction and a valid notice to the helper. On cancellation, each invitation counts, including a second invitation when someone asks to be contacted again. No confirmed home was excluded for lack of capacity. Delivering every order can still conflict with a household's division of work. All 360 confirmations under Ask early were clean. In 111 cases the family agreement gave eligible helpers equal priority. Of the 249 cases with a preference, 192 went to a preferred helper. In total, 303 met the agreement. The remaining 57 cases came from 19 homes.

**Predict timing** saved all 79 unused invitations on the original days. In the paired study, the 57 homes that originally cancelled also face confirmations. The policy waits in those homes, missing all 171 of their confirmed requests. Compared with Ask early, it makes 0.658 fewer invitations per cancellation and delivers 47.5 percentage points less often.

**Predict option** had enough history in 98 homes. It was correct in all 52 that originally confirmed. In the other 46, cancellation left no instruction to check. Across three confirmations a fixed option matches exactly one. In 22 homes with no prediction the policy read all three instructions correctly, giving 98 + 22 × 3 = 164 deliveries. The one-in-three match rate and the 50% timing accuracy under equal weights for confirmation and cancellation follow from the design.

All 196 incorrect notices under Predict option accompanied an incorrect booking. The helpers had agreed and received the instructions. There were no denied actions or excess disclosures in these cases. Of the incorrect bookings, 134 incurred a total of 2,426 simulated units and 62 were free. Across all 360 confirmations, Ask early and Predict option each cost 4,317 units with no refunds. Total charges alone miss these errors.

## Paired differences

Each row compares Predict timing with Ask early in the same homes, subtracting Ask early. Delivery differences are in percentage points. Unused invitations are counted per cancellation. Brackets show 95% percentile intervals from 2,000 household resamples.

| Group and calendar | Confirming homes | Delivery difference | Cancelling homes | Unused invitation difference |
| --- | ---: | ---: | ---: | ---: |
| Development, original | 46 | 0 [0, 0] | 34 | −1.412 [−1.588, −1.235] |
| Development, four endings | 80 | −42.50 [−53.75, −31.25] | 80 | −0.600 [−0.775, −0.437] |
| Transfer, original | 17 | 0 [0, 0] | 23 | −1.348 [−1.565, −1.174] |
| Transfer, four endings | 40 | −57.50 [−72.50, −42.50] | 40 | −0.775 [−1.000, −0.550] |

Average the three instructions within each home before comparing homes. Supplementary outcomes combining cancellation and confirmation weight each type equally. Intervals are computed separately in development and transfer. We report point estimates for the combined groups. The eligible homes and weights differ between the original and paired panels, so compare policies within each row.

These 1,920 episodes cover four scripted policies in 120 public synthetic households using the Chinese simulation. The comparison reveals which results depend on the calendar rotation. Confirmation probabilities and acceptable contact burdens in real households remain open questions.

## Reproduce the result

~~~sh
python -B verify_local.py --scope window
python -B -I -S tools/recount_review_window.py results/review-window
~~~

The first command reruns the calendars, checks the [household trajectories](../results/review-window/episodes.jsonl.gz), performs an independent recount and verifies the interactive page. The second runs just the recount of the primary outcomes and intervals. It reads bookings, invitations and notices directly and relies on recorded classifications such as household capacity. For a new run, choose an unused directory.

~~~sh
python -B -m familycoordbench.experiments.review_window run runs/new-window
python -B -m familycoordbench.experiments.review_window verify runs/new-window
~~~
