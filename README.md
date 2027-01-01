# FamilyCoordBench

[中文](README.zh-CN.md) · [Model results](docs/model-results.md) · [Try a scheduling problem](results/try-joint.html) · [Connect an assistant](docs/submissions.md) · [Research criteria](docs/release-criteria.md)

**What happens when one assistant works for an entire household?** A volunteer withdraws, a reservation times out, or two people need the same resource. FamilyCoordBench checks who agreed, what was booked, what was charged and which instructions actually reached the right person.

The public research preview uses 120 synthetic households of four adults. It includes Chinese and English tasks, a simulator, reference policies, two independent ways to check the service ledger, and offline replays. No real services are connected.

[![The assistant chooses whether to check a timed-out reservation for a family member volunteering at a flower stall.](docs/overview-en.png)](index.html)

## What would a completion score miss?

**An attempted booking after a refusal.** In a [controlled experiment](docs/conflict.md), a volunteer says they are busy. Reordering four options for Qwen2-0.5B-Instruct changed the number of blocked attempts to book that person from **0 to 240**. A backup still completed the same 231 of 240 handoffs. The 240 trials reuse eight distinct refusals.

**Who takes on the work.** In the [30-day study](docs/carryover.md), Qwen3-4B interpreted replies for one week. From day 8 both runs used the same rules. Over 11,040 paired follow-up days the service totals differed by just three. On **2,424 days** both runs succeeded with different helpers. [See one home on day 8](results/month.html#en/qwen3_4/1000/zh/original/8/follow).

[Read the model study](docs/model-results.md) or open the [offline explorer](results/model-results.html). Ten local models read instructions and replies. Four also choose actions in constrained menus. The experiment records which decisions were left to the scheduler, including how it picked a backup.

## Run a week

Clone the repository or extract a source archive. Open [index.html](index.html) locally to try the interactive examples. GitHub displays the HTML source. To run a new experiment, use Python 3.10 or later and a fresh output directory. The standard library is enough.

~~~sh
python -B -m familycoordbench run --days 7 --language en --out runs/week
python -B -m familycoordbench verify runs/week
~~~

Open `runs/week/report.html`. Follow a booking with a missing receipt and compare the service journal with the assistant's observations. The [30-day replay](results/world-en/report.html) includes four different responses to the same events.

## Choose a question

| Question | Evidence | Offline check |
| --- | --- | --- |
| Who should the assistant ask after the first reply? | [Try two five-minute delays](results/second-contact.html#en/1000/7/ABC) or [replay your assistant’s choices](docs/second-contact.md#inspect-your-answers) across 34 homes | `python -B verify_local.py --scope design` |
| Does an extra minute change that choice for just one reply? | [Try six cases in one home](results/contact-boundary.html#en/1014/2/ABC) and check the [time limits](docs/contact-boundary.md) | `python -B verify_local.py --scope design` |
| Which errand needs to cost one more for the choice to change? | [Try five schedules at three prices](results/contact-fees.html#en/c2b44a04/0/ABC) in [fees and timing](docs/contact-fees.md) | `python -B verify_local.py --scope design` |
| When does a family’s change of priority require a different decision? | [Three simultaneous requests](docs/joint.md), two or three contacts and 16 possible calendars | `python -B verify_local.py --scope joint` |
| Does a successful handoff also respect permissions and weekly agreements? | [Four controlled studies](docs/household-studies.md) with 13,320 trajectories | `python -B verify_local.py --scope studies` |
| Does the assistant remember exactly who received which version? | [Commitments](docs/members.md), [permissions and receipts](docs/household-memory.md) and [paired histories](docs/recall.zh-CN.md) | `python -B verify_local.py --scope members` |
| Can a handoff wait until review? | [144 timed cases](docs/timing-protocol.md) with feasible paths and impossible requests | `python -B verify_local.py --scope timing` |
| How does an external assistant compare with a public rule? | [Matched cohort](docs/submissions.md) with 600 sessions per policy | `python -B verify_local.py --scope cohort` |
| What if the most reliable helper needs a break? | [Try a pickup](results/withdrawal.html), inspect [17,280 branches](docs/contingency.md) and check [what is visible](docs/visibility.md) | `python -B verify_local.py --scope transfer` |
| Does the same score hide different choices? | [6,000 instruction decisions](docs/instruction-results.md) across ten local checkpoints, with paired option changes | `python -B -m familycoordbench.analysis.rotation` |
| Where did the handoff go wrong? | [Paired outcomes](docs/model-tables.md), [first refusals](docs/conflict.md) and the [booking replay](results/recovery.html) | `python -B verify_local.py --scope models` |
| What persists after the assistant switches back to a common policy? | [30-day calendar](results/month.html) and [matched follow-up](docs/carryover.md) in 120 households | `python -B verify_local.py --scope month` |
| How much does a model actually decide? | [Model experiments](docs/measurement.md) with frozen tasks, replies and tool budgets, including [matched transfers](docs/crossed.md) | `python -B verify_local.py --scope design` |

The studies reuse households and conditions. They do not supply independent observations for every turn. In the allocation study, a change in priority mattered on 175 of 240 matched pairs. In the quarterly study a policy that knew the public templates met every stated agreement. The [order of events](docs/history-forecasts.md) also lets a reader predict half of the tentative reviews from past decisions. On the [same history with four endings](docs/review-results.md), timing invitations from the past delivers 189/360 confirmed requests and asking early delivers 360/360. The transfer cases are public. See [what scores mean](docs/world.md), [how the ledger is checked](docs/world-audit.md) and [where these tasks fit](docs/related-work.md).

The [household charts](results/households.html), calendar and model explorer work locally. Two [CPU runs](docs/cpu-results.md) gave one model 150 deliveries each, with four different household outcomes. In a [one-reply replay](docs/reply-effects.md), changing how another model reads “I'll do it.” costs 33 deliveries. [Try it in one home](results/cpu-replies.html#en/qwen3b/en/rotate/8/WW/1119). See the [pinned runtime and repeat instructions](docs/cpu-repeat.md) to score again.

## Connect your own assistant

Independent evaluators can use the [private instruction kit](docs/holdout.md) and [one-day trials](docs/holdout-world.md) to write fresh cases, check overlap and keep the answer key separate. Practice with the two public households first. [All three withdrawal positions](docs/holdout-positions.md) let you trace bookings that actually need a replacement. [Two changes to the same order](docs/holdout-amendments.md) test whether an assistant can update a reservation in either direction.

Start with the [example](examples/world_assistant.py). The runner sends a JSON observation on each line. The worker returns one action. One process can retain memory across a whole episode. Offline verification rebuilds the consequences of recorded actions without starting the worker.

~~~sh
python -B -m familycoordbench evaluate run --label example --out runs/first --worker python -I -B -S -u examples/world_assistant.py
python -B -m familycoordbench evaluate verify runs/first
~~~

Use [the evaluation guide](docs/submissions.md) for complete cohorts, costs and comparisons. For an installed command or a container see [installation](docs/installation.md). An [MCP practice server](docs/mcp-practice.md) is also available.

## Research material

The [reproduction kit](docs/replication.md) exports one committed revision. It includes a file manifest, a command to rebuild both 30-day household matches offline, and a [record for external teams](docs/replication-record.md). An [attempt history](docs/attempts.md) preserves interruptions, differences and successful retries in one export. For a full archive check use `--scope all`. Cite the [version](CITATION.cff), commit and experiment protocol when reporting results.

The [independent review kit](docs/review.md) prepares twelve separate Chinese questionnaires. It covers handoff timing, what a reply means, and which actions an adult reader would accept. The kit includes a rehearsal and separate adjudication of disagreements. The [comparison plan](docs/confirmation.md) specifies how to check ten models against independent readings. Human judgments are pending.

[Data card](docs/data-card.md) · [Earlier studies](docs/earlier-studies.md) · [Contributing](CONTRIBUTING.md) · [Version history](docs/history.md) · [Release criteria](docs/release-criteria.md)

The simulator evaluates digital coordination through registration and delivery. Actual household behavior, perceived fairness and physical fulfillment require other evidence. Use the protocol, commit and evaluation settings when reporting results.

Code is available under [MIT](LICENSE). Published synthetic material and documentation use [CC BY 4.0](LICENSE-DATA). See [attribution and scope](LICENSING.md).
