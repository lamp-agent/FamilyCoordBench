# Comparing two measurements

[CPU comparison plan](cpu-repeat.md) · [中文](cpu-repeat.zh-CN.md)

After a [fresh measurement](measurement.md), compare the two sealed directories. Start with the same repository revision and the same checkpoint files. The [comparison tool](../familycoordbench/analysis/replicates.py) uses Python 3.10+ and the standard library. It runs each selected study’s offline verifier on both sides. It never loads model weights or contacts a service.

~~~sh
python -B -m familycoordbench.analysis.replicates results runs/measurement --out runs/comparison.json
python -B -m familycoordbench.analysis.replicates results runs/measurement --verify runs/comparison.json
~~~

The default compares `instructions` and `intentions`. Each `--study` selects one experiment and replaces the default selection. To include every measured study, use the following command after both runs have sealed the extended studies.

~~~sh
python -B -m familycoordbench.analysis.replicates results runs/measurement --study instructions --study intentions --study recovery --study contacts --study forecast --out runs/all-comparisons.json
~~~

Repeat the same selection with `--verify` to recompute a saved report. Without either output option the command prints JSON. `--out` requires a new filename. The inputs are the parent directories containing the selected studies. A missing study, failed replay, changed plan, different checkpoint, template, runtime version or inference budget stops the comparison. Python and platform differences appear under each model’s `environment`.

With `--out` or `--verify`, the terminal summary includes tokenization, label ID and logit changes even when every winning letter agrees. The maximum score difference appears as `n/a` when the runs have no common calls.

## Read coverage first

A different action after a booking timeout can lead to a retry menu on only one side. Matching by line number would then pair unrelated decisions. Check `left_only` and `right_only` before interpreting agreement on shared prompts.

Within each study and checkpoint, the tool matches the exact system and user message digest and the ordered candidate letters. Log order can differ. Repeated use of a cached decision counts once. The report records plan and manifest file hashes and groups results under `studies`, then `models`. Each study and the entire report also have `totals`.

| Field | Meaning |
| --- | --- |
| `common`, `left_only`, `right_only` | Scored calls matched across runs or found only on one side |
| `same_choices`, `choice_changed` | Equal and different choices among the common calls. Up to three changes per model are identified by prompt digest, letters and selections |
| `full_choice_match` | True only with a nonempty comparison, no unmatched calls and no changed choices |
| `tokenization_changed`, `label_ids_changed` | Common calls with a changed input token digest or length, and calls with different candidate token IDs |
| `logits_changed`, `max_abs_logit_change` | Calls with any unequal candidate score and the largest absolute score difference across matched letters. The maximum is null when there is no overlap |
| `left_cost`, `right_cost` | Each run’s scored calls, logical decisions, reused choices, input and output tokens, and elapsed microseconds. These totals include unmatched calls |

Check tokenization before interpreting score differences. Exact numeric comparisons use the recorded scores without a tolerance. A score can change while the winning letter stays the same. Elapsed time includes local load and excludes model startup.

To connect a [tokenization receipt](tokenization.md) to a specific run, compare its `manifest_sha256` with the study’s `left_manifest_sha256` or `right_manifest_sha256`. Match `model_sha256` to the checkpoint and `selected_sha256["plan.json"]` to `plan_sha256`. These file digests identify which sealed inputs were checked.

Two copies of the same archive can match perfectly. `identical_manifest` flags matching study manifests. Establishing that a different team performed fresh inference requires separate evidence about who ran it, how it was run and which archives were produced.

## 中文速查

按[重新测量说明](measurement.zh-CN.md)生成新目录并封存，再用上面的命令比较。默认只比较指令选择和成员回复判读。指定 `--study` 后只比较列出的实验。工具会在两侧重放所选实验，不会启动模型。

先核对两侧独有的调用数，再看共有调用中有多少次分词、候选词元、分数或选择不同。动作分叉可能让后续菜单无法配对。总成本包含两侧各自的全部调用。即使所有选择都相同，独立复现仍需另行提供执行记录和来源。

使用 `--out` 或 `--verify` 时，终端也会列出分词、候选词元和分数差异。拿到分词核验回执后，可以把 `manifest_sha256` 与对应实验的左右两份清单摘要逐一核对。
