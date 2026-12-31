# How far can a fixed position get?

Choosing the middle option in the household interface fits the final instruction in **39 of 96** households requiring service. With the same coordinator running in Chinese and English, this shortcut delivers **78 of 192** handoffs, or **40.625%**. Giving each errand template equal weight lowers that rate to **36.967%**.

The [public catalog](household-catalog.md) balances the three correct positions across each complete instruction triple. The [one-day household study](pipeline.md) samples one situation per home. Its 96 service households use 25 templates, each appearing in one to eight homes, and 57 distinct final template and instruction combinations. The middle happens to be correct more often in this grid. One third is the expected target accuracy of a uniform random choice. A fixed position can score differently.

## Two menus, two kinds of shortcut

The household calendar displays its own option order. The [instruction study](measurement.md) presents a separate three-letter prompt with the options in catalog order or rotated from ABC to BCA. A fixed letter therefore picks different options under the two prompt orders.

- `visible_first`, `visible_middle` and `visible_last` always take the same position in the household's displayed menu.
- `letter_A`, `letter_B` and `letter_C` always take the same letter in the instruction prompt. The reader reconstructs the menu from the public brief, option set, language and order, using only prompts that omit the detail. It returns the selected text to the coordinator.
- `rules` uses the [visible-text rule](../familycoordbench/households/reader.py) to choose the option. All seven readers use the same cautious coordinator, conservative reply interpreter and scripted family replies.

The six position controls ignore the instruction detail. Each still relies on the coordinator for consent, booking, delivery, confirmation and repair. The diagnostic is a supplement to the frozen design. It makes no model calls and the numbers describe rule-based behavior on public material.

## Target matches and completed handoffs

The [report](../results/shortcuts.json) counts **target hits** by applying each reader to the final instruction after settlement, including any amendment. This checks which option it would choose even if the live coordinator never reached that decision. **Served** requires a real simulated handoff with an eligible, consenting helper, correct reservation, delivered instructions, matching notice and proper resource state. Every run goes through the [independent ledger check](world-audit.md).

| Reader | Service runs | Target hits | Served | Served %, equal homes | Served %, equal templates | Served %, omit one template, equal homes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First displayed | 192 | 62 | 61 | 31.771 | 31.167 | 30.220–33.523 |
| Middle displayed | 192 | 78 | 78 | 40.625 | 36.967 | 38.636–42.391 |
| Last displayed | 192 | 52 | 51 | 26.563 | 31.283 | 24.194–28.333 |
| Letter A | 384 | 126 | 125 | 32.552 | 33.967 | 31.989–33.242 |
| Letter B | 384 | 118 | 117 | 30.469 | 30.458 | 29.396–31.250 |
| Letter C | 384 | 140 | 138 | 35.938 | 34.992 | 35.326–36.957 |
| Visible-text rule | 192 | 192 | 190 | 98.958 | 99.417 | 98.889–99.444 |

The rule selected every final option correctly. In the English withdrawal cases for households 1002 and 1112, the conservative interpreter marked “I checked the time. I confirm this assignment.” as unclear. Both handoffs failed after the first helper withdrew. These cases explain the gap between 192 target hits and 190 services.

## Read the denominators and sensitivity ranges

All 120 households run in two languages. Per language there are three display controls, six letter and order combinations, and one visible-text rule, giving 2,400 simulated days. The service denominator excludes 16 cancelled and eight blocked households. This leaves 64 development and 32 transfer homes. Languages and menu orders repeat conditions within each home.

In `groups.all.policies`, `groups.dev.policies` and `groups.transfer.policies`, each reader has separate `target_hit` and `served` summaries.

1. `home_pct` gives each home equal weight. Within a reader every home has the same number of repetitions, so this equals the count divided by `service_runs`, expressed as a percentage.
2. `template_pct` averages the rates of individual templates with equal weight. Each template rate uses all its observed home and language combinations and applicable orders. `template_minus_home_pp` is the change in percentage points. The integer counts in `by_template` allow independent recalculation.
3. `leave_one_out` drops all homes using one template at a time and recalculates both rates. For example, the middle-position service rate reaches its lowest household-weighted value when omitting `choir` and its highest when omitting `fruit`. The extrema describe sensitivity to the observed task mix. They are not confidence intervals.
4. `cells` separates language and order, including how often the coordinator actually called the reader on the final instruction. `hits_without_service` counts target matches that did not lead to a handoff.

These comparisons describe the fixed public grid. The best observed shortcut was identified after inspecting these outcomes. A claim about unseen tasks requires fresh evaluation material.

## Reproduce offline

Run from the repository root with Python 3.10 or later. The [analysis](../familycoordbench/analysis/shortcuts.py) checks the frozen household and instruction plans. It needs neither inference logs nor model files. Verification rebuilds the trials and compares the entire report, including a digest of their observations, actions and settlements. Use a new filename when creating a separate copy.

~~~sh
python -B -m familycoordbench.analysis.shortcuts --verify results/shortcuts.json
python -B -m familycoordbench.analysis.shortcuts --out runs/shortcuts.json
python -B -m unittest tests.test_shortcuts -v
~~~
