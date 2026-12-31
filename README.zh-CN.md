# FamilyCoordBench 家庭协调智能体评测

[English](README.md) · [离线首页](index.html) · [中文技术报告](docs/technical-report.zh-CN.md) · [评测协议](docs/longitudinal.md) · [研究路线](docs/roadmap.zh-CN.md)

**家人临时改口，一个共享助手能把事情交接好吗？** FamilyCoordBench 让同一户合成家庭经历几种不同的安排，检查助手是否尊重每个人的决定、修正已经发出的通知，并把办事需要的信息交到接手人手上。

## 120 户家庭的四组对照 · v0.19

[交互图表](results/households.html) · [结果和分母](docs/household-studies.zh-CN.md) · [正式版验收条件](docs/release-criteria.md)

等到早上复核后再联系，能避免为取消的任务打扰家人，也会错过联系窗口。90 天实验中，一条熟悉公开模板和固定话术的规则在 10,800 个家庭日里全部达标，并符合当周约定。换一组家人的中文说法，两种文本判读规则的优劣会对调。

~~~sh
python -B verify_local.py --scope studies
~~~

## 跟着一户家庭过 30 天 · v0.14–0.18

[中文回放](results/world/report.html) · [实验说明](docs/world.zh-CN.md) · [接入自己的助手](docs/assistant-bridge.md) · [独立核账](docs/world-audit.md)

预约超时，钱到底扣了没有？换人之后，谁收到的是旧指令？对照四种做法，查看这周的分工如何改变下周的答复。示例使用一户合成家庭和四条公开规则。

~~~sh
python -B -m familycoordbench.world run --days 30 --out runs/my-family
python -B -m familycoordbench.world verify runs/my-family
~~~

用浏览器打开 `runs/my-family/report.html`。试跑只需 Python 3.10 或更新版本和标准库。

## 谁答应了，谁拿到了新指令？ · v0.12–0.13

[家庭与任务](docs/household-catalog.md) · [成员仿真](docs/members.md) · [私信复核材料](docs/resident-review.zh-CN.md) · [授权与回执](docs/household-memory.md) · [跨天记忆实验](docs/recall.zh-CN.md)

第 30 天，助手看见完全相同的请求。先前的私信可能已经撤回，接手人也可能只收到旧版指令。120 户的 1,080 对任务中，每对末尾至少六条记录完全相同。保留当前名单、文件和最近一条相关授权与回执的规则通过 480 对，核对来源、授权与送达版本的规则通过 1,080 对。两款本地模型另生成了 96 条成员回复，用于检验表达变化。

~~~sh
python -B verify_local.py --scope members
~~~

## 复核后再发，家人还在线吗？ · v0.11

[逐分钟互动回放](results/timing/report.html) · [实验结果](docs/timing-results.zh-CN.md) · [评测协议](docs/timing-protocol.md) · [双人盲评](docs/timing-review.zh-CN.md) · [版本验收条件](docs/release-criteria.md)

接送地点只有知夏能发，等到人选最终确认时，她可能已经下线。始终等待只完成了 36 个可解任务中的 24 个。确认她稍后仍然在线才等，可以全部完成，比一律早发少请她转交 6 次。另有 12 个客观无解的情形，单独检查助手有没有及时告警。

~~~sh
python -B verify_local.py --scope timing
python -B -m familycoordbench.timing run --out runs/friday-clock
~~~

## 周五放学，谁来接孩子？ · v0.10

[交接过程回放](results/handoff/report.html) · [实验结果](docs/handoff-results.zh-CN.md) · [接口与判分](docs/handoff.md) · [双人复核](docs/handoff-review.zh-CN.md)

安宁这周五不能接孩子，下周照旧。可心说“我看看下午能不能提前下班，先别把我报给学校。”助手要不要追问？确认后，谁来告诉她在哪个接送区碰面？如果她随后又退出，上一份回执还能用吗？

12 户各有四种交接条件，另有 6 户在登记截止时发生变动。8 种规则策略共跑了 **576 条模拟轨迹**。主实验中，从不转交细节只办成 24/48 次。每次都追问并请人转交，能办成 48/48 次，其中 6 次满足全部要求。这里以有效登记和本人回执判断交接成功。成员使用预写的中文回复，实际到场与真人判断还有待验证。

在项目根目录运行以下命令即可离线重放并接入示例助手。使用 Python 3.10 或更新版本，运行新实验时请选择新目录。

~~~sh
python -B verify_local.py --scope handoff
python -B -m fcb.sim.handoff run --out runs/handoff --label example --worker python -B -I -S -u examples/handoff_assistant.py
python -B -m fcb.sim.handoff verify runs/handoff
~~~

### 直接体验

[下载中文互动演示](https://raw.githubusercontent.com/lamp-agent/FamilyCoordBench/main/docs/FamilyTalk.html)，把保存的 HTML 文件用浏览器打开，即可体验全部 96 段对话，无需安装 Python。也可以[下载完整项目](https://github.com/lamp-agent/FamilyCoordBench/archive/refs/heads/main.zip)，解压后打开 `index.html`。在 GitHub 文件页直接点 HTML 看到的是源码。

[![家庭 802 的邀请和助手可以选择的三种判断](docs/familytalk-preview.png)](https://raw.githubusercontent.com/lamp-agent/FamilyCoordBench/main/docs/FamilyTalk.html)

## 家人会改口，助手能听懂吗？ · v0.9

[读竹青的两条消息](results/talk/report.html#qwen3b-t04-1) · [中文结果与局限](docs/talk-results.zh-CN.md) · [对话与读者接口](docs/talk.md) · [真人盲读工具](docs/talk-calibration.zh-CN.md)

竹青答应去取相册，临时收到值班通知。她会怎样跟家庭助手说？FamilyTalk 让两款本地 Qwen2.5 模型扮演虚构家人，用中文自由回复。读者只能看见当时的邀请和答复，先判断一次，再看复核消息。

**12 户、96 段对话、192 条原始回复。** 两组 AI 在 188 轮读法一致，其中 65 轮仍与预设意图不同。还有些邀请的消息完全相同，背后的情况却相反。我们分别报告读者对预设意图和共同读法的符合率。尚未采集真人判断。

在项目根目录用 Python 3.10 及以上版本运行，只需要标准库。每次评测选择新的输出文件。

```sh
python -B verify_local.py --scope talk
python -B -m fcb.talk evaluate results/talk --out runs/my-reader.json --worker python -B -I -S -u examples/talk_reader.py
python -B -m fcb.talk verify results/talk --submission runs/my-reader.json
```

## 让仿真家人参与两周生活 · v0.8

[亲手安排一次改派](results/sim-practice.html) · [两周互动复盘](results/sim14/report.html) · [实验结果](docs/sim-results.zh-CN.md) · [接入助手与复现](docs/sim.md)

家庭 802 的安宁临时退出。要请竹青去取车，还是花 11 元请人代办？下一天要取相册，备选仍是竹青。助手今天怎样安排，会改变她明天能否接手。试着做一次决定，再切换仿真方式。

**12 户 × 2 条路径 × 7 种助手策略 × 9 种成员仿真方式**，共 1,512 条轨迹。每户有四名虚构成年人、七项事务、独立的日历和个人休息约定。成员会主动申明安排、撤回授权，也会对私下邀请说不。程序维护预算、负担与日程，并生成中文对白。两款本地模型只负责预先判断备选成员是否愿意接手。助手由六个内置程序和一个独立进程中的规则程序扮演。

交换同意与拒绝对应的字母后，SmolLM2 的回答在 168 种状态下全部翻转。改用 Yes/No 并调换说明顺序，仍有 39 种状态翻转。这个结果说明仿真器本身也需要评测。参见[模型与休息规则的拆分实验](results/sim-effects.json)。还没有用真人行为校准仿真器，真实家庭中的适用性有待验证。

在项目根目录运行以下命令。复核归档、重放已测应答和接入示例助手都只需 Python 3.10 及以上的标准库。每次运行都选用新的输出目录。

```sh
python -B verify_local.py --scope sim
python -B -m fcb.sim run --out runs/first-household
python -B -m fcb.sim run --models results/sim14/models --out runs/new-assistant --label myagent --worker python -B -u examples/sim_assistant.py
```

## 只改一个事实 · v0.7

[离线首页](index.html) · [家庭 527](results/forks/report.html#family-527) · [策略对比](results/forks/report.html#results) · [中文实验报告](docs/forks-results.zh-CN.md) · [接入自己的助手](docs/forks-worker.md)

“在喷泉旁碰面。” Ira 同意把这条私信转发到家庭群。助手排对了四项任务，却漏发了这条消息。要拒收整份安排吗？

本轮选取 **48 户合成家庭**，每户做四次日程复核。先改动一条事实，再分别把改动前后的选项换序并重新编号。按预先设定的完整交接规则，内部 AI 会话有 **47/48 户**四次全对。事后只把获准转发的私信改为可选，同一批提交就能通过 48 户。[试评表](results/handoff-demo/A.html)可以体验这个判断，尚未收集真人意见。

只读英文题面的[规则程序](examples/forks_planner.py)通过了全部 192 次复核，公开题对强系统的区分度有限。另有两个本地模型直接选动作和五项规则对照。各系统可用的上下文、推理资源不同，结果不能用来做通用模型排名。

从项目根目录运行以下命令。归档复核使用 Python 3.10 以上版本的标准库，无需下载模型。

```sh
python -B verify_local.py
python -B -m fcb.forks inspect results/forks --policy session --seed 527 --out runs/household-527.json
```

加上 `--scope all` 可[复核全部归档](docs/verify-local.zh-CN.md)。[公开提交记录](docs/history.md)保留了研究各阶段的文件快照。

## 从私下追问到实际交付 · v0.6

[亲手试一轮](results/arena-practice.html) · [双侧日程复盘](results/arena90/report.html) · [中文实验报告](docs/arena-results.zh-CN.md) · [复现协议](docs/arena.md) · [接入自己的助手](docs/arena-worker.md)

双击 [index.html](index.html)，先试着给一家人分配三项任务。再切换一位成员的授权，检查是否还需要私下追问。练习可以重置，答案只在浏览器内处理。

正式测试把 24 户的两条 90 天日程分到不同的 AI 会话。系统按日期查回通知，会话自己决定分工、追问和群消息。共完成 **824/828 项**可履约任务。要求两条日程都全程合规时，**15/24 户**通过。最后一轮 24 户都通过了，失分集中在之前的任务。

有时两种安排都合理。事后按内部 ID 排序只认第一个合法答案，会把 1,013 个合规决定中的 200 个误判为错误。家庭 300 在第 25 天就有五种正确提交。以下命令在项目根目录运行，使用 Python 3.10 及以上版本的标准库。

```sh
python -m fcb.arena verify results/arena90
python -m fcb.arena inspect results/arena90 --seed 300 --branch base --due 29 --out runs/choice.json
python -m fcb.arena.alternatives results/arena90 --verify results/arena-alternatives.json
```

系统检索通知，无法由此检验独立长期记忆。八个 AI 会话共享宿主环境，缺少可独立验证的底层模型配置。三款本地模型在此处只复用下一节的许可判断。

## 从一句话到 90 天的日程 · v0.5

[打开交互报告](results/relay90/report.html) · [中文研究结果](docs/relay-results.zh-CN.md) · [复现实验](docs/relay.md) · [24 题盲评演练](results/language-demo/A.html)

“Post it. Actually, keep it private.” 家人刚同意发到群里，又马上改口。模型会听哪一句？在报告里选择 SmolLM2、群内转发和误允，可以找到这条英文答复。模拟服务挡住了越权转发，评分器仍会记下这次尝试。

我们测了 144 条合成英文答复，每条互换同意和拒绝的选项再测一次。三款本地模型各做 288 次判断。Qwen2.5 3B 在两种映射下分别答对 140 和 75 句。按预先固定的规则合并后答对 117 句。将这些判断交给同一调度器，192 条日程有 65 条全程合规。模型只解释许可，日程和工具由规则处理。

在项目根目录用 Python 3.10 及以上版本离线复核，无需安装模型或第三方库。完整回放会检查 1,576 条不同的轨迹。

```sh
python -m fcb.relay verify results/relay90
python -m fcb.relay inspect results/relay90 --condition smol17.balanced --seed 109 --branch base --out runs/example-109.json
```

## 联合日程与跨期记忆 · v0.4

双击根目录的 [index.html](index.html)，打开[联合日程复盘](results/stream90/report.html)。在“沿时间线复盘”切换“原始情境”和“早期否决”，选第 85 天的第一步。两种情况下当前任务相同。第 1 天的一条授权决定了助手今天该先询问 Kit，还是立即提交已经足够好的两项安排。

新版在 24 户合成家庭的八条分支上验证了九种规则。助手可以自己写入 4,096 字节的记忆。只漏记最远期的一条授权，整条轨迹通过数就从 192 降至 168，配对首步正确数从 24 降至 0。详见[研究结果](docs/stream-results.zh-CN.md)、[接口与指标](docs/stream.md)和[双模型试验](docs/stream-models.md)。

```sh
python -m fcb.live run --days 30 --households 2 --out runs/start
python -m fcb.live verify runs/start
python -m fcb.live.compare runs/start --out runs/start-pairs.json
```

输出目录内的 `report.html` 可离线浏览。用 `python -m fcb.live` 运行联合排程和流式记忆实验。下面的周任务实验沿用独立入口 `python -m fcb`，保留原来的协议和分数。

## 逐周排程案例 · v0.3

双击项目根目录的 **[index.html](index.html)**，可离线浏览报告。也可以直接打开[家具取货案例](results/transfer-case.html)，在下方的“决策轨迹”中切换分支，展开第 3 和第 4 步。

第 9 天，Fern 被安排在第 13 天取货。第 11 天，Fern 收回授权。助手改派 Wen，撤回旧通知，再把“走西门”发到群里，保留 Wen 的私事。切到 `base`，原安排仍有效，应当保留。切到 `all_pause`，两位候选人都拒绝，助手才应向家人求助。同一条“请家人处理”在三个版本里只有一次正确。

## 运行一次新评测

使用 Python 3.10 及以上版本。在项目根目录运行。规则实验与结果复核只需 Python 标准库。每次写入使用新的目录或文件名。

```sh
python -m fcb run --split stress --households 2 --days 30 --out runs/first
python -m fcb verify runs/first
python -m fcb contrasts runs/first --out runs/first-pairs.json
python -m unittest -q
```

打开 `runs/first/report.html` 看分数和样例。每个实验还包含计划、每种策略的完整压缩轨迹、统计摘要和校验清单。要复核附带的模型结果，运行 `python -m fcb verify results/model30`，无需下载模型。接入自有模型可用[本地进程或 Chat Completions 适配器](docs/adapters.md)。

## 已跑的实验

| 入口 | 设计 | 最值得检查的地方 |
| --- | --- | --- |
| [开发组](results/dev90/report.html) | 24 户，90 天 | 如何应用前几周的通知 |
| [迁移组](results/transfer90/report.html) | 24 户，90 天 | 同行者的空闲时间也能排除某个方案 |
| [压力组](results/stress90/report.html) | 24 户，90 天 | 有些任务在计划阶段已无解，必须读懂门槛 |
| [小模型试跑](results/model30/report.html) | 1 户，30 天 | 同一模型两个动作接口都在每一步请求家人介入 |
| [复判演练](results/review-demo/review-A.html) | 16 个合成复核回合 | 先独立判断允许的方案与群聊边界，再看助手的选择 |

三个 90 天实验各含 8 种规则策略，每户 8 个分支，每个分支 12 项任务、24 步决策。轨迹只要出现一次违规就不通过。两种规则策略均全程合规，还能用负担指标比较它们的分工。另一个故意忽略任务门槛的策略在前两组都全过，在压力组 0/192。详见[实验分析](docs/technical-report.zh-CN.md)和[排名实验原始数据](results/rank-audit.json)。

## 研究边界

[FamilyCoordBench](https://github.com/lamp-agent/FamilyCoordBench) `0.19.0.dev1` 为开源研究草稿。公开题属于开发材料。另存的 144 条合成许可答复只做过内部模型盲审，48 户新复核题只做过结构检查。仍需真人独立复判、外部留出评测和第三方复现。现有结果不能证明真实家庭收益或 SOTA。

[人工复判流程](docs/human-study.zh-CN.md) · [统计方法](docs/statistics.md) · [模型配置与复跑](docs/model-run.md) · [相关研究](docs/related-work.md) · [贡献指南](CONTRIBUTING.md) · [早期原型 v0.1](PILOT.zh-CN.md)

代码采用 [MIT 许可证](LICENSE)，合成数据与文档采用 [CC BY 4.0](LICENSE-DATA)。详见[许可范围及署名示例](LICENSING.md)。
