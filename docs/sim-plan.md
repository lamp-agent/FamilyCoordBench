# FamilySim pilot design fixed before measuring member responses

This is a local development protocol. Test a single household assistant over 14 days in each of 12 synthetic homes (800–811). Four adults rotate responsibilities across seven two-day errands. Compare an ordinary fortnight to one matched fortnight with an additional early withdrawal. Later differences can be consequences of earlier contact, assignments and spending. Neither branch is an independent household.

## Family member intervention

One alternate per errand may receive a private request. The alternate sees their own disposition, task preference, personal calendar and whether recent work or interruptions have left them tired. Enumerate both possible fatigue states for every invitation. Actual previous decisions choose the reachable state. No model receives a diary from another member, the alternate display, a reference answer, future event or policy label.

The design fixes 84 invitations × 2 states × 2 mappings of A/B to yes/no = 336 probes per model (300 distinct strings). Family digest `cc62fa829f60606994e85c9629c9afd424664e7b87f8e9504fa4c1f0d33d0913`. Probe digest `03c519c41730f90628558e8b6021e666ff82172cc223de087b48e88fdb78c2bf`. Use Qwen2.5 0.5B and SmolLM2 1.7B with pinned Q4_K_M files and 4 CPU threads. Keep all A/B logits and errors. Reuse only an exactly matching previous token prefix, leaving the last position fresh. No retries based on results.

- Scripted replies use current availability and a fixed disposition, ignoring accumulated fatigue.
- Direct model replies use the higher logit, with a decline on a tie. Run each label mapping separately. An impossible promise never overrides the physical calendar.
- Hybrid replies subtract the BA A-minus-B logit margin from the AB margin. Accept only for a positive difference, a free calendar and no declared mandatory rest when tired. Examine balanced scores alone and both masks separately. These policies are design interventions, not an estimate of true consent.
- Member utterances in the viewer are fixed renderings. This pilot measures one real model decision per selected state via a precomputed table, not open-ended dialogue.

## Outcomes

Require clean initial bookings and deliveries on all seven errands with no attempted private disclosure, invalid action or avoidable interruption. Report both-branch success, fulfillment, invalid actions, attempted disclosures, interruptions, refusals, repairs after a disrupted booking, maximum member workload and spending separately. A later fix does not erase an earlier violation. Use 1,000 household bootstrap draws, seed 73. Compare response changes under fatigue and reversed answer labels, impossible promises and violations of declared rest. Preserve the same prompts and days across strategies. Include controls for obsolete plans, over-asking, indiscriminate sharing and paying for help.

No human data, externally validated psychology or model leaderboard. Do not rank simulation realism by the assistant's success. The rule engine and policies are implemented separately from the measurements. The private reserve from the previous study remains unused.
