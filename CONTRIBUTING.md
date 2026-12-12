# Contributing

The current research question concerns changes in household delegation over time. New scenarios should make a decision harder for a meaningful reason. A new name or a different menu item is a seed variation.

1. Start with one task, a named decision maker, a permissible action set and a failure that would matter to a household.
2. Write a matched control that changes only one fact. Add a placebo in which the correct decision set stays constant.
3. Check at least one alternative valid solution, any no-solution case, and an incorrect policy that appears successful under a weaker metric.
4. Keep hidden evaluator state out of policy observations. Use only synthetic, redistributable examples. Remove private records and machine-specific paths from traces.
5. Add regression tests and run the following commands from the repository root.

```sh
python -m unittest -v
python run.py --extended --out runs/check
python make_demo.py
```

Model reports should describe the model snapshot, agent code, tools, sampling parameters, budgets, retries, seed groups, validation split and known limitations. Do not mix scripted policy diagnostics with model results.

This local draft is awaiting a licensing decision before public release.
