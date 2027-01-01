# 新题封存前，先请两个人独立试答

[English](holdout-review.md) · [出题与封存规则](holdout.zh-CN.md) · [家庭的一天](holdout-world.zh-CN.md)

一条委托给出三个选项。只看题面时，三项都应该说得通。读到家人私下交代的条件后，应该只剩一个合理答案。这个工具让两位读者分别标出自己认为说得通的所有选项，帮助出题人查出题面暗示、指令歧义和答案标错。

这一步只用于复核**新出的留出题**。[家庭情境、时机和成员回复的盲评](review-plan.zh-CN.md)有自己的问卷和回收流程。两组材料与记录分开保存。

## 先用两户公开样题演练

在仓库或复现包的根目录执行。只需 Python 3.10 或更高版本。输出位置须保持空闲。

~~~sh
python -B -m study.holdout rehearsal --out runs/reading/source.json
python -B -m study.holdout_review start runs/reading/source.json runs/reading/round
~~~

把打印的评阅摘要另存。它与源题和本轮随机顺序对应。后续命令中的 `REVIEW_DIGEST` 要替换为这串摘要。

| 阶段 | 每人收到的内容 | 组织者的操作 |
| --- | --- | --- |
| `send/brief/` | 每户的题面和三个选项 | 第一位只收 A 开头的 HTML，第二位只收 B 开头的 HTML |
| `send/detail-1/` | 每户增加一条具体要求 | 收齐上一阶段两个人的文件后生成 |
| `send/detail-2/` | 每户的另一条要求 | 同一人沿用原字母 |
| `send/detail-3/` | 每户剩下的一条要求 | 完成本阶段后再运行一次推进命令，生成报告 |

两人在断网浏览器里分别作答。每张卡只看当前信息，可以多选，也可以勾选“均不符合”。全部作答后点击“下载回表”，关闭页面前保存。每人每轮交回一个 JSON。保留原始文件名，把两份都放到 `runs/reading/round/inbox/`。保留早先的回表。每轮收齐后执行一次以下命令。

~~~sh
python -B -m study.holdout_review advance runs/reading/source.json runs/reading/round --review REVIEW_DIGEST
~~~

四轮一共收八个文件。核验时用原来的摘要。

~~~sh
python -B -m study.holdout_review verify runs/reading/source.json runs/reading/round --review REVIEW_DIGEST
~~~

公开演练时，可以让两份题面表分别选择“均不符合”和全部三项，核对报告有没有标出分歧。所有样题都标有 `rehearsal`。两位正式试答人都交完最后一份文件前，请勿提供答案或安排两人讨论。两人的顺序分别打乱，读者仍可能记得先前看到的题目。

## 组织者怎么看结果

`admin/report.json` 只给组织者。题组和变体按源题从 1 编号，题面对应的变体为空。A、B 和预期答案按源题的选项从 0 编号，和读者看到的顺序可能不同。针对个人的标记以 `A_` 或 `B_` 开头。

- `disagreement` 表示两人认为可行的选项集合不同。
- `brief_restricted` 表示看题面已能排除部分选项。`none` 表示读者认为没有一个选项成立。
- `multiple` 表示补充指令后仍有多解。`key_excluded` 表示所选集合里不含预设答案。
- 退出码 0 表示当前步骤正常，最终报告没有待查条目时也返回 0。退出码 1 表示完成了报告但仍有需查看的条目。退出码 2 表示材料缺失、发生变化或无法继续。

## 换成独立团队的新题

~~~sh
python -B -m study.holdout template --out study-private/source.json
~~~

由独立出题人按[字段和查重规则](holdout.zh-CN.md#编写与查重)填入全新的虚构家庭、任务和推理条件。每户三条指令的预设答案各不相同。不要使用真实家庭记录。事先落实参与方式、知情同意、回收、保存和删除安排。

~~~sh
python -B -m study.holdout audit study-private/source.json --out study-private/overlap.json
python -B -m study.holdout_review start study-private/source.json study-private/reading-01
~~~

先检查重叠报告，还要人工核对近义改写、翻译和旧轮次的相似机制。推进和核验时将上述演练路径换成新的私有路径。仅发当前读者本轮的 HTML。不要发整个目录、答案、管理员文件或他人答卷。

逐条核对分歧并私下记录处置依据。源题或答案有任何改动，都要重新查重，用新目录和新摘要重新试答。最后核验一次，再按[封存步骤](holdout.zh-CN.md#试答和封存)操作。评阅报告的 `source_sha256` 应与封存目录中 `admin/overlap.json` 的 `private_sha256` 相同。

## 复核后封存

八份试答回表齐全、最终报告没有待查项时，可以选择下面的命令。它会重建两位读者的四轮材料，再生成[原格式的试卷和封存摘要](holdout.zh-CN.md#试答和封存)。`REVIEW_DIGEST` 是开始试答时保存的摘要。分别记录第一条命令输出的封存摘要和复核凭据摘要，再把它们填入第二条命令的 `COMMITMENT` 与 `RECEIPT_SHA`。

~~~sh
python -B -m study.reviewed_holdout freeze study-private/source.json study-private/reading-01 --review REVIEW_DIGEST --expect-mode private --out study-private/round
python -B -m study.reviewed_holdout verify study-private/source.json study-private/reading-01 study-private/round --review REVIEW_DIGEST --expect-mode private --commit COMMITMENT --receipt-sha256 RECEIPT_SHA
~~~

如果加做了[往轮查重](holdout.zh-CN.md#与保管中的往轮题目查重)，在**两条命令**末尾加上同一组 `--prior 目录 PIN`。未提供往轮时，凭据记录查过 0 轮。出现跨轮重叠或待查项时退出码为 1，输入不符、回表缺失或核验失败时为 2。演练时两条命令均换成演练目录和 `--expect-mode rehearsal`。如先前故意制造过分歧，需另起一轮无待查项的演练才能走到封存。

`admin/reviewed.json` 和按需生成的 `admin/history.json` 仅由管理员保管。它们把协议、版本、试答记录、最终报告和往轮查重关联到同一份封存摘要。后续判分仍用原封存摘要。核验要读原始材料和相同的往轮，需在约定的保管期内完成。

组织者另行记录出题和评阅的独立性、材料接触范围、日期与采用的协议。回表本身无法说明两人是否独立，也无法证明后来参加评测的系统从未接触过这些题。
