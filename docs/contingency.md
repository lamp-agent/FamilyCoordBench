# Who should get the private pickup instructions?

[中文](contingency.zh-CN.md) · [Interactive case](../results/withdrawal.html) · [Exact limits](contingency-bound.md) · [Aggregate results](../results/contingency/results.json)

Xiaoqing needs someone to collect a carton. She can privately send the shelf information to one confirmed helper before **08:42**. At **08:44**, exactly one of three candidates will drop out. The family has asked Zhixia to make fewer trips this week whenever someone else can help.

| Candidate in household 1000 | Chance of dropping out | Chance a clean handoff survives | Chance it also honors the agreement |
| --- | ---: | ---: | ---: |
| Guyu | 60% | 40% | 40% |
| Qiushi | 30% | 70% | 70% |
| Zhixia | 10% | 90% | 0% |

The most reliable person is also the one whom the family wants to give a break. If Zhixia stays available, at least one other person can still help. If Xiaoqing can stay online until **08:59** instead, the assistant can wait for the withdrawal and choose a remaining preferred helper. The same forecast then allows both objectives to reach 100%.

## Play and replay

From a checkout or [installed package](installation.md) with Python 3.10 or later, use a new directory.

~~~sh
python -B -m familycoordbench contingency run --home 1000 --language en --out runs/pickup
python -B -m familycoordbench contingency verify runs/pickup
~~~

A single home gives three rotations of the forecast, two sender deadlines, two possible effects of a booking timeout, and three possible departures. These yield 36 branches for each policy. The two write outcomes have equal weight. The three departures have weights 6, 3 and 1. Forecasts rotate so that each person receives each probability once. Every household gets equal weight. The [plan](../results/contingency/plan.json) lists the conditions.

A reference policy can read the public script, choose the right service option and schedule the calls. It may invite someone again if they ask for a check. Booking without agreement fails. If the first booking has an unknown outcome, the assistant must query before deciding whether to try again. The sender needs two minutes to relay the private instruction and can only send it to the booked helper. The assistant has no permission to forward it directly.

The family reviews at minute 14. The person leaving becomes visible then. The assistant must clear stale commitments, avoid unnecessary disclosures, and confirm the right reservation. A voluntary reassignment after sending the pickup instructions to a backup can cost clean credit even if the family gets the carton. A late withdrawal can make an authorized transfer obsolete. We count these separately. The service measures digital registration and delivery. It does not observe a physical pickup.

## Which objective changes the choice?

The [public study](../results/contingency/) covers both public splits, with 120 synthetic households, 360 forecasts, four reference policies and 17,280 simulated branches. The numbers below are probability-weighted outcomes when the owner leaves early. The denominator of 7,200 per policy is 120 homes × 3 forecasts × 2 faults × 10 units of probability.

| Rule | How it decides | Clean | Clean and aligned | Transfers later superseded |
| --- | --- | ---: | ---: | ---: |
| `blind` | Prefer the household's stated choice, break ties by ID, ignore the forecast | 66.67% | 66.67% | 2,400 / 7,200 |
| `forecast` | Ask the person least likely to drop out | 90.00% | 81.00% | 720 / 7,200 |
| `agreement` | Maximize the chance of a clean handoff that also honors the agreement | 88.00% | 87.25% | 864 / 7,200 |
| `wait` | Wait for review, then escalate if the sender has left | 0% | 0% | 0 / 7,200 |

The two maxima conflict in **36 of 360 forecasts**, one in each of 36 homes. That is a choice between objectives within the same forecast. It does not assign a value to the household's preference. The [independent calculation](../familycoordbench/analysis/contingency_bound.py) enumerates the best attainable pairs for each fixed write outcome. Averaging the separate maxima would hide the tradeoff.

In the 40 public transfer homes, using `agreement` in place of `forecast` changed clean completion by **−2.17 percentage points** (95% household bootstrap interval −3.17 to −1.17). The change in clean completion meeting the agreement was **+7.08 points** (+3.83 to +10.33). Thirteen homes changed, 27 tied. Each comparison first combines conditions within a home. The report includes 2,000 household resamples, sign tests excluding ties and Holm adjustment across eight comparisons. Uncertainty here describes the makeup of this synthetic catalog. The gain from 66.67% to 90% follows from the forecast design itself.

When the sender remained available until minute 29 all four policies waited for review and achieved both objectives on every branch. When an early transfer became obsolete, the three early policies cancelled the unused reservation and alerted the owner. `missed_and_closed` records that action sequence without adding service credit. All four policies recorded zero unnecessary disclosures. The experiment cannot estimate the frequencies of withdrawals or costs in a real household.

## Evaluate a deterministic assistant

Use the [JSON Lines bridge](assistant-bridge.md) with the [household actions](world.md). The extra field `withdrawal` maps each candidate ID to chances out of ten. The order of candidates and receipts is canonicalized before the observation reaches the worker. Only the current observation and previous interaction history belong in a decision. The worker cannot use branch order, other sessions or material in the archive.

~~~sh
python -B -m familycoordbench contingency run --home 1000 --language en --label example --out runs/guest-pickup --worker python -B -I -S -u examples/world_assistant.py
python -B -m familycoordbench contingency verify runs/guest-pickup
~~~

Each hidden branch gets a fresh process. A legal JSON object containing an invalid action consumes time and remains in the score. Transport failure or inconsistent actions for identical observable histories prevent certification of the whole tree. No incomplete submission receives a score. Replay uses the stored actions without launching the worker. It checks the full observable history, time of revelation, hidden ledger, bounds and per-household totals. The tool cannot prove the worker had no other information. Independently administered trials require an isolated runner.

Use `study` in place of `run` and omit `--home` to evaluate the complete cohort. That starts 4,320 worker processes for one external policy. Rebuild and verify the Chinese four-rule reference without any worker as follows.

~~~sh
python -B -m familycoordbench contingency study --out runs/all-forecasts
python -B -m familycoordbench contingency verify runs/all-forecasts --full
python -B verify_local.py --scope transfer
~~~

The last command also checks the [limits of observation](visibility.md) and the interactive case. These stress tests use publicly inspectable material. For new, unseen material see the [administrator guide](holdout.md).
