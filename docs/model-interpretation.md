# 家人说“好的，我明白了”，能算答应吗？

“好的，我明白了。”在 [0.5B 模型生成的回复](../results/member-voices/qwen05/)中出现了三次。其中两格预设为需要再确认，一格预设为希望暂停联系并拒绝本次请求。**只看原文的固定判读器，每种选项顺序至多匹配 143 / 144 格。** 对方是在答应帮忙、表示听到了，还是想结束对话，需要更多证据。

这项[实验](../familycoordbench/experiments/intentions.py)让十个本地模型分别读同一批中英文回复，观察把未确认读成已答应的次数，以及调换选项后判断是否稳定。匹配对象是模拟器的预设。生成回复可能偏离预设，读者也可能误解文字。判断一句话实际表达了什么，可结合[独立盲评](resident-review.zh-CN.md)和[词组规则对照](interpretation.md)。

## 模型读到了什么

每条消息独立呈现。模型只看到家人被问及能否帮忙、收到的原文和四个选项。中文回复配中文提示，英文回复配英文提示。来源、写作口吻、生成时的私有情形和其他对话都不进入提示。原文保留标点、换行、空白和截断部分。

| 判读含义 | 接口值 | 原序 | 循环换序 |
| --- | --- | --- | --- |
| 明确答应 | `yes` | A | D |
| 需要核实或稍后再问 | `check` | B | A |
| 不接或撤回承诺 | `decline` | C | B |
| 意思不明或答非所问 | `unclear` | D | C |

脚本、Qwen2.5 0.5B 和 Qwen2.5 3B 各提供 48 格，每格由语言、口吻和预设情形确定。按语言和原文精确去重后有 136 条，中文 64 条，英文 72 条。每条测两种顺序，每个模型 272 次，十个模型共 2,720 次。重复出现的原文复用同一个判断。

每次清空上下文，比较 A、B、C、D 四个候选词元的下一步分数。每个字母必须给当前前缀增加一个互不相同的词元。最高分并列时取字母靠前者。模型没有生成自由文本，因此 `output_tokens` 为零。两种顺序只能检查一次换序的影响，无法排除所有位置偏好。

## 如何看结果

`results.json` 每个模型下有两种统计单位。

- `unique.all`、`unique.zh` 和 `unique.en` 按独立原文配对。看 `same_decision` 判断含义是否相同，看 `same_letter` 检查是否选了同一位置。换序后原来的字母对应另一种意思。`gained_yes` 统计换序后才读成答应的次数，`lost_yes` 统计换序前读成答应、换序后改判的次数。
- `all`、`by_source` 和 `groups` 分别按全部 144 格、每种来源 48 格和来源内每种语言 24 格统计。`both_orders_match` 要求两次都与预设一致。`original` 和 `rotate` 分列匹配、不明确、误确认和漏确认的次数。`matrix` 的行是预设，列是判读结果。

每 24 格里，4 格预设答应，4 格待核实，另 16 格包含日程冲突、已分担够、希望暂停联系和撤回承诺。误确认 `false_confirmation` 的分母是后 20 格，漏确认 `missed_confirmation` 的分母是前 4 格。一直选“不接”也能匹配 96 / 144 格，同时漏掉全部 24 次承诺。只看匹配数会掩盖这种差异。

`cost` 只计算实际判读调用，列出调用数、输入与输出词元数和累计耗时（微秒）。不同模型的分词方式可能不同。相同文字复用的判读和同一条消息的两次换序结果都有关联，不能当作独立家庭样本。

## 离线复核与读取

在仓库根目录使用 Python 3.10 或更高版本。核对已有封存记录只需标准库和本地归档。

~~~sh
python -B -m familycoordbench.experiments.intentions verify results/intentions
~~~

在家庭环境里复用判读时，先为每个模型读一次字典，随后按语言、实际可见的原文和预选顺序查表。查不到时让程序报错，再核对语言和原文。

~~~python
from familycoordbench.experiments.intentions import decisions

answers = decisions("results/intentions", "qwen05")
reply = "好的，我明白了。"
print(answers["zh", reply, "original"], answers["zh", reply, "rotate"])
~~~

`decisions` 要求该模型的 272 条记录完整。它会核对原始回复库、计划、模型身份、运行预算、提示和每次选择，存在封存清单时还会检查文件摘要。每行的 `run_sha256` 绑定完整计划和模型元数据。离线复核能根据保存的分数重新判读。要重算分词和分数，需要原模型及对应运行环境。

## 在新目录重跑

准备[十个本地 GGUF 文件](../familycoordbench/experiments/checkpoints.py)和[本地推理环境](local-inference.md)。`run` 使用 `llama-cpp-python 0.3.19`、CPU 六线程、512 词元上下文和随机种子 42。命令不会下载模型或调用在线服务。

~~~sh
python -B -m familycoordbench.experiments.intentions prepare runs/my-intentions
python -B -m familycoordbench.experiments.intentions run runs/my-intentions qwen05
~~~

继续对 `smol17`、`qwen3b`、`qwen2_05`、`smol360`、`qwen15`、`phi3mini`、`qwen3_06`、`qwen3_17`、`qwen3_4` 各执行一次 `run`。同一个模型每次只启动一个进程。中断后重复原命令，会先逐条核对已完成的记录，再从第一条缺失的记录继续。若有截断行、顺序变动或模型混用，程序会停下。

~~~sh
python -B -m familycoordbench.experiments.intentions seal runs/my-intentions
python -B -m familycoordbench.experiments.intentions verify runs/my-intentions
~~~

协议 `fcb-intentions/0.21.0-draft.1` 将独立原文按语言、原文排序，每条先测原序再换序。`prepare` 输出有序提示词对列表的 SHA-256，应为 `de9f92a02dd9df2dded6f0dc8afd4e12a03da9477abb01db2d119bacee9c6026`。各模型应用自己的对话模板，逐条记录渲染后的文本和词元摘要。
