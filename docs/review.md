# Independent review of household judgments

[分发指南](distribution.zh-CN.md) · [汇总和裁决](review-round.zh-CN.md) · [组织者记录表](review-plan.zh-CN.md)

Would a volunteer hear “I understand” as consent? When two replies disagree, a service log can establish whether someone was contacted, but cannot establish how that person would have interpreted the exchange. This kit pairs independent readers on the same fictional material. The current questionnaires are in Chinese. Save the [commitment comparison plan](confirmation.md) before collecting judgments to compare the model panel with agreed and adjudicated readings separately.

| Question | Material | What to report |
| --- | --- | --- |
| [When should the assistant act?](timing-review.zh-CN.md) | One pair reads ten short handoffs. Each pair of cases differs in one fact | Initial agreement on acceptable actions, set overlap and changes within a reader. The scenarios have no program-supplied answer key |
| [What did the person mean?](resident-review.zh-CN.md) | Four pairs read 16 distinct messages each. The 64 Chinese messages represent 72 source slots | Interpretations, plausibility and acceptable actions. Separate repeated wording, conflicting intended labels and missing judgments |
| [Does the response fit the situation?](world-review.md) | One pair reads seven scenarios with four possible responses each. The simulator checks 32 paths for those 28 responses | Plausibility, contact burden and which actions are acceptable, cross-tabulated against service completion and clean completion |

Each pair uses different orders. In total there are 12 initial readers and 162 question presentations. This is a small calibration round. It has no population sampling frame. The same household or message can occur in related conditions. A single score pooling these studies would have no common interpretation.

The rehearsal and the study contain the same questions. Reserve the demonstration packets for staff who will neither rate nor adjudicate the material. Prospective readers can [check their device](../study/device-check.zh-CN.html) with an unrelated shapes and colors exercise. The exercise file contains no selections. It cannot enter the response inbox.

For a live study, prepare a separate [participant information sheet](briefing.zh-CN.md) with the actual organizer, contact and data handling details, compensation, expected time, return and withdrawal instructions. Organizers can use the [offline Chinese editor](../study/briefing-editor.zh-CN.html) to save the settings and [check all missing fields](briefing.zh-CN.md#一次查出全部缺项) in one step. The check compares dates against the verified envelopes. Keep the configuration with the organizer. Give each reader the applicable notice and a single ZIP. The reply file contains an opaque code, the questionnaire, the consent marker and the choices. Store contact details separately as the return channel may identify a participant.

## Rehearse the handoff

Use a source checkout with Python 3.10 or later. Start with the demonstration mode. Record the printed digest independently and replace `DIGEST` below.

~~~sh
python -B -m study.distribution prepare runs/blank --out runs/dispatch
python -B -m study.distribution verify runs/blank runs/dispatch --digest DIGEST
~~~

Inspect one ZIP in `runs/dispatch/envelopes/` offline. Extract it and open `review.html`. Each file is intended for one reader. Keep the source, administrator records and code mapping separate. The pages export answers as local JSON. They do not send them anywhere.

To check which notice goes with which ZIP, run the two commands below. Use the `digest` printed by `demo` for `PAIR_DIGEST`. These fictional notices have expired dates and are only for rehearsals.

~~~sh
python -B -m study.dispatch demo runs/blank runs/dispatch runs/pairs --digest DIGEST
python -B -m study.dispatch verify-demo runs/blank runs/dispatch runs/pairs --digest DIGEST --dispatch-digest PAIR_DIGEST
~~~

For a complete rehearsal, put the 12 demo returns in `runs/replies`. The initial scoring step checks the distribution, original forms, votes and consent fields. Each first-round disagreement with two definite answers can be reviewed independently. Keep missing and unclear answers separate.

~~~sh
python -B -m study.review_round score runs/blank runs/dispatch runs/replies runs/initial --digest DIGEST
python -B -m study.review_round verify runs/blank runs/dispatch runs/replies runs/initial --digest DIGEST --round-digest ROUND_DIGEST
~~~

Replace `ROUND_DIGEST` with the digest from scoring. Give each adjudicator only the assigned `judges/<code>/J.html`, without the earlier answers or scores. To include any returned judgments, repeat scoring in a new directory with `--judges runs/decisions` and use the same option when verifying. Preserve the initial report. A third answer different from both previous ones keeps a disputed question unresolved.

## Before involving people

Record the [study arrangements](review-plan.zh-CN.md) first. Participation is voluntary and limited to consenting adults. Inform readers of the purpose, recipient, retention date, access, compensation, deletion and withdrawal procedure. Keep the mapping from readers to delivery codes separate from their responses. Ask for no accounts, real household messages or schedules. Minimize subgroup disclosure when reporting aggregate results.

The [distribution instructions](distribution.zh-CN.md) explain how to prepare new materials with `--mode human` and a future deletion date. Use restricted storage, a fresh batch and separate independent readers. The software can verify file consistency. Consent and independence require an organizer's records. Do not convert rehearsals into study data. Keep all response files, detailed results, contact lists and reviewer pages outside public archives.

For a live round, first complete and verify the [participant information sheets](briefing.zh-CN.md). The optional pairing commands below take the original forms, distribution directory, completed settings, notice directory and a separate new output directory. Replace `DIGEST` with the recorded distribution digest and `PAIR_DIGEST` with the `digest` returned by `prepare`.

~~~sh
python -B -m study.dispatch prepare study-private/forms study-private/dispatch study-private/briefing-settings.json study-private/briefings study-private/paired --digest DIGEST
python -B -m study.dispatch verify study-private/forms study-private/dispatch study-private/briefing-settings.json study-private/briefings study-private/paired --digest DIGEST --dispatch-digest PAIR_DIGEST
~~~

Verify before the return deadline. For each code, give the reader only the HTML notice in the first subfolder. After consent, give the same reader the original ZIP from the second subfolder. Keep the directories, code mapping, full notices and receipts with the organizer. The command sends nothing. Include the copies in the retention plan.

Use [the round guide](review-round.zh-CN.md) to interpret denominators and distinguish observed agreement from adjudication. No human results accompany this kit.
