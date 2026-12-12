# Data card

## Contents and origin

FamilyCoordBench is a local research draft. Every household, name, permission, cost, time slot and message is synthetic. The archive contains generated schedules, a fixed English response bank, local model decisions, two candidate logits per language trial, usage measurements and aggregate diagnostics. There are no participant records. Study forms include fictional scenarios. Code and data licensing is pending.

| Directory in `results/` | Family unit | Purpose |
| --- | --- | --- |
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

The simulated family has four adults and no household roles assigned by gender or seniority. The typed English tasks omit child and elder representation, language variation, informal bargaining, interpersonal pressure, mistaken user statements and external service outages. Time costs, resource limits and permission priorities are design assumptions. A synthetic agreement is not evidence that real people have consented. A blocked private field is an attempted disclosure, not proof of harm. The workload ratio does not measure experienced fairness.

Prioritize inspecting individual records, legal alternatives, failure clusters and matched interventions. External workers can write arbitrary output. Redact any accidental personal information and check model and dataset rights before distributing new traces. Keep private feedback and unexposed validation material separate from this development package.
