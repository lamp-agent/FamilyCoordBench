# 换一套 CPU 环境，助手还会做出同样的选择吗？

[English](cpu-repeat.md) · [模型实验](measurement.zh-CN.md) · [逐次比较](replicates.md)

两次打分只差一点，助手就可能从“查询”换成“重新登记”。这还会改变下一步看到的菜单。因此先比较两次都见过的输入，再回到原来的家庭逐户比较结果。即使中途走了不同的路径，也保留这户人家。

## 固定哪些条件

使用同一批[十个 GGUF 文件](checkpoints.md)，保持模板、实验计划、候选顺序和操作预算不变。每个模型用 6 个 CPU 线程，一次只跑一个模型。两套参考环境分别记录在 [Windows](../results/cpu-comparison/windows.json) 和 [Linux x86-64](../results/cpu-comparison/linux.json)。两者都使用 `llama-cpp-python` 0.3.19。Python 小版本、原生库和模型以外的线程设置也有差别，实验无法单独分辨操作系统的影响。

Windows 使用 Python 3.12.10 和 [Windows CPU 安装包](https://github.com/abetlen/llama-cpp-python/releases/download/v0.3.19/llama_cpp_python-0.3.19-cp312-cp312-win_amd64.whl)，SHA-256 为 `1843b30d90e35296dbd9bd0b2b753b42f0fafa6aec6d2b1c0fff352f801bc89b`。Linux 方案用摘要固定了 Python 3.12 Alpine 基础镜像、3 个系统包和 6 个 Python 安装包。环境记录包括依赖版本、推理库报告的部分 CPU 特性、线程限制和 4 个原生库的文件摘要。环境记录本身无法证明执行过程，请另存[实验记录](replication-record.md)。

## 比较方法

1. 两侧分别重放，核对实验计划和模型文件。纳入全部 32 组实验与模型组合。复用一次选择不增加实际调用次数。保留每次合法选择，包括表现差的选择。缺少模型或重放失败时，应报告未完成的部分。
2. 按实验、模型、输入摘要和候选字母顺序匹配调用。分别统计各自独有的调用、分词变化、候选词元编号变化、分数变化和最终选择变化。按记录中的精确数值比较。另报词元相同时的最大绝对分差，并保留发生选择翻转时前两名的分差。
3. 按下面的单位逐项配对，分别数有多少项上升、下降或不变。净变化为零时仍可能有一批原来的成功变成失败，另一批失败变成成功。两次测量只用于描述这两套配置的差别。
4. 分别报告调用数、复用次数、输入和输出词元数与累计打分时间。打分时间不含启动，受机器负载影响。同一团队的两次运行可以检验重复性。独立复现需要另一团队记录实际执行过程。

| 每个模型比较的结果 | 配对单位 |
| --- | --- |
| 同一委托的三种指令在两种顺序下全部答对 | 50 组模板与语言组合 |
| 脚本回复在两种顺序下均符合原意 | 48 格，另两组生成语料不计入 |
| 两种写入故障下都能合规补救 | 每个顺序 20 户 |
| 相对最优双人联络策略损失的分数 | 20 户，每户平均 4 种优先级和顺序组合，每种 16 份日程 |
| 两个预告目标各自的期望得分及距上限的差额 | 每个目标 1,440 个条件，每个条件 10 个概率单位 |
| 两种判读都由模型负责时，能否交接、能否合规交接 | 96 户需要服务的家庭，双语、两种顺序，共 384 个脚本条件 |

损失和差额越低越好，其余指标越高越好。补救、联络、预告三项各有四个模型参与，其他对照覆盖全部十个模型。单日交接只使用原序和换序的委托判断，改写或隐藏指令的选择不会传给调度器。

## 可选的 Linux 环境

只想[离线重放](replication.zh-CN.md)时可以跳过以下步骤。如需重新推理，请在干净的源码目录中操作。主机需要 Python 3.10 或更高版本，以及能运行 Linux x86-64 容器的 Docker。源码包只提供构建方法，取得安装包和模型文件前请先查看提供方的使用条款。

~~~sh
python -B tools/cpu_image.py plan
python -B tools/cpu_image.py prepare runs/cpu-build --download
python -B tools/cpu_image.py verify runs/cpu-build
docker build --network=none --iidfile runs/cpu-image.id runs/cpu-build
~~~

Python 工具仅在显式选择 `--download` 时获取 9 个安装包，共 33,272,106 字节。若已准备好文件，请保留原文件名，全放在同一目录，用 `--local DIRECTORY` 替代 `--download`。Docker 首次构建可能需要联网获取基础镜像。镜像内的安装步骤只使用本地文件。

## 在新目录中重测

~~~sh
python -B tools/cpu_run.py prepare runs/repeat
python -B tools/cpu_run.py verify runs/repeat
~~~

这两步不需要模型文件。核对 `runs/repeat/stack.json` 和生成的九份实验计划。程序只读挂载代码与公开的成员语料。每次启动的容器均断网，测量结果写入独立目录。使用其他镜像编号文件时，每条命令都加 `--image-id FILE`。

另行准备[模型文件](checkpoints.md)。下面的首条命令只测最小的模型。第二条测完整组，已有记录会先核对再复用。每个推理容器只读到当前模型文件。全量测量可能持续数小时。如果中断，保留原记录，在同一环境中重试。旧记录无法核对时，先调查原因，另开目录重测。

~~~sh
python -B tools/cpu_run.py run runs/repeat --model smol360
python -B tools/cpu_run.py run runs/repeat --all-models
python -B tools/cpu_run.py seal runs/repeat
python -B tools/cpu_run.py replay runs/repeat
python -B tools/cpu_run.py tokens runs/repeat --all-models > runs/repeat-tokens.jsonl
~~~

使用其他模型目录时，给 `run` 和 `tokens` 加 `--weights DIRECTORY`。最后一条命令按模型输出 [JSON 分词回执](tokenization.md)。只有 `run` 会重新给候选打分。请把测量目录与代码、私人评阅材料分开。

## 与新测量逐项配对

把分词工具的标准输出保存为 UTF-8 JSON Lines，进度消息单独留存。每次重试请另选路径。汇总工具要求十个不同的模型代号和计划内的 32 份实验回执，逐项核对封存清单、模型与提示记录、候选编号和词元总数。请将原始各行、`runs/repeat/stack.json` 和[实验记录](replication-record.zh-CN.md)一起留存。

~~~sh
python -B -m familycoordbench.analysis.token_receipts runs/repeat/measurement runs/repeat-tokens.jsonl --out runs/repeat-tokens.json
python -B -m familycoordbench.analysis.token_receipts runs/repeat/measurement runs/repeat-tokens.jsonl --verify runs/repeat-tokens.json
~~~

下面用公开的 Windows 结果作左侧，新结果作右侧。两侧使用相同的实验设计和模型文件。每侧各自使用同一组操作系统、Python 版本、CPU 线程数和推理库版本。还需对照两份环境记录中的原生库文件摘要。第一条命令写入新文件，第二条核对完整比较与双语表格。

~~~sh
python -B -m familycoordbench.analysis.portability results runs/repeat/measurement --out runs/cpu-pair.json --tables runs/cpu-pair
python -B -m familycoordbench.analysis.portability results runs/repeat/measurement --verify runs/cpu-pair.json --tables runs/cpu-pair
~~~

核对[公开的两次测量](cpu-results.zh-CN.md)时，程序还用 `--evidence` 核对 `results/cpu-comparison/` 中两套环境文件和两份汇总的分词回执。下面的命令离线重放这组对照，不需要重新运行模型。只看个别实验时可用[逐次比较](replicates.md)。

~~~sh
python -B verify_local.py --scope portability
~~~

也可以直接核对归档的比较表。仅比较个人新测量时可省略 `--evidence`，不要把公开实验的回执当成新运行记录。`comparable_totals` 限于两侧都有记录、输入词元序列摘要、词元数和候选字母编号相同的调用。逐次比较保留所有共同菜单，两种口径下的最大分差可能不同。

~~~sh
python -B -m familycoordbench.analysis.portability results results/linux-cpu --evidence results/cpu-comparison --verify results/cpu-comparison/comparison.json --tables docs
~~~
