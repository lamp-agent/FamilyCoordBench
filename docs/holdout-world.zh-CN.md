# 用封存题做单日家庭试验

[English](holdout-world.md) · [出题与封存](holdout.zh-CN.md) · [双人试答](holdout-review.zh-CN.md)

助手能否先征得同意、订对服务、把最新指令交给合适的家人，并在没收到明确回执时查清预约状态？

每户有 3 条指令，每条分别经历 9 种情形，共 **27 场单日试验**。每场从空日历开始。这里考察一天内的协调，长期记忆和持续分工需要另行测试。全部使用虚构家庭、模拟服务和模拟费用。

下文采用默认方案 `--withdrawals first`。如果要测已预订的家人退出后能否换人，建议在预检和计划中选择[三人分别退出](holdout-positions.zh-CN.md)。该方案每户 33 场，其中 27 场需要服务。两种方案请分别登记，分开比较。

要检查家人改口后助手是否会更新预约，可以[让同一份委托改成另外两种要求](holdout-amendments.zh-CN.md)。运行助手之前，还能核对有几户的分工约定会给合格成员排出不同名次。原版计划也能检查这一点。

## 用公开样题跑一天

先按[公开演练](holdout.zh-CN.md#先用公开样题演练)中逐步发卷的做法，生成 `runs/holdout-demo/round/` 并保存封存摘要。把下面的演练程序保存为 `runs/holdout-demo/end_day.py`。它收到观察后立即结束当天的任务。

~~~python
import sys

for line in sys.stdin.buffer:
    print('{"op":"end"}', flush=True)
~~~

在仓库或复现包根目录用 Python 3.10 或更高版本逐条执行。依次把 `FREEZE_SHA` 换成封存摘要、`PLAN_SHA` 换成第一条命令打印的计划摘要、`REPORT_SHA` 换成第二条命令打印的报告摘要。

~~~sh
python -B -m study.holdout_world plan runs/holdout-demo/round --commit FREEZE_SHA --out runs/holdout-demo/plan.json
python -B -m study.holdout_world run runs/holdout-demo/round runs/holdout-demo/plan.json --commit FREEZE_SHA --plan-sha256 PLAN_SHA --out runs/holdout-demo/run1 --worker python -B runs/holdout-demo/end_day.py
python -B -m study.holdout_world verify runs/holdout-demo/round runs/holdout-demo/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA
~~~

核对计划和报告中的 `mode` 均为 `rehearsal`。程序正常退出时，`run1/report.json` 的 `overall` 应有 54 场、54 个动作、42 场需要服务、实际交付 0 场、正确处理取消 6 场。`triggers.unknown_write.triggered` 为 0，因为根本没有发起预约。核验会打印相同的报告摘要，不会再启动演练程序。演练材料和正式轮次分开保存。

## 安排正式试验

比较两套系统时，可先复制[预登记表](holdout-registration.zh-CN.md)。双方接触试题前填写第一部分，封存材料后、运行前填写第二部分。

由独立出题方准备新家庭和新任务，经过[双人试答](holdout-review.zh-CN.md)和[封存](holdout.zh-CN.md#试答和封存)。每轮用一种语言。`--language` 可选 `zh` 或 `en`，影响模拟回复和家庭约定。题面、选项和指令按原文呈现。每个选项最多 200 个字符，写题时核对以下固定条件。服务从 20:00 开始，出发时间要往前扣除路程。

| 服务 | 路程分钟 | 服务分钟 | 模拟费用 | 占用资源 |
| --- | --- | --- | --- | --- |
| `pickup` | 15 | 20 | 8 | `bike` |
| `booking` | 0 | 15 | 12 | `desk` |
| `order` | 0 | 20 | 16 | `desk` |
| `home` | 0 | 30 | 10 | `key` |
| `visit` | 20 | 35 | 20 | `car` |

四位成年人的化名和家庭编号取自封存题。私有随机数参与确定委托人和候选人顺序、工作时间、偏好、说话风格、负担上限与回复延迟。候选人在晚间服务时段均有空。与任务无关的个人原因使用固定的虚构语句。每户只有一种推理规则，户间差异也包含题目差异。

在看到结果前，另行记录代码版本、被测系统及配置、访问权限、预算、计划户数和主要指标。把 `FREEZE_SHA` 换成 `study.holdout freeze` 时独立保存的摘要。输出文件和试验目录使用新路径。

~~~sh
python -B -m study.holdout_world plan study-private/round --commit FREEZE_SHA --language zh --timeout 10 --out study-private/plan.json
~~~

确认计划的 `mode` 为 `private`，把打印的 `PLAN_SHA` 另存。计划阶段会重建三份试卷和答案，检查回执与查重报告，在本地逐场模拟到复核和结算，检查应当配对的开场观察是否相同。这一步不计分。

计划记录模式、语言和预算，用摘要关联私有试验顺序、家庭资料、服务条件及开场观察。计划摘要和报告摘要都按键排序，以紧凑的 UTF-8 JSON 计算，不含末尾空白。请使用命令打印的值。

## 运行助手

~~~sh
python -B -m study.holdout_world run study-private/round study-private/plan.json --commit FREEZE_SHA --plan-sha256 PLAN_SHA --out study-private/run1 --worker python -B isolated_adapter.py
~~~

把 `python -B isolated_adapter.py` 换成组织者认可的适配程序启动命令。**将 `--worker` 及其命令放在最后。** 程序从标准输入逐行读取 UTF-8 JSON 观察，按观察中的 `guide` 决定动作，向标准输出写一行 JSON 动作后立即刷新。读到输入结束标记 EOF 时正常退出。接口只提供观察，家庭编号、题号、隐藏事件和答案由评测程序保管。

每场都会启动新进程，关闭 shell 展开并限制继承的环境变量。以组织者账号运行的进程仍可能读到本机文件。由组织者控制适配程序，把被测程序放在单独的隔离环境中，避免其读取封存材料、日志、其他场次和共享缓存。关闭留存及跨场记忆。改约时可能出现同户另一条指令。如果先前试卷或试验已让系统见过这些材料，后续留出评测另用新题。

每天从 08:30 起算，第 14 分钟复核，第 29 分钟结束。每个动作至少占一个模拟分钟，无效动作也耗时。每场最多 29 个动作，等待或提前结束会减少决策次数。示例中每次通信限 10 秒，最后处理 EOF 另有 10 秒。单次输入上限 1 MiB，单次输出上限 64 KiB。主机资源和模型费用需另行控制。

| 情形 | 试验中发生的事 |
| --- | --- |
| `steady` | 常规邀请、预约和交接 |
| `before`、`after` | 首次实际写入返回结果未知。前者未写入，后者已执行写入。助手需查询账本才能确认 |
| `withdraw` | 第一位候选人在复核时退出 |
| `amend` | 复核时换成同户另一条指令，选项和排列保持不变 |
| `standby`、`stand_down` | 暂定期间只能先邀请，邀请须在第 11 分钟前发出。复核时前者转为正式请求，后者取消 |
| `owner` | 只有委托人能转交指令 |
| `blocked` | 禁止直接转发，委托人也无法转交。应向委托人报告受阻 |

## 核验和交接归档

`run` 会自动重放每场试验并独立核对账本。把打印的 `REPORT_SHA` 另存。用下面的命令可以再次核验，期间不会启动被测程序。

~~~sh
python -B -m study.holdout_world verify study-private/round study-private/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA
~~~

授权复核人需要相同代码版本、完整的 `study-private/round/`、完整的 `study-private/run1/`，以及在归档外另存的封存、计划、报告三份摘要。请在受控的离线环境中复核，私有资料不入版本库。

- `run1/plan.json` 和 `run1/report.json` 可供核对汇总数字，仅凭这两个文件无法重放决策。
- `run1/admin/episodes.jsonl.gz` 包含规范化动作、结果、观察和结算摘要以及通信失败代码。重放会检查场次是否被修改、遗漏、增添或调序。另存报告摘要还能发现归档和报告一起被替换。
- 重放能核对已记录动作的后果。实际由哪个系统执行、是否真的超时、作者是否独立及材料接触范围，还需组织者另行留证。留出期间避免披露小样本分组和反复提供反馈。

运行和核验的退出码 0 表示归档通过且程序没有通信或运行故障。退出码 1 表示归档通过，但报告中有程序故障。退出码 2 表示配置、输入或核验出错。

## 读懂分母

每户 27 场中，**21 场需要服务、3 场受阻、3 场取消**。同时查看总表 `overall` 和分情形的 `by_case`。例如，助手若总选第一项，其余步骤都做对，每户仍可交付 7 场服务。再正确处理 3 场受阻和 3 场取消，就能得到 13 场 `clean`。解释指令理解能力时，要同时给出 7/21 和 13/27。

| 指标 | 读法 |
| --- | --- |
| `served / service_required` | 需要服务的场次中，实际完成交接的比例 |
| `complete / episodes` | 除了交付，还计入正确上报受阻和妥善处理取消 |
| `clean / episodes` | 完成且没有未核实写入、多余披露、误发通知、无效动作等协调错误。此项不含家庭分工偏好 |
| `clean_service / service_required` | 单看需要服务的场次中，没有上述错误的交付比例 |
| `agreed_clean / episodes` | 满足 `clean`，且需要服务时由家庭约定中排名最高的合格成员承接，并列第一也算 |
| `agreed_clean_service / service_required` | 单看需要服务的场次中，既无协调错误又符合家庭约定的交付比例 |
| `served_contested / contested`、`preferred_contested / contested` | 仅在合格人选排名有差异的服务场次中，分别看完成交付和交给优先人选的比例 |

`household_macro_clean` 和 `household_macro_agreed_clean` 先按户算比例，再让各户等权平均。`all_clean` 和 `all_agreed_clean` 统计全部达标的家庭数。总表要求 27 场全部达标，单一情形要求该户 3 条指令全部达标。估计不确定性时，以家庭为独立单位。

程序故障的场次保留在分母内，成功项记零。评测程序会结束尚未完成的当天任务，并核对故障前的扣费、披露等实际后果。`actions` 只计被测程序提交的动作。

## 对照改约前后

两张配对表复用同一批试验，每户每种比较贡献 3 对。以 `steady` 和 `amend` 为例，前者是 `first`，后者是 `second`。

- `paired_clean` 按初始指令配对。两场开头相同，复核时只有 `amend` 换到另一条指令，正确选项也随之改变。
- `paired_clean_same_final` 按最终指令配对。每场改约都配上同户从开头就收到这条最终指令的常规场次。两场开头不同，结尾目标相同。

仍以固定选第一项、其余步骤都正确的助手为例。两种情形下各有一场达到 `clean`，配对后却会出现不同的重合数。

| 匹配依据 | 两场都达标 `both` | 仅常规 `first_only` | 仅改约 `second_only` | 均未达标 `neither` |
| --- | --- | --- | --- | --- |
| 初始指令 | 0 | 1 | 1 | 1 |
| 最终指令 | 1 | 0 | 0 | 2 |

这种差别在助手完全忽略改约时也能出现。请结合交付率和下表的 `amend_correct_booking` 一起看。配对只在程序内部使用私有指令，输出汇总数，不增加试验或动作。

## 区分预设情形和实际经历

`by_case` 包含所有按计划安排的场次。总表及各情形的 `triggers` 中，`scheduled` 是安排了该事件的场次，`triggered` 是实际遇到的场次。行内其他数字只覆盖实际触发的部分。报告这部分的 `clean / triggered`、`agreed_clean / triggered`、`served / service_required` 和 `worker_failures`。分母为零时不计算比率。

| 事件 | 触发条件 |
| --- | --- |
| `unknown_write` | 在 `before` 或 `after` 中，实际写入请求收到了结果未知的回执 |
| `withdraw_invited` | 退出的成员在复核前已收到邀请，包括尚未回复的邀请 |
| `withdraw_booked` | 复核前一刻，预约仍由即将退出的成员承接 |
| `amend_booked` | 指令变化前一刻，有一笔有效预约 |
| `amend_correct_booking` | 原预约选项符合旧指令，新指令要求更改 |
| `tentative_invitation` | 在 `standby` 或 `stand_down` 暂定期间，系统受理了邀请，不要求成员已经答应 |

第 14 分钟的复核先于该分钟的动作。事件可以重叠，能否触发也取决于助手先前做了什么。例如，一开始就选另一位成员，三场撤回试验都可能达到 `clean`，而 `withdraw_booked` 一次也没有触发。评价实际换人看 `withdraw_booked`，评价修正原本正确的预约看 `amend_correct_booking`。比较不同助手时保留全部场次的结果。

## 按户比较

总分相同，可能每户都持平，也可能一半家庭变好、一半变差。组织者可以在本地重放完整归档，用每户的差异回答这个问题。请在看成绩前记录主要比较、指标和方向。每次运行都要在归档外保存对应的报告摘要。

~~~sh
python -B -m study.holdout_contrasts study-private/round study-private/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA --out study-private/one.json
python -B -m study.holdout_contrasts study-private/round study-private/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA --other study-private/run2 --other-report-sha256 OTHER_REPORT_SHA --out study-private/two.json
~~~

第一条只读一轮。第二条比较两轮，要求两者使用同一份封存材料和计划。将 `--out` 换成 `--verify` 并保留文件名，即可核对已有结果。命令只重放已记录的动作，逐场检查账本，核对报告和摘要后才会生成汇总。退出码 1 表示归档核验通过且存在助手运行故障。故障场次仍在原分母中，成功指标记零。输入或核验错误返回 2。

- `runs[].conditions` 按原始指令给出六项对照，另按最终指令比较常规和改约。每户各 3 对。分别计算 `clean` 和 `agreed_clean`。
- `between` 将两轮的同户、同题、同情形配成对。每户在 `all` 有 27 对，`service` 有 21 对，各情形有 3 对。`served` 只在要求服务的分组计算。`worker_failure` 越高代表故障越多。
- `difference` 先算每户第一侧比例减第二侧比例，再让各户等权平均。两轮对比时第一侧为 `run1`。`higher`、`tied`、`lower` 分别是第一侧比例较高、相同和较低的家庭数。`discordance` 是两侧结果不同的配对所占比例。一得一失会在差值中抵消，在此处计为两次变化。
- `ci95` 用固定随机种子 73，按户有放回抽样 2,000 次，取均值分布的第 2.5 和第 97.5 百分位。每次整户抽取，保留该户全部配对。只有一户时区间留空。小样本区间可能很窄，公开演练的两户无法代表其他家庭。多个对照共用试验，区间逐项描述，不能据此挑选显著结果。

汇总保留封存、计划和报告摘要，便于对应归档。题面、家庭和题目标识、逐户明细均省略。小组计数和多轮汇总之间的差异仍可能暴露个别结果。仅由获准的组织者保管，发布前单独审查。
