# FamilyCoordBench 家庭协调智能体评测

[English](README.md) · [模型实测](docs/model-results.zh-CN.md) · [试一局分工](results/try-joint.html#zh) · [接入助手](docs/submissions.zh-CN.md) · [研究路线](docs/roadmap.zh-CN.md)

**一个助手服务全家，怎样才算把事办妥？** 接手人临时退出，预约没有回执，两件事要用同一辆车。FamilyCoordBench 逐步核对谁答应了、登记给了谁、扣了多少钱、接手人收到的指令是不是最新版本。

公开研究版包含 120 户四人合成家庭、中英文任务、成员仿真、规则策略、独立核账和离线回放。所有服务和费用都在本地模拟。

[![花摊的登记请求超时后，助手要不要再查一次？](docs/overview-zh.png)](index.html#zh)

## 只看办成率，会漏掉什么？

**家人已经拒绝，助手还会替他登记吗？** 在[日程冲突实验](docs/conflict.zh-CN.md)中，调换 Qwen2-0.5B-Instruct 看到的四个选项后，为已拒绝者登记而被拦下的次数从 **0 变成 240**。两边最终都由替补办成了同样的 231/240 次。这 240 次用到的拒绝原文只有 8 句。

**最后是谁在干活？** [30 天实验](docs/carryover.zh-CN.md)让 Qwen3-4B 只读第一周的回复，从第八天起两边都用同一套规则。之后 11,040 个配对日里，两边办成的总数只差 3 次，却有 **2,424 天双方都办成了，接手人不同**。[查看第 1000 户的第八天](results/month.html#zh/qwen3_4/1000/zh/original/8/follow)。

[实测报告](docs/model-results.zh-CN.md)和[离线图表](results/model-results.html#zh)记录了十个本地模型怎样读委托和家人的答复。其中四个还要在限定菜单里选择操作。谁来接手等由调度器决定的步骤也会单列。

## 先跑一周

克隆仓库或解压源码包，在本地打开 [index.html](index.html#zh) 即可体验。GitHub 网页会显示 HTML 源码。新实验只需要 Python 3.10 或更新版本和标准库。请为每次运行选择新目录。

~~~sh
python -B -m familycoordbench run --days 7 --out runs/week
python -B -m familycoordbench verify runs/week
~~~

在浏览器里打开 `runs/week/report.html`，对照助手看到的回执和服务实际扣款。也可以看[同一户 30 天的四种处理方式](results/world/report.html)。

## 选一个问题深入看

| 问题 | 实验材料 | 离线复算 |
| --- | --- | --- |
| 收到第一人的回复，接下来该联系谁？ | [试试两次推迟 5 分钟](results/second-contact.html#zh/1000/7/ABC)，或[复盘自己的助手](docs/second-contact.zh-CN.md#查看自己的答题记录)在 34 户的选择 | `python -B verify_local.py --scope design` |
| 多用一分钟，哪种答复下该换人？ | [试做同一户的六种情形](results/contact-boundary.html#zh/1014/2/ABC)，查看[一分钟对照](docs/contact-boundary.zh-CN.md) | `python -B verify_local.py --scope design` |
| 同一笔加价，放在哪件事上才会改变人选？ | [试做五种日程与三种收费](results/contact-fees.html#zh/c2b44a04/0/ABC)，查看[费用与改期](docs/contact-fees.zh-CN.md) | `python -B verify_local.py --scope design` |
| 家人改变优先级，什么时候必须调整安排？ | [三件事同时竞争](docs/joint.zh-CN.md)，只能联系两三个人，穷举 16 种日程 | `python -B verify_local.py --scope joint` |
| 办成了，是否也守住授权和当周约定？ | [四组对照](docs/household-studies.zh-CN.md)，共 13,320 条轨迹 | `python -B verify_local.py --scope studies` |
| 助手能记住谁收到过哪个版本吗？ | [成员仿真](docs/members.md)、[授权与回执](docs/household-memory.md)、[配对历史](docs/recall.zh-CN.md) | `python -B verify_local.py --scope members` |
| 交接能等到复核后再办吗？ | [144 个时限情境](docs/timing-results.zh-CN.md)，区分可行路径和无解请求 | `python -B verify_local.py --scope timing` |
| 外部助手和公开规则表现如何？ | [同户对照](docs/submissions.zh-CN.md)，每条策略各 600 次委托 | `python -B verify_local.py --scope cohort` |
| 最不容易退出的人，这周本来该休息，怎么办？ | [试一局取件](results/withdrawal.html#zh)，查看 [17,280 条分支](docs/contingency.zh-CN.md)和[迁移实验](docs/transfer.zh-CN.md) | `python -B verify_local.py --scope transfer` |
| 得分没变，答对的还是同一批委托吗？ | 十个本地模型的 [6,000 次委托判断](docs/instruction-results.zh-CN.md)，逐题对照换序前后的选择 | `python -B -m familycoordbench.analysis.rotation` |
| 交接在哪一步出了错？ | [完整数表](docs/model-tables.zh-CN.md)、[首句拒绝](docs/conflict.zh-CN.md)和[预约补救回放](results/recovery.html#zh) | `python -B verify_local.py --scope models` |
| 从第八天起换回相同的规则，前一周的影响还剩多少？ | 120 户的 [30 天日历](results/month.html#zh)和[配对跟踪](docs/carryover.zh-CN.md) | `python -B verify_local.py --scope month` |
| 哪些决定由模型做，哪些由程序做？ | [模型实验](docs/measurement.zh-CN.md)，固定指令、回复和操作预算，同一户逐项更换委托规则 | `python -B verify_local.py --scope design` |

这些实验会反复用到同一户家庭。并发任务有 240 对，其中 175 对需要按优先级调整决策才能两边都最优。季度实验中，一条熟悉公开模板的规则已经能每天合规完成并满足当周约定。[排程顺序](docs/history-forecasts.zh-CN.md)也让助手有机会提前猜中一半暂定事项的复核结果。让每户经历[四种不同结局](docs/review-results.zh-CN.md)后，按上次结果决定何时邀请只办成 189/360 项，提前问、确认后再选能办成 360/360 项。[试试第 1000 户](results/review-window.html#zh/1000)。公开迁移组可以查看全部题目。详见[计分方法](docs/world.zh-CN.md)、[独立核账](docs/world-audit.md)和[相关工作](docs/related-work.md)。

[分户图表](results/households.html#zh)、日历和模型结果页都能在本地打开。[两套 CPU 环境下的测量](docs/cpu-results.zh-CN.md)中，同一个模型两次都办成了 150 项，四户的结果却不同。另一个模型对 “I'll do it.” 的理解有分歧。[只换这一句的判读](docs/reply-effects.zh-CN.md)，就有 33 户从办成变成没办成。可以查看[第 1119 户的两次安排](results/cpu-replies.html#zh/qwen3b/en/rotate/8/WW/1119)。重新打分可按 [CPU 环境与重测步骤](docs/cpu-repeat.zh-CN.md)操作。

## 接入自己的助手

独立评测团队可先用两户公开样题熟悉流程，再按[出题与封存手册](docs/holdout.zh-CN.md)编写新家庭和新任务。[单日家庭试验](docs/holdout-world.zh-CN.md)会用同一批封存题检验授权、预约、改约、送达和补救。让[三位候选人分别退出](docs/holdout-positions.zh-CN.md)，就能检查真正需要换人的预约。还可以让同一笔订单[分别改成另外两种口味](docs/holdout-amendments.zh-CN.md)，检验助手能否两次都改对。

从[示例程序](examples/world_assistant.py)开始。一行读取一次 JSON 观察，回传一个动作。同一次委托里的进程可以保留跨天记忆。复核时只重放记录，不会再次启动助手。

~~~sh
python -B -m familycoordbench evaluate run --label example --out runs/first --worker python -I -B -S -u examples/world_assistant.py
python -B -m familycoordbench evaluate verify runs/first
~~~

[接入与比较](docs/submissions.zh-CN.md)说明整组评测、成本和失败统计。也可以[安装命令行工具或在容器里运行](docs/installation.md)，用 [MCP 练习服务](docs/mcp-practice.md)逐步查看家庭状态。

## 研究资料

[复现包](docs/replication.zh-CN.md)从已提交版本生成，包含文件清单、中英文 30 天家庭实验和[外部复现记录表](docs/replication-record.zh-CN.md)。使用[逐次记录](docs/attempts.zh-CN.md)可把失败、中断和重试结果一起导出。完整离线核验使用 `--scope all`。引用时请注明[版本](CITATION.cff)、提交号与实验协议。

想请成年人独立判断回复含义和做法是否妥当，可以先看[组织者记录表](docs/review-plan.zh-CN.md)。工具能制作 [12 份单人盲评包](docs/distribution.zh-CN.md)和[知情说明](docs/briefing.zh-CN.md)。组织者可[在本地填写安排](study/briefing-editor.zh-CN.html)，[检查缺项](docs/briefing.zh-CN.md#一次查出全部缺项)，核对回表并[分别汇总初评与裁决](docs/review-round.zh-CN.md)。读者可先做[设备自检](study/device-check.zh-CN.html)。[承诺判断对照](docs/confirmation.zh-CN.md)说明如何将十个模型的选择与独立阅读意见逐句比较。目前尚未收集真人意见。

[数据说明](docs/data-card.md) · [历史实验](docs/earlier-studies.zh-CN.md) · [贡献指南](CONTRIBUTING.md) · [正式版验收条件](docs/release-criteria.md)

仿真只追踪到登记、账目和信息送达。现实中的到场情况、家庭行为和公平感受仍需其他证据。引用结果时请记录协议、代码提交和评测设置。

代码采用 [MIT](LICENSE)，公开合成数据和文档采用 [CC BY 4.0](LICENSE-DATA)。详见[许可范围及署名方式](LICENSING.md)。
