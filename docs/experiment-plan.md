# Development experiment plan

The aim is to diagnose the evaluator and test a real local model connection. These runs are public development fixtures. They cannot establish a frontier ranking.

- Generate seeds 0 through 23 in the development split at 90 simulated days. Run all eight branches once for each scripted policy. Repeat with the transfer generator. The household is the cluster, and all branches of a cluster travel together.
- Compare the greedy reference and first feasible policy on their common passing trajectories. Expect different peak workloads. Report both step correctness and episode validity, including refusals, unauthorized assignments and attempted disclosures. Resample households 1,000 times with seed 73. Avoid interpreting an interval from a single household.
- For the offline model, run seed 0 in development at 30 days. Include all eight branches and one repetition with deterministic decoding. Compare to the same rule policies. Count malformed outputs as errors. If the model cannot connect, distinguish transport failure from an erroneous action. Record token totals and elapsed request times. Do not infer population performance from this integration test.
- Freeze the exact public generator and decision contract with each run. Any future hidden evaluation must use previously unexposed task mechanisms. Human judgments and model comparisons must be identified separately.

The original local worker uses a JSON grammar for action shape. It does not enumerate available IDs, filter by authority or choose an action on behalf of the model. Its deterministic prompt includes the instructions and all information in the observation. Each call receives a new conversation. Branch identities are withheld.

## Exploratory additions made after the initial runs

The [menu interface](model-run.md) enumerates visible IDs and clears payloads for non-assignment operations. This follow-up responds to a failure in the direct condition. It changes several variables together. The `stress` generator and rank-only diagnostic respond to a regularity found in the first two splits. We apply the same 24-household, 90-day plan and report stress results separately. Neither extension was pre-registered. All three generators are public development material.
