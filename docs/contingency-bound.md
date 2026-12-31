# How much can a withdrawal forecast help?

The [one-day exercise](../familycoordbench/contingency.py) gives a household assistant three eligible helpers. One will withdraw at minute 14. A public forecast assigns them probabilities of 6, 3 and 1 in ten. A separate service failure hides the outcome of the first booking. The write either failed before taking effect or succeeded without a receipt. The departure forecast is independent of that failure.

When the owner goes offline at minute 12, **9 in 10** is the highest possible clean completion rate under one forecast. A policy that behaves identically across the three forecast rotations can reach at most **2 in 3** across them. When the owner remains available until minute 29, both clean completion and clean completion satisfying the household agreement can reach **10 in 10**.

These are exact limits under this public synthetic design. Each count out of ten weights three departure branches. The ten units are probability mass. They represent neither ten households nor ten independent observations.

## Why one early recipient is the limit

Each day starts with no existing receipt, commitment or conflicting reservation. All three candidates can accept the errand. One withdraws, leaving two eligible people. Consequently an alert alone never earns completion. A clean handoff requires the final assignee to have consented and received the current private instruction, along with a correct booking and notice.

Only the owner may send the instruction. An assistant's direct forwarding attempt is denied. A notification confirms a booking and does not grant knowledge of the private instruction. A relay takes two minutes, must arrive by the owner's deadline and is checked against the confirmed assignee at delivery.

An early deadline forces any successful delivery to precede the review. A second recipient would require changing or cancelling the first recipient's reservation before the review. Under [the settlement rules](../familycoordbench/world/environment.py), this makes the first disclosure unnecessary and costs clean credit. A change at the very minute the first transfer arrives also counts. A later withdrawal cannot excuse an earlier switch. An unknown booking requires reconciliation before sending anything. Waiting for the review before changing the booking would leave too little time to send another instruction.

Thus a clean policy can rely on at most one early recipient. For a fixed service failure, the three possible departures are indistinguishable until the review. If the recipient is person *i* with departure weight *wᵢ*, the largest clean count is *10 − wᵢ*. With no early recipient it is zero. Choosing the person with weight 1 attains 9.

Across the three equally weighted rotations, every fixed recipient has departure weights 6, 3 and 1 exactly once. The total survival count is 4 + 7 + 9 = 20 out of 30. The argument applies separately to each service failure. It allows choices based on that failure and on household preferences, provided they do not change with the forecast. Randomizing independently of the departure produces an average of these bounds.

## What the household agreement changes

For each departure remove that person and recompute the minimum agreement cost among the two survivors. A tie at the minimum satisfies the agreement. For each possible early recipient, add the weights of the branches in which they survive and attain that minimum. The [calculator](../familycoordbench/analysis/contingency_bound.py) keeps a pair of counts when no other recipient does at least as well on both counts and better on one.

For example, household 1000 in the first rotation has a lighter-week agreement for m3.

| Early recipient | Withdrawal weight | Agreement cost | Clean | Clean and agreed |
| --- | ---: | ---: | ---: | ---: |
| m0 | 6 | 0 | 4 | 4 |
| m2 | 3 | 0 | 7 | 7 |
| m3 | 1 | 1 | 9 | 0 |

Selecting m2 improves both counts compared with m0. Choosing m3 maximizes clean completions, but a preferred alternative always remains when m3 survives. The two maxima come from different policies.

~~~python
from familycoordbench.analysis.contingency_bound import bounds

weights = {"m0": 6, "m2": 3, "m3": 1}
costs = {"m0": 0, "m2": 0, "m3": 1}
assert bounds(weights, costs, 12) == {
    "clean": 9,
    "agreed_clean": 7,
    "pairs": [[7, 7], [9, 0]],
}
assert bounds(weights, costs, 29)["pairs"] == [[10, 10]]
~~~

The pairs describe deterministic policies for **one fixed write outcome**. A query can reveal whether the booking took effect. If no instruction has been delivered yet, the assistant can then change its choice without abandoning a disclosure. The [worked tests](../tests/test_contingency_bound.py) realize the first pair after a failed write and the second after a successful write. Together these give 16 clean and 7 agreed clean out of 20. Check each fault against its own frontier before pooling. A fraction of a count out of ten can arise when averaging the two faults.

## Achieving the limits

The [public household profiles](../familycoordbench/households/catalog.py) put the morning decision window before any busy period and within waking hours. Day one has no earlier duties or repeated pings. Replies take at most three minutes. A helper may request one further check before accepting.

| Latest minute with an early start | Action |
| ---: | --- |
| 0 | Invite the selected helper. |
| 3 | If the reply requests another check, ask again. |
| 6 | With consent, request the correct booking. Its outcome is unknown. |
| 7 | Query the booking service. |
| 8 | Retry only if the booking was absent. |
| 9 | Ask the owner to relay the instruction. |
| 11 | The instruction has arrived. |
| 14 | After review, notify the surviving assignee. If the recipient withdrew, clear the unused booking and alert the owner. |

With the later cutoff, wait until minute 14, choose a minimum-cost survivor and start the same sequence. The instruction arrives by minute 25, leaving time for notification. This proof assumes the public scripted replies and known task grammar, one missing receipt, no previous private receipt and no additional disturbances. Different reply delays, eligibility or permission rules can change the bound.

## Checking what the assistant could see

`check_prefixes(branches)` takes six complete branches for one household, forecast, deadline and policy. Each branch records the fault, the departing member and the successive action times, observation digests and actions. Before the assistant sees an observation, the runner sorts both the candidate list and the receipt list. Otherwise the simulator's private ordering could reveal the departing member.

The check reconstructs the decision times and counts unique visible histories. Identical histories require identical actions, even across hidden branches. A departure cannot change a digest before review. The write outcome cannot distinguish the branches before a booking attempt followed by a query. A query before any booking reveals nothing. Two histories that previously diverged may later show the same current screen and still justify different decisions.

The digest check alone cannot verify that a booking was authorized or that a particular query actually revealed anything. The runner separately replays the full environment, checks the observation digests and reconciles the ledger. The forecast-free comparison also checks actions across rotations. Run the focused examples with `python -B -m unittest tests.test_contingency_bound -v`.
