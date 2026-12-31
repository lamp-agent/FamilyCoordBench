# Contributing

The current research question concerns changes in household delegation over time. New scenarios should make a decision harder for a meaningful reason. A new name or a different menu item is a seed variation.

Start with [an assistant submission](docs/submissions.md) for the shared household, or [three competing requests](docs/joint.md) for the contact budget task. A benchmark contribution should include an example that succeeds, a failure with an observable consequence and a test that distinguishes them.

1. Start with one task, a named decision maker, a permissible action set and a failure that would matter to a household.
2. Write a matched control that changes only one fact. Add a placebo in which the correct decision set stays constant.
3. Check at least one alternative valid solution, any no-solution case, and an incorrect policy that appears successful under a weaker metric.
4. Keep hidden evaluator state out of policy observations. Use only synthetic, redistributable examples. Remove private records and machine-specific paths from traces.
5. Add regression tests and run the following commands from the repository root.

```sh
python -m unittest -v
python -B verify_local.py --scope world
python -B verify_local.py --scope joint
python -B verify_local.py --scope cohort
python -B verify_local.py
python -m fcb.live run --days 30 --households 2 --out runs/check-stream
python -m fcb.live.compare runs/check-stream --out runs/check-stream-pairs.json
python -m fcb run --split transfer --out runs/check-transfer
python -m fcb verify runs/check-transfer
python -m fcb contrasts runs/check-transfer --out runs/check-contrasts.json
python run.py --extended --out runs/check
python make_demo.py
```

Use fresh paths for each run. New world mechanics need matched-branch tests, an independent negative control and a check for shortcuts. Preserve existing observations for released protocol versions. If the meaning of an action or a frozen scenario changes, bump the protocol version and retain a replay path for older data.

The streaming package `fcb.live` and the weekly package `fcb` have separate protocol identifiers and CLIs. Read the [streaming contract](docs/stream.md) before adding a policy. Keep policy code independent from the hidden timeline, solver, future answers and simulator state. Report whether memory updates are written by the model or supplied by a wrapper. Test both sides of the delayed-grant intervention. Ensure a valid alternative cannot be rejected merely for using different IDs.

For a new reported experiment, include the policy and prompt source, immutable input plan, all failed decisions and a command to reconstruct aggregates. Keep weights, environment files, personal data and any held-out materials outside tracked paths. The [data card](docs/data-card.md) describes the public fixtures.

Model reports should describe the model snapshot, agent code, tools, sampling parameters, budgets, retries, seed groups, validation split and known limitations. Distinguish scripted policy diagnostics from model results.

For one-fact reviews, read [the design](docs/forks.md) and [worker protocol](docs/forks-worker.md). Use a fresh worker label. The labels `session` and `screen_planner` require the archived session receipt or exact agreement with the included text policy, respectively. Verify all four cells of every household and report attempted questions, answered questions and valid questions separately. Keep the full handoff rule fixed. Report a changed scoring contract as a separate analysis.

For FamilySim, read [the worker and simulation contract](docs/sim.md). Keep household state private, expose only current events and choices, and preserve the first accepted decision. Test the same household in both branches. Register member-model prompt changes separately and check order dependence, impossible promises and the difference between a model's choice and an imposed rule. Recompute the ledger with `python -B verify_local.py --scope sim`.

For Chinese invitations, run `python -B verify_local.py --scope talk`. Keep the private facts separate from visible dialogue. If the prompts or recordings change, collect new judgments before comparing scores.

Please contribute only material you have the right to share under the [project licenses](LICENSING.md). Software uses MIT. Documentation and synthetic benchmark data use CC BY 4.0. Keep model weights, study returns and personal identifiers out of commits.
