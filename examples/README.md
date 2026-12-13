# Examples

For two-turn Chinese invitations, [talk_reader.py](talk_reader.py) reads one JSON object per visible history and returns B, N or U. See the [FamilyTalk protocol](../docs/talk.md) for evaluation and replay commands.

For the live protocol, `python -m examples.live_agent` reads one streamed observation, applies a rule and prints the decision and updated memory. See the [streaming contract](../docs/stream.md) for the complete evaluation command. `live_menu.py` provides the two local models with the same automatic notice ledger.

The [two-family experiment](../docs/stream-models.md) uses `smollm_menu.py` and `qwen_factorized.py`. The [original study](../docs/model-run.md) compares that Qwen interface with `qwen_worker.py`. These weights are optional for fresh inference and excluded from the archive. All saved recordings replay without model packages.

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
