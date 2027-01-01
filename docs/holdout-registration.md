# One-day holdout comparison · blank preregistration form

[中文](holdout-registration.zh-CN.md) · [New tasks](holdout.md) · [One-day trials](holdout-world.md) · [Candidate withdrawals](holdout-positions.md)

Copy this form to restricted storage outside the repository. Keep a dated copy after each stage. Record amendments separately. Omit names, contact details, tasks and answers.

## 1. Fix the comparison before either team sees the private tasks

| Decision | Fill in |
| --- | --- |
| Round and oversight | Round code ___ · administrator role and independence ___ · date, time and zone ___ |
| Question and scope | Claim to test ___ · language ___ · source revision (40 characters) ___ |
| Candidate withdrawals | Plan option (`first` or `all`) ___ · reason for choosing it ___ · episodes and required services per household ___ |
| Sample | Household and mechanism selection ___ · exclusions and replacements before freezing ___ |
| Size | Target households N ___ · precision or feasibility rationale ___ · action if short ___ |
| Candidate A | System and adapter revision ___ · configuration digest ___ |
| Comparator B | System and adapter revision ___ · configuration digest ___ · reason for choice ___ |
| Budget per system | Hardware ___ · permitted tools ___ · seconds per response ___ · inference and cost limits ___ |
| Single primary comparison | Outcome and denominator ___ · direction ___ · decision rule or estimation only ___ |
| Operations | Run order ___ · access and session isolation ___ · interruption policy ___ |

Include model files, prompts, decoding settings and seeds in each configuration record where applicable. Keep these records with the form.

Choose one design for both systems now. Use that option later in `study.holdout_world plan`. Each household contributes three instructions per condition.

| Plan option | Plan protocol | Who withdraws at review | Episodes per household | Required services | Services with a withdrawal |
| --- | --- | --- | ---: | ---: | ---: |
| `--withdrawals first` (default) | `fcb-private-world/1` | First candidate in the list | 27 | 21 | 3 of 21 |
| `--withdrawals all` | `fcb-private-world/2` | One candidate per episode, covering all three positions for each instruction | 33 | 27 | 9 of 27 |

Each design also includes three blocked requests and three cancellations per household. Report them separately. The second design gives withdrawals more weight in the service rate. Keep the two protocols' estimates separate. The extra positions are repeated observations of the same household, so the sample size remains N.

One **possible primary outcome** is `between.service.agreed_clean.difference` in the [paired comparison](holdout-world.md#compare-households). Count clean handoffs to an eligible member ranked first by the household agreement, including ties. For each household subtract B's count from A's and divide by the required services for the chosen design (21 for `first`, 27 for `all`). Report the equally weighted household `mean`. For two or more households, `ci95` uses 2,000 whole-household resamples with seed 73.

For **sample planning**, suppose the standard deviation of household differences is 0.25. A target 95% interval half-width of 0.10 suggests 25 households after rounding up `(1.96 × 0.25 / 0.10)²`. Actual precision depends on the sample.

## 2. Record the frozen materials before either system runs

| Record | Fill in |
| --- | --- |
| Link to stage 1 | Dated copy reference ___ · date, time and zone of this record ___ |
| Source checks | Overlap coverage ___ · [independent review](holdout-review.md) and decisions ___ · review receipt if used ___ |
| Shared round | Mode (`private` for evaluation, `rehearsal` for practice) ___ · households ___ · freeze commitment ___ · plan SHA-256 ___ |
| Plan check | `protocol` ___ · `episodes` ___ · expected service pairs (`households` × 21 or 27) ___ |

Check that the plan matches stage 1. Run each system once on the same complete plan (27 episodes per household for `first`, 33 for `all`). Use A as the first archive and B as `--other`. Check `between.service.agreed_clean.pairs` against the expected count. Keep a separate log of every attempt, exit code, report digest and comparison digest. Do not add households or repeat runs based on scores.

For runs and comparisons, exit 1 means verification passed with worker failures. Keep failed episodes in the denominator with zero success credit and retain their side effects. For exit 2, check inputs and archives. Replay saved actions without relaunching workers. If exposure invalidates the comparison, record why and use fresh tasks for a new round.
