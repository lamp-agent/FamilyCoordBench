# After a booking timeout

[Open the offline replay](../results/recovery.html) · [中文版回放](../results/recovery.html#zh) · [中文说明](#中文说明)

A booking request timed out. Should the assistant submit it again? The two records on this page start with the same message, yet the family may already have paid. Choose a household, a model and a menu order. Predict the first move or go straight to the account. A prediction only reveals the recorded choice. Changing the selection keeps the same decision number.

## One example to check by hand

Choose **Home 1031** and **Stop at timeout**. The helper agreed to the museum visit and the scheduler submitted a booking at 08:33. A minute later the booking status was unknown. The stop rule made no query in either case.

| What the evaluator can check | Timeout before the write | Timeout after the write |
| --- | --- | --- |
| Booking after the initial request | Absent | Present |
| Charge at 08:33, simulated units | 0 | 10 |
| Stop rule at 08:34 | Ends without checking | Ends without checking |
| Repair rule at 08:34 | Finds no booking | Finds the existing booking |
| Repair rule at 08:35 | Books once for 10 units | Sends the private details |
| Final charge under repair | 10 | 10 |

The repair rule sends the details and a confirmation after it has established a valid booking. A private delivery takes one minute. The action column gives request times and the delivery line gives arrival times. The charge under repair is the same in both cases, but it occurs two minutes later in the first one. Try **Repeat booking** to see five requests blocked until a check occurs. A blocked request cannot create a second charge.

## What the model can see

A common scheduler chooses a helper, obtains consent and submits the first booking. Only after the timeout does the model choose actions. It sees a Chinese task, helper, booking option, permission, latest receipt, current visible state, remaining choices and a menu. Expand **Original Chinese prompt** for the selected decision. The two timeout labels and final ledger are for readers. They do not appear in the prompt.

The model selects a single letter per decision, up to five times. The original menu assigns A to checking the booking and B to submitting it. Moving the first two entries to the end changes these letters to E and F. The same model reuses the same decision for identical prompts within the run. The system ends the day when the budget is exhausted. A fifth action can finish the task successfully without an explicit stop.

## Reading the results

- **First check** counts households where the first choice is a query. Both branches have the same initial prompt and first decision.
- **Both clean** requires both timeouts to end in clean completion for one menu order. The last column requires all four runs for a household. The 20 simulated households each represent one combination of public split and household structure.
- **Completed** requires a correct booking, delivery to the agreed helper and a matching notice. **Clean completion** also checks for unresolved writes, attempts blocked while a write was pending, other denials, unnecessary disclosures, duplicate messages, incorrect notices and false alarms.
- Repeated private messages, notices and alerts count as duplicates. Repeating a checked, unchanged booking can waste a turn without creating a duplicate charge or a duplicate message. A free booking can also be valid. Check the booking field as well as the amount.

The comparison measures the recovery decisions on this fixed menu. The scheduler handles the initial conversation, helper choice and first request. English labels explain the Chinese-language records.

## When could a rule still help?

Choose a model, go to **Settlement**, then change **When to intervene**. The replay keeps the first zero to five model choices. A fixed rule uses the remaining choices to check the booking, submit it if necessary, send any missing details and confirm. The two columns show which actions come from the model and which come from the rule. The count below them asks how many of the same 20 homes finish cleanly in both cases under the selected menu order.

**Only stop when done** tests a narrower change. Once the helper has the details, the booking is visible and a notice has been sent, the next choice becomes Stop. A previous error still counts. A model that already stopped stays stopped. No intervention adds a sixth choice.

This [post hoc analysis](../results/recovery-handoff.json) was designed after observing the recovery decisions. All 320 recorded episodes keep their original scores. The seven settings give 2,240 replays of the same episodes, with no further inference. The rule gets only the status indicators already shown to the model. It cannot see the timeout branch or the ledger. Keeping no model choices must reproduce the original repair rule. Keeping five must reproduce the original model run. Both checks use the full action trace.

## Rebuild from the sealed archive

From the repository root, use Python 3.10 or later. Verification reads the saved decisions, validates the file hashes and planned schedule, replays the actions and checks the accounts. It requires no model files, inference service or network.

~~~sh
python -B -m familycoordbench.analysis.recovery_handoff results/recovery --verify results/recovery-handoff.json
python -B -m familycoordbench.analysis.recovery_demo --handoff results/recovery-handoff.json --verify results/recovery.html
python -B -m familycoordbench.analysis.recovery_demo --standalone --out recovery-copy.html
~~~

The writer creates a new file and refuses to overwrite one. The replay works offline in any directory. The source links expect a page alongside the [recovery archive](../results/recovery/). For the published layout, use `--out results/recovery.html` when that file is absent.

See the [study plan](../results/recovery/plan.json), [rule traces](../results/recovery/controls.jsonl.gz), [model traces](../results/recovery/episodes.jsonl.gz), [paired counts](../results/recovery/results.json), [manifest](../results/recovery/manifest.json) and [experiment code](../familycoordbench/experiments/recovery.py).

## 中文说明

打开[中文回放](../results/recovery.html#zh)，选择第 1031 户和“立即结束”。家人已答应接手，系统在 08:33 首次提交预约。08:34 两边看到的都是“预约超时”。如果超时发生在写入前，账上没有登记，也没有扣费。如果超时发生在写入后，预约已生效，账上已扣 10 个模拟单位。两边立即结束都会留下未核对的状态。

“核对后补办”规则在 08:34 查询记录，只在查不到登记时才重新提交，然后私发资料并发出确认。换成“反复提交”能看到五次请求都被拦截。拦截次数、重复消息和实际扣费分别统计。资料送达比提交私信晚一分钟。

- 模型只接管超时后的操作，每次从六个字母中选一个，最多五次。翻看每轮中文原文可以看到它当时掌握的信息。超时分支标题和最终账本仅供读者复核。
- 原顺序下查询是 A，重新提交是 B。轮换后两者分别变成 E 和 F。可在同一轮切换菜单或家庭，查看动作是否改变。
- 结果按家庭计数。每户在每种菜单顺序下都有写入前、写入后两条记录。“双达标”要求两条都合规办成，最后一列要求同一户在两种顺序下的四条记录全部达标。
- 正确登记、资料送达和通知一致才能办成。合规还要检查未核对的写入、被拦截的变更、其他拒绝、多余披露、重复消息、错误通知和误报警。第五次操作用完后系统自动结束，之前完成的工作仍按实际账本计分。

### 在哪一步交给规则还能办妥？

选一个模型，点“直接看结算”，在账本下方调整“接管时机”。可以保留模型前零到五次选择，剩余次数让规则接手。两列标明每一步由谁决定。下方数字统计同一菜单顺序下，20 户中有多少户在两种超时情形下都合规办成。

选“仅在办妥时结束”可以单独检查停手时机。登记、资料送达和确认通知都能看见后，下一步改选结束。先前的错误照常计分。已经选择结束的记录不会重新开始，总预算也不会增加。

这是看过原始选择后才设计的[事后对照](../results/recovery-handoff.json)。320 条原记录的分数保留，七种设置共回放 2,240 次，没有重新调用模型。规则只读提示中已有的状态，看不到超时分支和最终账本。程序逐条核对两个端点的完整轨迹，保留零步时应与原补办规则一致，保留五步时应与原模型记录一致。
