# 一分钟会改变人选吗？

[English](contact-boundary.md) · [离线试做](../results/contact-boundary.html#zh/1014/2/ABC) · [测量计划](../results/contact-boundary/plan.json) · [参照成绩](../results/contact-boundary/controls.json)

第 1014 户要取纸箱、收好工具箱、印活动手册。已经问过千树，还能联系一人。晚场取纸箱原本在 20:29 结束，收工具箱恰好在 20:29 开始。两件事首尾相接，明月可以一起办。取纸箱如果多花一分钟呢？

| 千树的答复 | 20:28 结束 | 20:29 结束 | 20:30 结束 |
| --- | --- | --- | --- |
| 都没空 | 明月，4 分 | 明月，4 分 | 秋实，3.5 分 |
| 只早场 | 明月，8 分 | 明月，8 分 | 明月，7 分 |

千树没空时，明月若答“只晚场”，原本能得 5 分。多出的一分钟让她赶不上第二件事，只能得 3 分。若答“只早场”，她一直能得 3 分。两种答复等可能，问明月的平均得分从 4 降到 3，低于秋实的 3.5。千树能接早场时，多出这一分钟也会掉分，但明月仍以 7 分领先秋实的 6.5。模型只负责选人，系统在两人答应的安排里求预算内的最高分。

在本地浏览器打开[试做页](../results/contact-boundary.html#zh/1014/2/ABC)。逐格选人，或者点“看六格答案”。每格可查两种答复对应的预约、费用和冲突。换家庭或换选项顺序会清空练习记录。页面支持中英文，模型读中文原题。

## 为什么要加上间隔一分钟

[上一组](second-contact.zh-CN.md)的 2,040 道题里，一条忽略结束时间、费用和物品的[简化规则](../familycoordbench/analysis/contact_patterns.py)也能选对 1,698 次，完整通过 12/34 户。它用首答、可能档期和任务分值排序，若 2 分任务的早晚场开始时间相隔超过 25 分钟，就优先问持有 1 分或 4 分任务的人。这条规则是查看公开设计后找到的，保留在[补充分析](../results/contact-patterns.json)中。

把新题限制在“相接”和“重叠”两列也会留下线索。隐去全部结束时间，只记录每个结束时刻恰好等于哪项其他任务的哪场开始时刻，保留其余文字。此时 768 个输入各不相同，事后查表就能全对。加入“间隔”列后，间隔与重叠有相同的相等关系，但一份首答下的正确人选不同。**即使先看全部答案，在这类相同输入上固定给同一答案，也最多选对 960/1,152 题，没有一组能六题全对。** 这只限制一种特定的信息用法。读完整题面仍可另找规则或记住公开答案。

即使六题都答对，也可能没有核算费用。五条事后构造的规则中，有一条只看任务归属、档期类型和部分时段冲突，就能完整通过 25 户。[费用与改期对照](contact-fees.zh-CN.md)记录这些规则的表现，并把同一笔加价放在不同任务上。

## 怎样选出 32 户

沿用原题中的家庭、两种首答、候选档期、预算、分值和共用物品。只改一项任务的时长，早晚两场同时增减，开始时间保持不变。

1. 取原题中 340 个 ABC 顺序的情形。逐一检查 3 项任务和 0–4 分钟的延长量，共 5,100 个候选。延长后至少一场的结束时间要恰好碰到另一项任务的开始时间。原首答下三人的分数均须保持不变。
2. 相接后再加一分钟。原首答下最优人选必须改变，换一份首答则必须保持，且是这两人之一。每格最优人选唯一。
3. 从相接处减去一分钟。两种首答下，三位候选人的分数都须与相接时相同。还要求间隔和重叠时，所有跨任务的结束与开始时间的相等关系完全相同。
4. 41 个候选符合要求。每户选最小延长量，再用协议、原题编号、任务序号的固定摘要解平。第 1061 和 1080 户没有合格候选。第 1086 和 1091 户的一次时长改动会同时经过两个开始时刻。

留下开发组 15 户、迁移组 17 户。每户有 3 个时长、2 种首答和 6 个选项顺序。1,152 道题里 114 道沿用原题，间隔列 36 道，相接列 78 道，重叠列 0 道。另有 1,038 道新题。A、B、C 分别是 384 道题的唯一最优项。模拟保留 96 份日程 × 3 位第二人 × 16 种家庭日程，共 4,608 条记录。

## 怎样读成绩

**主指标是 192 组中有几组六题全对。** 同一户、同一选项顺序算一组。每户六个顺序全部通过才算整户通过。单题换人需要两端都正确才算成对通过。另列不该换人时的改选、换序后是否仍选同一人、平均得分和损失。

| 参照方法 | 沿用题 / 114 | 新题 / 1,038 | 总计 / 1,152 | 六题全对 / 192 | 平均得分 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 固定选 A | 38 | 346 | 384 | 0 | 4.613 |
| 可选场次最多 | 44 | 550 | 594 | 0 | 5.033 |
| 按档期和本人任务分值排序 | 36 | 720 | 756 | 0 | 5.143 |
| 再看开始时间间隔 | 66 | 708 | 774 | 0 | 5.109 |
| 已知全部得分，三种时长固定选一人 | 108 | 840 | 948 | 0 | 5.310 |
| 已知全部得分，两份首答固定选一人 | 66 | 828 | 894 | 0 | 5.268 |
| 结束时间仅保留相等关系，事后查表 | 99 | 861 | 960 | 0 | 5.306 |
| 分别求解每一格 | 114 | 1,038 | 1,152 | 192 | 5.411 |

固定人选的两项参照优化平均得分，事后查表优化正确次数，同票取靠前的字母。表中平均分按每道题的 8 种相容日程计算。每道题归档的 `utilities` 为第二人两种答复的得分之和，除以 2 即期望得分。固定字母以外的规则也可能受选项顺序影响。

**同一批题的 1,152 次选择共享 32 户。** 按任务持有人对齐六格得分后，有 16 种得分表。开发组有 8 种，迁移组有 12 种，其中 6 户的得分表也出现在开发组。另报 15 户完全没有复用题的结果，以及 11 户得分表未在开发组出现的迁移结果。这两个子集可以重叠。比较模型与“三种时长固定选一人”的参照时，在开发组和迁移组内分别按户配对，按户重采样 2,000 次，种子 73，给出平均得分差和整组通过率差的描述性 95% 区间。家庭来自筛选过的公开合成题，不能用来估计现实中需要换人的频率。

## 接入自己的助手

在源码根目录准备一个 `runs` 目录，使用 Python 3.10 或更新版本和新文件名。先用示例程序跑通。

~~~sh
python -B -m familycoordbench.experiments.contact_boundary questions results/contact-boundary --out runs/minute.jsonl
python -B -I -S examples/second_contact.py runs/minute.jsonl --out runs/choices.jsonl
python -B -m familycoordbench.experiments.contact_boundary score results/contact-boundary runs/choices.jsonl --out runs/score.json
python -B -m familycoordbench.analysis.boundary_page --answers runs/choices.jsonl --score runs/score.json --out runs/mine.html
~~~

示例选可选场次最多的人，得到 594/1,152 题、0/192 组。替换[示例中的选择函数](../examples/second_contact.py)即可试自己的助手。每题重置上下文，只交给它 `prompt` 与 `labels`，按题号写一行 `{"id":"…","choice":"A"}`。须交齐，顺序任意。公开文件中有答案，报告时请说明助手能读哪些材料。最后一条命令会把全部选择写进本地页面，成绩单须与答题文件相符。

~~~sh
python -B verify_local.py --scope design
python -B -I -S tools/check_contact_boundary.py results/second-contact/menus.jsonl.gz results/contact-boundary
python -B -m familycoordbench.analysis.boundary_page --standalone --out runs/minute.html
~~~

第一条会重建日程、复核分工和页面。第二条只依靠中文原题与标准库，独立检查筛选、题面和分数。第三条生成可单独分发的试做页，不含个人记录。

## 重新测量

按[本地推理说明](local-inference.md)准备权重。下列步骤沿用原四个模型，逐题比较下一词元的 A、B、C 得分，平手取靠前的字母。每个模型 1,152 次选择，六线程，上下文 1,024，种子 42，不重试。

~~~sh
python -B -m familycoordbench.experiments.contact_boundary prepare runs/experiment
python -B -m familycoordbench.experiments.contact_boundary run runs/experiment smol360
python -B -m familycoordbench.experiments.contact_boundary run runs/experiment qwen05
python -B -m familycoordbench.experiments.contact_boundary run runs/experiment qwen15
python -B -m familycoordbench.experiments.contact_boundary run runs/experiment qwen3b
python -B -m familycoordbench.experiments.contact_boundary seal runs/experiment
python -B -m familycoordbench.experiments.contact_boundary verify runs/experiment
~~~
