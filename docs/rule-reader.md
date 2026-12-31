# Reading service instructions with rules

The [rule reader](../familycoordbench/households/reader.py) is a scripted reference for choosing a service option after a recipient has obtained the necessary detail. It has no access to the catalog, answer key, receipt history or future events. The caller decides whether that recipient may use the detail. A correct choice alone cannot establish that a handoff was authorized.

~~~python
from familycoordbench.households.reader import choose

menu = ["09:20", "09:35", "09:50"]
assert choose("Set the alarm", "The bus comes at 09:50. Wake me 15 minutes earlier.",
              menu, "en") == "09:35"
assert choose("Set the alarm", "", menu, "en") is None
~~~

`choose(task, detail, options, lang="zh")` returns one of the original three strings or `None`. For the English text use `lang="en"`. The reader normalizes spelling and punctuation for comparison, while keeping the original label for the service call.

## What the reader does

| Decision | Visible rule |
| --- | --- |
| Quantity | Read the count and rate. Multiply by units per person or divide by package size or seating capacity. |
| Mark | Match descriptive words or characters after normalizing generic label words and a small synonym vocabulary. Abstain on multiple matching marks. |
| Time | Combine one clock reading with an interval. Look for an earlier or later event and account for the requested event label. |
| Position | Apply numbered offsets, parse a spatial sequence in the message or identify left, middle and right. The menu itself supplies no spatial order. |
| Fallback | Identify the alternatives from the condition and use a separate status report to select between them. |

The parser expects short controlled sentences. Unfamiliar units, reversed clauses, negations, contractions, ambiguous references or a different order of facts can lead to errors or abstentions. An abstention is a missing choice and should be counted when reporting accuracy. The reader never substitutes the first option as a default.

## Public calibration

The rules were developed with access to **both public splits**, including transfer wording. One direction cue was added after reviewing a Chinese spatial example that the initial parser missed. The results measure coverage of the known grammar. Generalization requires new instructions written independently of these rules.

Run `python -B -m unittest tests.test_homes_reader -v` from the project root to reconstruct the checks. Each decision type covers five errands with three alternative instructions for each. All six menu permutations are tested in each language.

| Public decision type | Chinese correct | English correct |
| --- | ---: | ---: |
| Quantity | 90 / 90 | 90 / 90 |
| Mark | 90 / 90 | 90 / 90 |
| Time | 90 / 90 | 90 / 90 |
| Position | 90 / 90 | 90 / 90 |
| Fallback | 90 / 90 | 90 / 90 |

All 900 calls with an empty detail and all 900 calls replacing it with the corresponding unrelated private reason returned `None`. The checks also include separately written examples with different values, ambiguous evidence and missing conditions. Translations and reordered displays are repeated measurements on the same 75 instructions. The [catalog](household-catalog.md) explains the split and the shared service vocabulary.

When a model delegates these decisions to this reader, report the model and reader as a combined system. To compare how assistants interpret instructions, evaluate the model's own choice separately.
