# Data card

## Contents and origin

[FamilyCoordBench](https://github.com/lamp-agent/FamilyCoordBench) is a public research draft. Every household, name, permission, cost, time slot and message is synthetic. The archive contains generated schedules, public replies in Chinese and English, local model decisions, usage measurements and aggregate diagnostics. There are no participant records. Study forms include fictional scenarios.

Copyright © FamilyCoordBench contributors. The project code is available under the [MIT License](../LICENSE). The project's published synthetic data and documentation are available under [CC BY 4.0](../LICENSE-DATA). See [Licensing](../LICENSING.md) for scope and attribution.

| Directory in `results/` | Family unit | Purpose |
| --- | --- | --- |
| `instructions`, `instruction-pilot` | 25 task templates in two languages | [6,000 choices](instruction-results.md) from ten local checkpoints. The 1,800 earlier pilot decisions support a separate repeat comparison |
| `intentions` | 136 distinct language and message pairs, representing 144 reply slots | [Reply readings](model-interpretation.md) in two option orders. A repeated text can have more than one intended meaning |
| `pipeline`, `reader-effects` | 120 households, three reply banks, two languages, two menu orders, 32 policies | [46,080 simulated days](pipeline.md#replaying-a-household-day). [Day replay](../familycoordbench/analysis/day_trace.py) ties the readers’ choices to actions, receipts and charges. [Paired effects](reader-effects.md) use the 96 households needing service and scripted replies for the main comparison |
| `conflict` | 120 homes, two calendars, two languages and four interpretations | [1,920 paths](conflict.md) reused for 16 first-reply readers in two orders. Eight distinct refusal texts are repeated across households |
| `carryover`, `month.html` | 120 homes, two languages, 22 reader settings and 30 days | [158,400 simulated days](carryover.md). Only the first week uses the chosen reply reader. A common policy handles days 8–30 |
| `second-contact` | 34 selected public homes, ten conditions and all six candidate orders | [2,040 menus](second-contact.md) and 9,792 service trajectories. Two matched delays test whether an assistant reacts to a change in timing. Only the second contact is chosen |
| `confirmation-plan.json` | 64 distinct Chinese replies, up to 63 comparable after excluding conflicting origins | [Planned comparison](confirmation.md) with ten saved model readings. The public file contains no ballots or participant judgments |
| `recovery`, `contacts`, `recovery.html` | 20 households under two menu orders | [Four checkpoints](closed-loop.md) select actions after a timeout or choose whom to contact. Follow-up menus depend on earlier actions |
| `recovery-handoff.json` | Seven settings on the same 320 recovery episodes | [Post hoc replays](recovery-demo.md) preserve a model prefix or stop after service. All share the original five-choice limit |
| `model-report.json`, `model-results.html` | Aggregates from the measured and simulated studies | [Outcomes, costs and limits](model-results.md). The [numerical appendix](model-tables.md) reports distinct denominators by study |
| `cpu-comparison` | [Two reference installations](cpu-repeat.md) | Package versions and native library fingerprints, with no model weights or machine names |
| `contingency`, `withdrawal.html` | 120 households, three forecasts per home | [17,280 simulated branches](contingency.md), weighted using specified withdrawal probabilities. [Independent bounds](contingency-bound.md) |
| `visibility` | 120 households in both languages | [Paired observations](visibility.md) before and after information becomes available |
| `shortcuts.json` | 96 households needing service and 24 with other outcomes | [Position controls](shortcuts.md) with 2,400 simulated days, including sensitivity to template weights |
| `crossed`, `forecast` | 120 households | [Same-home instruction changes](crossed.md) reuse earlier choices. [Recipient selection](forecast-selection.md) measures which volunteer is chosen under each objective |
| `joint`, `try-joint.html` | 120 public households with two contact limits and a pair of priorities | Three simultaneous errands and an exhaustive evaluation of 16 possible calendars per card. [Assumptions and limits](joint.md) |
| `cohort-cautious`, `cohort-example`, `cohort-comparison.json` | 40 transfer homes under all 15 morning conditions | 600 external worker sessions and a matched reference. The cautious rule repeats a subset of the matched study. [Evaluation protocol](submissions.md) |
| `world`, `world-en` | Two language views of the same home for 30 days | Four reference assistants, visible action histories, private settlement digests and interactive replays |
| `world-matched`, `world-history` | 120 households with 15 possible mornings or six different permission histories | 9,000 single days and 1,440 longitudinal episodes. The history comparison uses the last day only |
| `world-horizon` | 120 homes over 90 days under 12 policy or feedback settings | 129,600 simulated days with per-person contact and booking totals. Previous choices can affect availability |
| `world-language`, `wording-sensitivity.json`, `households.html` | The same 120 homes for a week, two languages, three reply banks and two readers | 10,080 days, exploratory wording contrasts, and an offline presentation of [all four studies](household-studies.md) |
| `member-voices`, `interpretation` | 48 scripted and 96 locally generated resident replies, including exact duplicates | Wording and simulator intent are separate. Repeated messages do not represent independent speakers |
| `cooperation`, `recall` | 120 four-adult homes in ten living arrangements | Private schedules, contact pressure and a separate test of matched histories, grants and recipient-specific delivery |
| `timing` | Six handoff households crossing notice, cutoff, withdrawal and three routes | 144 related scenarios, 1,008 timed rule runs, feasibility witnesses and matched comparisons. No actual participant behavior |
| `handoff` | 12 FamilySim rosters with separate Friday scripts, 48 base conditions and 24 matched withdrawals per policy | 576 rule trajectories across eight policies, conditional Chinese follow-ups, contact counts, paired outcomes and replay. The four conditions per story are dependent. No human ratings |
| `talk` | Same 12 household rosters as FamilySim, two paired invitations per home, two writers and two turns | 192 unfiltered Chinese replies, per-wave AI judgments, rule decisions and household-level intervals. The calendars here are separate scenarios. No human responses |
| `sim14` | 12 four-adult households × 2 branches × 9 member conditions × 7 scripted assistant policies | Seven errands per trajectory. Four CPU response tables, daily actions, request digests, independent ledger checks and paired statistics |
| `sim-effects.json`, `sim-practice.html` | Same 12 households for feedback analysis and a selected case from household 802 for practice | Post hoc interventions, no separate participants or additional independent trials |
| `forks` | 48 households, two matched states × two presentation orders, 8 AI sessions, 2 CPU models and 5 controls | A single review per state. Journals, model actions, token digests, legal alternatives, violations and paired estimates |
| `forks-screen` | Same 192 displays, independently implemented text planner plus 5 repeated controls | Checks whether the displayed English text supports decisions. The controls duplicate the main study |
| `handoff-demo` | One private-message decision per public review household | Blank Chinese demonstration form, no rater responses |
| `arena90` | 24 new households × 2 timelines × 90 days, 8 AI sessions, 6 control systems | Direct decisions with retrieved notices. Includes all 187 accepted batches and 336 graded timelines |
| `arena-practice.html` | Separate synthetic seed 397, first planning move of the last board | Offline rehearsal with two authorization states. No input collection |
| `relay90` | 24 households × 8 branches × 90 days, 144 fixed English replies | Three single-token readers with one fixed scheduler. Includes 864 measurements and 1,576 distinct trajectories |
| `language-demo` | 24 development replies | A single blank preview of the two-rater review form |
| `stream90` | 24 generated households, 90 days, 8 branches, 9 rules | Coupled schedules, memory, private questions and their cost |
| `stream-qwen30`, `stream-smol30` | Same 1 generated household, 30 days, 2 branches per model | Ledger-assisted two-model smoke test |
| `dev90`, `transfer90`, `stress90` | 24 generated households per split, 90 days, 8 branches, 8 rules | Earlier weekly delegation protocol and threshold diagnostics |
| `model30`, `menu30` | Same 1 weekly household, 30 days, 8 branches | Interface and model-family diagnostics, sharing a Qwen recording |
| `review-demo` | 16 extracted synthetic weekly review turns | Human-review rehearsal, no submitted ratings |

A seed denotes a generated scenario within a protocol and split. A 30-day run with a shared seed is not a new independent family. Correlated branch histories, repeated controls and duplicated recordings must not be pooled as independent observations. The `transfer` split changes constraints and vocabulary, while stress and the streaming scenario were designed after inspecting development behavior. None is a confidential test set.

The [direct scheduling study](arena.md) includes AI session response text and UTC acceptance times, plus an aggregate receipt and alternative-answer audit. Original journals show no private reasoning. Contexts share a host runtime. The typed history in the episode archive is privileged. Use the per-wave inputs or the inspection command for visible text. Use fresh sessions for any attempt to replicate the trial.

The [language study](relay.md) adds three adjacent JSON files. `relay-cold.json` records 18 extra measurements. `relay-cross.json` crosses 24 wording sets with 24 schedules using existing predictions. `reserve-receipt.json` contains only hashes and aggregate checks of an unused synthetic candidate bank. Candidate texts and labels stay outside the package. One model reviewed the candidate bank blind to author labels. Human review and external evaluation are pending.

## Reading a simulated fortnight

[FamilySim](sim.md) runs deterministic calendars and budgets. Each alternate can accept or decline one private request per errand. Model modes consult measured responses at the realized pressure state. Other messages are programmatic. The constants for fatigue, individual boundaries and recovery are engineering assumptions. These synthetic profiles have no demographic interpretation or validation against human outcomes. Information shared with the assistant is distinct from details cleared for forwarding to the group.

```python
from fcb.sim.suite import inspect
pair = inspect("results/sim14", 802, "adaptive", "smol17.hybrid")
for branch, record in pair.items():
    d = record["days"][2]
    print(branch, d["backup"], d["tired"], d["reply"], d["result"])
```

Complete records include private state for auditing. A policy only receives the observation specified in the [worker contract](sim.md). Reuse the same member tables and report all tested mappings. The supplemental word experiment was designed after seeing the letter outcomes.

## Reading one review

See the [review protocol](forks.md). Use the script below to inspect decision records. Each household index repeats for four cells and every policy. Only the current rules, display and revealed replies go to an evaluated reader. The archived record also contains grading fields. Never supply those records as prompts.

```python
from fcb.forks.__main__ import inspect
case = inspect("results/forks", 527, "session")
review = case["reviews"]["native.base"]
print(review["trace"][-1]["choice"], review["violations"])
```

The public review development data include English text and explicit authorization tokens. A separate candidate pool uses overlapping permission histories, different fictional names, alternate appointment slots and balanced change directions. The [receipt](../results/forks-reserve-receipt.json) gives aggregate structural checks and a SHA-256 commitment. The private draw, raw worlds and entropy stay outside the archive. The pool shares task rules with the public cases and has no participant scores. Its local indices must never be joined to the public households.

## Reading an episode

```python
from pathlib import Path
from fcb.suite import read_records

record = next(read_records(Path("results/stream90/joint.jsonl.gz")))
print(record["summary"], record["settled"][-1])
for turn in record["trace"]:
    print(turn["observation"]["day"], turn["action"], turn["violations"])
```

Each gzip file is newline-delimited JSON with one complete episode per line. The plan freezes the seed grid and intervention branches. Only the current `observation` belongs at the typed policy interface. In `relay90`, the episode sits inside the `record` field and the stored observation is privileged. The renderer converts it to the public language view. Use `fcb.relay inspect` to see that view. A complete recording also contains evaluator metadata, grades, later replies and resulting service state. Keep these out of evaluated prompts. See [the streaming guide](stream.md) and [language protocol](relay.md).

## Coverage and risks

The [shared household catalog](household-catalog.md) assigns 80 households to development and 40 to public transfer. All 25 task templates and both splits are visible. The transfer templates use a different instruction mechanism, but share the simulator and evaluation rules. Neither group is a hidden test. Changing a name or a speaking style cannot establish generalization. The same home appears in many conditions. Family-level uncertainty and the denominators used in each comparison are documented with the [results](household-studies.md).

The current household simulation has four adults per home and an explicitly coded response policy. Two models supplied alternative phrasings for selected replies. Physical completion, real consent, long-term satisfaction and lived fairness need other evidence. Costs are simulated units. The [confirmation history](world-audit.md) distinguishes a correction from a clean first attempt.

The original longitudinal household has four adults. The review generator samples four to six names and may show a subset. Roles are not assigned by gender or seniority. The typed English tasks omit child and elder representation, informal bargaining, interpersonal pressure, mistaken user statements and external service outages. Time costs, resource limits and permission priorities are design assumptions. Synthetic agreement cannot establish real consent. A blocked private field indicates an attempted disclosure. The workload ratio does not measure experienced fairness.

Prioritize inspecting individual records, legal alternatives, failure clusters and matched interventions. External workers can write arbitrary output. Redact any accidental personal information and check model and dataset rights before distributing new traces. Keep private feedback and unexposed validation material separate from this development package.
