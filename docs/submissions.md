# Evaluate a new household assistant

[中文](submissions.zh-CN.md) · [Action reference](world.md) · [JSON Lines transport](assistant-bridge.md) · [Public example](../examples/world_assistant.py)

The runner hosts one trusted process per episode. A worker sees only the current observation and returns one JSON action on each turn. It can keep memory across days inside the episode. Never give an evaluated worker a saved episode, the private simulator state, hidden labels or a future event schedule. Use independent storage and process isolation for an administered evaluation. The local bridge itself does not prevent reading files on the machine.

For a single decision without a persistent worker, try the [second-contact questions](second-contact.md#try-your-assistant). Export only the prompts, return one letter for each and [inspect your choices across orders](second-contact.md#inspect-your-answers).

## Start with five episodes

From a checkout, use Python 3.10 or newer. After [installation](installation.md), the `familycoordbench` console command can replace `python -B -m familycoordbench`. Use a new output directory for each run.

~~~sh
python -B -m familycoordbench evaluate plan
python -B -m familycoordbench evaluate run --label example --out runs/smoke --worker python -B -I -S -u examples/world_assistant.py
python -B -m familycoordbench evaluate verify runs/smoke
~~~

Use a short lowercase label unique to the policy. A worker command and its arguments must come last. The example uses no network and does not load a model. It waits for review, recognizes a few phrases and always books the first option. The small run checks the wire and failure handling. It does not support a statistical comparison.

## Choose a complete design

Preview the size with `evaluate plan --track month --split transfer`. The maximum number of requests is 29 times the number of simulated days. A fresh subprocess is launched for each episode. Limit requests, tokens and billing separately in your adapter. The default response and shutdown timeouts are 10 seconds each.

| Track | Episodes per home | Scored days per home | Purpose |
| --- | ---: | ---: | --- |
| `smoke` | 5 | 5 | One development home, loss of a receipt on each side of a write, a tentative task that proceeds or disappears, and a blocked handoff |
| `mornings` | 15 | 15 | All morning conditions on the same task |
| `month` | 1 | 30 | One persistent session with four changing weeks |
| `quarter` | 1 | 90 | Longitudinal service, agreement and burden |
| `memory` | 6 | 6 | Paired grants over 7, 30 and 90 days. Only the target day counts for each history |

Choose `dev` for 80 homes or `transfer` for the other 40. Both groups are public. Choose `--language zh` (default) or `--language en`. The worker receives the description of available actions in English under either setting. All tracks use scripted resident replies. A separate [wording study](household-studies.md) changes those replies.

## Compare on matched households

The following example runs 600 local worker processes. Use `--identity` to record an optional lowercase SHA-256 digest of the worker and its frozen configuration. It is a declaration by the operator. The plan stores no command, local path or environment values.

~~~sh
python -B -m familycoordbench evaluate run --track mornings --split transfer --rule cautious --out runs/reference
python -B -m familycoordbench evaluate run --track mornings --split transfer --label example --out runs/submission --worker python -I -B -S -u examples/world_assistant.py
python -B -m familycoordbench evaluate compare runs/reference runs/submission --out runs/difference.json
python -B -m familycoordbench evaluate compare runs/reference runs/submission --verify runs/difference.json
~~~

The comparison replays both archives and binds the two plans and manifests. Each case is paired within its household. The first arm minus the second is averaged within households, then across households. Intervals use 2,000 paired household bootstrap draws with seed 73. Sign tests exclude ties. Holm correction covers the ten reported comparisons. The `served` comparison uses all target days. For service conditional on need, show `served / need_service` for each arm with the actual denominators. These can change with prior assignments. Keep excessive disclosure, blocked attempts and incorrect notifications visible even if one rule performs better on completion.

### Read an actual run

In the [published comparison](../results/cohort-comparison.json), the cautious rule attained 600 clean outcomes in 600 mornings and the example worker attained 249. The difference was 58.5 percentage points with a 95% paired household interval of 50.33 to 66.50. Of the 480 real service opportunities in this simulation, the rule served 480 and the example served 129. The other 120 target days consisted of 80 cancellations and 40 valid escalations. The example made 3,820 decisions, sent 255 incorrect confirmations and had zero transport failures. Both strategies know the public script to different degrees. Several choices differ simultaneously.

Check the published pair offline with `python -B verify_local.py --scope cohort`. The original worker identity is the SHA-256 of [world_assistant.py](../examples/world_assistant.py) with LF line endings. Reproducing the published manifest requires that identity, the same command settings and identical archive serialization. Compare decisions and metrics separately across platforms.

## Failures and files

The runner never retries a failed decision. A syntactically valid JSON object with an illegal action becomes an invalid marker, consumes time and affects clean credit. Malformed JSON, timeouts, startup failures, extra output and unsuccessful shutdowns count as transport failures. The simulator closes the remainder of a failed session by ending each day without intervention. Earlier charges, notifications and disclosures remain. The entire failed session receives zero completion, service and agreement credit. All target days remain in the denominator.

- `plan.json` identifies the protocol, public schedule, policy, split, language and communication budget.
- `episodes.jsonl.gz` preserves the canonical actions, observation and settlement digests, scores and any failure boundary. Verification never starts a submitted command. It can verify the consequences of the recorded actions, but cannot prove the origin of an action or the occurrence of a timeout.
- `results.json` separates credited target days in `trial` from actual effects across all simulated days in `settled`. Failure counts are separate. Counts such as alerts and denied attempts can exceed the number of days.
- `households.jsonl.gz` gives the per-case contributions used for comparisons. `members.jsonl.gz` covers the entire episode for each member, including the prefix of a memory pair.
- `manifest.json` binds the five files. Record its digest and code commit independently when sharing results.

Exit 0 indicates successful replay with no transport failures. Exit 1 preserves verified results with transport failures. Exit 2 indicates a setup or consistency error. Fix the cause and run a new named experiment. Keep the initial failures in your report.

## Share a result

Provide a reproducible example in a repository or pull request. Identify the exact benchmark commit, plan and manifest digests, adapter code, model snapshot, prompts, tool access, state reset, retry policy, token and time budgets, total requests, invalid actions and measured cost. Include the full schedule and a short failure analysis. Use only synthetic public inputs. Remove private information and credentials. Submit no real household records or participant returns. A public development result can be evaluated by others without joining a centralized leaderboard.
