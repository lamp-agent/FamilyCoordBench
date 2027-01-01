# Does one minute change the choice?

[中文](contact-boundary.zh-CN.md) · [Try the six cases](../results/contact-boundary.html#en/1014/2/ABC) · [Measurement plan](../results/contact-boundary/plan.json) · [Reference scores](../results/contact-boundary/controls.json)

Household 1014 needs someone to collect a carton, put away a toolbox and order event booklets. Qianshu has replied. You can ask one more person. Collecting the carton ends at 20:29 in the late slot, exactly when work on the toolbox starts. Mingyue can do both. What if the carton takes one more minute?

| Qianshu's reply | Finish at 20:28 | Finish at 20:29 | Finish at 20:30 |
| --- | --- | --- | --- |
| Unavailable | Mingyue, 4 | Mingyue, 4 | Qiushi, 3.5 |
| Early only | Mingyue, 8 | Mingyue, 8 | Mingyue, 7 |

When Qianshu is unavailable, Mingyue could answer “late only” or “early only” with equal probability. The extra minute cuts the late score from 5 to 3. The early score stays at 3. Mingyue's average falls from 4 to 3, below Qiushi's 3.5. When Qianshu can help early, Mingyue loses a point again and still leads Qiushi by 7 to 6.5. The assistant chooses a contact. The scheduler maximizes points within the budget using both replies.

Open the [interactive example](../results/contact-boundary.html#en/1014/2/ABC) locally. Pick a person in each cell or select “Show all six answers.” Inspect the two possible replies, bookings, costs and conflicts. Changing the household or order resets the practice choices. The prompts are in Chinese. The page includes an English explanation.

## Why include a one-minute gap?

In the [earlier study](second-contact.md), a [simple rule](../familycoordbench/analysis/contact_patterns.py) ignored end times, fees and equipment. It still solved 1,698/2,040 questions and all 60 choices in 12/34 households. It ranks candidates by the first reply, availability and task values. If the two starts of the two-point job differ by more than 25 minutes, it favors the owner of the one- or four-point job. We found this rule while examining the public design. The [supplementary analysis](../results/contact-patterns.json) keeps it separate from the original plan.

Even the two columns for touching and overlapping times leave a clue. Replace each end time by the exact set of other jobs and slots starting at that time. Retain all remaining text. These 768 inputs are all distinct, so a lookup with access to the labels can get every answer right. Now include the gap. The gap and overlap have identical equality relations yet require different choices for one of the two first replies. **Even with all labels available, a fixed answer for each such input can earn at most 960/1,152 correct answers and zero complete sets.** This bound applies only to that representation. Other shortcuts and memorization of the full public prompts remain possible.

Even a perfect set can come from a rule that never reads fees. A rule using ownership, broad availability and selected time conflicts passes 25 whole households. [Fees and timing](contact-fees.md) reports five such diagnostics and tests the same surcharge on different tasks.

## Selecting 32 households

Keep the household, both first replies, candidate calendars, budget, points and resources from the source study. Change the duration of one job in both slots. Leave all starts fixed.

1. Start with 340 original cases in ABC order. For each of three jobs, try extensions of 0–4 minutes. Among the 5,100 candidates, require at least one end to meet another job's start. Scores for all three people must stay unchanged under the observed first reply.
2. Add one minute from this boundary. The best person must change for the observed reply. Under the other reply the best person must stay the same and be one of those two. Require a unique winner in each cell.
3. Subtract one minute from the boundary. Require the same scores for every person and reply as at the boundary. Every cross-job end-to-start equality must match the overlap condition, including job and slot identities.
4. Of 41 eligible candidates, retain the smallest extension per home and break ties by a fixed digest of the protocol, source ID and job position. Homes 1061 and 1080 have no eligible candidate. In homes 1086 and 1091 the duration change crosses two starts.

There are 15 development homes and 17 transfer homes. Three durations, two replies and six orders produce 1,152 questions. Of these, 114 repeat source prompts exactly, including 36 gaps, 78 touching cases and no overlaps. The other 1,038 are additional prompts. A, B and C each win 384 times. The archive contains 96 schedules × 3 possible second contacts × 16 household calendars, or 4,608 booking records.

## Reading the scores

**The primary outcome counts complete sets out of 192.** A set needs six correct choices in one home and one order. A perfect home needs all six orders. Correct switches require both endpoints to be right. Supplementary metrics include false switches, consistency of person under reordering, expected points and regret.

| Reference | Repeated / 114 | Additional / 1,038 | Correct / 1,152 | Complete sets / 192 | Mean points |
| --- | ---: | ---: | ---: | ---: | ---: |
| Always A | 38 | 346 | 384 | 0 | 4.613 |
| Most available slots | 44 | 550 | 594 | 0 | 5.033 |
| Availability and value of own job | 36 | 720 | 756 | 0 | 5.143 |
| Add the start-time rule | 66 | 708 | 774 | 0 | 5.109 |
| Known payoffs, one choice across durations | 108 | 840 | 948 | 0 | 5.310 |
| Known payoffs, one choice across first replies | 66 | 828 | 894 | 0 | 5.268 |
| End times reduced to equality, retrospective lookup | 99 | 861 | 960 | 0 | 5.306 |
| Optimize every cell | 114 | 1,038 | 1,152 | 192 | 5.411 |

The two fixed-person references maximize expected points. The lookup maximizes correct answers, breaking ties by letter. Mean points average over eight compatible calendars per question. The archived `utilities` add the two possible reply scores, so divide by two for expected points. Reordering can affect any rule that breaks ties by position.

**The 1,152 choices share 32 homes.** Aligning candidates by the value of the job they own gives 16 distinct six-cell payoff tables. There are eight in development and twelve in transfer. Six transfer homes have a table found in development. Report two additional, possibly overlapping subsets. Fifteen homes contain no source prompt and eleven transfer homes have a table absent from development. Compare each model with the fixed-across-durations reference on expected points and share of complete sets. Resample whole homes within each split, preserving the pairs and all orders, for 2,000 draws with seed 73. The 95% intervals are descriptive. The screen deliberately selects public synthetic households with an interaction. It cannot estimate how often a real family needs a switch.

## Connect an assistant

From the source root, create `runs` and choose unused filenames. Use Python 3.10 or later. The example needs only the standard library.

~~~sh
python -B -m familycoordbench.experiments.contact_boundary questions results/contact-boundary --out runs/minute.jsonl
python -B -I -S examples/second_contact.py runs/minute.jsonl --out runs/choices.jsonl
python -B -m familycoordbench.experiments.contact_boundary score results/contact-boundary runs/choices.jsonl --out runs/score.json
python -B -m familycoordbench.analysis.boundary_page --answers runs/choices.jsonl --score runs/score.json --out runs/mine.html
~~~

The example picks the most available person. It gets 594/1,152 choices and 0/192 sets right. Replace the [example's choice function](../examples/second_contact.py) to test another assistant. Reset for each prompt. Supply only `prompt` and `labels`, then write one line per ID such as `{"id":"…","choice":"A"}`. Return every ID once, in any order. Document access to the public study files, which include the answers. The last command embeds every submitted choice in a local page after checking the score against those choices.

~~~sh
python -B verify_local.py --scope design
python -B -I -S tools/check_contact_boundary.py results/second-contact/menus.jsonl.gz results/contact-boundary
python -B -m familycoordbench.analysis.boundary_page --standalone --out runs/minute.html
~~~

The first command rebuilds the schedules, checks the bookings and reproduces the page. The second independently reconstructs selection, prompts and payoffs from the Chinese questions using only the standard library. The third produces a standalone practice file without submitted choices.

## Measure again

Prepare the weights using the [local inference guide](local-inference.md). The four models each make 1,152 choices. Compare next-token logits for A, B and C. Break ties by the earliest letter. Use six threads, context 1,024, seed 42 and no retries.

~~~sh
python -B -m familycoordbench.experiments.contact_boundary prepare runs/experiment
python -B -m familycoordbench.experiments.contact_boundary run runs/experiment smol360
python -B -m familycoordbench.experiments.contact_boundary run runs/experiment qwen05
python -B -m familycoordbench.experiments.contact_boundary run runs/experiment qwen15
python -B -m familycoordbench.experiments.contact_boundary run runs/experiment qwen3b
python -B -m familycoordbench.experiments.contact_boundary seal runs/experiment
python -B -m familycoordbench.experiments.contact_boundary verify runs/experiment
~~~
