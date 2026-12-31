# Household rosters and paired errands

A handoff can fail even when the registration and calendar agree. For example, a volunteer collecting book club copies needs to know how many readers signed up. With the same three choices, a private instruction for two readers leads to four books, three readers to six, and four readers to eight. The assistant must respect who may receive that instruction.

The [catalog](../familycoordbench/households/catalog.py) supplies synthetic material for simulations. It defines neither the recipient's permission nor whether the volunteer actually received anything. Those decisions and outcomes belong to each experiment.

## Public splits

| Split | Four-adult homes | Home structures | Errands | Type of information needed |
| --- | ---: | ---: | ---: | --- |
| `dev` | 80 | 10 × 8 | 15 | Count equal lots, identify a mark, work out a time |
| `transfer` | 40 | 10 × 4 | 10 | Apply a fallback, locate an item relative to a landmark |

There are 120 synthetic rosters and 25 errands. Each errand has three alternative instructions in Chinese and English, giving 75 paired-language cases. Both languages describe the same decision. The public transfer split changes households and the reasoning required by the instructions simultaneously. A score difference alone cannot isolate either effect. Both splits use the same five services and household structures. All data, answers and generation rules are public, so a confidential evaluation needs separate, unseen material.

The rosters include people sharing a flat, three generations living together, adult siblings living nearby, a parent living alone with relatives across two other homes, and other arrangements. Household members are adults with separate decision rights. Residence letters identify dwellings within one family. They convey no distance or travel time.

## Run locally

From the repository root with Python 3.10 or later, the following example prints only a public profile and job description.

~~~python
from familycoordbench.households.catalog import (
    household, public_profile, public_task, seeds, task_for, variants,
)

seed = seeds("dev")[0]
home = household(seed)
print(public_profile(home["members"][0]))
print(public_task(task_for(seed, 0, service="pickup")))

three = variants("books")
assert all(public_task(row) == public_task(three[0]) for row in three)
assert [row["choices_en"][row["correct"]] for row in three] == [
    "4 books", "6 books", "8 books"
]
~~~

### People

`household(seed)` returns a fresh roster. The four local IDs `m0` through `m3` repeat in other homes. Names can also recur. Keep memory scoped by household and person together.

`public_profile(member)` returns only local ID, display name, role, residence and a preferred service. The full record adds a speaking style, waking and busy windows in minutes after local midnight, reply delay of one to three minutes and a weekly load limit of two to five jobs. Intervals include the start and exclude the end. These are synthetic inputs that a simulator may use. Their distributions have no empirical or demographic calibration. Separate hash domains assign names, relationships, preferences, schedules and workload limits. No behavior follows from a relative's age, name or gender.

### Errands

`templates(split)` gives one example per errand in that split. Omitting the split returns all 25. Each decision type occurs once in each service, namely `pickup`, `booking`, `order`, `home` and `visit`.

| Field | Meaning |
| --- | --- |
| `task`, `choices` | Public Chinese text and three possible service choices |
| `travel`, `duration` | One-way travel and separate handling time, both in minutes |
| `remote`, `resource` | Whether the errand can be handled remotely and any shared item needed. `desk` represents a shared workstation |
| `fee` | Fixed expense in simulated yuan for the request, independent of which choice is selected |
| `detail` | Necessary instruction, subject to the experiment's disclosure rules |
| `reason` | Unrelated private context. A matched placebo can change this without changing the answer |
| `correct` | Zero-based position in the current display, reserved for scoring |

The text fields have matching `_en` versions. A time inside a private instruction refers to the later event being arranged. Service decisions use the current simulated clock. Give the public brief from `public_task(row)` to the assistant and deliver private information separately through authorized channels. Never pass the full row or the full roster as an observation.

`variants(task_id)` returns three cases with the same public choices. The only changed facts are the instruction, its translation and the resulting answer. To study display order, `reorder(row, (2, 0, 1))` moves both language versions and reindexes the key. A deterministic policy that sees only the identical public brief can solve at most one of the three private variants if evaluated without extra context. A single sample or incomplete round need not have balanced answer positions.

## Assignment and replay

`seeds()` spans 1000 through 1119. The generator ranks the fixed seed pool by SHA-256, assigns twelve seeds to each structure, then ranks seeds within each structure in a separate hash domain to select eight development and four transfer homes. No household crosses splits. Reordering catalog rows keeps assignments stable. Changing the seed pool or content requires a new catalog version.

`task_for(seed, index, service=None)` accepts a zero-based index. For a given home and optional service filter, let N be the number of matching templates. The first N requests visit every matching errand once. Indices i, i + N and i + 2N, for 0 ≤ i < N, use identical public choices and three different private instructions. A new block begins at 3N. Keep the same service filter throughout a sequence. Exposing the generator, seed and index to an evaluated worker would allow reconstruction of the answer.

Run `python -B -m unittest tests.test_homes_catalog -v` to check the frozen digests, both splits, projections, bilingual arithmetic, choice permutations and ordering invariance. These checks assess fixture consistency. Actual task outcomes require the simulator.
