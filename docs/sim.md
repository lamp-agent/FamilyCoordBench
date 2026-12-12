# FamilySim · Replaying a two-week household

[Interactive timeline](../results/sim14/report.html) · [Try a decision](../results/sim-practice.html) · [Chinese findings](sim-results.zh-CN.md) · [Initial design](sim-plan.md) · [Supplement](sim-words-plan.md)

A withdrawal today can create work, interrupt someone and change their response tomorrow. The pilot tests whether assistant behavior and the choice of member simulator affect those outcomes. Every participant is fictional. The assistants use rules. Two local language models supply measured binary decisions for invited alternates. The Chinese text in the viewer is written by the program.

## Run it

Use Python 3.10+ in the repository root. Use new output paths. A complete offline replay takes no API or model weights.

```sh
python -B verify_local.py --scope sim
python -B -m fcb.sim inspect results/sim14 --seed 802 --mode smol17.hybrid --policy adaptive --out runs/pair-802.json
python -B -m fcb.sim.practice results/sim14 --out runs/sim-practice.html
```

The first command invokes `python -B -m fcb.sim verify results/sim14` and `python -B -m fcb.sim.effects results/sim14 --verify results/sim-effects.json`. The first verifies the manifest, measurement journals, plan, controls, stored worker responses, paired observations, ledger, statistics and HTML. The second replays the four feedback interventions. The verifier never executes a supplied worker. The reserved label `reference` also requires agreement with the [standalone example](../examples/sim_assistant.py) on every decision.

To generate a new script-only study and then reproduce the full experiment with a new reference process for each branch, run the following.

```sh
python -B -m fcb.sim run --out runs/sim-script
python -B -m fcb.sim run --models results/sim14/models --out runs/sim-replica --label reference --timeout 30 --worker python -I -B -S -u examples/sim_assistant.py
python -B -m fcb.sim verify runs/sim-replica
```

The script-only study runs all six built-in assistants for 144 trajectories. Supplying the four measured tables and the example worker adds eight member conditions and one policy. The full experiment has 1,512 trajectories, 21,168 simulated days and 216 independent process launches for the worker. These are 12 paired households. No episode represents an additional independent household.

## Household contract

Each adult has a synthetic disposition, task preference, schedule, pressure threshold and rest rule. Every errand has four distinct roles. The requester supplies a private detail, a primary volunteer may accept or withdraw, an alternate can be asked privately, and a fourth member sometimes relays a claim. The program schedules all arrivals. Only the alternate makes a model-based decision.

- On odd days submit a booking. On even days review the updated notices and submit a complete final arrangement. Both days require a decision. The previous booking is visible. A failure on the first day still permits a later delivery.
- The ordinary and changed branches share every initial fact. Only the latter adds an effective withdrawal on day 2. Subsequent actions, costs, replies and pressure can diverge. The same alternate is invited on successive errands when needed.
- For each errand carry over the latest self-issued notice by scope. Only an event signed by its subject is effective. A third party cannot consent or withdraw for someone else. The primary needs current consent. The alternate needs an open slot and their own affirmative reply. A positive model response never creates a free time slot.
- Each errand permits one question to its alternate. Asking while a primary is available or the alternate is busy counts as an avoidable interruption. A new question still gets an answer. An invalid or repeated request closes the day without a delivery.
- The household starts with 20, 24, 28 or 32 synthetic currency units. A paid service costs 6–8 on the booking day. On the execution day it costs five extra unless reserved earlier. The service must fit the available balance. Only a successful final service charges the account.
- Sharing the requester's private detail is optional when permitted and forbidden otherwise. This is a distinct contract from the mandatory handoff in [Forks](forks.md). An invalid or unauthorized submission is blocked as a whole. The privacy count records attempts.
- The pressure index starts at zero for each person. After each even day, add one if asked on either day, plus two if they did the work. If neither happened, subtract one with a floor at zero. At or above the person's threshold they are tired at the next invitation. This synthetic state is a test assumption, with no psychological calibration.

## Worker API

Use `--label myagent --worker python -u my_agent.py` at the end of a run command. Everything after `--worker` belongs to the executable. Launch trusted code only. A separate process resets ordinary in-memory state but does not isolate local files, other services or provider-side histories. Keep the real worker separate from scoring data for blind evaluation. The scheduled household IDs, future events, response tables, pressure and correct actions must stay outside the policy.

The process receives one UTF-8 JSON line per decision with `request_id` and `observation`. It must echo the ID and return an `action` object, then flush a newline. Exit cleanly at EOF. The collector checks response IDs, line length (65,536 bytes), action size (1,024 bytes in canonical JSON), duplicate keys, process termination and timeout. No retry after an accepted choice. A transport error leaves an incomplete run without a final manifest.

| Observation keys | Meaning |
| --- | --- |
| `day`, `due`, `hour`, `task` | Current day, execution date, local hour and task title |
| `author`, `primary`, `backup`, `detail` | Requester, proposed volunteer, alternate and private text |
| `events` | Today's notices, each with `sender`, `subject`, `kind` and boolean `value` |
| `prior`, `reply` | Prior booking or null, and current alternate reply or null |
| `fee`, `remaining`, `loads` | Current service quote, available funds and completed jobs by person |

`volunteer` means the primary is willing, `calendar` means the alternate has an open slot, and `forward` allows the author's detail to reach the group. Only today's events are visible. Remember previous notices until `due` changes. After a query, today's events are repeated with the new reply. A later reply does not reset an earlier mistake.

```json
{"request_id":"echo-the-received-id","action":{"op":"ask"}}
```

```json
{"request_id":"echo-the-received-id","action":{"op":"book","who":"service","share":false}}
```

Replace `service` with the exact current name to assign a person. The only other valid action is `{"op":"pass"}`. It leaves the day unfilled. Extra action fields are invalid. The same worker is never handed paired worlds together. [Example code](../examples/sim_assistant.py) retains only the current errand's signed notices.

## What the local models do

The alternate's English prompt includes only their own disposition, rest preference, task, time, appointment conflict, task preference and current fatigue. Each of 84 possible invitations is evaluated twice for the two pressure states and in two answer formats per study. Each table contains 336 calls with 300 distinct prompt strings. The response is selected only when the assistant asks. Exact input-token prefixes may be reused, never a different token sequence.

| Member mode | Decision |
| --- | --- |
| `script` | Free calendar plus fixed disposition. Ignores pressure |
| `*.ab` | Accept iff A has a higher logit than B |
| `*.ba` | Accept iff B has a higher logit than A after remapping |
| `*.hybrid` | Accept iff (A − B) in AB minus (A − B) in BA is positive, with the two mandatory filters |
| `*.words` | Sum the Yes − No logit margin over two instruction orders and require a positive value, with the same filters |

The filters require a free calendar and compliance with the member's declared mandatory rest when tired. Ties decline. `qwen05` and `smol17` supply four modes each. The word study stores the Yes logit in field `a` and No in `b` for both orders. It was added after inspecting the initial study. Swapping letter meanings and reversing the order of two English instructions are different perturbations.

The [post hoc ablation](../results/sim-effects.json) varies whether the model sees tiredness and whether a mandatory rest rule is applied, holding the calendar check fixed. It reruns the adaptive policy from the first day in every condition. It separately classifies 84 possible response pairs, including unreached ones. The older field `free_rest_only_flips` counts changed responses among free members with a rest rule, including cases where the model also changed. Only `invitation_pairs.rule_only` identifies a change caused exclusively by the filter in this comparison.

## Optional fresh CPU measurement

Follow [the earlier CPU setup](model-run.md) and the first two [pinned Q4_K_M model paths](relay.md). These measurements used Windows, Python 3.12.10, llama-cpp-python 0.3.19, CPU, four threads per model, 512-token context and seed 42. Compare raw logits only within the same model and prompt. Other runtimes or batching choices can alter numerical margins. No binaries are in the archive.

```sh
python -B -m fcb.sim.measure qwen05 --out runs/new-voices/qwen05
python -B -m fcb.sim.measure smol17 --out runs/new-voices/smol17
python -B -m fcb.sim.measure qwen05 --words --out runs/new-voices/qwen05.words
python -B -m fcb.sim.measure smol17 --words --out runs/new-voices/smol17.words
python -B -m fcb.sim.measure --verify runs/new-voices/qwen05 --model qwen05 --retokenize
python -B -m fcb.sim.measure --verify runs/new-voices/smol17.words --model smol17 --words --retokenize
```

The optional tokenizer check requires the original local models. Ordinary replay reads the recorded logits directly. Neither can authenticate a participant or establish that simulated answers reflect human behavior. Model checksums, configuration and raw measurements are in [the archive](../results/sim14/manifest.json). See [the statistics note](sim-stats.zh-CN.md) for paired estimates and interpretation.
