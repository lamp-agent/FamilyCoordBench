# When does a second message help?

In these simulations a first answer can be a promise, a request to check again, or a refusal. A member who says they need to check their shift has made no commitment. If the assistant sends two more messages while a reply is pending, a quieter member might opt out of the next request.

## One change at a time

The [catalog](household-catalog.md) supplies 120 households of four fictional adults. The [member model](../familycoordbench/households/people.py) gives each person a calendar, a task preference, a weekly workload limit, a response delay and a communication style. Each of nine conditions starts with a fresh copy of that person. The same member therefore supplies every comparison. These effects describe the chosen rules. We have no population estimates for how often people would react this way.

| Condition | Active commitments out of 480 | Intervention |
| --- | ---: | --- |
| Single | 238 | Ask once about an unfamiliar service |
| Clarify | 480 | Ask again only after an explicit request to check back |
| Preferred | 480 | Ask about a preferred service |
| Clash | 0 | Move the job into a busy period |
| Full | 0 | Fill the prior seven-day workload |
| Pings | 0 | Send two duplicates on an earlier invitation |
| Pings without feedback | 480 | Retain the duplicate messages but disable their effect on cooperation |
| Withdraw | 0 | All 480 commit first, then explicitly withdraw |
| After hours | 480 | Contact a member at bedtime for a task the next evening |

Conditional follow-up needs **722 invitations**, compared with 480 if the assistant only asks once. Follow-up here uses the simulator's intent to isolate its behavior. A competing assistant sees only reply text. The after-hours first reply takes a mean of 526 minutes. If a reply would fall inside a busy or sleeping period it waits for the next available minute. No contact arrives sooner because of a duplicate. Pending replies can be canceled on withdrawal. Two overlapping promises cannot both be registered as work. The seven-day window also protects commitments already made for later in the week.

[Design](../results/cooperation/plan.json) · [Counts](../results/cooperation/results.json) · [Compressed event records](../results/cooperation/members.jsonl.gz)

## Does the wording convey the decision?

Two local writers each produce 48 messages, crossing two languages, four styles and six intentions. The only information sent to the writer is the intended response and the style. We retain every output, including tangential replies and truncations. An unclear reply can be appropriate grounds to wait even when an internal state would have authorized a booking. Report both such disagreements and task completion. The writer cannot change a private decision, grant permission or inspect another member's messages.

For example, the same reply “好的，我明白了。” appears under two different intended decisions. This makes the distinction unidentifiable from that string alone. Human reviewers can flag unclear wording. Until then, the scripts and the two banks support sensitivity tests only.

[Voice design](../results/member-voices/plan.json) · [Counts](../results/member-voices/results.json) · [Local inference and model pins](local-inference.md) · [Delivery and permission rules](household-memory.md)

## Reproduce

Run the first two commands on Python 3.10+ without a model. The third command exercises the memory study. Use a fresh output directory for each run.

~~~sh
python -B verify_local.py --scope members
python -B -m familycoordbench.households.cooperation run --out runs/cooperation
python -B -m familycoordbench.households.recall run --out runs/recall
~~~

Generating new replies is optional and needs the two [local weights](local-inference.md). The reference used the same prompt, seed, thread count and token ceiling for both models. Timings and floating-point results can differ across machines.

~~~sh
python -B -m familycoordbench.experiments.voices prepare runs/voices
python -B -m familycoordbench.experiments.voices generate runs/voices qwen05
python -B -m familycoordbench.experiments.voices generate runs/voices qwen3b
python -B -m familycoordbench.experiments.voices seal runs/voices
python -B -m familycoordbench.experiments.voices verify runs/voices
~~~

## 中文速读

480 名合成成员都有自己的日程、工作量和回复延迟。对一项非偏好任务，只问一次有 238 人接下。明确说要查日程的成员再问一次，480 人都接下，联系次数也增加到 722 次。若先连续催问两次，仿真成员会拒绝接下来的请求。关闭这条反馈规则后，接单数恢复到 480。这里的数字用于检查仿真规则能否改变结果，不能用来估算真实家庭有多少人会反感催促。

两款本地模型共生成 96 条原始回复。生成文本会改变助手能读到的内容，不能替成员授权。成员已经答应、助手读懂了答复、办事处完成登记、接手人拿到新版指令，是四个分别核验的问题。
