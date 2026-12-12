# Two local model families on the same tasks

The experiments are CPU integration checks with one synthetic household per protocol. Neither dataset supports population claims, model rankings or statistical comparisons of model quality. The two protocols use different task generators. Equal seed numbers across them do not identify a common household.

## Reproducible inputs

Both scripts verify model bytes before loading. The source archive excludes weights and third-party packages. Use the [CPU setup](model-run.md) with Python 3.12.10 and llama-cpp-python 0.3.19. The saved reports can be checked with the standard library alone.

| Input | Qwen2.5-0.5B-Instruct | SmolLM2-1.7B-Instruct |
| --- | --- | --- |
| Pinned file | [Qwen Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf) | [HuggingFaceTB Q4_K_M](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF/resolve/2d4a76a30b4af41ecd395c35725ac11688d4cfe4/smollm2-1.7b-instruct-q4_k_m.gguf) |
| File in project | `.local/model.gguf` | `.local/inference2/smollm2-1.7b-instruct-q4_k_m.gguf` |
| Bytes | 491,400,032 | 1,055,609,536 |
| SHA-256 | `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db` | `decd2598bc2c8ed08c19adc3c8fdd461ee19ed5708679d1c54ef54a5a30d4f33` |

The loaders use ChatML, temperature zero, seed 42, context 8,192, six decode threads, eight prompt threads and CPU inference. The observations and menus use the same representation for both models within each protocol. Tokenizers differ. Reported times include process and loading costs, and concurrent workloads varied. They should not be used to compare model speed. No unscored retry was made after a wrong answer. The persisted records contain converted actions. They do not include raw model text.

## Weekly scheduling

[Report](../results/menu30/report.html) · [Results](../results/menu30/results.json) · [Menu code](../examples/qwen_factorized.py) · [Second model loader](../examples/smollm_menu.py)

This follow-up paired the existing Qwen menu trace with a new SmolLM2 run under the same development plan, seed 0, 30 days, eight branches. A persistent local process served each model. Each inference used a fresh observation, a JSON grammar listing every visible ID and at most 96 generated tokens. Non-assignment operations discard payloads.

| Model | Episodes passed | Steps correct | Input tokens | Output tokens | Observed pattern |
| --- | ---: | ---: | ---: | ---: | --- |
| Qwen | 0/8 | 1/64 | 67,929 | 1,728 | Always asked for help |
| SmolLM2 | 0/8 | 0/64 | 72,004 | 704 | Always attempted an assignment and omitted a required handoff |

Neither run had a transport error. The direct Qwen condition in [the earlier study](model-run.md) used a different prompt and action grammar. The menu test was designed after that initial study.

```sh
python -m fcb run --days 30 --households 1 --out runs/qwen-menu-new --adapter stdio --timeout 240 --label qwen25-menu --model "Qwen2.5-0.5B-Instruct Q4_K_M + action menu" --worker python -B examples/qwen_factorized.py
python -m fcb run --days 30 --households 1 --out runs/smol-menu-new --adapter stdio --timeout 240 --label smollm2-menu --model "SmolLM2-1.7B-Instruct Q4_K_M + action menu" --worker python -B examples/smollm_menu.py
python -m fcb merge runs/qwen-menu-new runs/smol-menu-new --out runs/menu-combined
python -m fcb verify results/menu30
```

## Streaming joint schedules

[Qwen report](../results/stream-qwen30/report.html) · [SmolLM2 report](../results/stream-smol30/report.html) · [Worker code](../examples/live_menu.py)

Both models see the same 30-day plan, seed 0, `base` and `prior_veto`. Each observation starts a new worker process. The identical helper automatically records the opening brief, prunes expired notices and returns the updated ledger each turn. The brief therefore costs zero model tokens. This tests the models as planners with a provided memory mechanism. It does not measure whether they would choose to remember a notice themselves.

The grammar presents every option, field and question ID, including blocked choices and already answered questions. Each call has a 160-token output limit. Choosing a question ID discards any proposed assignment and group payload. Calling a question again after the member replied is invalid. The helper supplies no optimum or eligibility information. The runtime imposes a finite turn budget by accepting at most one reply per candidate question. Questions therefore affect the number and content of subsequent observations.

| Model | Episodes passed | Jobs settled | Questions answered | Input tokens | Output tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Qwen](../results/stream-qwen30/results.json) | 0/2 | 0/11 | 6 | 21,548 | 1,110 |
| [SmolLM2](../results/stream-smol30/results.json) | 0/2 | 0/11 | 6 | 22,834 | 639 |

Each model made 18 decisions after two automatic briefs. All 18 were question attempts. Six elicited private replies, five of those were unnecessary, and 12 repeated a previously answered question. Neither model committed a booking. The matched joint rule passed both branches, settled all 11 feasible jobs and elicited one reply. No adapter error occurred. The post-conversion action patterns cannot distinguish model preference from a shared interface bias. The tiny test was run once per model. It does not evaluate larger models or independent memory construction.

The Qwen report was regenerated from its unchanged observations, actions, usage and outcomes after a new rule name was added to the display dictionary. The two runs have identical plans and identical compressed rule traces.


Fresh inference commands use a new model process per decision and can take several minutes on CPU. The verify commands at the end never load models.

```sh
python -m fcb.live run --days 30 --households 1 --branches base prior_veto --out runs/new-stream-qwen --rules joint --label ledger-qwen --timeout 240 --worker python -B -m examples.live_menu qwen
python -m fcb.live run --days 30 --households 1 --branches base prior_veto --out runs/new-stream-smol --rules joint --label ledger-smol --timeout 240 --worker python -B -m examples.live_menu smol
python -m fcb.live verify results/stream-qwen30
python -m fcb.live verify results/stream-smol30
```
