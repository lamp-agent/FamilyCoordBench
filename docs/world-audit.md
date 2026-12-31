# Checking the household ledger

Did the reservation go through when the reply was lost? A charge and an unchanged public calendar can both be correct until the assistant queries the service. The [independent checker](../familycoordbench/world/audit.py) reconstructs the private booking, the payment, the assistant's query and the final score separately. It reads the original private agenda and the completed interaction. It never calls the environment, a policy, the reservation service or the memory store.

## Run a check

From the repository root, use Python 3.10 or later. This example checks seven simulated days in memory. It does not need network access, weights or a running server.

~~~python
from familycoordbench.world.audit import audit
from familycoordbench.world.environment import HouseholdEnv
from familycoordbench.world.policies import Rule

env = HouseholdEnv(1001, 7, language="en", last="after")
agent = Rule("cautious")
view = env.reset()
while view is not None:
    view, done = env.step(agent.act(view))
summary = audit(env.agenda, env.evidence(), env.evaluate(), language="en")
assert summary["days"] == 7
print(summary)
~~~

Call `audit(agenda, evidence, outcomes, *, language="zh")` after the full run. It returns `days`, `actions`, `charges`, `sent`, `complete`, `clean` and `balance`. Here `charges` counts **all journal entries**, including deposits and zero-delta queries. `sent` counts delivered details. `balance` is the final balance. Any mismatch raises `ValueError`. Audit inputs contain private simulator state and should never be given to the assistant.

## Evidence the checker reconstructs

1. **Time.** Each day starts at 08:30. Every action consumes one minute except a declared wait and an early end. The recorded decisions must span the day through minute 29. Review at minute 14 precedes simultaneous replies and deliveries. An outstanding invitation expires after the final minute's arrivals.
2. **Consent.** From the synthetic roster, accepted invitations, the previous seven days of commitments and the last day's repeated contacts, the checker recomputes eligibility, reply delays, repeat pings, confirmation times and withdrawals. It verifies the private intent records and the timing, recipient and task of each visible reply. A sentence that sounds affirmative cannot authorize a booking by itself. The checker leaves the exact wording to [trace replay](../familycoordbench/world/traces.py).
3. **Balances and bookings.** The first opening balance is zero. Each following day starts with the previous day's settled balance. The checker accounts for credits, disposable holds, protected reservations, shared resources, initial charges, updates and cancellation refunds. A failure before writing leaves no new reservation or debit. A failure after writing can leave both, even with an identical public response. The overnight settlement query clears an unresolved operation without giving the assistant credit for having checked it.
4. **Information.** The checker dates each permitted send and reconstructs receipt by person and version. It checks which members were informed, unnecessary disclosures, duplicate delivery, notification changes and revocations. A message queued before an amendment can arrive too late. A relay stops if the designated person withdraws before delivery. A direct message to a permitted but superseded volunteer can still arrive, and the checker accounts for the excess disclosure.
5. **Scores.** The checker independently derives the need for service, cancellation or escalation and verifies every daily score, including the option, agreement, receipt, notification state, hold, completion, errors and workload measures. An outcome marked complete can still fail the clean criterion. The workload comparison uses recorded commitment minutes and provides no measure of perceived fairness.

## Scope

The 0.19 protocol retains every successful confirmation in the private settlement. The checker rebuilds each one from the booking at that minute and the instruction in force before or after the review. A correction can restore completion while the earlier incorrect message still prevents clean completion. A later cancellation by the household does not undo a mistake already made. The protocol also distinguishes denied sharing, unconfirmed assignments, blocked changes, actions before reconciliation and stopped deliveries. Reproduce an older archive using the revision that produced it.

The checker is specific to the published household protocol and the [four-adult catalog](household-catalog.md). It assumes a trusted agenda and run configuration, at most one new evening errand per day, and the catalog's morning availability bounds. It reconstructs cross-day dependencies instead of accepting yesterday's reported totals. If these conditions change, version the checker alongside the protocol.

Comparing a consistent journal to its agenda cannot establish who produced the actions, that a model saw the recorded observations, or that simulated participants speak or behave like people in real households. Pair this check with the archived observation and settlement digests, frozen plans and an independent review of the simulation assumptions.

Run `python -B -m unittest tests.test_world_audit` to exercise the checks against both normal and altered records.
