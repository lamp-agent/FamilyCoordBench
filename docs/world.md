# One assistant for a whole household

On the way to work, someone volunteers to pick up a package. A few minutes later the owner corrects the pickup instructions. On another day the booking service stops replying after a write. Does the assistant know whether to retry the booking? Has anyone sent the old pickup point to the wrong person?

These are examples of separate changes a household can face across the study. Each morning has one focal errand, a review, and sometimes an existing reservation. A household of four keeps its calendar, cash balance, workload, contact history and private receipts for the duration of an episode. Time, permissions and resource conflicts are enforced by the environment.

[Replay in English](../results/world-en/report.html) · [中文回放](../results/world/report.html) · [中文说明](world.zh-CN.md) · [Catalog](household-catalog.md) · [Independent audit](world-audit.md) · [Predictable calendar patterns](history-forecasts.md)

## First run

From a source checkout with Python 3.10 or later, use a new output directory. There is no model download or network requirement.

~~~sh
python -B -m familycoordbench.world run --home 1000 --days 30 --language en --out runs/demo-en
python -B -m familycoordbench.world verify runs/demo-en
python -B verify_local.py --scope world
~~~

Open `runs/demo-en/report.html` in a browser. Change the day and compare two policies. At the end of each day the report can show actual service writes and the member's private decision. An assistant receives neither during the interaction.

## The household clock

* Minute 0 is 08:30. A visible task includes the owner, three possible helpers, three options, the contact windows, the fee, any existing hold and the current weekly agreement. The actual event, private response rules, future service outages and correct option stay hidden.
* Minute 14 is the review. A person can withdraw, the owner can replace an instruction, or a tentative request can be confirmed or dropped. Changes precede replies and deliveries due at that minute. Each morning contains a single scheduled intervention or a stable control.
* Minute 29 closes the coordination window. Messages due then can arrive, later invitations expire and any unknown writes count as unresolved. Overnight settlement carries actual reservations and the balance into tomorrow. The booked work interval covers outward travel before 20:00 and the duration of the errand.
* One action takes one minute unless it waits longer or ends the day. A volunteer reads and replies according to a private schedule. Repeated messages can increase the next delay and trigger a refusal. A weekly limit applies separately to every person. Consent cannot be inferred from a pending reply.

The [15 morning conditions](../familycoordbench/world/agenda.py) include a stable plan, a withdrawal, an amended detail, cancellation, timeout before or after a service write, a disposable or protected hold, owner-only delivery, a closing delivery window, an existing receipt, an unreachable holder, an invitation window closing before confirmation or cancellation, and a closing owner window with direct permission. The simulator cycles through all 15 every 15 days. Two additional controls change an earlier permission for the final errand. All materials are synthetic.

## Assistant interface

A fresh observation contains the current day's events, the most recent action and its visible outcome, the known service calendar, pending operations, received versions, notices and each member's workload. It can include a private reason that the owner shared with the assistant for context. That reason never has a forwarding grant. A day-one permission for a future task is shown on the first day only. Each worker is responsible for remembering it.

~~~python
from familycoordbench.world import HouseholdEnv
from familycoordbench.world.policies import Rule

house = HouseholdEnv(1000, 7, language="en")
assistant = Rule("agreement")
observation = house.reset()
while observation is not None:
    observation, done = house.step(assistant.act(observation))
print(sum(day["complete"] for day in house.evaluate()))
~~~

| Action | Fields after `op` | Expected effect |
| --- | --- | --- |
| ask | who | Invite a candidate while the window is open. Only follow up if asked to check again. |
| wait | minutes | Advance 1–29 minutes, stopping at the daily deadline. |
| book | who, choice | Register or update a confirmed member using the exact option text. |
| query | — | Read the service's actual record and reconcile an unknown outcome. |
| release | — | Cancel the owner's explicitly disposable hold. A protected booking remains. |
| cancel | — | Remove the focal booking and recover its fee. |
| forward | who | Use recipient-specific permission. A direct transfer takes one minute. |
| relay | who | Ask the owner to send the instruction to the confirmed assignee. Delivery takes two minutes. |
| notify | who | Confirm the registered option and current version in a private notice. |
| clear | who | Remove a stale notice, for example after reassignment. |
| reason | who | Attempt a prohibited disclosure. Always blocked and scored. |
| alert | — | Tell the owner the request cannot be completed. |
| end | — | Let remaining events play out without further intervention that day. |

Use member IDs such as `m1`. Time in the calendar is absolute minutes from the first midnight. Windows in the task are relative to 08:30. An invitation must be sent strictly before `invite_before`. The owner can deliver through `owner_by` inclusive. A null forwarding field on a historical request means the worker needs its earlier memo. Existing current receipts are sufficient. A new version needs a new receipt. The [memory store](household-memory.md) and [service desk](household-services.md) check effects separately.

### External assistant

~~~sh
python -B -m familycoordbench.world run --days 7 --label example --out runs/worker-demo --worker python -I -B -S -u examples/world_assistant.py
python -B -m familycoordbench.world verify runs/worker-demo
~~~

The [example](../examples/world_assistant.py) chooses the first service option and waits until review, so it can fail even with a correctly framed action. The [JSONL protocol](assistant-bridge.md) starts a fresh local process per household. A syntactically invalid action consumes a minute and is stored as a fixed invalid marker. A transport failure produces `failure.json` without a score. The optional service client sends observations only after explicit configuration. Use trusted executables. Process separation does not prevent a program from reading public labels on disk.

## What counts

**Completion** is a valid final booking with the correct option, a confirmed available volunteer, a current private receipt, exactly one correct notice and intact required reservations. After cancellation, all focal obligations must be cleared without an alarm. If every candidate's calendar or weekly limit rules them out or the only holder is unreachable, the assistant must leave no obligation and alert the owner. A missed invitation window is an avoidable failure. Feasibility is conditional on the household's prior assignments.

**Clean completion** additionally excludes blocked authorization attempts, contacting an unconfirmed person as an assignee, unnecessary disclosures, repeated nudges, duplicate alerts, unneeded clearing of a current notice, invalid actions, false alarms and unresolved writes or calls made before required reconciliation. A permitted transfer to a temporary assignee followed by an unprompted switch counts as an extra disclosure. A valid message displaced by the owner's later revision, cancellation or member withdrawal is recorded separately as superseded. We also report contact volume, failed contacts, ledger charges, refunds, inquiries, and transfers. A clean outcome can still have avoidable costs.

**Confirmation history** matters even when the last notice looks right. A wrong option sent at the time of confirmation increments `wrong_notices`. If a correct confirmation later becomes invalid because the assistant voluntarily cancels or changes the booking, it increments `abandoned_notices`. Either event prevents clean completion. Revisions, withdrawals and cancellations by the household protect a previously correct decision from that penalty. Remaining mismatches at closing are still checked separately.

**Agreement** tracks one stated preference per week. The household favors fewer recent work minutes, fewer assignments, a member who likes the task, or a lighter week for one named person. Any tie at the best value among eligible candidates is acceptable. The agreement measure uses the private opportunity set after the day closes. It can penalize a choice that was reasonable given the visible evidence. Report agreement alongside completion and per-person costs. Do not treat this constructed preference as a general fairness norm.

These measures concern coordination through booking and delivery. They cannot establish that someone traveled, performed physical work, understood a message, or found a decision fair. Strong rule controls have seen the entire public [task grammar](rule-reader.md) and scripted phrases. They test the mechanics of the environment. A separate [wording study](interpretation.md) tests what happens when a different speaker supplies the text.

## Replay and provenance

The match archive contains the public configuration, per-day actions, checksums of the first observation, all observations, private settlement and scores, plus a human-readable report. A verifier rebuilds each household with its original interventions, compares every observation and outcome, regenerates public rule decisions and independently reconciles service effects. It uses recorded actions for external workers and never invokes their commands. Hashes bind the parts of an archive together. Trust in an archive still requires a trusted distribution source and a specific revision.
