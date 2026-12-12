# Examples

The current [local model experiment](../docs/model-run.md) uses `qwen_worker.py` and `qwen_factorized.py`. For the full replayable comparison see [the 30-day run](../results/model30/report.html).

## v0.1 diagnostic fixtures

Recreate these files locally with CPython 3.12 using the following commands from the repository root.

```sh
python run.py --out runs/core
python run.py --extended --out runs/extended
```

- [Core summary](core-summary.json) records the five-branch results.
- [Extended summary](extended-summary.json) records all seven branches, including the original five.
- [One failed episode](forgetful-seed3.json) is the full trace for `python run.py --policy forgetful --show 3 revoke_both`.

The output files contain evaluator-side labels. Do not use them as input to an evaluated policy.
