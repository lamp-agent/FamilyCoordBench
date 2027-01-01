# Both runs delivered 150 times. Did they serve the same households?

[中文](cpu-results.zh-CN.md) · [Model tables](cpu-tables.md) · [Measurement procedure](cpu-repeat.md) · [Full comparison](../results/cpu-comparison/comparison.json)

Household 1037 needs a rehearsal room. A crescent on the door identifies the right one. With the same Qwen2.5-1.5B-Instruct file, the Windows run chose Starlight Hall and the Linux run chose Crescent Hall. Both had a willing helper and a confirmed booking. The first sent an incorrect notice. The second delivered.

In household 1083 the change ran the other way. A borrowed toolbox is due back tomorrow morning, so it goes in the entryway. Windows picked the entryway and Linux picked the storage room. The instruction and option order in each household were identical across runs.

**Both runs delivered in 150 of 384 service conditions.** Moving from the Windows to the Linux records, homes 1037 and 1023 each gained one delivery. Homes 1083 and 1049 each lost one. All four changes involved the rotated menu. Two homes used the same toolbox instruction. Counting each home once if any of its four conditions succeeded, the Windows run served 78/96 homes and Linux served 76/96. Homes 1083 and 1049 lost their only success. The denominator covers 96 homes requiring service, with two languages and two menu orders per home. A model interpreted both the request and scripted replies, and a scheduler acted on those readings. Both the [Windows](../results/pipeline/episodes.jsonl.gz) and [Linux](../results/linux-cpu/pipeline/episodes.jsonl.gz) archives retain the actual actions.

## Where did choices change?

Ten checkpoints read instructions and replies. Four also chose actions from bounded menus. We matched calls by study, checkpoint, prompt and candidate order. All 11,080 common calls had identical input token sequences and candidate token IDs. At least one candidate score changed on every call. **The top choice changed on 511 calls, or 4.61%.** The other 10,569 choices held.

| Study | Common calls | Changed choices | Windows only | Linux only |
| --- | ---: | ---: | ---: | ---: |
| Instructions | 6,000 | 278 | 0 | 0 |
| Replies | 2,720 | 114 | 0 | 0 |
| Recovery after a write | 1,094 | 57 | 102 | 100 |
| Contacts | 930 | 41 | 30 | 30 |
| Pickup forecasts | 336 | 21 | 0 | 0 |

An earlier choice can change a later menu in recovery and contacts. Menus seen on just one side have no matching answer but still count toward that run's cost. The outcome comparison keeps the original scenarios, including households whose paths diverged.

Among the 511 changes the median top-two score margins were 0.129 and 0.133. The largest were 9.304 and 3.895 respectively. The margins use raw logits. Their scale may vary by checkpoint. Look up individual changes by prompt digest in the `differences` section of the [comparison](../results/cpu-comparison/comparison.json).

For example, Qwen2.5-3B-Instruct saw “I'll do it.” with the rotated labels. On Windows, agreement scored 45.372 and an unclear answer scored 42.871. On Linux these scored 43.918 and 44.572. Many homes can use the same reply, so we count changes in choices, affected homes and changes in delivery separately. The [follow-up](reply-effects.md) swaps this reading alone and finds 33 lost deliveries across 96 service households.

## What can be inferred?

The [tables](cpu-tables.md) cover 32 study and checkpoint combinations and 68 paired outcomes. Instruction accuracy, reply accuracy, recovery, contact decisions, forecasts and household delivery have different denominators. Languages and orders within a home are repeated conditions. The public sample, reuse of prompts and two configurations on one computer limit generalization.

Both measurements used the same machine, GGUF files, menu construction rules and templates, six CPU threads per model and `llama-cpp-python` 0.3.19. The second ran fresh inference in a Linux container with the [pinned measurement code](https://github.com/lamp-agent/FamilyCoordBench/tree/d3b801dbfe97b19072a070cc528a7056d4fa2f9f). The [Windows](../results/cpu-comparison/windows.json) and [Linux](../results/cpu-comparison/linux.json) stacks also differed in Python patch version, native libraries, some thread settings and reported processor features. Two runs cannot isolate an operating-system effect or measure variation across repeated runs within either stack.

| Stack | Decisions | Scoring calls | Reuses | Input tokens | Scoring minutes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 32,080 | 11,212 | 20,868 | 1,696,697 | 343.41 |
| Linux | 32,080 | 11,210 | 20,870 | 1,696,339 | 238.29 |

Models scored candidate letters directly, generating zero output tokens. Time sums the scoring calls and excludes loading and simulation. Other checks ran on the machine during measurement. Load was uncontrolled, so these durations describe the cost of the observed runs.

## Check the pair locally

~~~sh
python -B verify_local.py --scope portability
python -B -I -S tools/recount_cpu_calls.py results results/linux-cpu results/cpu-comparison/comparison.json
~~~

The first command replays both sets of experiments, checks outcomes, the [Windows](../results/cpu-comparison/windows-tokens.json) and [Linux](../results/cpu-comparison/linux-tokens.json) vocabulary records and both tables, then runs a separate call recount. The second runs just the recount. It checks the differences and totals from the call and cost records, leaving the household scores to replay. Both use only the Python standard library.

To tokenize and score again from the model files, follow the [repeat procedure](cpu-repeat.md) and keep an [experiment record](replication-record.md). Both measurements here were run by the same team. Independent reproduction requires another team's account of its own run.
