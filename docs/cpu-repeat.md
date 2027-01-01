# Will the same model choices survive a change of CPU environment?

[中文](cpu-repeat.zh-CN.md) · [Study design](measurement.md) · [Compare calls](replicates.md)

A tiny score difference can change a booking. That change can send the assistant to a different menu on the next turn. The comparison starts at the calls both runs reached, then returns to household outcomes, including households that reached different menus.

## What to hold fixed

Use the ten [pinned GGUF files](checkpoints.md), the same templates, study plans, label order, budgets and six CPU threads per model. Run one checkpoint at a time. The reference environments are [Windows](../results/cpu-comparison/windows.json) and [Linux x86-64](../results/cpu-comparison/linux.json). Both use `llama-cpp-python` 0.3.19. The Python patch release, native libraries and thread settings outside the model can differ. Compare the complete environments. This design cannot isolate an operating system effect.

The Windows run uses Python 3.12.10 and the [Windows CPU wheel](https://github.com/abetlen/llama-cpp-python/releases/download/v0.3.19/llama_cpp_python-0.3.19-cp312-cp312-win_amd64.whl) with SHA-256 `1843b30d90e35296dbd9bd0b2b753b42f0fafa6aec6d2b1c0fff352f801bc89b`. The Linux recipe pins Python 3.12 on Alpine, three Alpine packages and six wheels by digest. The two installation records describe the current Python packages, a subset of the CPU flags reported by the backend, thread limits and four installed native library files. They cannot prove which code ran. Keep a separate [run record](replication-record.md).

## Decision rules for this comparison

1. Replay both archives and verify each study plan and checkpoint. Include all 32 study and checkpoint combinations. Count one score computation once, even if later reused. Retain every legal choice, including poor ones. A failed replay or missing checkpoint leaves the comparison incomplete.
2. Pair calls by study, checkpoint, prompt digest and ordered candidate letters. Report calls exclusive to each side, token sequence or candidate ID changes, any unequal score and any changed winning letter. For comparable tokens also report the maximum absolute score difference. Use exact stored scores. Keep the leading score margin for each changed choice.
3. Pair each outcome below by its original case, even where calls diverge. Count increases, decreases and ties separately. A zero net change can hide movement in both directions. Compare the two observations descriptively. There is no sampling distribution over computers.
4. Keep call count, reuse, input tokens, output tokens and summed scoring time separate. The latter excludes model startup and depends on machine load. The two runs can establish repeatability by one team. A separate team still needs to document its own execution.

| Outcome per checkpoint | Paired units |
| --- | --- |
| All three instructions right in both orders | 50 template and language combinations |
| Scripted replies match the intended reading in both orders | 48 slots, excluding the two generated banks |
| Clean recovery under both write outcomes | 20 households per order |
| Loss against the best two-contact policy | 20 households. Each averages 4 priority and order combinations over 16 calendars |
| Expected credit and gap to the ceiling for each objective | 1,440 conditions per objective, each with 10 probability units |
| Handoffs and clean handoffs using both readers | 384 service conditions, comprising 96 households in both languages and both orders, with scripted replies |

Loss and gap improve when they fall. The other outcomes improve when they rise. Only four checkpoints choose actions in recovery, contacts and forecasting. All ten take part in the other comparisons. The instructions from the original and rotated presentations feed the one-day coordinator. Rewrites and instructions with the detail hidden do not.

## Build the optional Linux environment

Skip this section for [offline replay of existing results](replication.md). To run fresh inference, use a clean source copy, Python 3.10 or later on the host and Docker for Linux x86-64 containers. Check the upstream terms before obtaining files. The source package contains no runtime binaries or model weights.

~~~sh
python -B tools/cpu_image.py plan
python -B tools/cpu_image.py prepare runs/cpu-build --download
python -B tools/cpu_image.py verify runs/cpu-build
docker build --network=none --iidfile runs/cpu-image.id runs/cpu-build
~~~

Only `--download` in the Python tool fetches packages, totaling 33,272,106 bytes. To supply them locally instead, put the nine original filenames directly in one directory and use `--local DIRECTORY` in place of `--download`. Docker needs the base image named in the plan. A first build may contact the registry to obtain it. The build steps use only local packages.

## Run from a new workspace

~~~sh
python -B tools/cpu_run.py prepare runs/repeat
python -B tools/cpu_run.py verify runs/repeat
~~~

These two commands need no weights. Check `runs/repeat/stack.json` and the nine generated study plans. The launcher mounts the code and public member utterances read-only. Each container has networking disabled. The measurement has its own output folder. For a different image ID file append `--image-id FILE` to each command.

Prepare the [weights](checkpoints.md) separately. A run can take hours. Each worker sees one verified GGUF file. The following first command measures just the smallest model. The second runs the full panel and checks any existing prefixes. If interrupted, keep the logs and resume in the same environment. If a prefix fails validation, investigate and prepare a clean workspace for a new attempt.

~~~sh
python -B tools/cpu_run.py run runs/repeat --model smol360
python -B tools/cpu_run.py run runs/repeat --all-models
python -B tools/cpu_run.py seal runs/repeat
python -B tools/cpu_run.py replay runs/repeat
python -B tools/cpu_run.py tokens runs/repeat --all-models > runs/repeat-tokens.jsonl
~~~

For another weights directory, append `--weights DIRECTORY` to `run` and `tokens`. The last command prints one JSON receipt per checkpoint. The [vocabulary check](tokenization.md) recomputes the inputs. Only `run` generates fresh model scores. Keep the dedicated workspace separate from your source and any private review material.

## Compare the new run

Save the token check's standard output as UTF-8 JSON Lines, keeping its progress messages separate. Use new paths for each attempt. The collector requires ten distinct model IDs and exactly the 32 planned study receipts. It checks the seals, model and prompt records, label IDs and vocabulary totals. Keep the original lines and `runs/repeat/stack.json` with your [experiment record](replication-record.md).

~~~sh
python -B -m familycoordbench.analysis.token_receipts runs/repeat/measurement runs/repeat-tokens.jsonl --out runs/repeat-tokens.json
python -B -m familycoordbench.analysis.token_receipts runs/repeat/measurement runs/repeat-tokens.jsonl --verify runs/repeat-tokens.json
~~~

Use the published Windows archive on the left and your new run on the right. Both sides must use the same experimental design and model files. Each side must have a single recorded combination of operating system, Python, CPU thread count and runtime version. Check the recorded stacks separately for native binary differences. The first command writes new files, the second checks the full comparison and both tables.

~~~sh
python -B -m familycoordbench.analysis.portability results runs/repeat/measurement --out runs/cpu-pair.json --tables runs/cpu-pair
python -B -m familycoordbench.analysis.portability results runs/repeat/measurement --verify runs/cpu-pair.json --tables runs/cpu-pair
~~~

The [published pair](cpu-results.md) additionally checks both stack files and the two collected vocabulary files in `results/cpu-comparison/` using `--evidence`. To check that pair offline, without running inference, use the command below. For individual call groups see [comparing runs](replicates.md).

~~~sh
python -B verify_local.py --scope portability
~~~

To check the comparison and tables directly, run the command below. Omit `--evidence` for a new pair unless you have the corresponding records. Published environment files describe only their own runs. The `comparable_totals` section requires matching input token sequence digests, input token counts and candidate token IDs on shared calls. A call-level comparison includes all common menus, so its maximum score difference can cover a different set.

~~~sh
python -B -m familycoordbench.analysis.portability results results/linux-cpu --evidence results/cpu-comparison --verify results/cpu-comparison/comparison.json --tables docs
~~~
