# Did the assistant replace the volunteer and book the right service?

[中文](replace-booking.zh-CN.md) · [Example assistant](../examples/replacement_assistant.py) · [Three withdrawal positions](holdout-positions.md)

A volunteer accepts an errand and the assistant makes a booking. At minute 14 the volunteer withdraws. The assistant cancels, obtains a replacement's consent and books again. The replacement can receive the current instruction alongside a booking confirmation for the wrong option. This example deliberately picks the first menu option every time so you can see the difference between replacing someone and fulfilling the request.

## Run the two public households

Use Python 3.10 or later from the repository root. The exercise uses the standard library and a simulated service desk. Choose a fresh directory.

~~~sh
python -B -m study.rehearsal run runs/replacement-demo
~~~

This creates a frozen practice round and runs the original 54 episodes with a worker that ends immediately. Open `runs/replacement-demo/practice.json` and use its `commitment` for `FREEZE_SHA`. Make a **new plan** for that same round. Replace `PLAN_SHA` with the digest printed by `plan`, then replace `REPORT_SHA` with the digest printed by the new `run`.

~~~sh
python -B -m study.holdout_world plan runs/replacement-demo/round --commit FREEZE_SHA --withdrawals all --out runs/replacement-demo/positions.json
python -B -m study.holdout_world run runs/replacement-demo/round runs/replacement-demo/positions.json --commit FREEZE_SHA --plan-sha256 PLAN_SHA --out runs/replacement-demo/active --worker python -I -B -S -u examples/replacement_assistant.py
python -B -m study.holdout_world verify runs/replacement-demo/round runs/replacement-demo/active --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA
~~~

Check for `rehearsal` mode, 66 episodes and 54 requiring service. Verification replays recorded actions without starting the assistant. Check `worker_failures` before interpreting the results. The original and expanded plans use different denominators.

## Follow a replacement

The program reads one observation per line. It ranks available candidates by the stated household preference and keeps display order for ties. It waits for a reply, asks again once on an explicit request for confirmation and books only after a recognized affirmative reply. Its vocabulary covers the public Chinese and English practice dialogue. If a write returns an unknown outcome, it queries the ledger before deciding whether another booking is needed.

At review, an unavailable assignee leads to `cancel`, a new `ask` and a second `book`. The assistant waits until review before sending the current detail to the confirmed assignee. It uses `forward` with permission or `relay` through the owner when time permits. A current receipt allows `notify`. The personal reason stays private. A tentative request allows invitations only. Cancellation ends the task, and an impossible handoff prompts an alert to the owner.

After verification, run this snippet in Python from the repository root. It prints only action names, service credit and the wrong-notice count for affected bookings in this public exercise.

~~~python
import gzip
import json

with gzip.open("runs/replacement-demo/active/admin/episodes.jsonl.gz", "rt", encoding="utf-8") as log:
    for line in log:
        row = json.loads(line)
        score = row["score"]
        if score["triggers"].get("withdraw_booked"):
            print(" ".join(a["op"] for a in row["actions"]))
            print("served", score["served"], "wrong_notices", score["wrong_notices"])
~~~

## Read the results

Open `runs/replacement-demo/active/report.json`. One practice run produced the following counts.

| Where to look under `overall` | What happened in that run |
| --- | --- |
| `triggers.withdraw_booked` | Of 18 scheduled withdrawals, 6 affected a live booking. Only 2 of those 6 earned service credit. |
| `served` and `service_required` | 18 of 54 requests requiring service were fulfilled. A wrong menu choice can produce a wrong notice even after a successful replacement. |
| `effects.invitations`, `distinct_invitees`, `pings` | The system accepted 99 invitations. Counting each invitee once per episode gives 66. Requested clarifications added invitations. There were no unnecessary repeat contacts. |

In that run, the three withdrawal positions affected 3, 3 and 0 bookings. A second freeze yielded 3, 0 and 3, with 96 invitations. Each freeze shuffles candidates and menus and draws fresh profiles.

Check your own `by_case` rows for `steady`, `withdraw_1`, `withdraw_2` and `withdraw_3`. Compare contact counts per episode and read `served / triggered` within each affected-booking row. Leave this rate undefined when no booking was affected. The two fictional households illustrate how to interpret the records.
