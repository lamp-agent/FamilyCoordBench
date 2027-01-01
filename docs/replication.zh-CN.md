# 从一份干净的副本复现家庭协调实验

[English](replication.md) · [外部团队记录表](replication-record.zh-CN.md) · [正式版验收条件](release-criteria.md)

收到复现包后，先向提供方核对 **完整提交号和 ZIP 文件的 SHA-256**。两者应来自单独保存的记录。把 ZIP 解压到新目录，在有 `REPRODUCTION.json` 的 `FamilyCoordBench` 文件夹里打开终端。使用 Python 3.10 或更高版本，只需要标准库。

导出复现包时，摘要中有提交号 `commit`、压缩包摘要 `sha256`、清单文件 `REPRODUCTION.json` 的摘要 `package_sha256` 和清单内的文件数 `files`。执行前把四项分别记下。两张回执可能完全一致，却来自同一个错误的版本。可在 `run` 和 `compare` 命令中加上 `--expect COMMIT MANIFEST_SHA256`，填入另存的完整提交号和清单摘要。若版本不符，命令返回 2，不启动重放，也不写回执。这次尝试仍应记入[复现记录表](replication-record.zh-CN.md)。

外部团队需要保留每次尝试时，可以用[一条命令记录整次复现](attempts.zh-CN.md)。它同时保存回执、退出码和首次轨迹差异。重试后仍能导出包含前几次结果的一份文件。

## 先重建两次 30 天的家庭生活

~~~sh
python -B -m study.replication run --scope world --out runs/first.json
~~~

程序先核对分发文件，再重放中英文归档与回复判读。最后从第 1000 户的初始条件出发，按四条规则各跑 30 天，两种语言分别核对配置、轨迹、网页、得分和 17 个计数。全程不用网络、Git、模型或真实账户。结果保存在本机，不会自动发送。

- `differences` 为空表示本次记录的各项都吻合。请同时核对 `versions` 中的提交号和 `scopes`。回执中的 `package_sha256` 是包内清单的摘要，与 ZIP 文件的摘要用途不同。
- `archive` 条目指出哪个实验重放失败。`package` 表示文件与清单不符，序号从按路径排序的第一项开始。请保留原件，另解压一份检查。
- `en.trace` 不同而 `en.decoded_trace` 一致时，先查压缩环境。如果某项服务计数也不同，先核对配置和解压后的交接记录。差异都应保留。
- 退出码 0 表示所选核对全部一致，1 表示发现差异，2 表示无法进行这次核对。每次重跑请另选输出路径。

## 查看每一步的退出码

希望保留失败原因的线索时，在运行前加上 `--exit-codes`，将每项检查的退出码另存为附件。回执和附件都使用新文件名。例如，另解压一份后执行下面的命令。

~~~sh
python -B -m study.replication run --scope world --out runs/repeat.json --exit-codes runs/codes.json
python -B -m study.replication details runs/repeat.json runs/codes.json
~~~

`details` 不会重跑实验。它先按回执文件的原始字节核对 SHA-256，再检查附件中的名称、退出码与回执状态是否相符。结果列出核验程序 `verifier`、各项检查 `checks` 和中英文重建 `matches` 的退出码。进程没有运行或无法确定退出码时记为 `null`。启动失败和正常通过要分开看。回执有差异时返回 1，文件不匹配或格式有误返回 2。

在[记录表](replication-record.zh-CN.md)另记外层命令的退出码。回执与附件要成对保留，编辑回执的缩进或换行也会改变摘要。附件只用于排查，`compare` 仍比较两份回执。同为失败的两次运行可能有不同退出码，需分别查看附件。出具者和执行过程仍需独立核对。

## 找到第一处轨迹差异

如果需要解释两次 30 天实验的差异，请在运行前加上 `--trace-diff`。程序会在删除临时重建文件之前比较已发布的轨迹和本次重建的轨迹。把屏幕输出中的 `trace_diff_sha256` 另存到[记录表](replication-record.zh-CN.md)。将第二条命令中的 `SHA256` 替换为该值。

~~~sh
python -B -m study.replication run --scope world --out runs/check.json --exit-codes runs/exits.json --trace-diff runs/trace.json
python -B -m study.replication_diff runs/check.json runs/trace.json --sha256 SHA256
~~~

查看 `matches.zh` 和 `matches.en`。状态 `identical` 表示轨迹文件逐字节一致，`compression_only` 表示解压后相同。`different` 时，看 `first` 里的规则、天数与动作序号。程序依次查看 `agreement`、`reactive`、`immediate`、`no_repair`，在每条规则里按日检查，序号从 1 开始。例如 `{"kind":"action","rule":"reactive","day":4,"action":2}` 指第二条规则第 4 天的第 2 次动作。当天观察和结算只留有按日摘要，因此只能定位到天。动作与当天的观察摘要同时变化时，优先报告动作。这些位置供排查使用，无法直接确定原因。

`serialization` 表示解析后内容相同，但文字编码方式有别。`structure` 或 `unreadable` 表示无法按正常轨迹定位。`failed`、`skipped`、`unavailable` 各指重建失败、未执行或所需记录不全。

附件只保留摘要和位置，不含家庭消息、动作正文或本机路径。第二条命令检查附件摘要、回执绑定和位置格式。要独立验证位置，需重新生成对照。退出码 1 保留整份回执中的任何差异，包括压缩差异。文件或摘要不匹配时返回 2。

## 单独复核实验设计或一项模型结论

选择 `design` 可以核对模型输入、承诺判断计划、[第二位联系人](second-contact.zh-CN.md)、[一分钟对照](contact-boundary.zh-CN.md)和[费用与改期](contact-fees.zh-CN.md)的设计。程序从中文原题独立求解，复算简化规则的成绩，并检查离线试做页。

选择 `transfer` 可以核对[从历史提前预测复核结果](history-forecasts.zh-CN.md)、[改口的循环规律](amendment-design.zh-CN.md)、配对试验计划、观察范围和[取件实验](contingency.zh-CN.md)。

要核对[模型怎么影响当天交接](model-results.zh-CN.md)，可以选 `models`。要检查[第一周的误判对后续三周的影响](carryover.zh-CN.md)，可以选 `month`。每条命令单独生成回执。

~~~sh
python -B -m study.replication run --scope design --progress --out runs/design.json
python -B -m study.replication run --scope transfer --progress --out runs/transfer.json
python -B -m study.replication run --scope models --progress --out runs/models.json
python -B -m study.replication run --scope month --progress --out runs/month.json
python -B -m study.replication run --scope portability --progress --out runs/portability.json
python -B -m study.replication run --scope window --progress --out runs/window.json
python -B -m study.replication run --scope sensitivity --progress --out runs/sensitivity.json
~~~

各范围都会核对分发包里的所有文件，重建中英文家庭对照。`models` 用已封存的选择检查交接结果、配对比较和公开图表。`month` 还会用另一套程序从逐日记录重新计数，并核对月历。`portability` 比较两次封存的 CPU 运行，核对[分词回执和模型选择](cpu-results.zh-CN.md)，再按原来的情境逐项比较结果。`window` 重新生成 120 户的[四种复核结果](review-results.zh-CN.md)，独立核算交付和邀请，再核对离线页面。`sensitivity` [逐句替换回复判读](reply-effects.zh-CN.md)，核对每户的成败、邀请次数和两份行动记录。全程都不需要运行模型。请用同一提交、同一范围的回执比较两次结果。

## 要验收完整研究结果

~~~sh
python -B -m study.replication run --scope all --progress --out runs/full.json
~~~

`all` 会按当前版本列出的全部离线实验逐项重放，耗时比 `world` 长。无论选什么范围，只有上面两组 30 天实验会在回执里并列展示从头生成和已发布的结果。收到另一团队用同一提交生成的 `all` 回执后，将其另存为 `runs/other-team.json`，再运行下面的命令。

~~~sh
python -B -m study.replication compare runs/full.json runs/other-team.json
~~~

`first`、`second` 表示各自相对参考记录的差异，`between` 表示两次执行之间的差异。两份都在同一步失败，仍然算有差异。按[记录表](replication-record.zh-CN.md)另外登记团队独立性、软件环境、尝试次数和差异处理。公开署名请先征得同意。

**模型实测分三层。** 离线重放可检查已有选择与后果。有指定模型文件时，可用[分词核验](tokenization.md)检查输入。要取得新模型分数，请按[测量步骤](measurement.zh-CN.md)另开新目录重新推理。报告时说明完成了哪一层。

两次测量都封存后，按[实测对比说明](replicates.md)逐条比较相同提示和菜单。助手前一步选了不同工具，可能使后一步根本不再出现，程序会分别统计只在一边发生的调用。下列命令默认比较读委托和读回复两项。

~~~sh
python -B -m familycoordbench.analysis.replicates results runs/measurement --out runs/comparison.json
~~~

## 自己制作分发包

在本地 Git 仓库根目录运行以下命令。脚本只读取已提交的版本，默认取当前 `HEAD`，输出文件必须尚不存在。

~~~sh
python -B tools/reproduction.py --out dist/FamilyCoordBench-reproduction.zip
~~~

需要特定版本时，加上 `--commit` 和完整的 40 位提交号。请保存命令打印的提交号、版本、文件数和压缩包摘要。发送时可以把文件名加上提交号前 12 位。GitHub 自带的源码下载不含这份清单。模型权重、参与者资料、私下出题和本地运行目录不随包分发。
