# Keep failed and successful reproduction attempts together

[中文](attempts.zh-CN.md) · [Reproduction scopes](replication.md) · [External record](replication-record.md)

An interrupted first attempt, a mismatch on the second and a match on the third tell a different story from a single successful receipt. The commands below preserve each attempt, including those that stop before a complete receipt is available.

## For the team running the experiment

Fill in the [record](replication-record.md) and check the ZIP and revision against a separate record. Extract the package into an empty directory and open a terminal in the folder containing `REPRODUCTION.json`. Use Python 3.10 or newer with its standard library. Replace `COMMIT` with the full 40-character revision and `MANIFEST_SHA256` with the SHA-256 of the manifest. The ZIP has a separate checksum.

~~~sh
python -B -m study.attempts run runs/world --scope world --expect COMMIT MANIFEST_SHA256 --progress
~~~

The `world` scope replays the archives and rebuilds both 30-day household matches. For all offline studies, use a separate directory such as `runs/full` with `--scope all`. These commands use recorded model decisions.

**To retry the same scope, repeat the command** once the previous process stops. Keep the directory. The first attempt goes in `runs/world/0001/`, the next in `0002/`. Each begins with `start.json`. After producing the receipt, process exit codes and trace comparison, the tool saves `finish.json`. The three result files use the [single-run formats](replication.md) and can still be inspected separately. Use a new directory if the revision, manifest or scope changes.

| Status | Run exit | Meaning |
| --- | ---: | --- |
| `matched` | 0 | All selected checks agree and all three files are present |
| `differences` | 1 | Checks finished with changes, failed experiments or mismatches. Inspect `differences`, `other_exits` and `trace_details` |
| `wrong_release` | 2 | The source revision or manifest differs from the planned release. No replay started |
| `error` | 2 | Reading, computing or writing failed before a complete result was available |
| `interrupted` | 130 | The process caught an interrupt and recorded it |
| `unfinished` | None | A start has no finish. Check whether the process is still running or stopped |

An unwritable directory, invalid arguments or unreadable local history can prevent a start record. Include such attempts in your written record. With `--expect` the tool can record the intended revision before checking the source. Without it the tool needs the local manifest to select the revision.

## Export one file for review

~~~sh
python -B -m study.attempts export runs/world --out runs/world-report.json
~~~

The exporter checks consecutive numbering, start and finish records, file digests and the contents of all three result files. Identical receipts get separate entries because process exit codes can differ. Exit 0 means the export succeeded even if some attempts failed. Keep the printed `report_sha256` separately. Use a new filename on the next export.

The report contains the intended revision and scope, attempt numbers, statuses, elapsed milliseconds, operating system family, Python version and process bit width. Each completed attempt includes its three structured records and their digests. A partial set stays local. Start and end times remain local. The export omits local paths, hostnames, terminal output, conversations, participant responses and task text.

**Review the file before sharing it.** The commands only write locally. Share the file and approved parts of the written record through the agreed channel after team approval. Confirm its digest separately. Keep the original bytes and line endings.

## For the team checking the report

Use the same release of the tools. Replace `REPORT_SHA256` with the report digest. This command only reads data. Optionally add `--reference` followed by a receipt for the same release and scope to compare every completed attempt with it.

~~~sh
python -B -m study.attempts check runs/world-report.json --scope world --expect COMMIT MANIFEST_SHA256 --sha256 REPORT_SHA256
~~~

Read `counts` for the number of attempts in each state. When every attempt matches, `all_matched` is true and the exit code is 0. Any incomplete run, discrepancy or difference from the reference gives exit 1. Invalid data, a wrong digest, a different scope or a different release gives exit 2. Earlier discrepancies remain visible after a successful retry. Record any explanations in the written record.

Software can check the submitted records and their internal consistency. Confirm who ran the experiment, whether other attempts exist, how independence was maintained and what can be made public.
