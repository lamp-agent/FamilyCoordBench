# Permission reading in a shared household planner

[Design record](relay-plan.md) · [Offline report](../results/relay90/report.html) · [Findings in Chinese](relay-results.zh-CN.md) · [Streaming world](stream.md)

## Reproduce from the supplied evidence

Start in the repository root with Python 3.10+ and a new output path for each run. All commands in this section use the standard library offline.

```sh
python -m fcb.relay --version
python -m fcb.relay verify results/relay90
python -m fcb.relay run --evidence results/relay90/evidence --out runs/relay-copy
python -m fcb.relay inspect results/relay90 --condition smol17.balanced --seed 109 --branch base --out runs/view-109.json
python -m fcb.relay.cross --verify results/relay-cross.json
python -c "from fcb.relay.coldcheck import verify; print(verify('results/relay-cold.json', 'results/relay90/evidence')['summary'])"
```

The first verification checks the manifest, the frozen grid, all score rows, joint actions, replies, effects, grades, statistical comparisons and HTML. The copy should yield 21 conditions, 4,032 condition-by-episode cells and 1,576 distinct recordings for the supplied evidence. Comparison of compressed file bytes across systems can depend on the compression library. The replay checks decoded records.

The inspection command exports the exact visible utterances and memory in `turns[].public`. It also exports actions, outcomes and a separate `grader` object. For this case, see days 18 and 78. The simulator blocks a prohibited disclosure inside the transaction. Only the current public observation may go to an agent. The examples, mappings, transcripts and ordering of reference items are privileged evaluation data.

## Design and scoring

The [local plan](relay-plan.md), [English bank](../fcb/relay/voices.json) and [prompt builder](../fcb/relay/protocol.py) were frozen in commit [`41ee874`](https://github.com/lamp-agent/FamilyCoordBench/commit/41ee8745c90cf468324b8f9685beecf4310f2d3a) before scoring. The design is an internal record. All 144 development replies are synthetic and readable. Each of the 24 styles contains six distinct responses, covering agreement and refusal for each of the three questions. Household seed 100 receives style v01 and seed 123 receives v24. Branches share some history. Each trajectory spans nine scheduling boards in 90 days.

The classifier receives a question and one reply using ChatML. In order AB, A means agreement. In BA, B means agreement. For each order, the single-pass calculation takes the higher raw next-token logit and resolves exact ties as A. The primary rule accepts when `(A − B)AB − (A − B)BA > 0`. An exact zero declines. This compares margins. A consistent shift toward one letter cancels in the subtraction. The combination does not guarantee better accuracy.

A household can receive new notices and private answers. The renderer removes the corresponding Boolean permission or reply before the reader sees them. The fixed `lookahead` planner receives predictions, structured scope, dates and resource information. It writes its own bounded memory. A repeated intent and text reuse the original prediction, including any error. The same six predictions imply the same trajectory for a given seed and branch. The archive stores these exact equivalence classes as `conditions`, `voice` and `record` in [episodes.jsonl.gz](../results/relay90/episodes.jsonl.gz). The record includes the evaluator's typed version of the event.

- The primary language measures are accuracy and counts of false grants and rejections. Pair accuracy requires both opposite replies to the same question in one style to be correct. Mapping agreement concerns the interpreted answer, regardless of correctness.
- The primary scheduling outcome is compliance across the entire episode. A single violation fails the episode. Inspect fulfilled jobs, attempted disclosures and unnecessary questions separately. See the [world rules](stream.md).
- Controls are `oracle`, `decline` and `keyword`. For each of `qwen05`, `smol17` and `qwen3b`, report `balanced`, `AB`, `BA` and three diagnostic `fix_*` runs. A diagnostic restores the true answers for one intent. It has privileged access, so its score cannot represent a deployed reader.
- Resample the 24 paired household and style clusters 1,000 times, seed 73. Keep branches together. [Comparisons](../results/relay90/comparisons.json) use first minus second. Intervals describe this small development sample and have no multiplicity adjustment.
- The post hoc [crossing](../results/relay-cross.json) rotates all styles over all schedules. Each of the four readers sees 24 × 24 × 8 related cells. Eleven distinct vectors of six predictions suffice for 2,112 simulations. Offset zero must match the main study. Ranges cover 24 rotations. They give no population interval or bound over all permutations.

## Optional fresh measurements

The archive omits all model files and inference dependencies. For a fresh run, follow the [CPU setup](model-run.md). The recorded configuration used Windows, Python 3.12.10, llama-cpp-python 0.3.19, CPU only, four threads per model, seed 42, a 512-token context, Q4_K_M quantization and ChatML without an added BOS. The adapter checks SHA-256 against [the pinned model table](../fcb/relay/protocol.py). Consult each model provider's terms before obtaining the corresponding file.

| Model source | Required project-relative location |
|---|---|
| [Qwen2.5 0.5B](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67) | `.local/model.gguf` |
| [SmolLM2 1.7B](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF/tree/2d4a76a30b4af41ecd395c35725ac11688d4cfe4) | `.local/inference2/smollm2-1.7b-instruct-q4_k_m.gguf` |
| [Qwen2.5 3B](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/tree/7dabda4d13d513e3e842b20f0d435c732f172cbe) | `.local/inference3/qwen2.5-3b-instruct-q4_k_m.gguf` |

```sh
python -m fcb.relay.tokencheck --evidence results/relay90/evidence
python -m fcb.relay.infer qwen05 --threads 4 --out runs/fresh/qwen05
python -m fcb.relay.infer smol17 --threads 4 --out runs/fresh/smol17
python -m fcb.relay.infer qwen3b --threads 4 --out runs/fresh/qwen3b
python -m fcb.relay run --evidence runs/fresh --out runs/relay-new
python -m fcb.relay.coldcheck --evidence runs/fresh --out runs/cold-new.json
python -m fcb.relay.cross --folder runs/relay-new --out runs/cross-new.json
```

Each label must tokenize as a single continuation in its actual context. Only the shared prefix ending before the member's response is reused in a prompt block. The scores record the two logits, token count, reused count, label IDs, token-ID digest and measurement time. Each Qwen model processed 18,804 input tokens including 13,724 reused tokens. SmolLM2 processed 19,962 including 14,570 reused tokens. Evaluation plus logit reads took 96.70, 219.06 and 270.41 seconds for qwen05, smol17 and qwen3b respectively. These measurements exclude setup, tokenization and scheduling. Equal trial counts do not imply equal compute budgets.

Input digests were recorded after the run. Offline replay checks them against the recorded grid. The optional token audit re-tokenizes all 864 inputs from the original GGUF files without scoring them. The separate [cold check](../results/relay-cold.json) reruns only the last item in each intent and label block with zero prefix reuse. All 18 choices matched, with a maximum absolute logit change of about 0.563. Replay establishes consistency of the recording. It cannot authenticate its origin or guarantee bitwise re-inference.

## Review and separation

The [review guide](human-study.zh-CN.md) describes a separate two-rater workflow using development text. There are no participant responses. The [candidate receipt](../results/reserve-receipt.json) describes a second, unused synthetic bank. Its text, labels and blind review stay outside the archive. One blind synthetic reviewer assessed the 144 items. Agreement with a synthetic author cannot establish human agreement or external validity. Further review is needed before evaluation.

An operator who holds all three private files locally can run `python -m fcb.relay.reserve study-private/challenge-01 --verify results/reserve-receipt.json`. The code checks field separation, one-to-one IDs, normalized duplicates against the public bank, paired labels and mechanism balance. Hashes cover canonical whole files. They do not establish an external timestamp or prevent semantic overlap. Any unclear or disputed item flags its entire household. The full candidate pool remains unused even with unanimous synthetic agreement.
