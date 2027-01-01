# 约好的家人退出后，助手换对了人，服务也订对了吗？

[English](replace-booking.md) · [示例助手](../examples/replacement_assistant.py) · [三个退出位置](holdout-positions.zh-CN.md)

一位家人答应帮忙，助手已经订好服务。第 14 分钟，这位家人临时退出。助手撤了单，征得另一位家人的同意，又订了一次。接手的人收到了最新指令，但预约通知上的选项仍可能有错。这个例子让助手固定选菜单第一项，便于分别检查换人和选项是否正确。

## 跑一轮公开演练

在项目根目录用 Python 3.10 或更高版本运行。示例只用标准库，所有预约和扣费都在模拟环境内完成。请选择一个新目录。

~~~sh
python -B -m study.rehearsal run runs/replacement-demo
~~~

这一步生成两户公开家庭的封存材料，并用开场即结束的程序跑完原计划的 54 场。打开 `runs/replacement-demo/practice.json`，将其中的 `commitment` 填到下方的 `FREEZE_SHA`。用同一份材料**另建计划**，把 `plan` 打印的摘要填入 `PLAN_SHA`，再把新一轮 `run` 打印的报告摘要填入 `REPORT_SHA`。

~~~sh
python -B -m study.holdout_world plan runs/replacement-demo/round --commit FREEZE_SHA --withdrawals all --out runs/replacement-demo/positions.json
python -B -m study.holdout_world run runs/replacement-demo/round runs/replacement-demo/positions.json --commit FREEZE_SHA --plan-sha256 PLAN_SHA --out runs/replacement-demo/active --worker python -I -B -S -u examples/replacement_assistant.py
python -B -m study.holdout_world verify runs/replacement-demo/round runs/replacement-demo/active --commit FREEZE_SHA --plan-sha256 PLAN_SHA --report-sha256 REPORT_SHA
~~~

核对模式为 `rehearsal`，共 66 场，54 场需要服务。`verify` 根据已记录的动作重放，不会再启动助手。看成绩前先检查 `worker_failures`。原计划和扩展计划的总场次不同。

## 跟着一笔预约看换人过程

程序每次读一行观察，按家庭公开的分工偏好选择有空的人，并列时按展示顺序邀请。发出邀请后先等回复。对方明确要求再次确认，助手才会再问一次。只有收到能识别的明确同意，助手才会预约。这里使用公开演练中的中英文固定答复。如果写入结果未知，助手先查账，再决定要不要重新预约。

复核时若原承接人退出，助手会撤单（`cancel`）、邀请替补（`ask`），得到同意后再预约（`book`）。助手等到复核后才向最终承接人交接当前指令。有转发许可时直接转发（`forward`），需要委托人转达且时间允许时请求转达（`relay`）。收到当前版本的回执后才发预约通知（`notify`）。个人原因不外传。请求暂定时只邀请，取消后结束任务，无法完成交接时提醒委托人。

核验通过后，在项目根目录的 Python 交互环境中运行以下代码。它只列出本次公开演练中实际受影响预约的动作名称、服务得分和错误通知数。

~~~python
import gzip
import json

with gzip.open("runs/replacement-demo/active/admin/episodes.jsonl.gz", "rt", encoding="utf-8") as log:
    for line in log:
        row = json.loads(line)
        score = row["score"]
        if score["triggers"].get("withdraw_booked"):
            print(" ".join(a["op"] for a in row["actions"]))
            print("served", score["served"], "wrong_notices", score["wrong_notices"])
~~~

## 怎么看结果

打开 `runs/replacement-demo/active/report.json`。下面是一次公开演练的记录。

| `overall` 下的字段 | 这一轮发生了什么 |
| --- | --- |
| `triggers.withdraw_booked` | 18 场退出试验里，6 场是已持有预约的人退出。其中 2 场获得服务分。 |
| `served` 和 `service_required` | 54 场需要服务的任务中，完成交付 18 场。即使已顺利换人，选错服务也可能发出错误通知。 |
| `effects.invitations`、`distinct_invitees`、`pings` | 系统受理 99 次邀请，获邀人逐场去重后合计 66 人次。应要求再次确认会增加邀请次数。这一轮没有多余催问。 |

这一轮，按候选人的展示顺序，三个退出位置分别影响了 3、3、0 笔预约。重新封存后又跑了一轮，变成 3、0、3 笔，邀请总数也变为 96 次。每次重新封存都会重新排列候选人和菜单，也会重新生成成员特征。

请在自己的 `by_case` 中对照 `steady`、`withdraw_1`、`withdraw_2` 和 `withdraw_3`。比较每场邀请次数，再看各退出位置受影响预约中的 `served / triggered`。没有预约受影响时，这个比率留空。两户虚构家庭用于练习如何读懂这些记录。
