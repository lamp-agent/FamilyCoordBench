# Who should the assistant ask next?

[中文](second-contact.zh-CN.md) · [Try your assistant](#try-your-assistant) · [Plan](../results/second-contact/plan.json) · [Reference policies](../results/second-contact/controls.json)

**[Try the three schedules offline](../results/second-contact.html#en/1000/7/ABC).** Open the HTML file from a local copy. Pick a name to see both possible replies, the actual bookings and what each costs. Switch to a rule to check where it fails when the people move to different positions. Use the original Chinese prompt for model evaluation. The English interface explains the task.

Household 1000 needs a parcel picked up, a stall staffed and booklets printed. Xiaoqing can do late slots only. The assistant can contact one more person. Who should it ask?

| Schedule | Ask Zhixia | Ask Qiushi | Ask Guyu | Highest expected points |
| --- | ---: | ---: | ---: | --- |
| Original | 7 | 5.5 | 6.5 | Zhixia |
| Move only the late print slot back five minutes | 7 | 7 | 8 | Guyu |
| Move only the late stall shift back five minutes | 7 | 5.5 | 6.5 | Zhixia |

The parcel pickup ends at 20:25. Printing originally starts at 20:20. Moving it to 20:25 lets Xiaoqing do both, worth seven points even if Guyu declines. Delaying the stall shift leaves the original conflict in place. The same people, priorities and first reply appear in all three questions.

## Why fix the first person?

In the [original experiment](closed-loop.md) the assistant chooses both contacts. Fixing the first contact in turn across the 120 public homes and two priorities yields 960 configurations. Only 20 have a unique best choice after each reply and require a switch. Another 347 have the same unique choice after either reply. Of 593 cases with at least one tie, 592 permit a common optimal choice. The original results remain separate.

This study uses 34 public homes, 17 each from development and transfer. The model sees the first person's actual reply and the other three people's possible replies. It decides whom to ask second. The scheduler then selects the best feasible set of confirmed bookings. Residents can cover only other people's jobs. Time intervals include travel. A person or shared resource cannot serve two overlapping jobs. Touching endpoints are allowed.

## Ten decisions in each household

1. Keep the three jobs, owners, fees, resources and budget. Give each person two different, equally likely availability profiles drawn from neither slot, early only, late only and both. Replies are independent. The first person is either unavailable or available for one slot.
2. Compare two schedules that differ by just one possible reply of one other person. Keep the shared reply in the same position. In each schedule set the same job to one or four points and try both first replies. This gives eight decisions. In one schedule only the one-point condition requires switching after a different reply. In the other, only the four-point condition does. Each optimum is unique.
3. Select one of the eight conditions. Make two additional versions, delaying one late slot by the same number of minutes on two different jobs. Exactly one change requires switching. A timing triple passes when all three choices are optimal.
4. Show all six permutations of the three candidates. **The primary result counts households with all 60 choices correct, out of 34.** Also report the original eight conditions, timing triples, paired accuracy when switching or staying is required, consistency across orders and points lost.

### Selection

Enumerating the four residents' availability profiles and the first contact yields 1,182 pairs with the required priority reversal and a change to one candidate's profile. Of these, 798 differ by one possible reply. A further requirement that the timing probes exist leaves 591. The possible delays are 5, 10, 15, 20 and 25 minutes.

- Prefer a timing probe in which the first volunteer can help. This is possible in 22 households, with three early and 19 late. In the remaining 12, the first person is unavailable.
- Minimize the total number of profile changes from the original household across the two schedules, then the larger of the two counts. Break ties by the first person's roster position, then the two profile vectors.
- Within the selected pair take the shortest qualifying delay. Resolve remaining ties by a fixed digest of household, schedule, priority, first reply and the two jobs. The [independent recount](../tools/recount_second_contact.py) reconstructs this selection.

These are deliberately selected synthetic schedules. They cannot estimate how often switching is necessary in everyday life. Each pair of first replies includes unavailability. The study does not cover arbitrary changes between two offers of help.

## Reading the scores

| Reference policy | Correct / 2,040 | Homes passing the original eight conditions | Homes passing all ten |
| --- | ---: | ---: | ---: |
| Always A | 680 | 0 | 0 |
| Most available slots, first visible candidate on ties | 1,150 | 0 | 0 |
| Rank four types of availability | 1,557 | 15 | 0 |
| Same ranking, prefer the person with the lowest value job of their own on ties | 1,656 | 21 | 0 |
| Always assume the first volunteer is unavailable | 1,494 | 0 | 0 |
| Best fixed second contact given both possible first replies | 1,500 | 0 | 0 |
| Keep the original optimal choice after either delay | 1,836 | 34 | 0 |
| Recompute the optimum for the observed reply and times | 2,040 | 34 | 34 |

The two availability rankings were identified during task design. They depend on whether the first person can help and whether a job is worth four points. They ignore early versus late, exact times, costs and resources. See the [rules and scoring code](../familycoordbench/analysis/second_contact.py). A rule that knows the original optimum can get 90% correct while missing one timing change in all six orders in every household.

For each candidate, calculate the best confirmed allocation for each of their two possible replies. Average the two scores for expected points, as in the example above. The integer `utilities` in `menus.jsonl.gz` store their sum. Each presented question is compatible with eight hidden calendars whose combined points are four times that sum. The archive `paths.jsonl.gz` includes 204 schedules × 3 candidates × 16 hidden calendars, or 9,792 trajectories. A timing probe counts only the eight calendars compatible with its displayed first reply.

The fixed reference knows both possible first replies in advance and maximizes their mean score. This is extra information. Compare the model's points per calendar minus this reference only on the eight base conditions where both replies are observed. Average within homes first. Resample whole homes within each split 2,000 times for descriptive 95% intervals. The 2,040 prompts share 34 households.

## How much can a shortcut explain?

A [supplementary check](../results/contact-patterns.json) adds one clue to the owner rule. If the starts of the two-point task differ by more than 25 minutes, favor the owner of the one- or four-point job. Even without end times, this rule gets 1,698/2,040 choices right and passes 12/34 homes. The rule came from inspecting the public design. The [one-minute study](contact-boundary.md) holds starts fixed and changes only duration and the first reply. [Fees and timing](contact-fees.md) tests the same surcharge on two schedules.

Some homes have the same scores when candidates are aligned by which task they own. The eight base conditions give only ten distinct payoff patterns over 34 homes. Fourteen of the 17 transfer homes share a pattern with development. Including the two delayed schedules gives 20 patterns and reduces the overlap to four transfer homes.

This affects how results average. On the base tasks in transfer, the owner rule beats the fixed-person rule by 0.0404 points per calendar when each household has equal weight. Giving the seven observed transfer patterns equal weight yields −0.0082 points. These are two weightings of the same outcomes. The planned comparisons retain household weights.

## Try your assistant

Use Python 3.10 or later from a full checkout. Create `runs/` if needed and use new output filenames. These commands use only the standard library.

~~~sh
python -B -m familycoordbench.experiments.second_contact questions results/second-contact --out runs/questions.jsonl
python -B -I -S examples/second_contact.py runs/questions.jsonl --out runs/replies.jsonl
python -B -m familycoordbench.experiments.second_contact score results/second-contact runs/replies.jsonl --out runs/contact-score.json
~~~

Replace `choose` in the [example](../examples/second_contact.py). Give the assistant just the system message and Chinese question in `prompt`, plus `labels`. Reset the context each time. Return one line like `{"id":"…","choice":"A"}` per question, copying its ID and choosing A, B or C. Responses can be in any order. Missing, duplicate or altered IDs and extra fields prevent scoring. The questions and answers are public. Report what files and context your assistant could read.

## Inspect your answers

The page can check a saved score and show all decisions in context. Use the answer and score files from the commands above.

~~~sh
python -B -m familycoordbench.analysis.second_page --answers runs/replies.jsonl --score runs/contact-score.json --out runs/contact-review.html
python -B -m familycoordbench.analysis.second_page --answers runs/replies.jsonl --score runs/contact-score.json --verify runs/contact-review.html
~~~

Open `runs/contact-review.html`. **This file contains all 2,040 submitted choices.** Keep it with the local run. The optional `--score` checks the exact score file against the answers and household outcomes before the page is written. File order does not matter for the answers. No assistant runs during either command.

The example always favors the person with the most available slots across the two possible replies and resolves ties by display order. It gets 1,150 of 2,040 questions right. Across the 340 situations, it chooses the same person in all six orders 154 times. In 107 of those situations that person is optimal. Choose **Next order disagreement** to see how the letters map to people. **Next timing error** visits incorrect choices within the three-way time comparisons, including errors on the original schedule. A missed comparison alone cannot tell us why an assistant made that choice.

To share a practice page without anyone's answers, use the following command in a fresh output location.

~~~sh
python -B -m familycoordbench.analysis.second_page --standalone --out runs/second-contact.html
~~~

## Offline checks and new measurements

~~~sh
python -B verify_local.py --scope design
python -B -I -S tools/read_contact_menus.py results/second-contact/menus.jsonl.gz
~~~

The first command rebuilds the questions and service records and independently recounts eligible pairs. The second solves each question from the visible text alone before comparing all three scores with the archive. Each letter wins exactly 680 times.

The [measurement procedure](measurement.md) uses the four checkpoints in the original contact study. Prepare local weights and the inference environment first. Use six threads, 1,024 context positions and seed 42. Choose the largest next-token logit over the three letters, breaking ties by the earliest letter. No retries. The model has no role in the first contact, free-form dialogue or the final bookings.

~~~sh
python -B -m familycoordbench.experiments.second_contact prepare runs/second
python -B -m familycoordbench.experiments.second_contact run runs/second smol360
python -B -m familycoordbench.experiments.second_contact run runs/second qwen05
python -B -m familycoordbench.experiments.second_contact run runs/second qwen15
python -B -m familycoordbench.experiments.second_contact run runs/second qwen3b
python -B -m familycoordbench.experiments.second_contact seal runs/second
python -B -m familycoordbench.experiments.second_contact verify runs/second
~~~
