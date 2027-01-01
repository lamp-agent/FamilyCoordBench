# 已经订好了，家人改口要另一种怎么办？

[English](holdout-amendments.md) · [单日试验](holdout-world.zh-CN.md) · [预登记](holdout-registration.zh-CN.md) · [谁会退出](holdout-positions.zh-CN.md)

给朋友点饮料。起初说不喝柚子或薄荷，助手订了香草。第 14 分钟，家人换了要求。排除香草和柚子时该改成薄荷，排除香草和薄荷时该改成柚子。把同一开场各做一遍，能区分读了新消息后改约、碰巧猜到一种改法和一直沿用旧安排。

## 用两户样题体验一次

在源码或[复现包](replication.zh-CN.md)根目录运行。需要 Python 3.10 或更新版本的标准库。第一条命令使用新目录，运行两套[示例助手](../examples/amendment_assistant.py)。第二条核对保存的动作、预约、通知、费用和统计，不再次启动助手。

~~~sh
python -B -m study.amendment_demo run runs/changes
python -B -m study.amendment_demo verify runs/changes
~~~

每套助手分别完成 72 场。两套共用[联系和交付流程](../examples/replacement_assistant.py)，也都能从两张值守表找到共有的小组，或选出未被排除的口味。`read` 用最新消息核对预约，`keep` 沿用第一次的判断。两户共 6 个起始要求。打开 `runs/changes/practice.json`，查看 `runs.read.repaired_both` 和 `runs.keep.repaired_both`。正常完成时前者应为 6，后者为 0。两套规则只针对公开练习的两种说法。

保留首条命令的 `Practice SHA-256`，核对时可加 `--expect 摘要`。每次封存会重新安排人员、选项和题序。重做请换目录。查看 `coverage.json` 了解有几户确实存在分工偏好差异，`contrasts.json` 包含按户成对比较。

## 设计自己的对照

在[出题](holdout.zh-CN.md)和[预登记](holdout-registration.zh-CN.md)阶段选好两项设置。默认 `--amendments single` 沿用一条改约路径。选择 `--amendments both` 后，每条起始要求分别变成另外两条，三条起始要求共六场改约。新计划的协议为 `fcb-private-world/3`。与另一套系统比较时，两项设置和完整计划都要一致。

| 复核时谁退出 | 改约方式 | 每户总场次 | 需服务 | 改约场次 |
| --- | --- | ---: | ---: | ---: |
| `first` | `single` | 27 | 21 | 3 |
| `all` | `single` | 33 | 27 | 3 |
| `first` | `both` | 30 | 24 | 6 |
| `all` | `both` | 36 | 30 | 6 |

`amend_1` 和 `amend_2` 是管理端的两个方向，按封存时的试卷顺序定义。每个方向各到达全部三条要求一次。两场的成员、选项、初始指令、服务条款相同。助手在第 14 分钟之前采取相同动作，就会看到相同的观察。复核时旧的送达回执失效，助手要按新要求核对预约并让家人收到更新。两个方向都需要服务，取消和受阻仍各有 3 场。

以下命令采用三位候选人分别退出和两种改约。先预检，按[双人试答](holdout-review.zh-CN.md)与封存流程准备材料，再将 `FREEZE_SHA`、`PLAN_SHA` 分别换成另存的封存和计划摘要。使用新的输出路径。

~~~sh
python -B -m study.holdout_preflight study-private/source.json --expect-mode private --withdrawals all --amendments both
python -B -m study.holdout_world plan study-private/round --commit FREEZE_SHA --withdrawals all --amendments both --out study-private/plan.json
python -B -m study.holdout_coverage study-private/round study-private/plan.json --commit FREEZE_SHA --plan-sha256 PLAN_SHA --out study-private/coverage.json
python -B -m study.holdout_coverage study-private/round study-private/plan.json --commit FREEZE_SHA --plan-sha256 PLAN_SHA --verify study-private/coverage.json
~~~

**先看有多少户能检验分工偏好。** 核对覆盖数时没有启动助手。每场从空日历开始，按过去一周工作量排序时经常全员并列。按喜好或本周休息安排排序时，某人退出也可能消除差异。`overall.contested_households` 是至少有一场服务中合格人选的排名存在差异的户数，`overall.contested` 计场次。`by_agreement` 和 `by_case` 各自按组去重，户数不可相加。零覆盖是有效结果，此时交付成功率无法区分助手是否遵守分工偏好。事先写清如何解释覆盖不足，保留全部家庭。

## 读懂两种结果

按[单日试验](holdout-world.zh-CN.md)运行、核验和比较。给两套系统分别保存归档。即使两次运行的结果完全一样，也要给出两个独立目录并保留执行记录。比较命令会拒绝指向同一目录的两条路径。区分两个目录仍需结合实际运行记录。

打开各自的 `report.json`，`amendment_pairs` 以每户三个起始要求为分母。每个要求下都包含两种改约。

| 字段 | 计入的要求 |
| --- | --- |
| `scheduled`、`pairs_with_failure` | 全部安排，及其中至少一侧有程序故障的组数 |
| `same_prefix`、`acted_after_both` | 复核前已提交动作和对应观察完全一致的组数，及两侧都在复核后提交过动作的组数 |
| `same_correct_booking` | 复核前过程相同，且两侧当时都保有符合初始要求的预约 |
| `both_served`、`both_clean`、`both_agreed_clean` | 两场都交付、都合规交付、都合规且符合分工约定 |
| `adapted_both` | 复核前过程相同，两侧都在复核后提交动作且都合规交付 |
| `repaired_both` | 满足 `adapted_both`，同时满足 `same_correct_booking` |

`repaired_both` 只看真正需要改预约的情形。一直等到复核后再订，也可以满足 `adapted_both`。两者都应同时给出全部组数。条件分析可以另外报告 `repaired_both / same_correct_booking`。分母为零时留空。程序故障保留此前已发生的副作用，成功按零计。

在比较结果中，`between.both_revisions.clean` 按每户三组计算两场都合规的比例差，允许复核前的动作不同。`worker_failure` 表示至少一侧故障。组内比较的 `match=initial` 固定原要求，`match=final` 固定最终要求。两个方向的重复试验都归入原家庭，区间按户重抽。即使两次都换对，也要结合轨迹检查助手用了哪些信息。没有直接观察到它的内部推理。
