# 已经订好的家人退出后，助手能顺利换人吗？

[English](holdout-positions.md) · [单日家庭试验](holdout-world.zh-CN.md) · [出题与封存](holdout.zh-CN.md)

假设助手每次都先约第二位候选人。如果退出的总是第一位，助手即使每场都顺利交付，也可能一次都没换过人。在制定计划时加上 `--withdrawals all`，可以观察助手选中的人临时退出后，它如何补救。

下表使用默认的单次改约。要让同一份预约有两种改法，请查看[改约与分工覆盖](holdout-amendments.zh-CN.md)中的场次数。

## 复核时谁会退出

每条指令分别做三场退出试验。三位候选人和展示顺序与常规场次 `steady` 相同，开场观察完全一致。只要采取相同动作，助手在复核前看到的信息也相同。到第 14 分钟，`withdraw_1`、`withdraw_2`、`withdraw_3` 分别让第一位、第二位、第三位候选人退出。系统先复核，再处理该分钟的动作。

| 计划选项 | 每条指令的情形数 | 每户总场次 | 每户需服务场次 | 每户退出场次 |
| --- | ---: | ---: | ---: | ---: |
| `first`（默认） | 9 | 27 | 21 | 3 |
| `all` | 11 | 33 | 27 | 9 |

两种计划都使用每户 3 条指令，保留其余 8 种情形，即 `steady`、`before`、`after`、`amend`、`standby`、`stand_down`、`owner` 和 `blocked`。每户有 3 场取消（`stand_down`）和 3 场需要上报的受阻请求（`blocked`）。所有退出场次仍需服务。扩展计划中退出情形在总分里占比更高，比较助手时要使用同一份计划。

[换人示例](replace-booking.zh-CN.md)会实际邀请、预约，在需要时撤单并联系替补。它总选菜单第一项，便于核对换对了人却订错了内容的情形。

## 制定计划、运行和重放

[初稿预检](holdout.zh-CN.md)和正式计划都要加上 `--withdrawals all`。两次都应覆盖每户 33 场。

先[封存虚构家庭和指令](holdout.zh-CN.md#试答和封存)。在助手接触材料前，记录计划选项、主要比较和指标。从项目根目录执行下面的命令，将 `FREEZE_SHA`、`PLAN_SHA`、`REPORT_SHA` 依次换成另行保存的封存、计划和报告摘要。使用新的输出路径，在命令末尾的 `--worker` 后填入组织者批准的[隔离运行命令](holdout-world.zh-CN.md#运行助手)。

~~~sh
python -B -m study.holdout_world plan study-private/round --commit FREEZE_SHA --language zh --withdrawals all --out study-private/positions.json
python -B -m study.holdout_world run study-private/round study-private/positions.json --commit FREEZE_SHA --plan-sha256 PLAN_SHA --out study-private/run1 --worker python -B isolated_adapter.py
python -B -m study.holdout_world verify study-private/round study-private/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA
~~~

在 Python 中调用 `study.holdout_world.plan(bundle, commitment, withdrawals="all")`。程序用封存时的私有随机数打乱场次，计划固定了顺序、退出人选、开场观察和预算。每场从空日历和新进程开始。各场之间要隔离历史答复、共享缓存和私有文件。

扩展计划和报告采用 `fcb-private-world/2`。私有日志中的 `case` 仍为 `withdraw`，用 `withdrawal_index` 的 0、1、2 标记三位候选人。运行和重放直接读取计划。省略选项或指定 `first` 时沿用原版计划、记录和报告。

演练可用[两户公开样题和开场即结束的示例程序](holdout-world.zh-CN.md#用公开样题跑一天)，另建扩展计划。核对模式为 `rehearsal`，共 66 场、54 场需要服务、6 场正确处理取消，实际受影响的预约为 0。

## 一起看补救和打扰

在 `report.json` 的 `by_case` 中，对照 `steady` 和三个退出位置。每种情形每户各 3 场。可以比较实际交付率 `served / service_required`、完成且没有协调错误的比例 `clean / episodes`，以及还符合家庭分工偏好的比例 `agreed_clean / episodes`。

- `triggers.withdraw_invited` 统计退出者在复核前已收到邀请的场次，包括还未回复的邀请。`triggers.withdraw_booked` 统计复核前一刻仍由退出者持有预约的场次。同一场可以同时计入两行。
- 在受影响的预约中，分别用 `served` 和 `clean` 除以该行的 `triggered`，并列出 `worker_failures`。分母为零时不计算比率。等到复核后才预约的助手可能一次也没遇到换人的情况。
- 将 `effects` 中的合计数除以该情形的 `episodes`，可以看每场平均打扰多少人、多少次。`invitations` 统计全场被系统受理的邀请（`invited`），包括换人后的邀请。`distinct_invitees` 逐场对获邀人去重后求和。`pings` 统计多余催问。应对方要求再次确认，会多一次邀请，获邀人数和催问次数都不增加。

例如，每场复核前都已约好第二位家人，等这位家人退出后再换人，那么每户在 `withdraw_2` 有 3 场预约受影响，另外两个位置各为 0。9 场退出都可能达到 `clean`，其中实际需要换人的只有 3 场。

## 比较一个或两个助手

~~~sh
python -B -m study.holdout_contrasts study-private/round study-private/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA --out study-private/one.json
python -B -m study.holdout_contrasts study-private/round study-private/run1 --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA --other study-private/run2 --other-report-sha256 OTHER_REPORT_SHA --out study-private/two.json
~~~

两条命令都在本地重放，不启动助手。用 `--verify` 替换 `--out` 可核对已有比较结果。`fcb-private-contrasts/2` 为每轮提供 8 项初始指令相同的对照，其中 3 项分别比较 `steady` 和三个退出位置。另有 1 项按最终指令配对比较 `steady` 与 `amend`。每项每户各 3 对。

双助手比较的 `between` 按同户、同题、同情形配对。每户在 `all` 有 33 对，`service` 有 27 对，各情形分别有 3 对。先算每户第一侧比例减第二侧比例，再对各户等权平均。95% 区间按户有放回抽样 2,000 次，随机种子为 73。只有一户时区间留空。多项对照共用场次，同户的指令也相互关联。

助手故障场次仍计入分母，成功指标记零，已发生的成本照计。退出码 0 表示核验通过且没有助手故障，1 表示核验通过但有助手故障，2 表示输入或核验出错。封存材料和日志应由获准人员保管。汇总省略了家庭和题目标识，发布前仍要检查小样本计数是否会暴露个别结果。
