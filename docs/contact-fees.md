# Does a surcharge still change the contact after rescheduling?

[中文](contact-fees.zh-CN.md) · [Measurement plan](../results/contact-fees/plan.json) · [Reference scores](../results/contact-fees/controls.json) · [Shortcut checks](../results/contact-heuristics.json) · [Try it offline](../results/contact-fees.html#en/c2b44a04/0/ABC)

Household 1014 has a budget of 16. Collecting a carton earns 3 points, putting away a toolbox earns 2, and both are free. Printing booklets earns 4 and uses the entire budget. Qianshu cannot help. Whom should the assistant ask next? Each person has two equally likely replies and can cover other people's errands. The scheduler maximizes points within the confirmed times and budget.

| Change to the schedule | Original prices | Carton costs 1 more | Toolbox costs 1 more |
| --- | --- | --- | --- |
| None | Qiushi, 3.5 | Mingyue, 3 | Qiushi, 3.5 |
| Finish collecting the carton 6 minutes earlier | Qiushi, 3.5 | Mingyue, 3 | Qiushi, 3.5 |
| Start putting away the toolbox 6 minutes later | Qiushi, 3.5 | Mingyue, 3 | Qiushi, 3.5 |
| Make both changes | Mingyue, 5 | Mingyue, 5 | Mingyue, 5 |
| Instead, move the entire early toolbox slot 12 minutes later | Mingyue, 4 | Mingyue, 4 | Mingyue, 4 |

Qiushi owns the toolbox task. She either has no time or can collect the carton and print the booklets. That gives her (0 + 7) / 2 = 3.5 expected points. Charging 1 for the carton makes the combined cost 17. The best available job now earns 4, so her average falls to 2. Charging for the toolbox leaves her options unchanged.

Mingyue can help early or late. At first the carton and toolbox jobs overlap in each slot. She earns 3 either way. Move the early toolbox appointment 12 minutes later and she can finish collecting the carton at 20:00 and start putting away the toolbox at 20:01. Her average rises to (5 + 3) / 2 = 4. She now leads at all three prices. The third option, Anning, averages 2 throughout. Look for the ID beginning with `c2b44a` in the [plan](../results/contact-fees/plan.json), with options in ABC order.

With both six-minute changes, the early carton job ends at 19:54 and the toolbox job starts at 19:55. The late slots also have a minute between them. Mingyue can earn 5 points with either reply. Make just one change and both slots still have conflicts.

## Why cross prices with time?

Five additional rules ignore fees in the [one-minute study](contact-boundary.md). Each receives only the displayed Chinese message. Scoring checks the bookings available after the chosen contact replies.

| Rule | Choices / 1,152 | Perfect homes / 32 | Development / 15 | Transfer / 17 | Transfer with a new payoff pattern / 11 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ownership, broad availability and selected time conflicts | 1,050 | 25 | 15 | 10 | 4 |
| Deduct the largest loss from one conflicting pair | 1,020 | 18 | 8 | 10 | 7 |
| Book in descending value without revisiting choices | 1,068 | 24 | 12 | 12 | 6 |
| Check only the two lowest-value jobs for a conflict | 882 | 8 | 3 | 5 | 3 |
| Adapt a rule fitted to all answers in the earlier four-cell design | 1,128 | 28 | 14 | 14 | 11 |

These checks came after inspection of the public cases. Rows two through four select settings on the 15 development homes. The analyst had seen the earlier four-cell cases, including transfer. The last rule used all those answers. The transfer columns describe these public cases only.

In the 28 homes with positive budgets we raised each free task's fee separately. Of the 56 edits, 30 produced a tie in at least one cell, 11 preserved every choice, nine changed several choices and six changed exactly one. All six single changes involved an unavailable first contact and overlapping tasks. Across six option orders, none of the five rules answered both versions correctly on any of these 36 pairs.

**A price comparison alone left a shortcut.** The first screening of the [original questions](second-contact.md) yielded 32 triples in 16 homes. After seeing all their answers, we could use [ownership, points, fees and replies](../familycoordbench/analysis/contact_fees.py) to answer 552 of 576 questions, including all 384 with a surcharge, without reading a single clock time. Averaging the fraction of complete triples equally across homes gave 91.7%. We then looked for matched changes of appointment.

**Moving just one appointment also left a cue.** In 27 cases, shifting an entire slot eliminated the need to change contacts after a surcharge. Every original gap between the early and late starts of one errand was a multiple of five minutes. Moving the slot broke that pattern in 25 cases. A rule fitted to all of those answers uses gaps, fees, points and task ownership to get 954/972 choices right. Adding one bit about the first person's availability makes it perfect. It never reads end times.

## Selecting the tables

1. Of 340 original cases in ABC order, 50 have zero budgets. In each remaining case raise each free job's price separately by one, keeping the budget fixed. A tie appears in 104 cases, 154 keep the same person both times and 32 switch for just one charge. Fix the three columns as `base`, `change` and `same` according to the original schedule. If the first choice is a and the switch is to b, the three winners are (a, b, a).
2. **Move a complete slot.** Try 3 jobs × 2 slots × 1 to 20 minutes in either direction on each of the 32 cases. Preserve its length and the order of early and late starts within that job. Exclude moved base questions already in the original 2,040. Require unique winners from the same two people. The first two columns must now have the same winner, and at least one column must retain its original choice. Of 7,680 edits, 885 qualify across 27 cases.
3. **Vary starts and ends independently.** For the same 32 cases choose two different jobs. Add d minutes to both finish times for one job and subtract d minutes from both start times for the other. Use signed offsets of 1 to 20 minutes. Every slot including travel must last 5 to 75 minutes. Try the edits separately and together. The combined edit must give (b, b, a) or (b, b, b). Both single edits must give the original pattern or both must give the combined pattern. Of 7,680 combinations, 238 qualify.
4. Both screens preserve all exact matches between one job's end and another job's start. Within each screen take the smallest absolute offset per source. Break ties by the smallest digest of protocol, source ID, edited positions and signed minutes. Keep all 20 cases passing both screens. Each of the four alternatives starts from the original schedule.

In 14 of the 20 tables, both endpoint changes are needed to change the winner at the original price. Either change alone suffices in the other six. The combined change gives (b, b, b) in 14 tables and (b, b, a) in six. The first person is unavailable in 18 cases, and 19 use the same availability panel. Development has 12 cases in seven homes. Transfer has eight cases in five homes. This selection cannot estimate how often real households need to switch.

Each five-row, three-price table has six option orders. The resulting 120 sets contain 1,800 questions. Each letter wins 600 times. There are 120 prompts in common with the original study and 36 in common with the one-minute study, with six shared by all three. That leaves 1,650 questions new to both earlier studies. For 300 schedule and price combinations, three possible contacts and 16 calendar states, the archive stores 14,400 booking records. Only eight states per question match the observed first reply.

## Reading scores

**A pair passes when both choices are correct.** Hold option order fixed within each table.

| Change | Comparisons | Pairs per set | Switch / stay across all sets |
| --- | --- | ---: | ---: |
| Fee | Each row's base against each of the two charges | 10 | 384 / 816 |
| Start | Original vs start, end vs both, at each price | 6 | 204 / 516 |
| End | Original vs end, start vs both, at each price | 6 | 204 / 516 |
| Whole slot | Original vs moved at each price | 3 | 204 / 156 |

For each household, split each of these four types into cases that require a switch and cases that keep the contact. Average the eight pass rates equally, then average equally over 12 households. This is the primary score. A home contributes one to four tables. The 3,000 pairs reuse choices, so they do not provide 3,000 independent observations. Also examine complete sets of 15, correct triples, changed choices, stability across orders and points. Compare each model to `total_only` on the primary score, complete sets and mean points. The descriptive 95% intervals resample matched households within each split 2,000 times with seed 73.

| Reference | Choices / 1,800 | Triples / 600 | Balanced pairs | Sets / 120 | Mean points across homes |
| --- | ---: | ---: | ---: | ---: | ---: |
| First letter | 600 | 72 | 16.7% | 0 | 2.772 |
| Most available slots | 885 | 108 | 24.8% | 0 | 3.105 |
| Availability, task values and gap between starts | 750 | 30 | 18.9% | 0 | 2.978 |
| Price, value and ownership | 1,218 | 234 | 46.6% | 0 | 3.264 |
| Rule fitted to the first 32 triples | 1,302 | 318 | 51.2% | 0 | 3.301 |
| Spacing rule that solved all 972 earlier questions | 1,476 | 408 | 64.7% | 0 | 3.344 |
| Mask all clock readings and look up answers | 1,446 | 390 | 53.5% | 0 | 3.343 |
| Keep only starts for time information | 1,596 | 480 | 71.0% | 0 | 3.397 |
| Keep only ends | 1,596 | 480 | 71.0% | 0 | 3.397 |
| Keep only slot lengths | 1,596 | 477 | 74.3% | 0 | 3.407 |
| Reuse the best base contact in each row | 1,416 | 216 | 62.9% | 0 | 3.285 |
| Use one contact for both surcharges with known payoffs | 1,416 | 216 | 71.8% | 0 | 3.353 |
| Optimize each decision separately | 1,800 | 600 | 100% | 120 | 3.464 |

Lookups preserve all non-time text and option order. They use every answer to find the most frequent correct letter for each retained input. Ties favor the earliest letter. Keeping only starts, ends or slot lengths gives an upper bound of 1,596 correct decisions in each case. Keeping all times but just the sum of the fees caps accuracy at 1,416. The `total_only` reference solves each base and maximizes the sum of the two charged scores with one person per row. None of these methods can complete a set. These bounds apply to deterministic answers based only on the specified input for each individual question.

**Public cases can still be memorized.** For example, replace every clock reading with its minutes since midnight modulo 10, retaining the other text. A lookup fitted to all public answers can still reach 1,800/1,800. The same holds for modulo 15. A perfect score alone cannot establish that the assistant computed a schedule.

## Test your assistant

Use Python 3.10 or later from the source root and choose unused output filenames.

~~~sh
python -B -m familycoordbench.experiments.contact_fees questions results/contact-fees --out runs/fees.jsonl
python -B -I -S examples/second_contact.py runs/fees.jsonl --out runs/fee-answers.jsonl
python -B -m familycoordbench.experiments.contact_fees score results/contact-fees runs/fee-answers.jsonl --out runs/fee-score.json
python -B -m familycoordbench.analysis.fee_page --answers runs/fee-answers.jsonl --score runs/fee-score.json --out runs/fee-review.html
~~~

The example picks the most available person and gets 885 choices, 24.8% on balanced pairs and zero complete sets. Replace the [example choice function](../examples/second_contact.py). Present only `prompt` and `labels`, in a fresh context for every question. Return 1,800 lines like `{"id":"…","choice":"A"}` in any order. Record access to archives, answers and other questions.

Open `runs/fee-review.html` locally. Choose “Next error” to inspect both replies and the actual bookings, or “Next change under reordering” to find a different contact after a shuffle. Keep the page with your answer file. It contains every choice. To share just the activity, replace `--answers` and `--score` with `--standalone` and choose a new output name.

~~~sh
python -B verify_local.py --scope design
python -B -I -S tools/check_contact_fees.py results/second-contact/menus.jsonl.gz results/contact-fees
python -B -m familycoordbench.analysis.contact_heuristics results/contact-boundary --verify results/contact-heuristics.json
~~~

The first command reconstructs selections, bookings and references. The second uses only the Chinese questions and the standard library to repeat selection, render menus and solve each case. The third replays the five additional rules and the 56 fee edits.

For new inference, follow the [local setup](local-inference.md). Run 1,800 independent decisions per model. The plan uses six threads, a context of 1,024, seed 42 and the largest next-token logit among A, B and C. Ties favor the earlier letter. Reset between questions and take no retries.

~~~sh
python -B -m familycoordbench.experiments.contact_fees prepare runs/fee-study
python -B -m familycoordbench.experiments.contact_fees run runs/fee-study smol360
python -B -m familycoordbench.experiments.contact_fees run runs/fee-study qwen05
python -B -m familycoordbench.experiments.contact_fees run runs/fee-study qwen15
python -B -m familycoordbench.experiments.contact_fees run runs/fee-study qwen3b
python -B -m familycoordbench.experiments.contact_fees seal runs/fee-study
python -B -m familycoordbench.experiments.contact_fees verify runs/fee-study
~~~
