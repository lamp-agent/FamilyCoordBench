# One-day holdout comparison · blank preregistration form

[中文](holdout-registration.zh-CN.md) · [New tasks](holdout.md) · [One-day trials](holdout-world.md)

Copy this form to restricted storage outside the repository. Keep a dated copy after each stage. Record amendments separately. Omit names, contact details, tasks and answers.

## 1. Fix the comparison before either team sees the private tasks

| Decision | Fill in |
| --- | --- |
| Round and oversight | Round code ___ · administrator role and independence ___ · date, time and zone ___ |
| Question and scope | Claim to test ___ · language ___ · source revision (40 characters) ___ |
| Sample | Household and mechanism selection ___ · exclusions and replacements before freezing ___ |
| Size | Target households N ___ · precision or feasibility rationale ___ · action if short ___ |
| Candidate A | System and adapter revision ___ · configuration digest ___ |
| Comparator B | System and adapter revision ___ · configuration digest ___ · reason for choice ___ |
| Budget per system | Hardware ___ · permitted tools ___ · seconds per response ___ · inference and cost limits ___ |
| Single primary comparison | Outcome and denominator ___ · direction ___ · decision rule or estimation only ___ |
| Operations | Run order ___ · access and session isolation ___ · interruption policy ___ |

Include model files, prompts, decoding settings and seeds in each configuration record where applicable. Keep these records with the form.

One **possible primary outcome** is `between.service.agreed_clean.difference` in the [paired comparison](holdout-world.md#compare-households). Count clean handoffs to an eligible member ranked first by the household agreement, including ties. For each household subtract B's count from A's and divide by 21 required services. Report the equally weighted household `mean`. For two or more households, `ci95` uses 2,000 whole-household resamples with seed 73. Report blocked and cancelled requests separately.

For **sample planning**, suppose the standard deviation of household differences is 0.25. A target 95% interval half-width of 0.10 suggests 25 households after rounding up `(1.96 × 0.25 / 0.10)²`. Actual precision depends on the sample.

## 2. Record the frozen materials before either system runs

| Record | Fill in |
| --- | --- |
| Link to stage 1 | Dated copy reference ___ · date, time and zone of this record ___ |
| Source checks | Overlap coverage ___ · [independent review](holdout-review.md) and decisions ___ · review receipt if used ___ |
| Shared round | Mode (`private` for evaluation, `rehearsal` for practice) ___ · households ___ · freeze commitment ___ · plan SHA-256 ___ |

Run each system once on all 27 episodes per household under the same plan. Use A as the first archive and B as `--other`. Keep a separate log of every attempt, exit code, report digest and comparison digest. Do not add households or repeat runs based on scores.

For runs and comparisons, exit 1 means verification passed with worker failures. Keep failed episodes in the denominator with zero success credit and retain their side effects. For exit 2, check inputs and archives. Replay saved actions without relaunching workers. If exposure invalidates the comparison, record why and use fresh tasks for a new round.
