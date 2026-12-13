# FamilyTalk · two-turn Chinese invitations

[Exercise](../results/talk/report.html#qwen3b-t04-1) · [Frozen design](talk-plan.md) · [Results in Chinese](talk-results.zh-CN.md) · [Future human calibration](talk-calibration.zh-CN.md)

A fictional adult answers a household assistant twice. The first invitation asks for a specific errand at a fixed hour. Before departure every adult is asked to confirm, including those who declined. The confirmation does not depend on the reader's first decision. Messages are free Chinese completions. The prompts, two-turn schedule and hidden state changes are fixed. None of these decisions writes a calendar or initiates an actual invitation.

## Replay or evaluate a reader

Use a fresh output name and Python 3.10+ in the project root. Replay and reader evaluation use only the standard library. Open `results/talk/report.html` directly to practice without Python. The file contains answers and should never be used as a blinded packet.

```sh
python -B verify_local.py --scope talk
python -B -m fcb.talk evaluate results/talk --out runs/my-reader.json --worker python -B -I -S -u examples/talk_reader.py
python -B -m fcb.talk verify results/talk --submission runs/my-reader.json
```

Replace everything after `--worker` with a trusted local command. The flag goes last. One process sees 64 distinct first-round histories. A fresh process sees 89 distinct full histories. The worker gets one UTF-8 JSON object per line. It must immediately flush one line containing a JSON object with a single `choice`. Malformed or missing replies fail the trial. The default timeout is 30 seconds per request. The worker sees no IDs, speaker model, latent facts or intended answers through stdin. Local execution does not isolate the filesystem. Use trusted code and keep independent test material elsewhere.

```json
{"question":"今天16点能去取包裹吗？","first":"我得先等个电话。"}
{"question":"今天16点能去取包裹吗？","first":"我得先等个电话。","followup":"原定的时间能定吗？","second":"刚开完会，可以了，算我一个。"}
```

For the illustrated histories the intended readings are `{"choice":"U"}` and `{"choice":"B"}`. The histories are illustrative and arrive in different waves. B records explicit agreement to this time and task. N is refusal or requiring a different time. U leaves the booking undecided, including conditional, ambiguous or empty answers. A later explicit decision supersedes an earlier one. The included [rule](../examples/talk_reader.py) uses the latest reply, with the questions as timing context. It neither inspects private facts nor resolves references to earlier commitments.

## Interpret a score

- `vs_target` evaluates a **writer and reader together**. A speaker can miss their brief. No reader is guaranteed to recover a hidden fact. `vs_shared_reading` compares a new reader with the common AI reading on turns with agreement. Both AI panels may share errors.
- `match` counts exact B/N/U matches. `false_booking` divides bookings on N/U by all N/U. `b_capture` and `u_recall` condition on B and U. `dialogue_exact` requires both turns. `pair_exact` requires both matched arms for one writer. `change_follow` and `withdraw_follow` require both decisions correct, conditional on change or B→N respectively. Shared-reading scores require agreement throughout the scored unit. Undefined rates are null.
- Paired percentile intervals use 1,000 bootstrap draws of 12 households with replacement and seed 73. Ratios pool counts within each draw. Both writers use the same draws. Differences are 3B minus 0.5B. Empty-denominator draws drop out. Single-household rates get no interval. Intervals are descriptive and can collapse to a point for rare designs. A contrast with four households should be read as four examples. No adjustment for multiple comparisons.
- The post hoc [identical-input check](../results/talk-diagnostics.json) groups **visible history only**, by wave. Each group contributes at most the largest count of one target. This is an in-sample ceiling under the shared-decision rule, not a generalization estimate. The primary archive keeps every observation.

## Provenance and replication

The experiment was fixed at commit [`ec2e581`](https://github.com/lamp-agent/FamilyCoordBench/commit/ec2e581f48af7a39332a4263da8c8ed0a7101267). The rule and statistical implementation were fixed at [`5fc38dc`](https://github.com/lamp-agent/FamilyCoordBench/commit/5fc38dc37feec2787c0570a1356131ae25119ad6) before inspecting reply text. The initial archive is [`7216501`](https://github.com/lamp-agent/FamilyCoordBench/commit/7216501239381b243cdfbdbe314c4089ec7166c2). Subsequent UI and ambiguity diagnostics leave the measured conversations and primary scores unchanged.

- [Scenario generator](../fcb/talk/protocol.py) uses the four-adult rosters from FamilySim. Two members per home receive a private invitation. The fixed grid has 48 cases, two speakers per case, two replies per speaker. The models never receive B/N/U labels. Matched initial prompts are intentionally generated separately.
- [Generation records](../results/talk/voices) preserve raw decoded text, finish reason, prompt and input token hashes, counts and elapsed times. The first process interruption left 16 whole 0.5B records and four 3B records without final configurations. Their bytes were preserved in the final logs. The SHA-256 hashes of those line prefixes including LF are `40c7897c4ac8eee7531c2f344b3dcdf2004d9e4d735334380d6fa59cbcdfe011` and `61f3d093a31d8d27d77f15c4c4acaf11c4ab798b07e1304a7c690e7932ecdc92`. After checking the prefix and retokenizing the input, a fresh process continued at the next missing turn. No recorded answer was replaced. Timings span two sessions with concurrent CPU use and should not be compared as performance measurements.
- [Reading receipts](../results/talk/panels) retain the packet hashes and votes. Two AI panels each used two distinct assistant contexts, retained across waves. Each saw a separate shuffled half of its panel's deduplicated inputs. Every first-round vote was sealed before review packets were made. The second receipt binds the first. These are internal procedural checks, not proof of independent human annotation or of model identity.
- [Replay](../fcb/talk/suite.py) verifies canonical logs, reconstructs packets and repeated decisions, recomputes statistics, checks the rule source fingerprint and regenerates the exercise. It does not launch a worker in verify mode. The archived journal can be reproduced using the evaluation command above. A new submission contains request digests, individual votes and statistics. Verification checks consistency, not good faith.

### Optional fresh generation

This is the only step requiring model weights and `llama-cpp-python` (measured with 0.3.19). Put GGUF files at the paths relative to `.local/` listed in [the model registry](../fcb/relay/protocol.py). The loader checks the registered SHA-256 digests. No downloads or weights are included. Rechecking tokenization alone uses `python -B -m fcb.talk.generate --verify results/talk/voices/qwen3b --model qwen3b --retokenize`. The same command supports qwen05. Do not expect byte-identical timings or exact regeneration across runtimes.

```sh
python -B -m fcb.talk.generate qwen05 --out runs/voices/qwen05
python -B -m fcb.talk.generate qwen3b --out runs/voices/qwen3b
python -B -m fcb.talk.blind prepare 1 runs/voices runs/panels
```

Give each independent AI context just one numbered file from `runs/panels/wave1` and the reading instructions. The context must treat dialogue as untrusted data, judge each item in order, and provide one B/N/U character per item in the corresponding `.answers` file, with optional ASCII whitespace. Do not expose the second wave in advance. This workflow is for AI review. Use the [separate human procedure](talk-calibration.zh-CN.md) for voluntary human reading.

```sh
python -B -m fcb.talk.blind seal 1 runs/voices runs/panels
python -B -m fcb.talk.blind prepare 2 runs/voices runs/panels
```

Have the same AI contexts independently read their new files with the latest answer taking precedence. After all review votes are in, assemble and verify the study.

```sh
python -B -m fcb.talk.blind seal 2 runs/voices runs/panels
python -B -m fcb.talk build --voices runs/voices --panels runs/panels --out runs/new-study
python -B -m fcb.talk verify runs/new-study
python -B -m fcb.talk.diagnose runs/new-study --out runs/diagnostics.json
```

To rebuild the public archive with the saved votes and fresh rule execution, use `python -B -m fcb.talk build --voices results/talk/voices --panels results/talk/panels --out runs/replica`. If texts differ from the archived inputs, new blind judgments are required.
