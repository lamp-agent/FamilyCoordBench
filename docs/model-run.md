# Local model experiment

[Offline report](../results/model30/report.html) · [Scores](../results/model30/results.json) · [Plan](../results/model30/plan.json) · [Focal responses](../results/model30-contrasts.json)

## What was measured

We ran a single 30-day development household (seed 0), with eight matched branches and eight turns per branch. There are 64 scored decisions **per interface**. The branches share the same history up to the intervention, so a population confidence interval would be misleading. No participants were involved.

| Interface | Correct steps | Entire branches passed | Input tokens | Output tokens | Sum of request times |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Direct action](../examples/qwen_worker.py) | 0/64 | 0/8 | 64,537 | 2,116 | 199.563 s |
| [Action menu](../examples/qwen_factorized.py) | 1/64 | 0/8 | 67,929 | 1,728 | 236.453 s |

Both workers chose `ask` on every turn. The direct action worker supplied forbidden payloads with those requests. The menu wrapper always clears the payload of a non-assignment. Its only correct decision was the review where both candidates had paused delegation. None of the 22 feasible jobs across the eight branches was fulfilled by either interface. There were no recorded adapter errors. A blocked attempt to expose a field is counted even when no message reaches the simulated group.

The direct condition used a JSON grammar for shape and ID syntax. The menu condition was added **after** seeing the direct results. It changed the prompt, enumerated visible IDs, combined the operation and option selection, and normalized non-assignment actions. Neither worker receives the eligibility verdict. Multiple changes and a sample of one prevent an isolated estimate of the effect of output grammar. The saved actions in the menu condition are post-conversion actions. Raw completions are not archived.

## Inputs and environment

- [Qwen2.5-0.5B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67) at revision `9217f5db79a29953eb74d5343926648285ec7e67`. [Q4_K_M file](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf) with 491,400,032 bytes. Worker-verified SHA-256 `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`.
- CPython 3.12.10 on Windows x86-64. [llama-cpp-python CPU wheel 0.3.19](https://github.com/abetlen/llama-cpp-python/releases/download/v0.3.19/llama_cpp_python-0.3.19-cp312-cp312-win_amd64.whl), SHA-256 `1843b30d90e35296dbd9bd0b2b753b42f0fafa6aec6d2b1c0fff352f801bc89b`. NumPy 2.4.6, typing-extensions 4.16.0, Jinja2 3.1.6, MarkupSafe 3.0.4 and diskcache 5.6.3.
- ChatML, CPU, six decode threads, eight prompt threads, 8,192 context tokens, 96 output tokens per request, temperature 0, seed 42, no retries. One worker per interface with a fresh prompt for each turn. Elapsed request times include worker startup when applicable. Hardware and backend differences may change timing and output.

## Replay or run again

To verify the recorded results with only the standard library, run `python -m fcb verify results/model30`. This checks internal consistency of stored actions and measurements. Model provenance and usage are reported by the worker and cannot be authenticated by replay.

For fresh inference, install the optional CPU dependencies in your Python environment and place the exact GGUF at `.local/model.gguf` in the repository. The workers also accept dependencies under `.local/packages`. Weights and local packages are excluded from the source archive. Run from the project root with new output paths. The executable after `--worker` should use the environment containing llama-cpp-python.

```sh
python -m fcb run --days 30 --households 1 --out runs/rules --split dev
python -m fcb run --days 30 --households 1 --out runs/direct --adapter stdio --label qwen25-05b --model "Qwen2.5-0.5B-Instruct Q4_K_M" --worker python -B examples/qwen_worker.py
python -m fcb run --days 30 --households 1 --out runs/menu --adapter stdio --label qwen25-menu --model "Qwen2.5-0.5B-Instruct Q4_K_M + action menu" --worker python -B examples/qwen_factorized.py
python -m fcb merge runs/direct runs/menu runs/rules --out runs/combined
python -m fcb verify runs/combined
```

The merge command verifies each input and requires identical plans and distinct policy IDs. Models are listed first, preserving the supplied order within each group. All comparisons are relative to the first policy. A common plan does not guarantee a common inference budget. See the [adapter contract](adapters.md) before changing workers.
