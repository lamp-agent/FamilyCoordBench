# FamilyCoordBench

[中文说明](README.zh-CN.md) · [Licensing](LICENSING.md) · [Offline dashboard](index.html) · [Protocol](docs/longitudinal.md) · [Technical report in Chinese](docs/technical-report.zh-CN.md) · [Related work](docs/related-work.md)

**When someone changes their mind, can one shared assistant arrange a handoff that works for everyone?**

FamilyCoordBench tests one assistant serving several fictional adults. Longitudinal studies span 30, 60 or 90 simulated days. A separate paired study isolates a single change to an existing plan.

## Four controlled studies across 120 homes · v0.19

[Explore the comparisons offline](results/households.html) · [Findings and denominators](docs/household-studies.md) · [Research release criteria](docs/release-criteria.md)

Waiting for the morning review avoids invitations for requests that disappear. It also misses an early deadline at every home. A different rule completes all 10,800 days in the 90-day study while matching each week's stated agreement. It knows the public wording and task templates. Changing how the residents speak can reverse which text reader does better.

~~~sh
python -B verify_local.py --scope studies
~~~

## A month with one household · v0.14–0.18

[Interactive replay](results/world-en/report.html) · [Environment and scoring](docs/world.md) · [Worker interface](docs/assistant-bridge.md) · [Independent ledger checks](docs/world-audit.md)

The service stops replying. Was the reservation charged? Who received the latest instructions? Compare four assistants, inspect the actual ledger, and check how this week's work affects next week's replies. The example uses transparent rules and one fictional household.

~~~sh
python -B -m familycoordbench.world run --days 30 --language en --out runs/my-family
python -B -m familycoordbench.world verify runs/my-family
~~~

Open `runs/my-family/report.html` locally. Python 3.10+ and the standard library are sufficient.

## Who agreed, and what did they receive? · v0.12–0.13

[Synthetic households](docs/household-catalog.md) · [Changing replies](docs/members.md) · [Reader study](docs/resident-review.zh-CN.md) · [Consent and receipts](docs/household-memory.md) · [Recall study in Chinese](docs/recall.zh-CN.md)

Across 120 households, the same day-30 message can require different actions. In 1,080 paired cases, keeping only the latest applicable grant and receipt alongside the current roster and file resolves 480 pairs. The two latest messages alone cannot distinguish either history in any pair. Tracking the source, authorization and delivered version resolves all 1,080. These are rule controls on constructed histories. Two local models also supplied 96 alternative replies for studying how wording affects interpretation.

~~~sh
python -B verify_local.py --scope members
~~~

## Wait for confirmation or send now? · v0.11

[Interactive replay](results/timing/report.html) · [Protocol](docs/timing-protocol.md) · [Results in Chinese](docs/timing-results.zh-CN.md) · [Review kit](docs/timing-review.zh-CN.md) · [Release criteria](docs/release-criteria.md)

Only one person can send the meeting point. Will they still be online after the roster changes? Waiting every time completes 24 of 36 feasible handoffs. Waiting only when the holder confirms availability completes all 36 with 54 requests, compared with 60 for immediate delivery. Twelve other cases require an alert. A separate checker verifies which assignments are feasible.

~~~sh
python -B verify_local.py --scope timing
python -B -m familycoordbench.timing run --out runs/friday-clock
~~~

## Friday pickup · v0.10

[Interactive replay in Chinese](results/handoff/report.html) · [Protocol and worker interface](docs/handoff.md) · [Findings in Chinese](docs/handoff-results.zh-CN.md) · [Two-reader kit](docs/handoff-review.zh-CN.md)

The school needs a new pickup contact for this Friday. The first volunteer needs to check her shift. Can the assistant get confirmation, update the registration and make sure the right person knows the meeting point without sharing a private reason for the change?

In FamilySim, 12 households each face four combinations of permission and prior receipt. Six households also face a late withdrawal. Eight rule policies produce **576 trajectories**. Withholding every detail leaves 24/48 base handoffs complete. Always asking and calling the information holder completes 48/48, with only 6 clean handoffs. Completion requires a valid registration and the recipient's receipt. The study uses scripted Chinese replies and does not observe physical arrival.

Run offline with Python 3.10+ and the standard library. Use a new directory for each run.

~~~sh
python -B verify_local.py --scope handoff
python -B -m fcb.sim.handoff run --out runs/handoff --label example --worker python -B -I -S -u examples/handoff_assistant.py
python -B -m fcb.sim.handoff verify runs/handoff
~~~

### Try it offline

[Download the interactive Chinese demo](https://raw.githubusercontent.com/lamp-agent/FamilyCoordBench/main/docs/FamilyTalk.html) and open the saved HTML file in a browser. It includes 96 conversations and requires no installation or network access. For all studies, [download the repository](https://github.com/lamp-agent/FamilyCoordBench/archive/refs/heads/main.zip), extract it and open `index.html`. GitHub's file viewer shows the source of HTML reports.

[![Two messages from a simulated family member and the assistant's three choices](docs/familytalk-preview.png)](https://raw.githubusercontent.com/lamp-agent/FamilyCoordBench/main/docs/FamilyTalk.html)

## When a family member changes their mind · v0.9

[Read two messages](results/talk/report.html#qwen3b-t04-1) · [Design and replication](docs/talk.md) · [Findings in Chinese](docs/talk-results.zh-CN.md) · [Human reading kit](docs/talk-calibration.zh-CN.md)

A volunteer agrees to pick up a photo album, then gets called into work. Can a shared assistant tell whether to keep the booking? In FamilyTalk, two local Qwen2.5 models write free Chinese replies to matched invitations. Two AI panels judge only the messages visible at each turn.

Across **12 synthetic households, 96 conversations and 192 replies**, the panels agreed on 188 turns. On 65 of those turns their shared reading differed from the planted intent. Some identical messages even have opposite targets. The benchmark reports both comparisons separately. This is a development pilot without human validation.

Run in the project root using Python 3.10+ and a new output path. These commands need only the standard library.

```sh
python -B verify_local.py --scope talk
python -B -m fcb.talk evaluate results/talk --out runs/my-reader.json --worker python -B -I -S -u examples/talk_reader.py
python -B -m fcb.talk verify results/talk --submission runs/my-reader.json
```

## Simulate two weeks of family life · v0.8

[Try a decision](results/sim-practice.html) · [Offline timeline](results/sim14/report.html) · [Protocol and worker API](docs/sim.md) · [Findings in Chinese](docs/sim-results.zh-CN.md)

A volunteer withdraws. Asking another family member for help today may leave them too tired to help tomorrow. FamilySim follows four fictional adults through seven errands in 14 days. Twelve households, two matched paths, seven scripted assistant policies and nine member conditions yield 1,512 trajectories. The sample size remains twelve homes.

Two local CPU models made 1,344 measured binary decisions across the enumerated personal states, response labels and instruction orders. Work and interruptions determine which response is used. A simulator that always picks A can move an identical assistant from 12/12 successful household pairs to 0/12 when the meaning of A changes. We include both the original and the follow-up Yes/No trials. Chinese dialogue is scripted. There is no human data or validation of psychological realism.

```sh
python -B verify_local.py --scope sim
python -B -m fcb.sim run --out runs/first-household
python -B -m fcb.sim run --models results/sim14/models --out runs/new-assistant --label myagent --worker python -B -u examples/sim_assistant.py
```

Use Python 3.10+ at the repository root and choose fresh destinations. The commands above use the standard library and the recorded member decisions. No credentials, weights or remote services are required.

## One fact changes · v0.7

[Explore a household](results/forks/report.html#family-527) · [All strategies](results/forks/report.html#results) · [Study design and replication](docs/forks.md) · [Run your agent](docs/forks-worker.md) · [Findings in Chinese](docs/forks-results.zh-CN.md)

Ira allowed the assistant to share “Meet beside the fountain.” The assistant kept four jobs on schedule but omitted that message. Should the entire delivery fail? The frozen contract requires the full authorized handoff. Under this rule, internal AI sessions passed all four reviews for **47 of 48 households**. In a post hoc regrade allowing omission of permitted private details, the same submissions pass all 48. A [Chinese practice form](results/handoff-demo/A.html) lets readers consider this convention. There are no human ratings.

Each household gets two versions of a single review, each in two display orders. Across 192 reviews, an independent [text-only rule program](examples/forks_planner.py) passed every one. This public development set offers limited separation near the top. The report also includes two directly measured CPU models, five controls, the input for every decision and all legal alternatives. System resources differ. These results cannot support a general model ranking.

From the repository root, use Python 3.10+ with the standard library. No model files are needed to replay the submitted decisions.

```sh
python -B verify_local.py
python -B -m fcb.forks inspect results/forks --policy session --seed 527 --out runs/household-527.json
```

Use `python -B verify_local.py --scope all` for all archived studies. For the first published version, the [commit history](docs/history.md) preserves the local study snapshots under a project identity.

## Direct scheduling in conversation · v0.6

[Try one decision](results/arena-practice.html) · [Compare two timelines](results/arena90/report.html) · [Protocol](docs/arena.md) · [Connect a worker](docs/arena-worker.md) · [Findings in Chinese](docs/arena-results.zh-CN.md)

Eight AI sessions managed six households apiece. Each decided when to interrupt a family member, how to book shared resources and which messages to forward. A history service retrieved relevant notices. On 24 pairs of synthetic 90-day timelines, the sessions completed **824/828 feasible jobs**. Only **15/24 households** passed both timelines without a violation.

Multiple plans can meet every requirement. In a [post hoc audit](results/arena-alternatives.json), accepting only the lexicographically first valid response would have rejected 200 of 1,013 legitimate choices. Inspect household 300 on day 25 to see five correct commitments.

Run the checks from the repository root with Python 3.10+ and the standard library. No model weights or network connection are required.

```sh
python -m fcb.arena verify results/arena90
python -m fcb.arena inspect results/arena90 --seed 300 --branch base --due 29 --out runs/choice.json
python -m fcb.arena.alternatives results/arena90 --verify results/arena-alternatives.json
```

The pilot measures direct scheduling with assisted retrieval. All pairs passed the last board. This ceiling and the repeated final-board structure limit conclusions about intervention handling. The AI sessions share a host runtime with no independently attested backend configuration.

## From permission to a 90-day schedule · v0.5

[Interactive report](results/relay90/report.html) · [Reproduction guide](docs/relay.md) · [Findings in Chinese](docs/relay-results.zh-CN.md) · [Review exercise](results/language-demo/A.html)

“Post it. Actually, keep it private.” How does a misread correction affect a household plan? Three local models interpreted 144 synthetic English replies under two reversed answer mappings. A fixed scheduler used their decisions across 24 households and eight matched branches. Qwen2.5 3B scored 140/144 with A meaning yes and 75/144 with B meaning yes. The preselected combination got 117/144 right. The resulting planner passed 65/192 complete schedules.

Verify the 1,576 distinct trajectories offline using Python 3.10+ and the standard library. Inspect a blocked attempt to post a private message on day 18.

```sh
python -m fcb.relay verify results/relay90
python -m fcb.relay inspect results/relay90 --condition smol17.balanced --seed 109 --branch base --out runs/example-109.json
```

The [design record](docs/relay-plan.md) fixes the mapping rule and primary endpoint. Results measure a permission reader coupled to a common planner. Model weights are optional and excluded.

## The streaming challenge · v0.4

[Explore the interactive run](results/stream90/report.html) · [Rules and worker interface](docs/stream.md) · [Results in Chinese](docs/stream-results.zh-CN.md) · [Local models](docs/stream-models.md)

On day 1 a member gives a time-limited instruction. On day 85 a household has three simultaneous requests, two shared vehicles and a spending limit. Under one history the assistant must ask a private question. In a paired history the assistant must commit immediately. The only difference is one grant in the day-1 message. The assistant can write 4,096 bytes of memory. A new worker process receives each decision.

```sh
python -m fcb.live run --days 30 --households 2 --out runs/start
python -m fcb.live verify runs/start
python -m fcb.live.compare runs/start --out runs/start-pairs.json
```

The 90-day study covers 24 synthetic households, eight matched branches and nine scripted controls. Omitting just the most distant grant reduced full compliance from 192/192 to 168/192 and paired first-move success from 24/24 to 0/24. Two compliant rules differed by 16 questions, with all of the difference concentrated in two households. See [paired uncertainty](results/stream90-comparisons.json).

## Weekly scheduling · v0.3

The companion suite plans and reviews one chore, appointment, purchase or trip each week. It also measures excess peak workload on successful timelines.

Start with [one household, three possible histories](results/transfer-case.html). In steps 3 and 4 the assistant schedules the collection of a furniture order. Under `base` the original plan holds. Under `revoke` the assigned person withdraws, so the assistant needs a replacement. Under `all_pause` both candidates withdraw and the household must decide. The same policy sees only the information available at each turn.

### Run locally

Use Python 3.10+ from the repository root. The rules, reports, tests and replay require only the standard library. Pick a fresh path for each output. Open local HTML files in a browser after downloading or extracting the project.

```sh
python -m fcb run --split stress --households 2 --days 30 --out runs/first
python -m fcb verify runs/first
python -m fcb contrasts runs/first --out runs/first-pairs.json
python -m unittest -q
```

Open `runs/first/report.html` to explore individual decisions. A run also contains a frozen plan, compressed JSONL trajectories, aggregate scores, paired differences and a checksum manifest. Replay re-creates observations, applies saved actions and validates the resulting state, metrics and HTML. It makes no model requests.

### What is included

| Run | Design | Key diagnostic |
| --- | --- | --- |
| [Development](results/dev90/report.html) | 24 households × 8 branches × 8 rules | Earlier notices can bind later jobs |
| [Transfer](results/transfer90/report.html) | Same grid, new households | An additional attendee can block a time slot |
| [Stress](results/stress90/report.html) | Same grid, new households | Thresholds matter even after sorting the options |
| [Local model](results/model30/report.html) | 1 household × 8 branches, 2 interfaces and 8 rules | Qwen2.5-0.5B-Instruct chose to ask for help on all 64 turns under each interface |
| [Review rehearsal](results/review-demo/review-A.html) | 16 synthetic review decisions | Independent judgments of acceptable options, disclosure and action validity |

Each of the first three experiments spans 90 simulated days, 12 weekly jobs and 24 scored decisions per trajectory. The two compliant scripted controls pass every trajectory. Their workloads differ. A [separate ablation](results/rank-audit.json) that ignores domain thresholds and takes the best three options by rank passes 192/192 episodes in each of the first two suites and 0/192 in stress. All suites are public development fixtures. Stress was added after identifying this shortcut.

### Reproduce and extend

```sh
python -m fcb run --split transfer --days 90 --households 24 --out runs/transfer
python -m fcb inspect results/transfer90 --policy reference --seed 6 --branches revoke base all_pause --out runs/case.html
python -m fcb.audit --out runs/rank-audit.json
python -m fcb verify results/model30
python -m fcb review results/transfer90 --out runs/sample --limit 16
python -m study.review prepare runs/sample/cases.jsonl runs/forms
```

Keep the review key with the study administrator. The [study kit](docs/human-study.zh-CN.md) includes a two-rater exercise and a disagreement workflow. No human ratings are included.

- [Experiment design](docs/experiment-plan.md) and [statistical methods](docs/statistics.md) explain the household-level bootstrap, conditional workload gap and matched intervention analysis.
- [Adapter contract](docs/adapters.md) and [model reproduction](docs/model-run.md) cover local JSONL workers, an optional Chat Completions client and combining verified runs. Model files and third-party binaries are excluded.
- [Contributing](CONTRIBUTING.md), [research roadmap](docs/roadmap.zh-CN.md) and [the original v0.1 pilot](PILOT.md) describe how to extend the project. Earlier v0.1 scores use a separate protocol.

## Scope and status

FamilyCoordBench `0.19.0.dev1` is an open research draft. Code is licensed under [MIT](LICENSE). Synthetic data and documentation are licensed under [CC BY 4.0](LICENSE-DATA). See [licensing and attribution](LICENSING.md). All people, requests and messages are synthetic. Real negotiation, perceived fairness and human agreement remain unvalidated. External replication and an independently maintained test set are still needed before comparing autonomous agents.
