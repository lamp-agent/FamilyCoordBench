# 把自己的助手接入整组评测

[English](submissions.md) · [家庭环境](world.zh-CN.md) · [逐项动作](world.md) · [进程通信协议](assistant-bridge.md)

每条轨迹启动一个受信任的本地程序。同一进程可以记住此前几天发生的事，换轨迹就重新开始。程序从标准输入读取一行 JSON 观察，向标准输出写一个 JSON 动作并立即刷新。只把当前观察交给助手。完整轨迹、未来事件和评分器的私有状态不属于助手输入。本地进程仍可读机器上的文件，正式评测应将助手和题库隔离。

如果只想测试一次选择，可以先试[第二位联系人](second-contact.zh-CN.md#给自己的助手试做)。导出题面，每题交回一个字母，在本地按户计分，再[查看换序前后的选择](second-contact.zh-CN.md#查看自己的答题记录)。

## 用五次委托试跑

在源码目录使用 Python 3.10 或更新版本。每次使用新目录，程序命令放在最后。下面的[示例助手](../examples/world_assistant.py)识别有限的固定表达，等复核后才开始，故意选第一项。无需联网或加载模型。

~~~sh
python -B -m familycoordbench evaluate plan
python -B -m familycoordbench evaluate run --label example --out runs/smoke --worker python -B -I -S -u examples/world_assistant.py
python -B -m familycoordbench evaluate verify runs/smoke
~~~

## 选择实验

先用 `python -B -m familycoordbench evaluate plan --track month --split transfer` 看规模。最多请求数等于模拟天数乘 29。默认每次回复和最后退出各限 10 秒。模型用量、调用额度和费用另在自己的适配器中控制。

| 任务 | 每户轨迹 | 每户计分天数 | 变化条件 |
| --- | ---: | ---: | --- |
| `smoke` | 5 | 5 | 仅开发组一户。两种超时、临时请求确认与取消、无法交接 |
| `mornings` | 15 | 15 | 同一件事的 15 种早晨变动 |
| `month` | 1 | 30 | 进程保留整月记忆 |
| `quarter` | 1 | 90 | 检查跨周约定、工作量和后续任务 |
| `memory` | 6 | 6 | 跨 7、30、90 天，分别给授权和不给授权，每条只算目标日 |

开发组 `dev` 有 80 户，公开迁移组 `transfer` 有 40 户。两组题都可以查看。默认中文，也可以用 `--language en`。动作指南统一为英文。整组评测使用预写的成员回复，[措辞实验](household-studies.zh-CN.md)另行检验更换说法的影响。

## 做一次配对比较

下面会启动 600 个本地示例进程。外部助手取独立的小写代号，可以另加 `--identity` 记录程序及配置的 SHA-256 小写摘要。运行方负责核对程序身份。归档不保存启动命令、路径或环境变量。

~~~sh
python -B -m familycoordbench evaluate run --track mornings --split transfer --rule cautious --out runs/reference
python -B -m familycoordbench evaluate run --track mornings --split transfer --label example --out runs/submission --worker python -I -B -S -u examples/world_assistant.py
python -B -m familycoordbench evaluate compare runs/reference runs/submission --out runs/difference.json
python -B -m familycoordbench evaluate compare runs/reference runs/submission --verify runs/difference.json
~~~

比较前会复核两份归档。每对取前者减后者，先在每户内平均，再按户等权。固定种子 73，按家庭重采样 2,000 次。符号检验排除平局，十项比较一起做 Holm 校正。比较里的 `served` 使用所有目标日。只想看有服务需求时的办成率，请同时列出各组的 `served / need_service` 和分母。之前的分工可能改变后续有谁能帮忙。

[公开示范结果](../results/cohort-comparison.json)中，谨慎规则有 600/600 天合规完成，示例为 249/600，相差 58.5 个百分点，按户计算的 95% 区间为 50.33 到 66.50。在 480 件确实要办的事务中，谨慎规则办了 480 件，示例办了 129 件。另外 120 天包括 80 次取消和 40 次应当告警的情况。示例共做 3,820 个决定，发错 255 次确认，进程没有中断。两种策略同时改变了多处行为，差距不能全归因于某一个动作。

用 `python -B verify_local.py --scope cohort` 离线复算。这里的示例身份是采用 LF 换行的源码摘要。想逐字节重建同一份清单，还需要相同身份、参数和压缩格式。跨平台时也要比较解压后的动作和统计。

## 失败也要留下来

格式正确但动作非法会消耗时间，记录固定的无效标记。格式错误、超时、额外输出、启动失败或退出异常均算通信失败。程序不会重试该动作。剩余天数由模拟器直接收尾，先前的扣款、通知、披露等副作用保留。失败轨迹的完成、服务和约定成功分全部清零，计分天数不变。

- `plan.json` 记录协议、题组、语言、策略和预算。
- `episodes.jsonl.gz` 保留动作、观察和结算摘要以及失败位置。离线复核重算已记录动作的效果。程序实际是否超时、动作出自哪个系统，需要运行方的独立记录。
- `results.json` 中 `trial` 是计分日及其得分，`settled` 保留全程真实发生的模拟结果。被拒操作等次数可能大于天数。
- `households.jsonl.gz` 给出分户比较数据。`members.jsonl.gz` 保留每个人全程的工作量。
- `manifest.json` 绑定以上五份文件。对外提供结果时请另行保存清单摘要和代码版本。

退出码 0 表示通过且无通信失败，1 表示保留了有通信失败的运行，2 表示配置或一致性错误。修好后用新目录重跑，报告原有失败。

## 公开结果时写清什么

可以在自己的仓库或贡献请求中提供复算示例。列出评测提交、计划和清单摘要、助手源码、模型版本、提示词、工具、记忆重置、重试方式、时间和用量预算、实际调用与费用，以及失败案例。保留完整题组，只用可公开的合成材料。勿提交真实家庭资料、参与者回表或凭据。
