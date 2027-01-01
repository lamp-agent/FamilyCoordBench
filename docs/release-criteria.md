# Research release criteria

FamilyCoordBench evaluates one assistant sharing responsibilities across people with independent preferences, consent and private information. The sequence below is a development plan. A milestone can ship without a stable research release.

| Version | Testable question | Evidence needed |
| --- | --- | --- |
| 0.11 | Can the assistant act before a contact window closes? | Matched timing pairs, verified feasible paths, timely escalation on impossible cases |
| 0.12 | Do people respond to the assistant's choices? | Independent calendars, commitments, delayed replies, controlled language and alternative voices |
| 0.13 | Does each person know only what reached them? | Private views, bounded consent, separate grants and revocations, stale-event tests |
| 0.14 | Do service changes persist across tools? | Joint registration, messages, reservations, resources, charges and receipts |
| 0.15 | Does an earlier decision change a later one? | Day, week, month and quarter replays with paired history controls |
| 0.16 | Who absorbs the extra work? | Per-person load, household agreements and response sensitivity checks |
| 0.17 | Does acting early help? | Opportunities with and without intervention, false alarms and lead time |
| 0.18 | Can failures be repaired? | Fault injection before and after writes, final state and costs of recovery |
| 0.19 | Is scoring auditable? | Independent state checks, household-level uncertainty, process and outcome metrics |
| 0.20 | Can a new assistant connect? | Installable package, isolated worker example, interface tests and offline replay |
| 0.21 | Do real model decisions agree with rule pilots? | Frozen inputs, matched model budgets, records of invalid outputs and costs |
| 0.22 | Do humans agree on acceptable actions? | Consented independent ratings, disagreement review and simulator calibration |
| 0.23 | Do findings transfer? | Unseen households and mechanisms, option order, paraphrases and independent holdout |
| 0.24 | Can others reproduce the findings? | Research report, reproducibility bundle, external rerun and discrepancies |
| 1.0 | Is the research release warranted? | All required checks below, with evidence linked to an exact protocol and revision |

## Required before 1.0

Use the [evidence guide](evidence.md) to locate the current artifacts, reproduce each check and identify what still needs independent review.

The [second-contact study](second-contact.md) tests adaptation and timing while holding the first person fixed. The [one-minute study](contact-boundary.md) crosses replies with durations and measures how well rules that ignore one factor can do. [Fees and timing](contact-fees.md) tests when moving one appointment removes the effect of a surcharge. The [confirmation plan](confirmation.md) defines how independent judgments enter a comparison with the models. The [model report](model-results.md) covers controlled choices and paired household replays. The [CPU comparison](cpu-results.md) pairs two sets of scores and household outcomes. Its [procedure](cpu-repeat.md) covers both replay and fresh inference. Independent reviewers, a separate administrator for fresh tasks and an external reproduction team each supply different evidence. Their [records](replication-record.md) should distinguish public replay from new inference.

1. Reproduce the public experiment from a clean checkout on multiple operating systems. Replay must check decisions, side effects and scores. Include failures and the cost of each policy.
2. Establish meaningful differences on fresh scenarios. Check simple text shortcuts, ordering effects and simulator-dependent reversals. Report uncertainty at household level. Exclude ambiguous or unverified cases from comparative claims.
3. Separate impossible service, recoverable failures, attempted violations and actual disclosures. Show that decision makers cannot observe future interventions or concealed intent.
4. Obtain independent human review of scenario plausibility, response interpretation and acceptable actions. Compare against program judgments and document adjudication and remaining uncertainty. Keep personal material out of the public archive.
5. Use an independently administered holdout with documented overlap checks and an external team's reproduction of the study. Record exact versions, methods and differences.
6. Publish research documentation, reproducible baselines and a submission procedure. Limit conclusions to validated settings. Preserve the code and synthetic content licenses.

A generated questionnaire is preparation for review. A second run by the same team checks repeatability. Neither supplies external evidence. A public transfer set supports stress testing even when all labels are inspectable. It cannot replace a separately administered holdout.
