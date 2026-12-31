# 12 份回表如何一起核对？

收齐[第二版盲评包](distribution.zh-CN.md)的 12 份首次回表后，组织者可以用一条命令核对分发包、还原答卷，并调用三套原始评分器。输出包括一份跨研究汇总和需要第三人处理的独立页面。工具在本机离线运行，不会发放问卷或联系读者。

## 初次汇总

在仓库根目录使用 Python 3.10 或以上版本。以下路径对应演练。把 `DIGEST` 换成打包时独立保存的分发摘要。将收到的 12 个 JSON 文件直接放在单独的 `demo-inbox` 目录中，避免混入其他材料。

~~~sh
python -B -m study.review_round score study-private/demo-forms study-private/demo-dispatch study-private/demo-inbox study-private/demo-first --digest DIGEST
~~~

四个路径依次是六组原表、完整分发目录、首次回表目录和新的输出目录。最后一个目录须与前三个目录分开。命令会核验原表、分发包、同意声明、题序和选项。缺少任意一份、出现重复代号、提交过期材料或改动题面都会阻止本次汇总。允许读者跳题，即使交齐了文件，也可能没有可比较的判断。

请将屏幕打印的 `round_digest` 与本次仓库版本另行保存。它是管理员清单的 SHA-256，供后续复核本次结果。工具先在输出目录的同级受限临时目录里完成处理，全部通过后再将结果移入新目录。原有目录不会被覆盖。

| 文件 | 使用方法 |
| --- | --- |
| `report.json` | 查看三项研究各自的分母、双评一致度、缺失和裁决进度。汇总中不含原始选择、姓名、题面、表格代号或设备信息 |
| `judges/<代号>/J.html` | 只有存在明确分歧且尚未收到裁决回表时才生成。每位裁决者只接收分配给自己的一份页面 |
| `admin/dispatch.json` | 依据代号核对需裁决组别、题数、保留期限与交回情况 |
| `admin/restored/` | 供原始评分器读取的匿名回表，按组保留 |
| `admin/initial/` 和 `admin/adjudicated/` | 原评分器生成的详细初评和已有裁决的结果。管理员目录中的材料留作复核 |
| `admin/manifest.json` | 记录分发摘要和各文件的内容摘要 |

## 收回部分或全部裁决

两位读者都明确答题且结论不同时才需要第三人判断。同一题的多个分歧会合并到一张卡片。只将 `judges` 目录下对应的单份 `J.html` 交给独立裁决者。读者看不到前两人的选择。不要把整组文件、管理员目录或原始答卷发给裁决者。

将自愿交回的裁决 JSON 直接放入单独的收件目录。保留原始 12 份首次回表，指定新的输出目录。只收到部分裁决也可以重算。

~~~sh
python -B -m study.review_round score study-private/demo-forms study-private/demo-dispatch study-private/demo-inbox study-private/demo-current --digest DIGEST --judges study-private/demo-judges
~~~

每次重算时请提供本轮截至当前收到的全部有效裁决。工具重新生成待裁决题目，按代号与原始双评绑定关系核对回表。错误批次、无对应分歧或重复提交都会阻止写入。第三人的选择与最初两人之一相同，才可解决这项分歧。多选题按整组选择比较。第三种意见、跳过或信息不足都可能留下未决项。已交回裁决的组不会再次生成分发页。尚未交回的页面继续保留。

## 只读复核

使用本次汇总时相同的原表、分发包和收件材料。将 `ROUND_DIGEST` 换成对应轮次的摘要。复核初次汇总时移除 `--judges` 并改用初次汇总目录。

~~~sh
python -B -m study.review_round verify study-private/demo-forms study-private/demo-dispatch study-private/demo-inbox study-private/demo-current --digest DIGEST --judges study-private/demo-judges --round-digest ROUND_DIGEST
~~~

复核会重新调用原始评分器，逐字节检查保存的结果和文件清单。现有输入和轮次目录保持只读。父目录需要有创建私有临时目录的权限。省略可选的 `--round-digest` 仍能检查当前材料与结果是否一致。另存并核对该摘要，还能发现回表和结果同时被替换的情况。

## 怎样解释三项研究

| 研究 | 分母和对照 |
| --- | --- |
| [交接时机](timing-review.zh-CN.md) | 10 个情境构成 5 对。每位读者在一对情境下都明确作答，才能比较其选择有没有变化。`within_reader` 最多有 10 次比较。原表没有程序给出的可接受动作标签 |
| [家人回复](resident-review.zh-CN.md) | 4 对读者合计评阅 64 条不同回复。合成时有 72 个生成位置。同一段话可能出现多次。按文字核对预设意图时，存在多种预设态度的文字单列。按生成位置比较时保留每次出现。两种匹配率各用自己的 `compared` 作分母 |
| [家庭情境](world-review.md) | 7 个情境、28 种候选做法和 32 条模拟路径。回执丢失时，同一个做法会在两种账目状态下运行。读者每种做法只判断一次。按所有、部分或零条路径达到 `complete` 和 `clean` 分别对照 |

`fields` 分开报告每问的原始双评。只有两人都明确作答才能计入 `compared`。多选空数组表示明确拒绝所有做法。`missing` 包括跳过和信息不足，其中一人跳过时优先计入跳过。多选的 Jaccard 相似度按可比题数加权。家人回复有四对不同读者，不合并计算机会校正的一致度。

`review_needed` 保留原评分器标记的待核查题目，可能涉及缺失、分歧、措辞、负担或与预设意图不符。`items_unresolved` 只统计仍有明确分歧的题目。`items_missing_any_field` 统计至少一问缺少明确判断的题目。多问情境可能同时落在这两个集合里，不能直接相加。`items_awaiting_adjudication` 只计算尚未收到裁决回表的争议题目。

`comparison.initial` 仅采用双评一致的结论，`current` 加入已解决的裁决。程序给出的预设意图、服务完成和操作记录用于对照。读者可以认为一项满足模拟条件的操作给家人带来了额外负担。三项研究分别解读，不合并成一个总分。

## 正式评阅

所有命令默认演练。正式批次需在每一步加 `--mode human`，使用仓库外的受限目录或已忽略的 `study-private/`。请按[研究说明](human-study.zh-CN.md)安排自愿参与的成年人，提前说明用途、保管人、接触范围、删除日期、补偿安排、交回和撤回渠道。裁决者同样适用。工具检查批次与声明，`verified_human_participation` 始终为 `false`。12 份文件本身无法证明 12 位独立读者实际参与。

对外分享前还需检查小样本披露风险。原始回表、核对明细、裁决记录和联络信息由组织者单独保管。发生撤回时，移除对应资料及关联裁决，停用受影响轮次的统计。到期删除原始材料和可关联副本。工具不会自动代办这些工作。
