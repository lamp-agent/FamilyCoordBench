# When a completed day conceals a missed service

[中文](household-studies.zh-CN.md) · [Offline results explorer](../results/households.html) · [Environment](world.md) · [Ledger checks](world-audit.md)

A household cancels an errand. Leaving no booking and sending no alarm is correct. Another household needs a reservation, but the assistant fails to recognize an offer of help. Counting only days with a tidy ending can obscure the difference. One reader completed 164 of 840 English days while serving **zero of 676 requests that needed service**.

The four studies use the same 120 synthetic households of four adults. There are 80 development households and 40 public transfer households. Their 13,320 episodes contain 209,640 simulated household-days, including shared histories and repeated conditions. All materials and reference strategies are public.

| Design | Episodes | Simulated days | What varies |
| --- | ---: | ---: | --- |
| [Morning changes](../results/world-matched/plan.json) | 9,000 | 9,000 | 15 conditions for the same home and task, five rules |
| [Earlier permission](../results/world-history/plan.json) | 1,440 | 60,960 | Day-one permission and memory use, over 7, 30 or 90 days |
| [A quarter](../results/world-horizon/plan.json) | 1,440 | 129,600 | Twelve policies or feedback settings over 90 days |
| [Wording](../results/world-language/plan.json) | 1,440 | 10,080 | Two languages, three reply banks and two readers for a week |

## When should the assistant start?

Each policy faced 1,800 [single-day requests](../results/world-matched/results.json). Of these, 1,440 needed service, 240 were cancelled and 120 required an alert because the only information holder was unavailable. Waiting until review for every action avoided 290 invitations on later-cancelled tasks. It lost 120 services to an early invitation deadline and 120 to an owner going offline. Stopping on an ambiguous write also lost 240 services, all with an unresolved receipt.

Three rules reached the right end state every time. Sending immediately led to 320 authorized transfers that later became obsolete through changes in plans. Waiting to send when possible avoided all 320. Always asking the holder to deliver the instruction required 1,320 owner calls. The cautious rule needed 240. The log separates obsolete transfers, unnecessary disclosures and blocked attempts.

## What was worth remembering?

A permission arrives on the first day. Everything after that notice, up to the final morning observation, is held constant within a pair for each policy. Both [memory strategies](../results/world-history/results.json) cleanly resolved all 720 target days. Retaining the grant reduced calls to the holder from 720 to 360. The entire difference came from the 360 days with permission. Only the final day counts toward the comparison. The per-person records retain work throughout the episode.

## What does a perfect score mean?

The [agreement rule](../familycoordbench/world/policies.py) knew the script and the public task grammar. It attained clean outcomes matching the stated agreement on all 10,800 days, including service on 8,634 of 8,634 applicable days. The cautious rule prioritized recent work minutes and had 9,554 clean outcomes matching the agreement, with 8,636 services. Assignments inside the week affect future eligibility. A difference in service denominators can therefore come from the policy itself.

In the [transfer comparison](../results/world-horizon/comparisons.json), the gain on clean outcomes matching the agreement was 11.61 percentage points, with a household bootstrap interval of 10.61 to 12.58. Repeatedly nudging people achieved 10,800 completed days when feedback was disabled and 8,711 when repeated contact could affect replies. Both settings penalize excessive nudges in clean completion. A script-aware policy can saturate this design. The study tests the consequences of these mechanisms and cannot establish how well a general agent would handle unfamiliar situations.

The [first-option policy](../results/world-horizon/results.json) sent 5,712 incorrect confirmations. These already coincided with failures to book the right option. For a more subtle case, consider a helper who first receives the wrong location and then the right one. [The final booking passes](../tests/test_world_notice_history.py), but the earlier instruction still went to the helper. The 0.19 protocol reconstructs each confirmation before awarding clean credit.

## Which reader fares better?

The [two text readers](interpretation.md) control the same scheduler. Local models wrote alternative replies for the residents. They did not schedule these errands. Each row covers 840 days per reader across both splits. Each service count has a denominator of 676. The final column uses only the 40 transfer households.

| Reply writer | Language | Clean, strict / loose | Served, strict / loose | Strict minus loose, clean, percentage points [95% interval] |
| --- | --- | ---: | ---: | ---: |
| Qwen2.5 0.5B | Chinese | 699 / 520 | 535 / 597 | +22.14 [14.64, 29.29] |
| Qwen2.5 3B | Chinese | 651 / 835 | 496 / 675 | −23.57 [−31.43, −15.71] |
| Qwen2.5 0.5B | English | 145 / 444 | 0 / 373 | −36.79 [−43.93, −30.35] |
| Qwen2.5 3B | English | 658 / 616 | 503 / 648 | +3.93 [−4.64, 12.50] |

The [planned comparisons](../results/world-language/comparisons.json) pool languages within each split and cover completion and blocked attempts. The [exploratory analysis](../results/wording-sensitivity.json) separates languages and examines clean outcomes. With Chinese replies the ranking reverses across the two writers in both splits. In English with the 3B writer, the transfer interval includes zero. Wording can change the observed result even when the simulator's initial intention is fixed. Both rules use the same small reply bank many times. No human labels enter these scores.

## Reproduce the comparisons

Use Python 3.10+ in a checkout. The long replay rebuilds every observation, transaction and settlement. To check just the chart against its source tables, use the second command.

~~~sh
python -B verify_local.py --scope studies
python -B -m familycoordbench.analysis.report --verify results/households.html
python -B -m familycoordbench.world study matched --out runs/new-mornings
python -B -m familycoordbench.world verify runs/new-mornings --study matched
~~~

Substitute `history`, `horizon` or `language` in both commands to regenerate the other experiments, always using a new directory. Each archive includes a design, an action log, per-person totals, per-household means, summaries, comparisons and a file manifest. See [design and scoring](../familycoordbench/world/studies.py) and [paired inference](../familycoordbench/analysis/paired.py).

Within a split the analysis pairs cases, averages the differences within each household and gives households equal weight. Intervals use the 2.5th and 97.5th percentiles of 2,000 paired household bootstrap draws with seed 73. Two-sided exact sign tests exclude ties. Holm adjustment covers each planned design and split separately, and all 40 exploratory contrasts together. These intervals describe variation across the synthetic homes. They do not cover error in the reply generator or uncertainty about real-world behavior. A blocked attempt is a count and can exceed one per day. The priority gap includes zeros on days without an eligible assignment.
