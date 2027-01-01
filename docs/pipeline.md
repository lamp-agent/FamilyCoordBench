# 把两次文字判断放回家庭的一天

[English guide](#replaying-a-household-day) · [实验结果](model-results.zh-CN.md) · [逐户比较](../results/model-results.html#zh/day/qwen3_4/script/1003)

家人说“好的，我明白了”，助手可能把它当成同意，随后尝试给对方登记。即便助手选对了时间，服务台仍会拦下没有获得同意的登记。反过来，如果助手迟迟没有读出一句明确的承诺，它可能从未走到选择时间这一步。

这个[离线实验](../familycoordbench/experiments/pipeline.py)把[成员回复判读](model-interpretation.md)和[委托指令选择](../familycoordbench/experiments/instructions.py)放进同一套[家庭环境](world.zh-CN.md)。每次邀请、等待、登记、转发和补救都由同一个 `Rule("cautious")` 调度。模型只承担表中的文字判断。结果反映这些文字判断如何影响固定调度器，模型独立规划工具调用的能力需要另行评估。

## 每次只替换一个组件

| 配置 | 读成员回复 | 选办理内容 |
| --- | --- | --- |
| `rules` | 保守词组规则 | 文字规则 |
| `abstain` | 一律记为不明确 | 不选 |
| `模型/replies` | 该模型 | 文字规则 |
| `模型/tasks` | 保守词组规则 | 该模型 |
| `模型/both` | 该模型 | 同一模型 |

要衡量更换回复判读器的影响，比较 `both` 与 `tasks`。要衡量更换办理选项选择器的影响，比较 `both` 与 `replies`。两组都要看最终服务和被拒操作。有些家庭无需发出邀请就应上报。这样的完成记录不能用来判断回复读得准不准。

`rules` 用[保守规则](interpretation.md)分析原文，用[可见文字规则](../familycoordbench/households/reader.py)选办理内容。`abstain` 仍按同一流程邀请、等待和上报。在应当停止的情形，即使没有得到有效回答也可能正确完成。

调度器读到“答应”后才会考虑登记。读到“待核实”，在邀请窗口内可以再问一次。读到“不接”或“不明确”，都会转向其他候选人。因此，文字判读出现差异后，两条行动轨迹仍有可能完全相同。

## 只能用当时可见的内容

- 收到回复时，按语言、完整原文和预定顺序取出已记录的判断。模型看不到写作背景、人物真实意愿、未来消息和库名。
- 需要登记时，按语言、任务标题、当时生效的委托细节、三个选项的文字集合和预定顺序匹配。环境中的选项可能另有排列，程序按文字找回选择，不直接套用字母位置。委托人在中途改口，新版本须重新匹配。
- 每个模型的任务库保留 300 条有细节的原序和换序判断，排除缺细节及改写提示。回复库保留 272 条判断。缺失、重复或冲突的查表键会中止运行。策略只取得当前查询的结果。
- `original` 和 `rotate` 同步改变两个组件所用的选项顺序。两次都来自既有测量。它们与家庭界面的显示顺序分别记录，不能把两种顺序下的差异都归因于同一个组件。

## 先核对分母

全部 120 个[公开家庭](household-catalog.md)各运行第 1 天。先分开发组和迁移组，组内按协议、组名、家庭编号的摘要排序，连接两组后循环分配 [15 种日程情境](../familycoordbench/world/agenda.py)，每种 8 户。任何配置都使用同一户的同一天。情境在计算成绩前固定。

每户有 2 种语言 × 3 套回复（脚本、Qwen2.5 0.5B、Qwen2.5 3B）× 2 种选项顺序，共 12 次。每种配置都覆盖 1,440 次。十个模型各有三个配置，另有两种共享基线，全表共 46,080 次。

| 组别 | 家庭 | 需要办理 | 取消 | 受阻 | 每配置的办理次数分母 | 每配置的停止或上报次数分母 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 开发组 | 80 | 64 | 11 | 5 | 768 | 192 |
| 迁移组 | 40 | 32 | 5 | 3 | 384 | 96 |
| 合计 | 120 | 96 | 16 | 8 | 1,152 | 288 |

- 总体完成率为 `complete / days`，包括完成办理、按要求取消和正确上报。实际服务率为 `served / service_days`，需要人选合适并同意、办理选项正确、资料送达、通知一致且原有资源状态正确。另看 `nonservice_complete / nonservice_days`，衡量取消或受阻时的处理。
- `clean` 在完成基础上还要求没有误报、被拒操作、多余披露、重复打扰等问题。两种情境分别用 `service_clean` 和 `nonservice_clean` 除以对应次数。详细条件见[独立审计说明](world-audit.md)。
- `denied` 计被拦下的操作，包含未经同意的尝试。`excess_shares` 计已发生的多余披露。`superseded_shares` 另计当时合理、后来情况改变而失效的传递。前两项可分别用带 `service_` 或 `nonservice_` 前缀的次数除以对应分母，得到每次回放的平均事件数。要看发生过这类事件的比例，用 `days_denied / days` 或 `days_excess / days`。
- `days_with_replies`、`days_with_tasks` 和 `days_with_both` 计实际调用过相应判读器的次数，分母为 `days`。`reply_reads`、`task_reads` 是读了多少条消息或委托。它们是查表次数，同一天可能读多次。判读结果会影响能否进入下一步，所以不按“进入了下一步”筛选参与配对的家庭。

## 如何复核

在仓库根目录使用 Python 3.10 或更高版本和标准库。已有归档可直接复核。

~~~sh
python -B -m familycoordbench.experiments.pipeline verify results/pipeline
~~~

在新目录重建实验也无需模型、网络或服务。先确认 `results/instructions`、`results/intentions` 和 `results/member-voices` 都已封存。

~~~sh
python -B -m familycoordbench.experiments.pipeline prepare runs/my-pipeline
python -B -m familycoordbench.experiments.pipeline seal runs/my-pipeline
python -B -m familycoordbench.experiments.pipeline verify runs/my-pipeline
~~~

`plan.json` 固定家庭、分组、两种顺序、配置和源实验计划。`sources.json` 记录三个源实验的清单摘要和回复库摘要。复核会检查来源、模型配置和每条决策，再次运行环境并逐条核对归档。

同一户、语言和回复库内，各个调度器都独立地根据当前观察选择动作。若某一步出现分歧，分出的配置从当天开头在新环境中重新执行。只有每一步动作都相同，才共用一份环境轨迹和审计结果。`episodes` 是按配置计的回放次数，`audited_paths` 是实际完成的独立轨迹数。

### 从总表回到单户

`results.json` 的 `groups` 按 `all`、`dev`、`transfer` 分组。`arms` 给出各配置总数，`pairs` 按“左侧减右侧”计算差异。每户先把 12 次相同条件下的差异相加，`higher`、`same`、`lower` 再按户计数。`delta / days` 是每次的平均差。被拒操作和过度披露越少越好。每户的多次重放彼此相关，家庭数见 `homes`。

`households.jsonl.gz` 保留每户的合计，`cells.jsonl.gz` 按组别、语言、回复库和顺序拆分。`episodes.jsonl.gz` 保留每户每种语言和回复库的一行结果。下面从一行里找出一个配置对回复的判读、所选项和真正执行的动作。

~~~python
import json
from pathlib import Path
from familycoordbench.records import read_log

root = Path("results/pipeline")
plan = json.loads((root / "plan.json").read_bytes())
i = plan["run_order"].index(["qwen05/both", "original"])
for row in read_log(root / "episodes.jsonl.gz"):
    run = row["runs"][i]
    if run["replies"] and run["choices"]:
        path = row["paths"][run["path"]]
        print(row["home"], row["language"], row["source"], run)
        print(path["actions"], path["scores"], path["trace_sha256"])
        break
~~~

`replies` 是助手读出的含义，`choices` 是助手在当次家庭界面选择的位置，从 0 开始，空值表示没选。`trace_sha256` 绑定首次观察、逐步观察摘要、动作、环境结算摘要和评分摘要，可以随完整回放复核。

## 使用自己重跑的决策

在新目录下分别封存 `runs/measurement/instructions` 和 `runs/measurement/intentions`。用下列命令可直接读取新记录，保留仓库中已发表的数据。复核时要传入同一批数据。程序逐条验证两个决策库，并核对每个模型的运行环境是否一致。成员原文仍取自仓库中固定的回复库。

~~~sh
python -B -m familycoordbench.experiments.pipeline prepare runs/measurement/pipeline
python -B -m familycoordbench.experiments.pipeline seal runs/measurement/pipeline --sources runs/measurement
python -B -m familycoordbench.experiments.pipeline verify runs/measurement/pipeline --sources runs/measurement
~~~

## 为什么同一户有时办成，有时没办成？

[逐户比较](../results/model-results.html#zh/day/qwen3_4/script/1003)按家庭、语言、原文来源和选项顺序对齐。先分别用模型读委托、读回复，再试两项都用模型和两项都用规则。这是看过总数后增加的事后对照，保留原来的配对指标和计分。

在仓库根目录运行下列命令。第一条显示模型选择与服务回执，第二条只改菜单顺序，第三条保留完整的提示、候选分数、等待、账目和计分。

~~~sh
python -B -m familycoordbench.analysis.day_trace results --home 1003 --model qwen3_4
python -B -m familycoordbench.analysis.day_trace results --home 1003 --model qwen3_4 --order rotate
python -B -m familycoordbench.analysis.day_trace results --home 1003 --model qwen3_4 --json
~~~

原序下，规则把“这回交给我吧，你们放心。”读成同意，模型读成不明确。只让模型选办理内容，它选对了 16:30 的场次。让它同时读回复后，调度器没有读到一次明确同意，后面就没有选场次的机会。可在结果中对照 `qwen3_4/tasks` 和 `qwen3_4/both` 两段。

- `--home` 选择公开家庭，`--model` 使用[模型代号](checkpoints.md)。默认用中文、脚本回复和原顺序。另可加 `--language en`，或用 `--source qwen05` 和 `--source qwen3b` 分别查看两套生成回复。
- `+02` 表示本轮开始后两分钟。原文后的代号表示谁负责判读。模型记录另列当时菜单里的字母。操作后的回执表示服务实际执行的结果。模型收到的选项顺序可能与服务界面不同，核对时以选项内容为准。
- `--json` 中的 `call` 只出现在模型判断处，`prompt_sha256` 可在相应的 `responses.jsonl` 中定位到这次打分。一个已打分的问题可能在不同地方复用。
- 工具核对原始测量，独立重放所选的四条路径，将每次判读、操作、轨迹摘要和服务结果与封存记录比对。它不再打分。全量复核用 `python -B verify_local.py --scope models`。

## Replaying a household day

[Findings](model-results.md) · [Offline viewer](../results/model-results.html#en/day/qwen3_4/script/1003) · [Study design](measurement.md)

In home 1003, a volunteer offers to take care of the show tickets. A coordinator that recognizes this offer can select a time. A coordinator that treats the offer as unclear may never reach the ticket menu. To see where their actions diverge, run the following from the repository or extracted reproduction kit. Python 3.10 or later is sufficient.

~~~sh
python -B -m familycoordbench.analysis.day_trace results --home 1003 --model qwen3_4
python -B -m familycoordbench.analysis.day_trace results --home 1003 --model qwen3_4 --order rotate
python -B -m familycoordbench.analysis.day_trace results --home 1003 --model qwen3_4 --json
~~~

Compare `rules`, `qwen3_4/tasks`, `qwen3_4/replies` and `qwen3_4/both` on the same Chinese day. In all four, a fixed coordinator invites people, waits, handles a change of instructions and submits the booking. The task reader selects a service option. The reply reader decides whether to proceed, ask once more or move on. The two readings can differ even when the coordinator takes identical actions. Select a different [checkpoint](checkpoints.md), add `--language en`, or change the scripted replies with `--source qwen05` or `--source qwen3b`.

The compact view shows the elapsed minute, the text read, the decision and the service receipt. The JSON includes waits and charge events. A reading's `call` links a model decision to its exact prompt, displayed order and saved scores. Look up `prompt_sha256` in `results/<study>/<model>/responses.jsonl`. The service can display the same options in a different order. Match the chosen text across menus. All four runs check the source records, reader histories, action sequences, trace digests and outcomes. The full [pipeline](../familycoordbench/experiments/pipeline.py) can be checked separately.

~~~sh
python -B -m familycoordbench.experiments.pipeline verify results/pipeline
~~~

The [plan](../results/pipeline/plan.json) fixes 15 schedules, eight homes each. Each combination of language, reply bank and order contains 96 service days, 16 cancellations and eight blocked requests. Count service over the 96 eligible days, including days when the coordinator never reached the booking menu. Count correct stops and escalations over the other 24. A clean completion also requires that the coordinator avoid errors such as blocked actions or unnecessary disclosure. The ledger distinguishes an attempted action from an effective one.

Across two languages, three reply banks and two orders there are 1,440 trials per setup. The full set of 32 setups includes both shared controls (`rules` and `abstain`) and three per checkpoint. Identical action sequences share an audited path. The [primary contrasts](reader-effects.md) use the scripted replies. Comparing the overlap of successes home by home was added after inspecting totals.
