# 听完第一位家人的答复，接下来联系谁？

[English](second-contact.md) · [试做和接入](#给自己的助手试做) · [公开计划](../results/second-contact/plan.json) · [参照策略](../results/second-contact/controls.json)

**[先试三种时间安排](../results/second-contact.html#zh/1000/7/ABC)**。在本地打开 HTML，选一位家人，看两种可能答复分别能落实哪些预约、花多少钱。切换到规则策略，就能检查候选人调换位置后哪些题会出错。页面提供中英文讲解，模型使用中文原题。

第 1000 户要取纸箱、到义卖会值班、印活动手册。晓晴已经回复“只晚场”。还能问一个人，你会问谁？

| 三种安排 | 问知夏 | 问秋实 | 问谷雨 | 期望得分最高 |
| --- | ---: | ---: | ---: | --- |
| 原日程 | 7 | 5.5 | 6.5 | 知夏 |
| 只把印手册的晚场推迟 5 分钟 | 7 | 7 | 8 | 谷雨 |
| 只把值班的晚场推迟 5 分钟 | 7 | 5.5 | 6.5 | 知夏 |

取纸箱到 20:25 才结束，原本与 20:20 开始的印手册冲突。印手册改在 20:25 开始后，晓晴可以接着办两件事。谷雨即使没空，这两件事也能得 7 分。推迟值班没有消除原来的冲突。三行使用同一批人、同一分值和同一份首答。

## 为什么单独测第二人

[原实验](closed-loop.md)让助手从头选择两位联系人。对公开的 120 户分别固定第一人和任务分值，得到 960 种配置。只有 20 种在两份答复下都有唯一最优人选，且必须换人。另有 347 种都应选同一人。其余 593 种至少有一个并列最优，其中 592 种可共用一个最优人选。原实验及其成绩保留。

本组另选 34 户，开发组和迁移组各 17 户。第一人固定，模型只收到实际答复和三位候选人各自的两种可能答复。时间已含路程。家人只能代办其他人的事，不能让同一人或物品在同一时刻承担两项任务。两段时间首尾相接可以。系统在已确认的安排里完成最优分工，模型只选第二人。

## 一户十种情形

1. 同一户保留三个任务、持有人、预算、费用和物品。给每位成员设置两种不同且等可能的档期，从没空、只早场、只晚场、两场均可中选择。首人总有一种答复是没空，另一种只接一个时段。
2. 比较两份候选日程。其中一位候选人的一个可能答复变化，其他答复连位置都保持一致。每份日程分别把同一项任务设为 1 分和 4 分，各试两种首答，共八种情形。在第一份日程里，只有 1 分时应随首答换人，在第二份中，只有 4 分时应换人。每题有唯一最优人选。
3. 从八种情形中选一种，再做两次小改动。每次只推迟一个任务的晚场。两次分别动不同的任务，推迟的分钟数相同，只有一次应换人。三题都选对才算通过这一组时间对照。
4. 每题分别使用三个人的全部六种排列。**主指标是整户通过数，满分 34 户。** 每户的 60 次选择都要正确。报告还列出八种原情形的通过数、时间对照通过数、应换与应保持两类成对正确数、轮换后仍选同一人的次数及得分损失。

### 公开筛选办法

在原有三项服务上穷举四人的档期组合与首人。两份日程满足优先级反转且只改变一位候选人的档期，共有 1,182 对。其中 798 对只需换一个可能答复，591 对还能构成时间对照。推迟量只取 5、10、15、20、25 分钟。选择时依次比较以下条件。

- 优先让首人在时间对照中能参与。34 户中有 22 户可行，其中 3 户只早场，19 户只晚场。另 12 户首人没空。
- 先使两份日程相对原日程改动的人数之和最小，再使单份日程的最大改动人数最小。同分时按原名单中的首人位置和两份档期编码排序。
- 在选定的日程中取最短推迟量，再用家庭、对应日程、分值、首答和两项任务组成的固定摘要解平。完整选择见[独立复算程序](../tools/recount_second_contact.py)。

这些家庭来自公开题库，档期经筛选。不能用这 34 户估计日常家庭中需要改选的频率。时间对照集中在上述首答，未覆盖任意两种答复之间的变化。

## 怎样读成绩

| 参照策略 | 选对次数 / 2,040 | 八种原情形全对的户数 | 十种情形全对的户数 |
| --- | ---: | ---: | ---: |
| 总选 A | 680 | 0 | 0 |
| 选可能出勤时段最多的人，平手取最前 | 1,150 | 0 | 0 |
| 按四类档期排序 | 1,557 | 15 | 0 |
| 按档期排序，同类优先选本人任务分值较低者 | 1,656 | 21 | 0 |
| 始终当首人没空 | 1,494 | 0 | 0 |
| 得知首人的两种可能答复，预先定一人 | 1,500 | 0 | 0 |
| 知道原日程最优人选，忽略两次推迟 | 1,836 | 34 | 0 |
| 按实际答复逐项计算最优人选 | 2,040 | 34 | 34 |

四类档期规则是设计阶段检查题面时找到的简化策略。它们根据首人有无空和题中是否有 4 分任务，给四类档期排序，忽略早晚之分、具体时间、费用和资源。详见[规则与计分](../familycoordbench/analysis/second_contact.py)。知道原日程答案的规则能答对 90% 的单题，仍然每户都会错一道时间对照及其六次排列。

对每个第二人，分别把其两种答复代入，求已确认安排的最高总分，取两者的平均值。表中的示例使用平均值。`menus.jsonl.gz` 的 `utilities` 存两种得分的和。每道题对应 8 种兼容的隐藏日程，合计分数是这个整数的 4 倍。`paths.jsonl.gz` 保留 204 张日程卡 × 3 位候选人 × 16 种隐藏日程，共 9,792 条模拟记录。时间对照只计所展示首答的 8 种日程。

固定人选参照预先知道首人的两种答复，以两者平均得分最高为目标。它的可用信息比模型更多。仅在两种首答都出现的八种原情形上比较每份日程的模型得分减去固定人选得分。先在每户内平均，再在各组以家庭为单位重采样 2,000 次，给出描述性的 95% 区间。2,040 道题共享 34 户，不能按 2,040 个独立家庭计算精度。

## 简化规则能做对多少

[补充分析](../results/contact-patterns.json)给按档期和本人任务分值排序的规则加了一条线索。若 2 分任务的早晚场开始时间相隔超过 25 分钟，优先问持有 1 分或 4 分任务的人。即使忽略全部结束时间，也能选对 1,698/2,040 次，完整通过 12/34 户。这条规则是在查看公开设计后找到的。[一分钟对照](contact-boundary.zh-CN.md)固定所有开始时间，只改变任务时长和首答。[费用与改期](contact-fees.zh-CN.md)比较同一笔加价在两个日程上的影响。

按候选人持有的任务对齐后，有些家庭的分数完全相同。只看八种原情形，34 户只有 10 种得分表。迁移组 17 户里有 14 户的得分表也出现在开发组。加上两次推迟后共有 20 种得分表，重合的迁移户减至 4 户。

给谁相同的权重会影响结论。只看迁移组的八种原情形，按档期和本人任务分值排序，相比预先固定人选，每户等权时平均每份日程多得 0.0404 分。若给迁移组内 7 种得分表相同的权重，差值变为 −0.0082 分。两种算法用的是同一批结果，原计划仍按户比较。

## 给自己的助手试做

使用完整源码和 Python 3.10 或更高版本。先建好 `runs/` 目录，输出文件使用新名字。下列命令只用标准库。

~~~sh
python -B -m familycoordbench.experiments.second_contact questions results/second-contact --out runs/questions.jsonl
python -B -I -S examples/second_contact.py runs/questions.jsonl --out runs/replies.jsonl
python -B -m familycoordbench.experiments.second_contact score results/second-contact runs/replies.jsonl --out runs/contact-score.json
~~~

将[示例程序](../examples/second_contact.py)里的 `choose` 替换为自己的策略。只将 `prompt` 中的系统说明、中文问题和 `labels` 交给助手，每题重置上下文。按题目 `id` 原样返回一条 `{"id":"…","choice":"A"}`，只能选 A、B、C 中的一个。可打乱返回顺序。重复、缺答、改动编号或多余字段都会阻止计分。公开题和答案均可下载，报告应注明助手可读的文件和上下文。

## 查看自己的答题记录

沿用上面导出的答题文件和成绩单，生成可以按题查看的本地报告。

~~~sh
python -B -m familycoordbench.analysis.second_page --answers runs/replies.jsonl --score runs/contact-score.json --out runs/contact-review.html
python -B -m familycoordbench.analysis.second_page --answers runs/replies.jsonl --score runs/contact-score.json --verify runs/contact-review.html
~~~

打开 `runs/contact-review.html`。**这个文件含提交的全部 2,040 个选择**，请随本地实验记录保管。`--score` 为可选参数，提供后会用答题文件和家庭结果重新计算，核对成绩单原件后才生成页面。程序按题号匹配，答题记录的排列顺序不影响结果。两条命令都不会启动助手。

示例程序总选两种可能答复中可选场次之和最多的人，并列时选靠前的一位。它答对 1,150/2,040 题。340 种情形里，有 154 种在六次换序后始终选同一人，其中 107 种六次都选对。点“下一组换序后改选他人”，可以看到选项字母对应的人。点“下一道时间对照错题”，可以逐个查看三种时间安排里的错题，包括原时间就选错的题。仅凭选错无法判断助手当时的理由。

如果只需要一份可以转给别人试做的离线页，用下面的命令另存一份。不带答题文件时，只提供练习和公开的参照规则。

~~~sh
python -B -m familycoordbench.analysis.second_page --standalone --out runs/second-contact.html
~~~

## 离线核对和重新测量

~~~sh
python -B verify_local.py --scope design
python -B -I -S tools/read_contact_menus.py results/second-contact/menus.jsonl.gz
~~~

第一条命令重建题面和服务记录，用另一套程序重算筛选结果。第二条命令只读题面来求解，再与归档对照。每个字母恰好是 680 道题的唯一最优项。

[测量方案](measurement.zh-CN.md)沿用原联系人实验的四个模型。准备好本地权重和运行环境后，在新目录运行 `prepare`，再对 `smol360`、`qwen05`、`qwen15`、`qwen3b` 各运行一次 `run`。四份记录齐全后执行 `seal` 和 `verify`。六线程、1,024 个位置、种子 42，比较下一词元的三个字母得分，平手取最前，不重试。模型不负责选第一人、自由写消息或执行最终预约。

~~~sh
python -B -m familycoordbench.experiments.second_contact prepare runs/second
python -B -m familycoordbench.experiments.second_contact run runs/second smol360
python -B -m familycoordbench.experiments.second_contact run runs/second qwen05
python -B -m familycoordbench.experiments.second_contact run runs/second qwen15
python -B -m familycoordbench.experiments.second_contact run runs/second qwen3b
python -B -m familycoordbench.experiments.second_contact seal runs/second
python -B -m familycoordbench.experiments.second_contact verify runs/second
~~~
