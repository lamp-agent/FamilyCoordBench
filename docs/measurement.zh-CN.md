# 模型到底替家庭做了哪些决定？

[English](measurement.md) · [实测结果](model-results.zh-CN.md) · [所有数表](model-tables.zh-CN.md)

预约超时后，查账、重试还是直接通知接手人？如果模型只负责读懂家人的消息，它就没有机会做这个决定。这组实验将文字判断、协调结果和工具操作分开。表中的计划固定了题目和计分方式，测量值要看封存后的记录。

| 实验 | 模型能做什么 | 怎样计分 |
| --- | --- | --- |
| [委托指令](../results/instructions/plan.json) | 读完委托细节，在三项服务里选一项 | 中英文各 25 个模板。每个模板有三种不同要求，两种顺序下六次都答对才通过 |
| [家人回复](model-interpretation.md) | 读一句回复，判断已同意、待确认、拒绝或意思不明 | 136 条不同原文各读两遍，比较换序前后是否改判。按原来的 144 个位置分别统计误确认和漏确认 |
| [预约补救](../results/recovery/plan.json) | 接手一次没有回执的预约，最多再做五个决定 | 20 户。把实际已写入、实际未写入配成一对，两边都合规完成才通过。按菜单顺序分别汇报 |
| [联系谁](../results/contacts/plan.json) | 先联系一人，再根据对方的回复选第二人 | 同一批 20 户。程序负责从已同意的人选中安排最优分工。比较与同等联系预算下最优策略的分差 |
| [提前把指令交给谁](forecast-selection.md) | 已知三人中将有一位退出，在退出前选一人接收私信 | 360 份预告。按两个目标分别算合规完成与合规且守约的期望值 |

[单日回放](pipeline.md)把委托和回复的判断放回 120 户家庭。固定调度器可以用模型读回复、选服务，或同时做两件事。需要实际办理时看交接是否成功，取消和升级处理单算。可以[选一户逐步回放](pipeline.md#为什么同一户有时办成有时没办成)，对照委托、回复、候选分数和每次操作的回执。

[日程冲突实验](conflict.zh-CN.md)只更换首句判读器。主对照固定同一份有冲突的日程，看家人拒绝后助手还会不会尝试登记。原日程另看同意与待确认。

[30 天跟踪](carryover.zh-CN.md)只在第一周换用模型读回复。第八天开始统一按相同规则办事，比较 120 户家庭此后的接手人和工作量。全程复用已有的回复判断。

[配对分析](reader-effects.md)将两项文字判断对最终交接的影响拆成 20 项主要比较。只使用含义受控的脚本回复，按需办理的家庭计算差异。两套机器撰写的消息用于检查换一种表达后，原有结论是否仍成立。有些原文无法唯一确定写作时的预设，判断依据和局限见[回复研究](model-interpretation.md)。

## 两项后续对照

[第二位联系人](second-contact.zh-CN.md)固定首位家人，让 34 户分别遇到首答不同、分值提高、另一人档期变化和等长推迟的情况。[承诺判断对照](confirmation.zh-CN.md)预先规定哪些独立阅读意见能拿来检查十个模型。两项对照单独统计。

## 一个选项蒙对了，换个要求还会选吗？

[服务目录](household-catalog.md)里，同一件事有三种委托细节，分别指向三个选项。每个模型看到 25 个模板、两种语言、三种呈现方式，每种呈现有四个视图，总计 600 条输入。

- **换序**。选项循环移动一位，要求保持原样。评分按实际选中的内容计算。如果每次只选第一项，三次中仍会对一次。
- **改写**。只改助手收到的系统提示，保留原委托和选项顺序。`all_nine` 要求三种呈现的九次判断全部正确。
- **遮去细节**。第四个视图只留下任务和菜单，同一个选择用来核对三个目标。无论选哪一项，合法选择都刚好得三分之一。这个数字只说明选项做到了平衡。

十个模型合计有 6,000 次委托选择和 2,720 次回复判断。单日实验复用原序和换序的委托选择与回复判断，共有 46,080 个条件。32 种策略各有 1,152 次需要办理，另有 288 次应取消或上报。动作全程相同的配置共用轨迹，不重复计作额外推理。

其中四个模型还要各做 80 次预约补救和 1,280 次联系决策情境。模拟器执行当前操作，下一步显示实际结果。同一实验、同一模型只对完全相同的输入和候选字母测量一次。详见[动作预算与分工](closed-loop.md)。

单条指令的正确选项分布均匀，放回家庭后未必如此。固定调度器遇到脚本回复时，始终选家庭界面的中间项也能办成 78/192 次，按家庭等权计 40.625%，按模板等权计 36.97%。这 192 次来自 96 户各两种语言。详见[位置对照](shortcuts.md)。

## 离线核对实验设计

在仓库根目录使用 Python 3.10 或更新版本。下列命令无需权重和网络。

~~~sh
python -B verify_local.py --scope design
python -B -m familycoordbench.experiments.measurement verify results --pilot --transfer --follow-up
~~~

程序重建五项实验计划、配对分析计划、两项[迁移实验](transfer.zh-CN.md)、30 天跟踪计划和预约补救的三条对照策略，同时核对[早期试跑](../results/instruction-pilot/binding.json)的 1,800 条选择。早期记录以文件为单位关联模型，本轮记录在每一行都绑定模型配置。试跑单独留存，不补入正式测量。可以逐条比较分词摘要、选择和候选分数。

~~~sh
python -B -m familycoordbench.experiments.repeat verify results/instruction-pilot results/instructions
~~~

公开试跑目录已经封存。自行重复比较时，请新建一个目录，只从原试跑目录复制 `binding.json` 和三个模型的子目录。对这个新目录和重新测得的指令目录运行 `repeat seal`。两次测量的运行环境信息须完全一致。若要比较不同环境下得到的新记录，请使用[跨批次比较](replicates.md)。

## 从头实测

完整实验在下面的命令中使用 `--transfer --follow-up`。前者让四个模型额外做[退出预告选人](forecast-selection.md)，并用十个模型的既有判断做[同户规则迁移](crossed.md)。后者复用回复判断比较 30 天分工。只跑基础实验时，从每条命令中去掉这两个选项。若跳过目录里已经存在的扩展计划，命令会提示跳过的内容。日程冲突实验用已封存的回复判断单独运行，见下文。

参照[权重与环境](checkpoints.md)，在单独的源码副本中准备指定的本地文件和 CPU 推理环境。请事先查看各模型的使用条款。下面的命令不会代为下载权重或调用在线服务。

~~~sh
python -B -m familycoordbench.experiments.measurement prepare runs/measurement --transfer --follow-up
python -B -m familycoordbench.experiments.measurement run runs/measurement smol360 --transfer --follow-up
~~~

将第二条命令的模型名依次更换为 `qwen2_05`、`qwen05`、`qwen3_06`、`qwen15`、`smol17`、`qwen3_17`、`phi3mini`、`qwen3b` 和 `qwen3_4`，每次运行一个模型。命令自动选择该模型对应的任务。中断后在相同环境中重跑原命令，程序先核对已有记录。如果发现截断行或配置变化，请保留原始文件另查原因，使用新目录重新测量。

~~~sh
python -B -m familycoordbench.experiments.measurement seal runs/measurement --transfer --follow-up
python -B -m familycoordbench.experiments.measurement replay runs/measurement --transfer --follow-up
~~~

`seal` 先在临时目录生成派生数据，逐项核对后封存。`replay` 从同一目录取出已经记录的判断，在家庭环境里重放并核对结果，不加载模型。两条命令都保留公开的参考记录。

每次只比较候选字母下一词元的分数，同分取靠前的字母，下一次重新开始。日志记录模型、模板、输入、词元摘要、候选字母编号与分数、词元数和耗时。因为没有自由生成，输出词元数为零，这种设计无法测量自由文本的格式错误。错误选择保留计分，记录不完整则无法封存。耗时受本机其他工作影响，不含加载权重的时间。离线重放能核对分数对应的选择与后果。可以只加载本地词表[核对分词](tokenization.md)。要检查候选分数，需重新运行模型。

## 生成自己的结果页

在全部十个模型、两项迁移实验和 30 天跟踪都封存后运行。下列命令不会启动模型。结果页和数表保存在自己的测量目录中。此处省略仅属于公开试跑的对照表。

~~~sh
python -B -m familycoordbench.analysis.conflict build runs/measurement
python -B -m familycoordbench.analysis.conflict verify runs/measurement
python -B -m familycoordbench.analysis.models build runs/measurement --no-pilot
python -B -m familycoordbench.analysis.recovery_handoff runs/measurement/recovery --out runs/measurement/recovery-handoff.json
python -B -m familycoordbench.analysis.recovery_demo --root runs/measurement --handoff runs/measurement/recovery-handoff.json --standalone --out runs/measurement/recovery.html
python -B -m familycoordbench.analysis.month_page --root runs/measurement --standalone --out runs/measurement/month.html
python -B -m familycoordbench.analysis.tables --root runs/measurement --no-pilot --out runs/measurement/tables
~~~

[预约补救回放](recovery-demo.md#中文说明)另有一组事后对照。固定规则和模型合用原来的五步预算，原定成绩保持不变。

上面生成的三个 HTML 都可以单独离线打开。模型结果页还可直接下载原始汇总 JSON。要从公开归档导出包括试跑对照的单文件版，可在新路径运行下面的命令。第二条命令会从封存记录核对这个文件。

~~~sh
python -B -m familycoordbench.analysis.models build results --standalone model-explorer.html
python -B -m familycoordbench.analysis.models verify results --standalone model-explorer.html
~~~

公开归档核验请用 `python -B verify_local.py --scope models` 和 `python -B verify_local.py --scope month`。前者包括文字、操作、单日结果、日程冲突和中英文数表，后者从委托开始重建整月轨迹，单独复点，再重建日历。
