# Reproduce the household matches offline

[中文](replication.zh-CN.md) · [External reproduction record](replication-record.md)

Can a fresh copy of the benchmark produce the published Chinese and English matches? The [local receipt tool](../study/replication.py) checks the distributed files, replays selected archives, and runs the two matches again from their starting conditions. It works with Python 3.10 or later and the standard library. The runs need no Git checkout, network connection, model, account or API key.

If a run may need a retry, [keep every attempt together](attempts.md). One command runs the same checks and records the receipt, exit codes and first trace differences. The team can export one file for review.

## Run on a clean copy

The export summary records `commit`, `sha256` for the ZIP, `package_sha256` for the bytes of `REPRODUCTION.json`, and `files` for the number of listed files. Record them together before the first attempt. To require a match even if two receipts happen to agree with one another, add `--expect COMMIT MANIFEST_SHA256` to `run` and `compare`. Supply the full revision and the manifest digest from that record. With a mismatch the command exits with code 2 before launching any replay or writing a receipt. Log that attempt separately.

1. Obtain the reproduction ZIP for the revision you intend to check, or build it from a local commit as described below. Confirm the full commit and ZIP checksum against a separate trusted record before running the code. An archive and a manifest received together can both be replaced.
2. Extract the ZIP into an empty directory. Open a terminal in the extracted `FamilyCoordBench/` folder containing `REPRODUCTION.json` and `verify_local.py`. The ordinary GitHub source snapshot lacks the reproduction manifest.
3. Run the following command. Use a new output filename for each attempt.

~~~sh
python -B -m study.replication run --scope world --out runs/receipt.json
~~~

The tool creates the output directory if needed. Keep the receipt locally and review it before deciding whether to share it. No step sends it anywhere. The file omits operator names, contact details, machine identifiers, filesystem paths, timings, process output and interaction transcripts.

### Keep process exit codes

For a record of every process exit, add `--exit-codes` to the same run. Choose new filenames for both outputs. For example, on another clean copy run the following commands.

~~~sh
python -B -m study.replication run --scope world --out runs/repeat.json --exit-codes runs/codes.json
python -B -m study.replication details runs/repeat.json runs/codes.json
~~~

`details` reads the two files offline. It checks the SHA-256 of the exact receipt bytes and checks each process name and code against the recorded status. The output covers the verifier (`verifier`), individual archive checks (`checks`) and the two language runs (`matches`). A null code indicates that a process did not run or its exit code is unknown. Consult the associated status. A recorded discrepancy returns 1. Invalid or mismatched files return 2.

Record the outer command's own exit code on the [attempt form](replication-record.md). Keep the receipt and attachment together without reformatting. The `compare` command still uses two receipts. Two failed runs may have different codes, so inspect their attachments separately. The operator and execution history need separate evidence.

### Locate the first trace difference

Request `--trace-diff` before a run. The tool compares both 30-day traces with the published ones before discarding the rebuilt files. Save the printed `trace_diff_sha256` in the [attempt record](replication-record.md). Replace `SHA256` in the second command with that digest.

~~~sh
python -B -m study.replication run --scope world --out runs/check.json --exit-codes runs/exits.json --trace-diff runs/trace.json
python -B -m study.replication_diff runs/check.json runs/trace.json --sha256 SHA256
~~~

Check `matches.zh` and `matches.en`. The status `identical` means the trace bytes match. For `compression_only` the decoded traces agree. If the status is `different`, look at `first`. The tool visits `agreement`, `reactive`, `immediate` and `no_repair` in that order, then days and actions within each rule. Both indices start at 1. For example, `{"kind":"action","rule":"reactive","day":4,"action":2}` points to the second action on day four for the reactive rule. Observation and settlement digests cover an entire day. An action difference takes precedence over a changed daily observation digest. These coordinates identify a place to investigate. They cannot establish the cause.

A difference in `serialization` means the parsed content agrees. A `structure` or `unreadable` result means that the comparison could not locate a change in a valid trace. Other statuses cover a rebuild that failed (`failed`), a run that did not start (`skipped`) and missing trace information (`unavailable`).

The attachment contains digests and coordinates. It omits messages, action text and local paths. The second command checks the attachment digest, the link to the receipt and the coordinate format. Independently checking the location requires another reconstruction. The command returns 1 for any difference in the receipt, including compression. It returns 2 for invalid files or a mismatched digest.

### Choose the archives

| Scope | Archives replayed by [verify_local.py](../verify_local.py) |
| --- | --- |
| `world` (default) | Chinese and English household matches plus interpretation |
| `members` | Cooperation, member voices and recall |
| `transfer` | [Public history forecasts](history-forecasts.md), the [amendment cycle](amendment-design.md), the paired review design, observation checks and the [pickup experiment](contingency.md) |
| `design` | Model inputs, confirmation plan, [second contacts](second-contact.md), [one-minute changes](contact-boundary.md), [fees and timing](contact-fees.md), offline examples and separate solutions from the Chinese questions |
| `models` | Recorded model choices, handoffs, paired comparisons and [published reports](model-results.md) |
| `month` | The [30-day follow-up](carryover.md), an independent recount of daily records and the household calendar |
| `window` | [Four endings](review-results.md) in each of 120 households, independent accounting and an interactive page |
| `sensitivity` | [One changed reply](reply-effects.md) at a time, counts from the traces and the interactive comparison |
| `portability` | [Two CPU measurements](cpu-results.md), vocabulary receipts, paired calls, household outcomes and bilingual tables |
| `all` | Every offline check listed by this release, including earlier studies |

Every scope also rebuilds **both matches** in a temporary directory. Each starts from household 1000, runs for 30 simulated days and uses the four built-in rules `agreement`, `reactive`, `immediate` and `no_repair`. The runner uses fixed commands. A manifest or receipt cannot specify a worker or a command. The archive checks replay existing evidence. Only the two household matches are generated from scratch.

For a focused check, choose a command below. All work offline without loading a model. Use the same revision and scope on each machine.

~~~sh
python -B -m study.replication run --scope design --progress --out runs/design.json
python -B -m study.replication run --scope transfer --progress --out runs/transfer.json
python -B -m study.replication run --scope models --progress --out runs/models.json
python -B -m study.replication run --scope month --progress --out runs/month.json
python -B -m study.replication run --scope portability --progress --out runs/portability.json
python -B -m study.replication run --scope window --progress --out runs/window.json
python -B -m study.replication run --scope sensitivity --progress --out runs/sensitivity.json
~~~

## Read a receipt

`REPRODUCTION.json` has protocol `fcb-reproduction/1`, the full 40-character Git commit and a `sha256` map of repository-relative filenames to file digests. It covers the distributed files other than itself. Paths use forward slashes. The receipt records the SHA-256 of the manifest bytes as `package_sha256`. This differs in meaning from a digest of the ZIP.

Each receipt includes file counts, archive check outcomes and two sets of observations per language. `published` comes from [world](../results/world/) or [world-en](../results/world-en/). `rebuilt` comes from a fresh run. The comparison covers the configuration, compressed trace, score file, HTML report and match manifest. It also checks the decompressed trace and 17 integer metrics per rule, including completed days, clean days with agreement, owner calls, excess shares and incorrect notifications.

| What appears in `diagnosis` | What to check |
| --- | --- |
| `package` | Each number is a one-based position in the sorted list of manifest filenames. Compare the expected and observed file digests. A changed Python file prevents execution. Extract a clean copy. |
| `archive.<name>` | Rerun `python -B verify_local.py --scope world` with the original scope to localize a replay failure. |
| `en.trace` alone or alongside `en.manifest` | If `en.decoded_trace` agrees, the recorded events match. Check gzip implementation differences. The byte mismatch still counts. |
| `zh.agreement.served` | Compare the two service counts and then the configuration and decoded trace to locate where behavior diverged. |
| A missing or failed run | Check the interpreter, temporary storage and file permissions. A missing observation is recorded as `null`. |

For paired values within a receipt, the reference comes first and the local observation second. A mismatch leaves a receipt and returns exit code 1. Exit code 0 means all recorded checks agree. Exit code 2 indicates an invalid input or output request, such as a missing manifest or an existing output file.

## Compare two receipts

For the `world` run above, save the other team’s `world` receipt for the same commit as `runs/other-world.json`. Keep both receipts on one machine and use the following command.

~~~sh
python -B -m study.replication compare runs/receipt.json runs/other-world.json
~~~

The comparison reads the two records and checks their structure and diagnoses. It prints versions, scopes, differences and questions for human review. It runs no experiments. `first` and `second` report discrepancies against the published archives, even if both runs failed identically. `between` lists differences across the two records. Empty forms, missing observations presented as successes and inconsistent diagnoses cannot yield a clean comparison.

**Agreement only describes the recorded computations.** Anyone can copy a receipt or construct a file containing plausible values. A reviewer must separately establish the release used, who conducted each run, whether the teams worked independently and whether they permit attribution. A local run or a second copy of its receipt cannot establish external replication.

## Build a distribution from a local commit

Use the root of a Git checkout. The exporter defaults to `HEAD`. To select a different local revision, append `--commit` and its full 40-character commit ID. Choose a new output filename. The build machine needs Git and Python. A recipient only needs Python.

~~~sh
python -B tools/reproduction.py --out dist/FamilyCoordBench-reproduction.zip
~~~

The exporter reads committed files from Git. It excludes local working changes, Git history, model weights, participant forms from private rounds and untracked experiments. The ZIP includes the simulator, public data, docs, source, offline pages and `REPRODUCTION.json`. Keep the printed version, commit, file count and ZIP digest with the distribution record. A convenient filename ends with the first twelve characters of the commit.

For a full audit, use the following command on the extracted copy. The optional progress display goes to standard error. It leaves timing details out of the receipt.

~~~sh
python -B -m study.replication run --scope all --progress --out runs/full.json
~~~

To remeasure a checkpoint, follow the [measurement guide](measurement.md) in a separate directory. [Checking input tokens](tokenization.md) and running inference require the local model files. Neither operation is part of the default receipt. Once both runs are sealed, [compare the decisions](replicates.md). Tool choices can lead to different later menus, so compare shared prompts and report calls reached in just one run separately.
