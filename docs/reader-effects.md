# 换一个文字判读组件，服务率会怎样变化？

[组合实验](pipeline.md)让同一户家庭在同一天尝试不同的助手配置。这里固定调度器和其中一个文字组件，观察更换另一个组件后，原本需要办理的事最终办成了多少。主分析只用脚本回复。两套机器生成的回复有时与预设不符，甚至会把不同意愿写成[同一句话](model-interpretation.md)，因此单列为模拟器敏感性分析。

## 读主表

每个模型有两个配对对照，十个模型共 20 项。两侧始终匹配家庭、语言、回复库和选项顺序。

| 更换的组件 | 左侧配置 | 右侧配置 | 固定的组件 |
| --- | --- | --- | --- |
| 回复判读 `replies` | `模型/both` | `模型/tasks` | 同一模型选办理内容 |
| 任务选择 `tasks` | `模型/both` | `模型/replies` | 同一模型读家人回复 |

`effect_pp` 为左侧实际服务率减右侧实际服务率，单位为百分点。正数表示在这个搭配下，把对应规则换成模型后，办成的次数增加。两个差值都以另一组件已经使用模型为条件，不能相加当作整体提升。

- 只保留家庭环境判定需要办理的 96 户，开发组 64 户，迁移组 32 户。取消和受阻另见组合实验。没有读到回复、没有选到办理内容的回放仍计入分母。
- 每户有中文和英文各两种顺序，主表每侧共 384 次。同一户内先把这四次的服务结果配对取平均，再对家庭等权平均。两侧服务次数可从 `left_served`、`right_served` 和共同分母 `pairs` 复算。
- `higher`、`same`、`lower` 分别是改善、持平和下降的家庭数，合计为 `homes`。`nonzero_homes` 只计家庭平均值发生改变的户数。`discordant_pairs` 计两侧办理结果不同的配对次数。例如某户中文多办成一次、英文少办成一次，这户计为持平，同时贡献两次配对差异。

## 区间如何计算

[分析程序](../familycoordbench/analysis/reader_effects.py)按开发组和迁移组分层，将家庭编号升序排列。用种子 73 初始化一次随机数生成器，依次在两组内有放回地抽取与原组同样多的家庭，各做 2,000 次。每次抽中一户，就同时带上它在所有条件下的记录。合并结果按原有家庭数加权，所有对照共用同一套抽样。

`ci95_pp` 取重抽样差值的第 2.5 和 97.5 百分位，分位点之间线性插值。这是对公开合成家庭构成变化的描述区间。它没有覆盖重新生成回复、替换模型或换一批任务带来的不确定性，也没有对多项比较做校正。区间是否跨零不足以确定优胜者。

## 附表

`supplement.jsonl.gz` 单列 919 项。按 `split` 取 `all`、`dev` 或 `transfer`，按 `left` 和 `right` 核对配置、来源和顺序。附表包含主对照的分组结果、单组件相对双规则的变化、双组件相对双规则的变化，以及规则与放弃判断两种基线的对照。

- `change=source` 固定配置，用一种机器生成的回复库减脚本库。它衡量换措辞对结果的影响，可能同时包含原回复偏离预设的影响。
- `change=order` 固定配置和回复库，用循环换序减原序。每户有两个语言配对。双组件配置会同时换两组选项，单组件配置只改变模型使用的那一组。

## 离线复核

在仓库根目录使用 Python 3.10 或更高版本。已有归档可直接运行第一条命令。另建分析时，先冻结计划，再在组合实验封存后生成结果。

~~~sh
python -B -m familycoordbench.analysis.reader_effects verify results/reader-effects
python -B -m familycoordbench.analysis.reader_effects prepare runs/my-effects
python -B -m familycoordbench.analysis.reader_effects seal runs/my-effects --pipeline results/pipeline
python -B -m familycoordbench.analysis.reader_effects verify runs/my-effects --pipeline results/pipeline
~~~

默认寻找分析目录同层的 `pipeline/`，以及与它同层的 `instructions/` 和 `intentions/`。源决策另放时可给 `seal` 和 `verify` 指定 `--sources`。脚本回复及公开生成库沿用组合实验的固定版本。

`plan.json` 绑定组合实验计划、对照定义和抽样设置。`results.json` 中的 `primary` 保存主表。复核会检查来源和轨迹清单，从轨迹重新汇总单户、分条件和总体计数，再重算所有配对结果。逐步重演动作与环境结算使用[组合实验的完整复核命令](pipeline.md#如何复核)。
