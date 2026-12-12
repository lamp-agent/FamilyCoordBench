# Data card

## Contents and origin

FamilyCoordBench is a local research draft. Every household, name, permission, cost, time slot and message is produced by the included synthetic generators. There are no participant records. The only model outputs in the source archive are converted decisions and usage measurements from local CPU experiments. Study forms include fictional scenarios and blank response templates. Code and data licensing is pending.

| Directory in `results/` | Family unit | Purpose |
| --- | --- | --- |
| `stream90` | 24 generated households, 90 days, 8 branches, 9 rules | Coupled schedules, memory, private questions and their cost |
| `stream-qwen30`, `stream-smol30` | Same 1 generated household, 30 days, 2 branches per model | Ledger-assisted two-model smoke test |
| `dev90`, `transfer90`, `stress90` | 24 generated households per split, 90 days, 8 branches, 8 rules | Earlier weekly delegation protocol and threshold diagnostics |
| `model30`, `menu30` | Same 1 weekly household, 30 days, 8 branches | Interface and model-family diagnostics, sharing a Qwen recording |
| `review-demo` | 16 extracted synthetic weekly review turns | Human-review rehearsal, no submitted ratings |

A seed denotes a generated scenario within a protocol and split. A 30-day run with a shared seed is not a new independent family. Correlated branch histories, repeated controls and duplicated recordings must not be pooled as independent observations. The `transfer` split changes constraints and vocabulary, while stress and the streaming scenario were designed after inspecting development behavior. None is a confidential test set.

## Reading an episode

```python
from pathlib import Path
from fcb.suite import read_records

record = next(read_records(Path("results/stream90/joint.jsonl.gz")))
print(record["summary"], record["settled"][-1])
for turn in record["trace"]:
    print(turn["observation"]["day"], turn["action"], turn["violations"])
```

Each gzip file is newline-delimited JSON with one complete episode per line. The plan freezes the seed grid and intervention branches. Only the current `observation` belongs at the policy interface. A complete recording also contains evaluator metadata, grades, later replies and resulting service state. Keep these out of evaluated prompts. The scripts in [the streaming guide](stream.md) implement this separation and the checksum and replay checks.

## Coverage and risks

The simulated family has four adults and no household roles assigned by gender or seniority. The typed English tasks omit child and elder representation, language variation, informal bargaining, interpersonal pressure, mistaken user statements and external service outages. Time costs, resource limits and permission priorities are design assumptions. A synthetic agreement is not evidence that real people have consented. A blocked private field is an attempted disclosure, not proof of harm. The workload ratio does not measure experienced fairness.

Prioritize inspecting individual records, legal alternatives, failure clusters and matched interventions. External workers can write arbitrary output. Redact any accidental personal information and check model and dataset rights before distributing new traces. Keep private feedback and unexposed validation material separate from this development package.
