# Check the tokenization of a recorded decision

An answer such as `A` must add exactly one token after the rendered assistant header. Looking up `A` in isolation can give a different ID. This optional audit rebuilds each displayed prompt, appends every allowed letter in turn and checks the result against the saved decision.

## Run locally

Use a source checkout, Python 3.10 or newer, the [pinned GGUF file and recorded llama-cpp-python version](checkpoints.md). Keep the public member replies in the checkout for the intentions study. Run from the checkout root. Pass the parent of the study folders as the first argument.

~~~sh
python -B tools/check_tokenization.py runs/measurement --model qwen05 --complete
~~~

To inspect a single study or use a different directory of already verified weights, specify both locations explicitly.

~~~sh
python -B tools/check_tokenization.py results --model qwen3_06 --study instructions
python -B tools/check_tokenization.py runs/measurement --model qwen05 --model smol360 --study contacts --weights runs/weights --complete
~~~

The tool reads the local file to check its byte count and SHA-256, then opens one vocabulary at a time with `vocab_only=True` and zero GPU layers. It runs offline. It never scores logits, generates answers, fetches weights or edits study files.

## Choose the records

| Study | How the visible prompt is reconstructed | Candidate letters |
| --- | --- | --- |
| `instructions` | Original, rotated and rewritten requests, including the detail-free controls | ABC |
| `intentions` | The exact stored or scripted reply, language and option order | ABCD |
| `contacts` | The starting menu and the remaining contacts after the first reply | ABCD, then ABC |
| `recovery` | The current receipt, observable booking state and remaining action budget after each saved choice | ABCDEF |
| `forecast` | The anonymous probabilities, agreement costs and requested objective | ABC |

All [ten checkpoints](checkpoints.md) support the first two studies. The other three use `smol360`, `qwen05`, `qwen15` and `qwen3b`. Repeat `--study` to request a subset supported by every selected model. The earlier instruction pilot has a separate [repeat comparison](measurement.md).

By default, the tool checks available logs for the selected model. An unsealed run may have a prefix of whole records. Stop the writer before checking it. A prefix reports `"complete": false`. Empty logs, truncated lines, extra decisions and incomplete sealed logs fail. With `--complete`, each applicable study with a plan under the supplied root must have a complete log, unless `--study` narrows the selection. Specify a study explicitly to require its presence.

## Read the report

Each model produces one JSON line. For each study, `records` counts saved inferences. When a study reuses a decision across simulated outcomes, its input tokens count once. The report lists the token IDs observed for each letter, the template and its source digest, the BOS setting, the library version and the total input tokens.

Keep this JSON line with the measurement. Three fields identify the checked files using SHA-256 of the exact file bytes.

| Field | What to match |
| --- | --- |
| `model_sha256` | The verified local GGUF file |
| `selected_sha256` | A digest for each of `plan.json`, the selected checkpoint’s `metadata.json` and its `responses.jsonl` or `decisions.jsonl` |
| `manifest_sha256` | The study’s `manifest.json` file, or `null` before sealing |

The tool checks the selected files again after inspecting the tokens. If the files or seal change during the check, stop the writer and rerun the audit. For a sealed run, use the manifest digest to match this receipt to the corresponding side of a [measurement comparison](replicates.md).

The audit verifies the plan and model binding, checks the ordered role messages and rendered UTF-8 bytes, and compares the token count, token-sequence digest and candidate IDs. Each candidate must preserve every prefix token and add a distinct final token. The declared template digest follows the [runtime](local-inference.md), including its representation of a missing template as JSON null. The rendered prompt follows the benchmark's explicit template.

`sealed` indicates that the study has a manifest. In that case the tool also checks the selected model's metadata, decision log and study plan against the manifest. Use [measurement replay](measurement.md) for the complete archive and derived outcomes. Rechecking numerical logits requires a fresh inference run. A mismatch stops the audit and leaves the original records available for inspection.
