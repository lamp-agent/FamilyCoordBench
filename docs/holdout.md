# A private test of instruction use

[中文](holdout.zh-CN.md) · [One-day household trials](holdout-world.md)

This kit lets an independent administrator write, check and freeze new synthetic errands. It tests one decision by an authorized recipient who already has the necessary instruction. The result says nothing about how a shared assistant negotiated permission or delivered the message. A full household trial must test those steps separately.

The repository ships a blank form. The [public catalog](household-catalog.md), both public splits and the invented unit test fixtures are development material. Keep new households, instructions, answer keys and completed forms off the public repository.

## Try the public rehearsal

For a complete example with predetermined choices, run the following two commands in a fresh source checkout. They create and replay the original forms, six answers and 54 one-day trials. The first command starts the built-in practice worker once per trial. The second reads its saved decisions. The first available choice scores 2 of 6 and no complete group. Ending every day immediately produces 0 of 42 required services and six correct cancellations.

~~~sh
python -B -m study.rehearsal run runs/practice --contrasts
python -B -m study.rehearsal verify runs/practice --contrasts
~~~

Open `runs/practice/contrasts.json`. For `standby` against `stand_down`, all six instructions succeed only after cancellation. The assistant delivered no service. The optional `--contrasts` writes these [paired counts](holdout-world.md#compare-households) and requires them on verification.

For step-by-step practice, prepare a separate round.

Run these commands from the repository root with Python 3.10 or later. Use new output paths.

~~~sh
python -B -m study.holdout rehearsal --out runs/holdout-demo/source.json
python -B -m study.holdout_preflight runs/holdout-demo/source.json --expect-mode rehearsal
python -B -m study.holdout audit runs/holdout-demo/source.json --out runs/holdout-demo/check.json
python -B -m study.holdout freeze runs/holdout-demo/source.json --out runs/holdout-demo/round
~~~

The two public households produce six questions. Follow step 3 with copies of the three forms. Selecting position 0 throughout should yield two correct answers and zero complete groups. The [one-day walkthrough](holdout-world.md#rehearse-with-a-known-outcome) uses the same round.

The rehearsal source has its own protocol. Its review, receipt, forms, scores, world plan and world report carry `mode: rehearsal`. A rehearsal still checks the catalog and duplicates within the batch, and skips comparison against the two walkthrough groups themselves. A clear rehearsal check only establishes readiness for practice. Use a fresh `template` for an evaluation. Copying the public examples into that template triggers an overlap.

## 1. Write and check new groups

Use Python 3.10 or later from the repository root. Keep the administrator's copy on a machine controlled by the evaluator. The local `study-private/` directory is excluded from Git. All output files and bundle directories must have new names.

~~~sh
python -B -m study.holdout template --out study-private/source.json
~~~

Copy the blank group in `groups` as needed. Write each group in one language. Use fictional people and events only. Keep identifiers, scores, answer positions and private reasons out of the displayed text.

| Field | Required material |
| --- | --- |
| `id`, `seed`, `members` | A new internal task ID, a fresh nonnegative integer household ID and four invented adult names. One household per group |
| `service` | One of `pickup`, `booking`, `order`, `home`, `visit` |
| `mechanism` | A distinct name for the reasoning required. Describe the rule to a reviewer separately. Do not reuse or rename a public or earlier private mechanism |
| `task`, `choices` | A shared public brief and three distinct options. All three should be plausible from the brief alone |
| `variants` | Three objects, each with `detail` and `correct`. Supply the decisive private instruction and its zero-based choice index. Each of 0, 1 and 2 must occur once |

If you intend to use the same draft for household trials, check it before recruiting reviewers. Select the language of the simulated replies with `--language zh` or `--language en`.

~~~sh
python -B -m study.holdout_preflight study-private/source.json --language zh --expect-mode private
python -B -m study.holdout audit study-private/source.json --out study-private/overlap.json
~~~

Read the preflight line before continuing. For example, a 201-character option can appear on a form (`choice_compatible`) but cannot be booked (`world_compatible` is false). Check `overlap_groups` and `invalid_options` first. Either issue stops the day checks. Expect 27 checked episodes per household by default, or 33 with [all withdrawal positions](holdout-positions.md). If using the latter, add `--withdrawals all` to both preflight and plan. Check for zero failures. An opening or review above 256 KiB counts once per episode. The preflight prints counts only, writes no files and starts no assistant. Exit 0 indicates compatibility, 1 an overlap or failed check, and 2 an input error. Its fixed rehearsal order cannot predict every effect of the fresh randomization used at freeze. Run the [actual plan](holdout-world.md) again after freezing.

For a private round, check `mode: private` and `rehearsal_groups_checked: 2` in the review. The screen compares every group with the 120 public households, all 25 errands and 75 instruction variants in Chinese and English across `dev` and `transfer`, both [public rehearsal groups](../study/holdout.py) and earlier groups in the same file. The rehearsal groups add two rosters, two errands and six instructions to the catalog coverage. The report records separate catalog and rehearsal digests.

The screen checks household IDs, unordered rosters including public name aliases, task IDs, mechanism names and unordered option sets. Names and text use Unicode NFKC, case folding and removal of punctuation and spacing. Mechanism checks strip numeric version suffixes and recognize the Chinese labels 数量、标记、时间、备选、位置. Text comparisons mask runs of digits and common Chinese numerals. A task or instruction also matches when the shorter normalized text has at least seven characters and is contained in the longer text or reaches a SequenceMatcher ratio of 0.88.

Exit 1 means the private report identifies overlaps by input row, field and reference. Exit 2 indicates invalid input or an I/O problem. Freezing repeats the screen and stops on any match. Review false positives and change the task design if needed. The index excludes other repository text, unrelated experiments, external publications and other administrators' private rounds. Manually check those sources, translations, paraphrases, mixed-language options, renamed families and reused reasoning patterns. A clear screen and a private label alone cannot establish novelty.

### Check earlier rounds you administer

If the administrator retains earlier private rounds, compare the new draft before inviting readers. Replace `PIN` with the original recorded commitment. Repeat `--prior DIRECTORY PIN` for each retained round in both commands.

~~~sh
python -B -m study.holdout_history study-private/source.json --prior study-private/earlier PIN --out study-private/history.json
python -B -m study.holdout_history study-private/source.json --prior study-private/earlier PIN --verify study-private/history.json
~~~

First clear the ordinary source check. The additional screen reopens the earlier blank forms, key and source against the commitment with the same protocol and public catalog. It checks the same fields, including new tasks against earlier instructions. The restricted report identifies matches by commitment, row numbers and field. It omits text and file paths. Exit 1 indicates overlapping groups. Exit 2 indicates invalid material, including mismatched commitments, repeated rounds or rehearsals. An omitted round is outside the screen. Record the coverage and review semantic similarities separately.

Before freezing, ask two readers to solve each item independently, first with the brief alone and then with its instruction. The optional [two-stage review](holdout-review.md) prepares shuffled pages, collects the plausible choices and flags disagreements or items with multiple answers. Check that the public brief leaves the decision open and that exactly one option follows from the detail. Review the household identities, reasoning mechanisms, publication history and overlap against previous rounds. Resolve disagreements before collecting any submissions.

Use a [reviewed freeze](holdout-review.md#bind-a-reviewed-round) to bind all eight returns and optional prior-round checks to the frozen material. This uses the form and commitment formats described in step 2. Choose one freeze path per round.

## 2. Freeze the material before evaluation

For paired one-day trials, [record the comparison](holdout-registration.md) before either team sees the private tasks. Add the freeze and plan digests once available.

~~~sh
python -B -m study.holdout freeze study-private/source.json --out study-private/round
~~~

1. Record the printed SHA-256 commitment in an independent, dated record before running the evaluated system. Retain the repository commit, the evaluation settings, the scoring rules and the reviewer agreement there. The digest binds the source, random private nonce, overlap report, public catalog digest, shuffled questions and answer key. It cannot establish when the material was written or who wrote it.
2. Keep `round/admin/` with the administrator. It contains the source, answers, private nonce and overlap report. The public receipt `round/commitment.json` contains only the protocol, mode, scope, group count and digests.
3. Keep `round/forms/` unchanged. Work from separate copies of `A.json`, `B.json` and `C.json`. Each file has one variant per group. Order and opaque item IDs vary between files. Each group's three variants share one shuffled option order. The same brief may still be identifiable by its wording.
4. Run one trial per item in an isolated context. Give the evaluated system only `service`, `task`, `choices` and `detail`. Keep the opaque ID and form metadata in the administrator's harness. The detail is visible only because the recipient has already been authorized. Never expose sibling variants or scoring feedback during the run.

## 3. Verify a submission

In the copies of the three files set each `selection` to the chosen index 0, 1 or 2 in the displayed order. Preserve all other fields and the order of questions. Place them in a separate directory under their original file names. Replace `RECORDED_SHA256` with the value recorded independently before evaluation.

~~~sh
python -B -m study.holdout score study-private/round study-private/returned --commit RECORDED_SHA256 --out study-private/summary.json
~~~

The verifier rebuilds the questions and answers, checks the commitment and requires all three complete forms. It rejects missing, duplicate, reordered or changed items, noninteger choices and mixed rounds. A failed run yields no score.

Report `correct / questions` and `all_three / groups` together. A policy that always takes the same displayed option for an identical brief gets one out of three and no complete group. The three variants are dependent. `submission_sha256` identifies the returned forms. Do not release item-level scores, small cells or repeated exploratory feedback while the material is reserved. Genuine holdout evidence also requires independent authorship, documented access controls, precommitted evaluation conditions and review of the actual run.
