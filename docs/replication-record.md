# External reproduction record

[中文](replication-record.zh-CN.md) · [Run instructions](replication.md)

Save a copy outside version control. Complete the first table before running the benchmark. Keep contact information and correspondence separate. Report all attempts, including differences and interruptions. The [receipt tool](replication.md) records computational outcomes. This form records who ran the study and under what conditions.

## Before the run

| Item | Record |
| --- | --- |
| Date, time zone and agreed team identifier | |
| Scope of independence | Prior involvement in design, implementation, scoring, curation or review, if any |
| Materials received | Source, date, exact 40-character commit, version, SHA-256 of both the ZIP and its `REPRODUCTION.json`, and how each reference was obtained |
| Check to perform | Choose archive replay, reconstruction of both matches, a new model measurement, or a defined combination |
| Primary comparisons and units | Record exact studies, policies, household or template grouping, success criteria and numerical tolerances |
| Environment | OS family, architecture, Python version and relevant compression or inference runtime. Omit machine names |
| Local changes and network access | Record any setup changes. Separate changed code from an unmodified reproduction |
| Model choices, if applicable | Checkpoint revision, file digest, prompt template, decision budget, hardware type and thread count |
| Retry policy and expected costs | Document when a repeat is allowed, what remains in the denominator and how costs are counted |

## For each attempt

With the [attempt history](attempts.md), enter each attempt number, the exported `report_sha256` and any attempt the tool could not record. Use `start.json` and `finish.json` for timestamps. If the finish record is missing, record the last confirmed state.

| Item | Record |
| --- | --- |
| Attempt number and date | |
| Commands used | Generalize personal paths. Omit credentials |
| Command exit code, scope and receipt filename | Include failed attempts and missing outputs. Record the optional [exit-code attachment](replication.md#keep-process-exit-codes) and the receipt SHA-256 it references |
| Manifest digest and file count | Compare `package_sha256` to the recorded manifest hash and `files_checked` to the expected count |
| Differences against the published run | Identify the first affected item, expected value, observed value and denominator |
| First trace difference, if requested | Record the [attachment](replication.md#locate-the-first-trace-difference), its separately saved SHA-256 and the language, status, rule, day or action where available |
| Comparisons with another run | If applicable, specify the second receipt and scope |
| New model decisions, if applicable | List changed choices, changes to tokenization, menu paths that diverged and effects on tasks |
| Resource use | Record durations, local compute and any approved charges separately |
| Diagnosis and follow-up | Keep original receipts. Link any rerun to this attempt |

## Review and sharing

1. State which claims the run could check. A replay of logged model choices does not remeasure their scores.
2. Record unresolved differences separately from differences explained by the environment. Check whether any conclusion changes.
3. Record any assistance received from the original authors and its timing. Explain how independence was maintained.
4. Confirm the team's intended public attribution, approved aggregate fields and permission to share its receipt. Submit only approved material through the agreed channel.

A second execution by the same operator is useful for repeatability. External reproduction requires a separate team and documented provenance. Keep participant responses, private test items and machine-specific details out of the public report.
