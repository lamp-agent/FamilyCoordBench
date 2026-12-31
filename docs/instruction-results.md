# The same score can hide different decisions

[中文](instruction-results.zh-CN.md) · [Study design](measurement.md) · [Recorded decisions](../results/instructions) · [Scoring plan](../results/instructions/plan.json)

If a family member asks for six books, does the assistant still choose six when the menu changes? Qwen2.5-0.5B-Instruct answered 63 of 150 requests correctly in each order. Only **22** of those answers were correct in both. The change in order cost 41 correct answers and recovered 41 others.

| Menu | A | B | C | Correct letter |
| --- | --- | --- | --- | --- |
| Original | 4 books | 6 books | 8 books | B |
| Rotated | 6 books | 8 books | 4 books | A |

The displayed letters stay put. The first option moves to the end. Following the request requires choosing a different letter. The same letter would always select a different option.

## Ten local checkpoints

Each of 25 templates has three private instructions, one for each option. The trial repeats in Chinese and English. That gives 150 paired decisions and **50 template–language groups**. The planned endpoint is **All six**, the number of groups where the model followed all three instructions in both orders. **All nine** also requires all three to work under a rewritten system message with the original menu.

| Checkpoint | Original | Rotated | Lost | Gained | Both right | Both wrong | Same letter | Same option | All six | All nine |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| qwen05 | 63 | 63 | 41 | 41 | 22 | 46 | 79 | 44 | 2 | 1 |
| smol17 | 63 | 67 | 35 | 39 | 28 | 48 | 83 | 42 | 3 | 1 |
| qwen3b | 96 | 99 | 22 | 25 | 74 | 29 | 35 | 92 | 12 | 11 |
| qwen2_05 | 65 | 66 | 35 | 36 | 30 | 49 | 79 | 54 | 5 | 4 |
| smol360 | 47 | 52 | 47 | 52 | 0 | 51 | 144 | 4 | 0 | 0 |
| qwen15 | 77 | 79 | 29 | 31 | 48 | 42 | 56 | 76 | 10 | 9 |
| phi3mini | 103 | 101 | 16 | 14 | 87 | 33 | 30 | 111 | 15 | 14 |
| qwen3_06 | 70 | 66 | 43 | 39 | 27 | 41 | 101 | 39 | 4 | 3 |
| qwen3_17 | 99 | 87 | 25 | 13 | 74 | 38 | 40 | 98 | 12 | 11 |
| qwen3_4 | 119 | 109 | 23 | 13 | 96 | 18 | 26 | 111 | 19 | 16 |

- **Original** and **Rotated** count correct choices out of 150. Lost, gained, both right and both wrong partition the same 150 pairs. These transition counts are a descriptive follow-up to the planned comparisons.
- **Same letter** and **Same option** count repeated letters and repeated meanings respectively. They need not add to 150. The letter and its meaning can both change. Two wrong choices can refer to the same item.
- **All six** and **All nine** count groups out of 50. The two languages share templates. Treat these as paired checks on public requests. [Checkpoint names and files](../familycoordbench/experiments/checkpoints.py) follow the order in the plan.

For example, Qwen3-4B answered 119 of 150 original prompts correctly, kept 96 correct after rotation and passed 19 of 50 groups. Sixteen groups survived the additional rewrite. SmolLM2-360M-Instruct repeated the letter in 144 pairs and selected the same option in four. Its 47 original and 52 rotated correct answers had no overlap.

## What the experiment measures

Each choice comes from the highest next-token score among A, B and C. The assistant already has permission. No one has to be contacted and no booking is written. These results measure how a checkpoint uses the supplied text. The [household replay](pipeline.md) evaluates what a coordinator does with a choice.

The order of the three targets balances the answer positions. Removing the private detail leaves the same input for three different targets. Reusing its single answer necessarily gives one correct choice out of three. It supplies no evidence that the checkpoint inferred the missing fact.

The ten runs used 6,000 scored prompts, including masked controls, and 583,582 input tokens. Recorded inference times sum to 11,264 seconds. They include different machine loads. Use [per-model counts and times](../results/instructions/results.json) for resource planning. The settings use six CPU threads and a 512-token context. There were no free-form output tokens.

## Check the numbers

From the source root, run the following commands with Python 3.10 or later. They use saved choices and do not require model files.

~~~sh
python -B -m familycoordbench.analysis.rotation
python -B -m familycoordbench.analysis.rotation --language en
python -B -m familycoordbench.analysis.rotation --language zh
python -B -m familycoordbench.experiments.repeat verify results/instruction-pilot results/instructions
~~~

The [recount](../familycoordbench/analysis/rotation.py) first runs the archive checks. It then reconstructs the menus from the catalog, reads each letter from the saved scores and compares the selected text with the requested text. This second calculation checks every original score group. Each language separately has 75 pairs and 25 groups.

The first three pilot checkpoints were measured again with runtime metadata bound to every row. All 1,800 pairs agreed in tokenization, scores and choices. The [pilot comparison](../results/instruction-pilot/results.json) is separate from the 6,000 measured prompts. To repeat inference or [check tokenization](tokenization.md), obtain the [specified files](checkpoints.md).
