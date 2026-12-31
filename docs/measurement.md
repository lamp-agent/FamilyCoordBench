# Which decisions does the model make?

[中文](measurement.zh-CN.md)

Suppose an assistant gets a booking timeout. Did it check the ledger, repeat the booking, or tell a volunteer that everything was settled? A model that only reads messages never has to make that choice. The five studies below separate interpreting words from choosing actions. Each has a frozen input plan. A plan describes a method. Use the sealed logs and replay when reporting measurements.

| Study | Information and choice | Unit and endpoint |
| --- | --- | --- |
| [Instructions](../results/instructions/plan.json) | A service request and three options. Which option fits the private detail? | 25 templates per language. Get all three variants right in both orders |
| [Replies](../results/intentions/plan.json) | A single message after an invitation. Did the person agree, defer, decline or leave the question unclear? | 136 distinct messages. Compare decisions under rotation. Separate missed and false confirmations in the 144 original slots |
| [Household replay](../results/pipeline/plan.json) | A fixed coordinator uses either or both of the recorded readers | 120 homes. Count actual handoffs on service days separately from proper cancellations and escalation |
| [Recovery](../results/recovery/plan.json) | The model controls a six-action menu after a missing receipt | 20 homes. Finish cleanly both when the write succeeded and when it failed, by menu order |
| [Contacts](../results/contacts/plan.json) | The model asks two people in sequence. An exact allocator books among confirmed offers | The same 20 homes. Points lost to the best policy with the same contact budget |

The [30-day follow-up](carryover.md) changes only the first week's reply reader. From day 8, everyone follows the same rules. Compare later assignments and workloads in all 120 households using the existing reply decisions.

The [paired analysis plan](../results/reader-effects/plan.json) fixes 20 main comparisons of the two readers on controlled scripted replies. The unit is a household needing service. Languages and orders are repeated conditions. Other speech banks and changes of order test sensitivity. The two generated banks include messages of uncertain interpretation. See the [reply study](model-interpretation.md), [household design](pipeline.md), [paired analysis](reader-effects.md) and [tool studies](closed-loop.md).

## What the controls show

The [service catalog](household-catalog.md) changes the private detail three times while holding a request and its menu fixed. Each variant requires a different answer. Each checkpoint sees 600 prompts, comprising 25 templates in Chinese and English, three presentations and four views.

* The original and rotated presentations move the options from ABC to BCA. Scoring converts the chosen letter back to the option text. One correct answer per template can come from a fixed position.
* The rewrite changes the system instruction only. The request and choices stay in their original order. `all_nine` requires all variants in all three presentations.
* The fourth view hides the detail. One decision is reused for all three targets. Any valid choice earns exactly one of three points by construction. This checks balance, and supplies no evidence of reasoning from a hidden instruction.

Each complete run has **6,000** instruction decisions and **2,720** reply decisions. The household replay applies them in **46,080** configurations of a single simulated day. Each of 32 policies contributes 1,152 service and 288 nonservice observations. Exact action sequences can share a replay. A repeated lookup incurs no new model call.

The two closed-loop studies use four of the ten checkpoints. The simulator executes each choice before showing the next menu. Identical prompts and candidate labels within a study and checkpoint reuse a choice. Each model has 80 recovery episodes and 1,280 contact episodes. See [costs, reuse and planning boundaries](closed-loop.md).

The household sample can favor one menu position even when the instruction study is perfectly balanced. A coordinator that always picks the middle option in the household display serves 78 of 192 cases with scripted replies. That is 40.625% with equal household weights and 36.97% with equal template weights. See [position controls](shortcuts.md). The same households appear in both languages.

## Check the design offline

Run from the source directory with Python 3.10 or newer. No model or network is needed.

~~~sh
python -B verify_local.py --scope design
python -B -m familycoordbench.experiments.measurement verify results --pilot --transfer
~~~

These commands rebuild all five plans, the paired analysis plan, the fixed recovery controls and the two transfer designs below. They verify 1,800 earlier instruction decisions in [three pilot logs](../results/instruction-pilot/binding.json). The pilot associated each file with its model. Every row in the new measurement also binds the model metadata. The pilots remain separate and never fill in missing measurements. Once both are available, compare their tokenization fingerprints, selected letters and logits with the following command.

~~~sh
python -B -m familycoordbench.experiments.repeat verify results/instruction-pilot results/instructions
~~~

This last command requires the comparison manifest in `instruction-pilot`. If the revision only has `binding.json` and the three original logs, wait for all repeated decisions. To make your own comparison, copy the original pilot directory to a fresh location and use `repeat seal` there with your repeated instruction directory. Both measurements must use identical runtime metadata. Keep the reference unchanged.

## Measure again

For the extended run, append `--transfer` to **every** command in this section, starting with `prepare`. It adds [recipient selection](forecast-selection.md) for the four tool models and [within-household instruction changes](crossed.md) using recorded choices from all ten. Only recipient selection needs additional model calls. Its menus are frozen before those calls. Without the flag, the core design stays unchanged.

Use a separate checkout with the [pinned model files and CPU runtime](checkpoints.md). Review upstream terms before obtaining model files. The new run uses the same public synthetic messages. It will take time even with all weights already present. No command below downloads a model or calls a remote service.

~~~sh
python -B -m familycoordbench.experiments.measurement prepare runs/measurement
python -B -m familycoordbench.experiments.measurement run runs/measurement smol360
~~~

Run the second command once for each remaining alias, one at a time. They are `qwen2_05`, `qwen05`, `qwen3_06`, `qwen15`, `smol17`, `qwen3_17`, `phi3mini`, `qwen3b` and `qwen3_4`. The schedule selects the applicable studies for each. For an interruption, reuse the same command and environment. It checks recorded prefixes. Keep inconsistent or truncated logs for inspection and use a fresh directory for a new measurement.

~~~sh
python -B -m familycoordbench.experiments.measurement seal runs/measurement
python -B -m familycoordbench.experiments.measurement replay runs/measurement
~~~

`seal` stages derived files in temporary storage, checks existing files before reuse and verifies each finished study. `replay` reads the new measurement without loading model weights. The coordinator and paired analysis use the newly sealed inputs under the same root. A different root never overwrites the published results.

Each choice compares the scores for distinct single-token labels, takes the first maximum and resets context on the next call. Logs record templates, model pins, prompt and token digests, label IDs, scores, input counts and elapsed time. There are zero generated tokens. This removes the option of producing prose, so invalid text generation cannot be measured here. An inconsistent record blocks sealing. A poor legal decision remains in the score. Timings include local machine load and exclude model startup. Use a fresh model execution to check tokenization or logits independently. A saved-log replay checks the consequences of the recorded scores.
