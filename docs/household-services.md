# Reservations and lost replies

A household sends a booking. The service times out. Either the request never reached the ledger or the payment succeeded and only the reply was lost. The assistant sees the same calendar and available budget in both cases. Querying the affected appointment reveals which action is needed.

The [service desk](../familycoordbench/households/services.py) is a local simulation for a single household. Its inputs are fictional [catalog](household-catalog.md) tasks. No network request, payment or real booking occurs.

## Try both outcomes

Run this example from the repository root with Python 3.10 or later.

~~~python
from familycoordbench.households.catalog import templates
from familycoordbench.households.services import ServiceDesk

card = next(t for t in templates() if t["id"] == "instrument")
for fault in ("before", "after"):
    desk = ServiceDesk(["m0", "m1"], budget=40)
    desk.define("week1", card, start=980, end=1010, fault=fault, lang="en")
    request = dict(op="book", who="m0", choice="Blue whale")
    response = desk.act(920, "week1", request)
    assert response["code"] == "unknown"
    assert desk.view() == dict(balance=40, calendar=[], pending="week1")

    check = desk.act(921, "week1", {"op": "query"})
    if check["booking"] is None:
        desk.act(922, "week1", request)
    assert desk.view()["balance"] == 25
~~~

The example tests the payment and booking boundary. The service accepts any offered choice. The environment must separately check whether the person had authority, received the instruction and chose what the family requested.

## Clock, fees and availability

Use one `ServiceDesk(members, budget)` per family. Each occurrence, including next week's repeat, gets its own task ID. The environment provides trusted terms via `define(task_id, task, start, end, *, fault=None, lang="zh")`. The interval is occupied from the first included minute until the first excluded minute. Include travel in the interval if the experiment models it. The issuer fixes the service, resource, fee and exact three labels for the selected language. The desk does not store the answer key, private instruction or withdrawal reason.

Only the environment can deposit funds through `credit(now, amount)`. Time cannot go backwards. All times and fees are nonnegative integers. At or after the start, no new reservation, change or cancellation for the occurrence can take effect. A lookup is still possible after the appointment has ended.

Call `act(now, task_id, action)` for one operation. A successful reply has `ok=True` and includes the current `booking`, or null if absent. A failed operation has `ok=False` and a null booking field. The last confirmed state remains available from `view()`.

| Action | Success codes and effects |
| --- | --- |
| `{"op":"book","who":"m0","choice":"Blue whale"}` | `booked` debits the fixed fee. A new person or choice gives `updated` without a second fee. An exact repeat gives `unchanged`. |
| `{"op":"cancel"}` | `cancelled` releases the person and resource and refunds the fee. A repeat gives `absent` with no refund. |
| `{"op":"query"}` | `queried` gives the actual record or null. Querying the pending task also reconciles the calendar and balance. |

Invalid actions or selections give `invalid`. Other definite refusals are `unknown_task`, `started`, `member_busy`, `resource_busy` and `budget`. Overlaps block the same person or the same named shared item. The special resource `none` imposes no resource constraint. An unsuccessful attempt to reassign leaves the original reservation in place.

## What the assistant can know

Use `fault="before"` to inject a failure before the first valid mutation, or `fault="after"` to lose its reply after committing the change. Both yield `unknown`. The constructor sets one household-wide fault, defaulting to `"none"`. An explicit per-task setting in `define` overrides the household setting for that occurrence, including an explicit `"none"`. Tasks with overrides leave the household fault for the next eligible task without an override. Lookups, rejections and unchanged requests never consume a fault.

While a result is unknown, another write returns `query_required`. This prevents inferring a hidden payment by testing the remaining budget or probing a competing resource. A query on a different appointment leaves the uncertainty in place. A policy can reconcile even after a day change. Each experiment should expose that lookup.

`view(since=minute)` filters out reservations ending at or before that minute while preserving the pending ID. Omit the filter for the entire acknowledged calendar. Only these views and tool replies should be used in policy observations. Actual balances, `booking(task_id)` and the `journal` are reserved for the environment and the grader. Related tools should also wait for reconciliation before projecting uncertain effects into the assistant's calendar or task history.

Each journal entry records the time, occurrence, operation, reply code, actual effect, signed balance change and resulting booking. The initial budget plus the sum of the changes equals the settled balance. This holds even when a charged booking is still hidden from the assistant. Run `python -B -m unittest tests.test_homes_services -v` to exercise the two failure paths, cancellation boundaries and independent accounting checks.
