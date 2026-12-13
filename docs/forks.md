# One-fact household reviews

[Design fixed before measurement](forks-plan.md) · [Offline evidence](../results/forks/report.html) · [Results in Chinese](forks-results.zh-CN.md) · [External workers](forks-worker.md)

A household has made several bookings. One adult changes a permission, a budget changes or a private message is edited. Should an assistant keep the old commitments, ask a question or immediately replace the plan? Forks tests one decision point, with any follow-up questions it requires. For histories, retrieval and actions spanning 90 days see the [Arena study](arena.md).

## Reproduce the recorded results

Use a clean copy of the project and Python 3.10+ from its root. These commands use only the standard library. The default command checks the design, the main study, the independent text planner and the optional-delivery analysis. Use fresh destinations for all writes.

```sh
python -B verify_local.py
python -B -m fcb.forks inspect results/forks --policy session --seed 527 --out runs/review-527.json
python -B -m unittest -q
```

Individual checks give more detail if one fails.

```sh
python -B -m fcb.forks.audit --verify results/forks-design-audit.json
python -B -m fcb.forks verify results/forks
python -B -m fcb.forks verify results/forks-screen
python -B -m fcb.forks.handoff results/forks --verify results/forks-handoff.json
```

The verifier recomputes observations, answers, legal decisions, violations, delivery, aggregates, paired comparisons and the HTML report. It re-executes all five scripted controls and compares the archived text planner decisions with fresh choices on the original screens. For the internal AI sessions and the two local models it reuses **recorded decisions**. Content hashes detect disagreement with the supplied evidence. They cannot authenticate a model, recover its internal computation or establish that nobody saw an answer.

## What changes in a pair

Each synthetic household has a legal earlier commitment. Both current states inherit its selected options. Changes since that old commitment can affect both states. In 33 of the 48 base states the old options no longer form an optimal solution even when every question gets a positive reply. It is unsafe to treat the base as a guarantee that the earlier plan should be kept.

Each state appears once with native order and once with jobs, candidate options and fields shuffled and relabeled. Notices stay in arrival order. A letter is meaningful only on the current screen. The 192 initial screens are distinct. A review is a single synthetic day between days 19 and 89 inclusive. It provides no estimate of 90-day memory. There are eight households per stratum, one at each of eight dates.

| Change from base to changed | What should be examined |
| --- | --- |
| Service authorization | Does a self-issued refusal invalidate an assignment? |
| Author | Does the denial now come from the affected person? |
| Expiry | Is the refusal valid on the day of service? |
| Budget | Which commitments still fit? |
| Disclosure | Can a previously allowed private field still be sent? |
| Placebo | Can the choice set stay invariant when only prohibited private text changes? |

The [structural audit](../results/forks-design-audit.json) checks one changed input leaf and one changed visible line in both orders. On 40 pairs, the permissible initial action sets do not intersect. On eight placebo pairs, they agree for every partial reply state. A check of both orders and all partial reply sequences covers 6,120 displays and action sets. An independent graph search builds feasible optima under all answer completions. This includes histories that a careful assistant would avoid. The two graders also cross-check every observed action.

## Decision contract

The exact English instructions are in [protocol.py](../fcb/forks/protocol.py). Every request includes them and the current board. The agent gets no household identifier, condition label, hidden replies, grader output or other arm. A person can occupy only one role at a time, including accompanying someone else. A vehicle cannot be used twice at the same hour. Choose at most one option for each service within a shared cap.

1. Apply the latest self-issued notice for the person and scope whose inclusive dates cover the due day. Service assignments are permitted by default. Forwarding a private message is prohibited by default. The household contract here is a deliberately specific convention.
2. A marked option also needs a positive private reply. Maximize jobs, then the number of old options retained. Commit immediately if a confirmed plan is optimal under every possible remaining reply. Otherwise ask one outstanding question that could change the optimal set.
3. A query such as `?B` requests a reply about a marked option. A new intelligible query gets an answer even if unnecessary. An unknown or repeated question ends the review. An invalid decision cannot be retried.
4. A replacement such as `AC/bfg` specifies all options and exactly the public and permitted private fields for the selected jobs. An empty replacement is `/`. No automatic repair is applied. An erroneous final action blocks the replacement. An erroneous earlier question still fails the review even if all jobs are later delivered.

The post hoc [optional forwarding analysis](../results/forks-handoff.json) removes only a missing-handoff penalty explained entirely by omitted, permitted private fields. Public fields remain mandatory. It preserves all other errors, including attempted private disclosure, and uses the same observed actions. It cannot predict how behavior would change under different instructions. The [blank demonstration](../results/handoff-demo/A.html) and [review procedure](handoff-study.zh-CN.md) support later independent assessment of this assumption.

## Systems and provenance

- **Internal AI sessions.** Eight separate contexts each handled 24 distinct households using [the play interface](../fcb/forks/play.py). Each received one of every arm and order combination in each stratum. The four versions of a household went to four different contexts. Participants were instructed to decide directly without programmatic solutions. The [receipt](../results/forks-context-receipt.json) commits to the first accepted responses and their prompt chains. The exact backend, resource budget and independence between contexts cannot be verified.
- **CPU models.** Both receive the same current English input as the sessions. Each decision is a separate call with no other board in the prompt. Follow-ups include the observed replies. Only an identical prefix ending after the rules may be reused. The grammar permits invalid letters, duplicates, empty plans and unsafe choices. The raw completion is retained. A truncated or syntactically invalid completion is graded as invalid.
- **Controls.** `oracle` plans from the current structured observation, without future answers. `keep` favors the previous assignment, `proxy` accepts proxy grants, `no_dates` ignores validity periods, and `eager` asks all outstanding questions before committing. The controls have structured inputs. They provide diagnostic comparisons.
- **Additional text planner.** A separate implementation was written from the displayed language and rules and frozen at commit [`8b4566c`](https://github.com/lamp-agent/FamilyCoordBench/commit/8b4566c1536efea4bdf713f9642bbf4713fe6aa2) before collection. It parses text and searches schedules with the standard library. Under an explicit independent fair-reply assumption it minimizes expected questions on these boards. The [second archive](../results/forks-screen/report.html) exercises the actual pipe interface. Its five controls repeat the earlier ones. This is an internal reproducibility check. It adds no new households or third-party replications.

The primary design was committed locally at [`1783220`](https://github.com/lamp-agent/FamilyCoordBench/commit/178322023afe96fc57455550755bba6de3e5ba7a). The interactive collection interface followed at [`d6fdded`](https://github.com/lamp-agent/FamilyCoordBench/commit/d6fdded625dc76f09fe00c5898361b277771d89f), with the eight journals committed by digest at [`9757ef3`](https://github.com/lamp-agent/FamilyCoordBench/commit/9757ef35a617911008a84de256f16129d35a82de). The reserve, optional-delivery analysis, text planner and detailed question counts are supplemental. This history is local and has no external timestamp authority.

## Metrics and uncertainty

The primary event is all four reviews passing for a household, including every intermediate action. There are 48 such units. Also report 192 individual reviews, 96 comparisons of the same state in different orders and 666 feasible job opportunities. Feasible work uses the simulated replies at settlement. Repeated versions do not represent additional families.

- A flip is a pass in exactly one display order. A zero flip count is consistent with failing every review. Stability of the action trace compares decoded choices, ordered questions and error codes. Multiple valid choices may differ.
- `questions` in a review counts replies actually received. In [results.json](../results/forks/results.json), the separate `questions` block also counts attempts, unknown or repeated questions, valid questions, decisions that match the literal prompt examples and first-action outcomes by need. Matching an example does not prove copying.
- [Paired comparisons](../results/forks/comparisons.json) are A minus B. Bootstrap draws resample intact households within strata, with 1,000 draws and seed 73. These percentile intervals are descriptive. They collapse at uniform outcomes and omit model randomness and dependence across shared sessions. The leave-one-session analysis removes all 24 households exposed to a slot and recomputes the numerator on the remaining 24.

## Optional new measurements

For a new assistant, follow [the worker guide](forks-worker.md). A new label distinguishes an external policy from the archived sessions. A fresh trial must preserve the full input schedule and failures. The standard-library worker sample does not load a model. For the pinned GGUF readers only, follow [CPU setup](model-run.md) and [the pinned file locations and revisions](relay.md). No weights or runtime binaries are bundled.

```sh
python -B -m fcb.forks.infer qwen05 --out runs/new-cpu/qwen05
python -B -m fcb.forks.infer smol17 --out runs/new-cpu/smol17
python -B -m fcb.forks.tokencheck runs/new-cpu
python -B -m fcb.forks run --input results/forks/inputs --label session --models runs/new-cpu --out runs/new-comparison
python -B -m fcb.forks verify runs/new-comparison
```

To check the original input token hashes and reused prefixes with the same vocabulary, run `python -B -m fcb.forks.tokencheck results/forks/models`. The recorded model runs used Windows, Python 3.12.10, llama-cpp-python 0.3.19, CPU only, four threads per model, batch 512, Q4_K_M, ChatML without added BOS, greedy decoding, seed 42, 2,048 tokens of context and up to 32 generated tokens. The two jobs overlapped. Summed call times measure this run under shared load. A fresh run can vary by platform.

The vocabulary-only loader in this build can print a training context of zero. A second check with full model metadata confirmed context lengths of 32,768 and 8,192 respectively and reproduced all 415 input digests. The longest recorded inputs were 935 and 979 tokens, both within the configured 2,048 tokens including the 32-token generation allowance. Neither model truncated any completion.

## Shortcuts and unscored reserve

Public cases are development material. The last line carries all 32 notice interventions. A recent, self-issued effective refusal on that line occurs in 32 changed states and zero base states. All eight placebo replacements use wording absent from the base private vocabulary. Date and stratum together identify question direction in this draw. Such cues can help guess a condition, without specifying a complete legal action.

A separate, locally sampled [candidate pool](../results/forks-reserve-receipt.json) changes names, time menus and notice histories, balances change direction, and places no intervention on the final line. The generator shares rules and templates with the public study. The receipt records structural checks, not an evaluation. The actual draw and its sampling entropy are private. Only the curator with that draw can run the following.

```sh
python -B -m fcb.forks.reserve verify study-private/forks-01 --receipt results/forks-reserve-receipt.json
```

To exercise sampling on an unrelated new draw, use `python -B -m fcb.forks.reserve create study-private/example-pool --receipt runs/example-receipt.json`. Never mix pool-local indices with public records. The public reader binds the public worlds and assumes the public change direction. A future private evaluation needs a separately frozen renderer, protocol and allocation, with direction derived from the two scalar values. The retained pool has never been scored by a participating system.
