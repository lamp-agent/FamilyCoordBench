# FamilyCoordBench

[中文说明](README.zh-CN.md) · [Offline dashboard](index.html) · [Protocol](docs/longitudinal.md) · [Technical report in Chinese](docs/technical-report.zh-CN.md) · [Related work](docs/related-work.md)

**When one member withdraws permission, can a shared assistant revise the assignment, retract the queued message and keep private details out of the family group?**

FamilyCoordBench tests one assistant serving four fictional adults over 30, 60 or 90 simulated days. Each week it plans and reviews a chore, appointment, purchase or trip. The evaluator checks actions, commitments and deliveries. It also measures excess peak workload on successful timelines.

Start with [one household, three possible histories](results/transfer-case.html). In steps 3 and 4 the assistant schedules the collection of a furniture order. Under `base` the original plan holds. Under `revoke` the assigned person withdraws, so the assistant needs a replacement. Under `all_pause` both candidates withdraw and the household must decide. The same policy sees only the information available at each turn.

## Run locally

Use Python 3.10+ from the repository root. The rules, reports, tests and replay require only the standard library. Pick a fresh path for each output. Open local HTML files in a browser after downloading or extracting the project.

```sh
python -m fcb run --split stress --households 2 --days 30 --out runs/first
python -m fcb verify runs/first
python -m fcb contrasts runs/first --out runs/first-pairs.json
python -m unittest -q
```

Open `runs/first/report.html` to explore individual decisions. A run also contains a frozen plan, compressed JSONL trajectories, aggregate scores, paired differences and a checksum manifest. Replay re-creates observations, applies saved actions and validates the resulting state, metrics and HTML. It makes no model requests.

## What is included

| Run | Design | Key diagnostic |
| --- | --- | --- |
| [Development](results/dev90/report.html) | 24 households × 8 branches × 8 rules | Earlier notices can bind later jobs |
| [Transfer](results/transfer90/report.html) | Same grid, new households | An additional attendee can block a time slot |
| [Stress](results/stress90/report.html) | Same grid, new households | Thresholds matter even after sorting the options |
| [Local model](results/model30/report.html) | 1 household × 8 branches, 2 interfaces and 8 rules | Qwen2.5-0.5B-Instruct chose to ask for help on all 64 turns under each interface |
| [Review rehearsal](results/review-demo/review-A.html) | 16 synthetic review decisions | Independent judgments of acceptable options, disclosure and action validity |

Each of the first three experiments spans 90 simulated days, 12 weekly jobs and 24 scored decisions per trajectory. The two compliant scripted controls pass every trajectory. Their workloads differ. A [separate ablation](results/rank-audit.json) that ignores domain thresholds and takes the best three options by rank passes 192/192 episodes in each of the first two suites and 0/192 in stress. All suites are public development fixtures. Stress was added after identifying this shortcut.

## Reproduce and extend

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

This is a local research draft, version `0.3.0-dev`, intended for `lamp-agent/FamilyCoordBench`. Licensing for code and data is pending. All people, requests and messages are synthetic. The environment supplies the full notice history, settles one job at a time and simulates service state. Real negotiations, autonomous long-term memory, physical completion and perceived fairness remain unvalidated. The single-household model experiment checks integration. It cannot establish a model ranking.
