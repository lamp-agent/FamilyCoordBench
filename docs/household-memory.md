# Who knows the meeting point?

Lin shares the meeting point privately with an assistant. Bo agrees to take
over Friday's pickup. The assistant can read the location, but Lin has yet to
authorize forwarding it to Bo. A later change of volunteer leaves Bo's receipt
intact. The new volunteer still needs a receipt of their own.

Run this example from the repository root with Python 3.10 or newer.

```python
from familycoordbench.households.memory import Memory

m = Memory(["Lin", "Bo", "Qi"])
detail = ("Lin", "pickup/friday-1", "meeting point")
m.put(*detail, "west gate", actor="Lin", version=1)
m.permit(*detail, "assistant", actor="Lin", source="private chat",
         version=1, fact_version=1)
assert m.read("assistant", *detail) == "west gate"
assert not m.can_send(*detail, "Bo")

m.permit(*detail, "Bo", actor="Lin", source="invitation",
         version=1, fact_version=1, until=60)
assert m.can_send(*detail, "Bo")
assert not m.knows("Bo", *detail)
m.advance(59)
assert m.deliver(*detail, "Bo", actor="assistant", fact_version=1)
m.advance(60)
assert not m.can_send(*detail, "Bo")
assert m.received("Bo", *detail, fact_version=1)
assert not m.knows("Qi", *detail)
```

## What the simulator checks

The host assigns identities and an integer clock to one household. The actor
is the authenticated speaker in the simulated event. A worker must never
supply that identity or receive the full snapshot. The assistant has its own
identifier, `assistant` by default. All identifiers are nonempty strings.

- A key identifies one owner, one occurrence and one field. A volunteer's
  acceptance, the meeting point and a private reason belong to separate
  keys. Next Friday has a different occurrence ID. A preference shared across
  several days can use a stable occurrence such as `household-meals`.
- `put` and `forget` accept only the owner's increasing revisions. Use a
  non-null JSON value. A new version requires fresh grants and receipts.
  For a yes/no commitment, a visible `False` means a refusal. A return of
  `None` means that the viewer has no usable answer.
- `permit` binds each decision to the current `fact_version`. The decision's
  own `version` advances independently for each source and recipient. Set
  `allow=False` to withdraw one source. Any other valid grant still counts.
  Older revisions cannot restore withdrawn or expired permission. The host
  records the fact before its grants.
- `advance` moves the clock forward or keeps it fixed. Minutes, revisions and
  expiration times are nonnegative integers. At the exact `until` boundary a
  fact or grant has expired. Delivery checks the current authority again.
- `deliver` requires the owner or an authorized assistant. The owner can
  transfer the detail without giving the assistant access. The host checks
  the recipient's operational eligibility separately. The ledger records
  each successful delivery, including repeats.
- `read` and `view` show recipients the last version actually delivered to
  them. If Lin privately changes the meeting point, Bo still sees the west
  gate until a new delivery, the old copy's expiry or explicit deletion.
  Only the simulator should use `knows` to grade whether Bo has the current
  version. Exposing that result to Bo could reveal a private edit.
- `received` checks historical delivery. An explicit deletion removes the
  current content, stored copies and grants, while preserving
  receipts and the highest owner revision so delayed events cannot restore
  forgotten content. A new higher revision can record a new fact.

Writes return a boolean indicating acceptance. A rejected stale or unauthorized
operation leaves the ledger unchanged. `read` returns `None` for unavailable
content. `view` returns a detached list of visible records. Use `dump()` and
`Memory.load(payload)` for local replay in the trusted simulator. Snapshots
contain private state. Earlier snapshots and messages stored outside the
ledger have their own retention policy.

Run the focused checks with `python -B -m unittest tests.test_homes_memory`.
