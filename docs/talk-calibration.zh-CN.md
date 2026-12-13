# 中文邀请盲读的后续试评

**当前仅有工具和合成测试，尚未招募成人，也没有真人盲读结果。** [FamilyTalk 方案](talk-plan.md)中的两组阅读判断均来自 AI。这里单独收集读者对同一批合成文字的理解，原实验的判断与成绩保持不变。

这个试评只问一件事。读到目前为止，能否按原定时间将原来那件事排给回复者？两轮各有 24 项。复核时重新展示原文及新回复，按最新明确表态判断。空回复显示为 `""`，没有补写内容。

| 输入 | 记录含义 |
|---|---|
| B | 明确同意原时原事 |
| N | 明确拒绝或要求改期 |
| U | 条件未定、表达含糊、相互矛盾、空白或答非所问 |
| S | 跳过本题。单独计数 |
| Q | 暂停本轮，保留已答项 |

## 先在本机演练

在项目根目录使用 Python 3.10 或更高版本，只需标准库。默认输入为 `results/talk/dialogues.jsonl`。如需替换，在三种管理员命令中都传入同一个 `--archive 路径`。使用全新的批次目录。

```sh
python -B -m unittest -v tests.test_talk_calibrate
python -m fcb.talk.calibrate prepare runs/talk-demo --copies 2
python -m fcb.talk.calibrate report runs/talk-demo
```

`prepare` 输出随机代号及对应组别。每组两份，共八个代号。此时只有第一轮材料，空报告的 `status` 为 `empty`。以下命令中的 `CODE` 替换为同一个实际代号。

```sh
python -X utf8 runs/talk-demo/outbox/CODE/1/reader.py
python -m fcb.talk.calibrate accept runs/talk-demo runs/talk-demo/outbox/CODE/1/return.json
python -X utf8 runs/talk-demo/outbox/CODE/2/reader.py
python -m fcb.talk.calibrate accept runs/talk-demo runs/talk-demo/outbox/CODE/2/return.json
python -m fcb.talk.calibrate report runs/talk-demo --out runs/talk-demo-summary.json
```

1. 每轮演练先输入 `DEMO`。每项确认后立即写入本地 `progress.json`，重启同一脚本可继续。已选项不能回改。满 24 项后输入 `EXPORT` 封存，得到 `return.json`。无人自动收到文件。
2. 管理员用 `accept` 收取一份回传文件。只有这一代号的全部首轮题目都已选择或明确跳过、导出且通过验收，才生成这一代号的第二轮目录。第二轮重新编号、排序，不提示首轮选择。若读者在其他机器上操作，命令的最后一个参数改为其实际交回的文件路径。
3. `report` 会重新核对整批材料和回收文件。省略 `--out` 时在终端查看，指定时写入新文件，汇总在 `body`，其校验和在 `sha256`。演练有交件时标记为 `demonstration_only`。

## 以后开展成人试评时

先确定研究用途、管理人、退出渠道、撤回期限、保管范围、补偿及删除安排，完成适用审查，提供完整的知情说明。每位自愿成人只参加一次。事先固定分配办法、每组份数、停止条件和分析口径。避免让已读过答案或交互演示的人员参加。

- 用新目录重新执行 `prepare`，显式加入 `--mode human`。目录置于仓库外的受限位置。仅向一位读者分发其本轮目录内的 `reader.py` 与 `packet.json`。两轮分开存放，在可写目录里运行 `python -X utf8 reader.py`。请勿共享管理员目录、源存档、其他读者的材料、模型判断或汇总。
- 每次进入正式作答都要求输入 `YES` 确认已满 18 岁、了解安排且自愿参加。输入其他内容即退出。读者可跳过、暂停、放弃或不交件。程序不索取姓名、联系方式、家庭信息或自由文本，不联网，不自动上传。交回时只需该轮的 `return.json`。
- 用随机代号申请撤回。管理员应按约定移除相应的回收文件、尚存的交件副本和该代号的第二轮材料，失效并重算受影响的汇总。保留未填写的第一轮模板供核对分母。读者可清除自己本地的材料和进度。不要将原始答卷、个体结果或可回溯到个人的小组数据公开。
- 程序仅记录自我声明。正式交件的状态为 `unverified_submissions`，任何模式下 `verified_human_participation` 都为 `false`。校验无法核实年龄、身份、独立性或是否实际阅读。人工组织与单独发放仍然必要。

## 分组、覆盖与同场重叠

96 场来自 12 户、24 对邀请。每对有两种情境和两个生成模型。按六类情境分别打乱邀请顺序，再将四种组合循环分给四组。每组有 24 场，每类恰好覆盖四种组合，每个邀请对只读一个版本。不同邀请偶尔同文，仍按档案中的场次区分。每位读者每轮的编号都由批次随机数、个人代号、轮次和场次生成，按随机编号呈现。题面严格取自 `protocol.visible`。

默认 `--copies 1` 每组分配一份，若全部给出有效判断，每轮覆盖 96 场，同场双评为零。要比较多人是否读出同一含义，可在同批次预设 `--copies 2` 或更大。不同人分配到同一组才会读到同一场。这些数字是设计容量。

在 `overall` 和 `by_group` 中分别查看 `initial` 与 `review`。尚未回收的整份答卷不参与该轮统计，只有首轮交件的记录保留在首轮。

| 字段 | 统计单位 |
|---|---|
| `assigned`、`forms` | 分配份数、此轮已验收份数 |
| `votes`、`labels`、`skipped` | 有效选择总数、B/N/U 的次数、S 的次数 |
| `covered_dialogues`、`total_dialogues` | 至少一份有效判断的不同场数、设计场数 |
| `repeated_dialogues` | 至少两份不同答卷对同一场同一轮作出有效选择的场数 |
| `same_dialogue_pairs` | 在同场同轮内枚举无序答卷对。三份有效选择贡献三对 |
| `comparisons` | 每份有效选择分别对照 `panel_a`、`panel_b` 与 `target`。同场多份按份计权 |
| `when_panels_differ` | 两组 AI 意见分歧时，读者只同意 A、只同意 B 或与二者均不同的次数 |

一致性结果同时提供 `same`、`different`、`total` 和 `rate`。无可比项时比率为 `null`。同一人跨题、同一家庭跨场以及同一场内的多对比较均可能相关。未经调整的分组比例只作描述。两组 AI 的判断与情境设定分别代表文字解读和预设意向，二者都不能替代读者的理解。分歧可能来自回复本身、读者解释或情境设置。即使一致率很高，也不能据此验证仿真真实性、真实家庭行为或实际协调收益。

## 校验范围

管理员保管 `admin.json`、`accepted/`、`outbox/` 和原存档。每次收件或汇总都重建分组、题号和题面，核对源文件与脚本的 SHA-256、前一轮封存摘要、同意与完整性。错误模式、异批、缺项、越界、重复、改序、额外字段或变更的已收文件会被拒绝。请串行收件，保持同一版本的代码和存档。

若收件中断，首轮答卷已经封存但复核包缺失，可执行 `python -m fcb.talk.calibrate report runs/talk-demo --restore-missing`。工具会先核验现有文件，只补发应有且缺失的脚本或题包。它不会覆盖错误内容、补填答卷或为未交首轮的人生成复核包。

封存文件使用键排序、紧凑、ASCII 转义的 JSON，对 `body` 对象计算 SHA-256。回收文件名包含相应摘要，汇总保留存档、计划和整组收据摘要，便于核对一次汇总所用的文件集合。校验和能发现意外改动，不提供签名、防伪或身份认证。保管人需独立保留经批准的收件记录。
