# 12 份离线盲评包怎样发放和回收？

一轮有六对原表，每对交给两位不同的读者。每人只收到一个以匿名代号命名的 ZIP。请预先安排 12 位独立读者，另留未接触对应题目的裁决者。发放包只包含首次双评。

| 管理员原表目录 | 每人题量 | 原始评阅工具 |
| --- | ---: | --- |
| `timing-01` | 10 | [交接时机](timing-review.zh-CN.md) |
| `members-01` 至 `members-04` | 每份 16 | [家人回复](resident-review.zh-CN.md) |
| `world-01` | 7 | [家庭场景与可接受做法](world-review.md) |

共 12 份问卷，162 次题目展示。每位交接时机读者做 10 项判断，每位回复读者做 48 项，每位家庭情境读者做 21 项。全部填写合计 446 项判断。一次多选算一项。同一位读者的多道选择、相似场景和同一题的双评相互关联。

## 使用第二版分发包

管理员清单的协议为 `fcb-review-distribution/2`，回表的 `form.format` 为 `2`。已有原表经过核对后可以重新打包。请使用新的分发目录，另存新的摘要。旧分发包和旧回表无法通过本版校验。收集时请记录分发版本，避免将不同措辞的轮次混在一起。

- 交接时机题的两种情境有相同的选项。每题现在有一个与本表及题序绑定的匿名题码，回表逐题保存 `code` 和 `actions`。即使选项完全一样，整行调换也会触发校验。题码只能发现错位，无法证明读者身份或排除有人刻意改写选择。
- 家人回复题先让读者判断“已经答应”“还没决定”或“这次不接”。确认后才呈现可采取的做法。三种态度仍分别对应 `confirm`、`ask`、`stop`。可继续选择信息不足或跳过。
- 评阅页面支持缺少 `Object.hasOwn` 和 `replaceChildren` 的浏览器。读者可以先用[设备自检页](device-check.zh-CN.md)确认能否离线操作和下载文件。演练包与正式包题目相同，只供不参加评阅的工作人员核对流程。

## 先演练

在仓库根目录使用 Python 3.10 或以上版本。命令读取仓库内的公开评阅材料，在新目录中写入结果。准备一套新原表并同时生成分发包，可运行以下命令。

~~~sh
python -B -m study.distribution prepare study-private/demo-forms --out study-private/demo-dispatch
~~~

如果已有上表所列的六个子目录，每个都保留了原始的 `admin.json`、`A.html` 和 `B.html`，直接用 `pack`。以下命令演示从现有演练原表生成另一套分发目录。

~~~sh
python -B -m study.distribution pack study-private/demo-forms study-private/demo-second
~~~

将打包命令打印的 `digest` 和仓库版本另存于管理员记录。把下文的 `DIGEST` 换成该值。发放前使用原表重新校验。

~~~sh
python -B -m study.distribution verify study-private/demo-forms study-private/demo-dispatch --digest DIGEST
~~~

校验会重建原表和每份 ZIP，逐字节核对内容，并检查管理员清单、摘要和说明。缺失文件、额外文件、改动过的页面或不匹配的批次都会被拒绝。摘要校验可确认材料一致性，参与者的身份、独立性和知情同意仍需组织者核实。

## 发给谁，发哪个文件？

- `envelopes/<代号>.zip` 是单人文件。一次只发其中一份。包里仅有 `review.html` 与中文 `README.txt`。解压后可断网作答。页面保留原情境、授权条件、选项顺序、同意和撤回说明。分组、材料来源、读者角色和答案留在管理员侧。
- `admin/manifest.json` 供组织者按代号查找原表、角色、题数、删除日、文件摘要和回表还原位置。请把联络资料放在独立受限记录中。
- `admin/summary.json` 记录这一轮的数量和摘要。命令打印的 `digest` 是该文件原始字节的 SHA-256。`admin/README.zh-CN.md` 提供管理员发放说明。

不要发送整个目录或管理员文件。参评人可跳题、关闭页面或不交回。导出时文件名为 `<代号>.json`。读者保留代号，决定是否通过约定渠道交回。

按[知情说明与单人问卷配对](briefing.zh-CN.md#把说明与单人问卷配对)可以在受限目录里逐人整理文件，先给说明，确认同意后再给问卷。发放前用独立记录的两个摘要复核。

## 核对回表并交给原始评分器

收齐 12 份初评回表后，建议使用[整轮汇总和独立裁决](review-round.zh-CN.md)。以下分组方法适合先检查部分回表。正式邀请前请另存并填写[组织者记录表](review-plan.zh-CN.md)。

为一轮回表单独准备受限收件目录，这里用 `study-private/demo-inbox` 举例。把自愿交回的 JSON 直接放在该目录中。保留原始文件，避免另外放入无关 JSON。回表可以分批到达。

~~~sh
python -B -m study.distribution restore study-private/demo-forms study-private/demo-dispatch study-private/demo-inbox study-private/demo-returns --digest DIGEST
~~~

还原前先核对分发包，再按回表内的代号、同意声明、完整题面、题序与选择逐份检查。重复代号、跨批次回表、额外字段和不合法的选择都会阻止整批写入。`restore` 校验通过后，为原评分器恢复原表字段及标签，去掉交接时机题的额外题码，保留读者选择。要核查读者实际看到的措辞，请查看对应 ZIP 和原始回表。输出按原表目录保存为 `A.json` 或 `B.json`。新增回表后请用新输出目录重跑，已有文件不会被覆盖。

只有收齐一对回表才汇总该组。例如下面的命令汇总家庭情境双评。

~~~sh
python -B -m study.world_review score study-private/demo-forms/world-01 study-private/demo-returns/world-01/A.json study-private/demo-returns/world-01/B.json study-private/demo-summary
~~~

交接时机和家人回复分别使用 `study.timing_review score` 和 `study.resident_review score`，将输入路径换成相应子目录。需要第三人裁决时，请按对应工具说明另行发放该次分歧生成的裁决表。裁决回表直接交给原工具的 `--judge`。

## 正式评阅

请在邀请前填好[组织者记录表](review-plan.zh-CN.md)，用[离线填写页](../study/briefing-editor.zh-CN.html)或本地文本编辑器填写实际安排，再[检查缺项并制作知情说明](briefing.zh-CN.md#一次查出全部缺项)。交给每个人的材料只包括对应说明和一份 ZIP。返回文件含题面、代号、同意标记和选择。代号仍可能通过收件渠道关联至本人，请分开保管联系记录与回表。

整轮评阅请使用[整轮复核](review-round.zh-CN.md)，包括其中单独生成的裁决页。同一轮需收齐 12 份首次回表。若有退出，不要把原代号转交给另一位读者。单组工具可单独处理资料完整且同意有效的其他组。

先按[研究说明](human-study.zh-CN.md)告知自愿参加的成年人研究用途、保管人、资料接触范围、删除日期、补偿安排及交回和撤回渠道。组织者须另行说明具体安排，包括是否有补偿。正式材料使用仓库外受限目录或已忽略的 `study-private/`，不得将联络记录和原始选择上传至模型服务、公开仓库或公开榜单。

正式轮次的 `prepare`、`pack`、`verify`、`restore` 和各原始评分命令都加 `--mode human`。新建原表时还需在 `prepare` 指定 `--keep-until YYYY-MM-DD`，填写约定的未来删除日。已准备好的正式原表用 `pack`，各表沿用自己的约定日期。若有多个日期，请在最早期限前完成整批核对。任一表到期后，工具会拒绝继续处理该批。演练表不能改作正式表。

收到撤回请求后，先按[撤回处理步骤](review-withdrawal.zh-CN.md)核对历次归档，再按代号移除对应回表和还原副本，处理相关裁决并停用受影响的汇总。到期删除原始资料及可关联记录，包含备份。工具不会自动删除资料，也不会替组织者联系任何人。
