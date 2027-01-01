# 正式评阅前，怎样准备一份单独的知情说明？

组织者先确认[评阅安排](review-plan.zh-CN.md)，再为已核对的[第二版单人盲评包](distribution.zh-CN.md)生成简体中文知情说明。每位读者先读对应说明，自行决定是否参加。说明页不收集信息，没有脚本、外部资源或发送功能。工具不会修改原表、ZIP、评分记录或公开摘要。

本流程对应首次双评。若需第三人裁决，请按实际任务量、补偿和日期另行告知。首次问卷的题数和预计时间可能不适用于裁决者。

## 先看版式

在仓库根目录使用 Python 3.10 或更高版本。以下命令只生成带有演练标记的虚构说明，不读取正式批次，不生成题目或回表。

~~~sh
python -B -m study.briefing demo study-private/briefing-example
~~~

组织者可用这个示例检查排版。正式读者须年满 18 周岁，能独立阅读简体中文，此前没有接触过本组题目或结果。请勿用同题的演练包让读者提前试答。只需检查浏览器和本地下载时，可以单独提供[设备检查页](../study/device-check.zh-CN.html)。

## 用浏览器填好评阅安排

在管理机上打开[组织者填写页](../study/briefing-editor.zh-CN.html)。可以从空白页开始，也可以点“打开已有配置”，选择自己保管的 `briefing-settings.json`。网页只读取你选中的文件。浏览器中的填写内容不会自动保存或上传。

1. 填入独立保存的分发摘要、实际组织者、用途和资料保管安排。
2. 说明交回、撤回和四种补偿情况。无补偿时明示。
3. 逐组填预计用时、交回截止、删除日和撤回截止日。第一组的日期可填入其他空白项，不会改变已有安排，也不会代填预计用时。当地时刻遇到夏令时变更时，请核对显示的 UTC 偏移。
4. “核对保存”列出尚未填完或格式需要调整的项目。选一项可直接返回。请另存为受限目录下的新文件。保存对话框不可用时，点“查看配置文本”，在本地编辑器中保存为 UTF-8 JSON。注意屏幕共享、剪贴板同步和资料备份。

这份配置只给组织者使用。表单可另存草稿，也可[直接编辑配置](#填写受限配置)。两种方式都需要用原表核对。**请勿将配置、填写页或分发目录交给读者。**

## 填写受限配置

以下命令导出一份空白 JSON。请保存在只有获准人员能访问的本地目录。可用仓库外受限目录或已忽略的 `study-private/`。目录的访问权限、共享和云同步设置由组织者检查。忽略版本记录本身不能限制他人读取文件。

~~~sh
python -B -m study.briefing template study-private/briefing-settings.json
~~~

用文本编辑器直接填写该文件。使用 UTF-8，保留字段和版本。联系方式只填写在本地配置中，不作为命令行参数。请使用简洁的单行文字，不填参与者信息、题目、预期答案或希望读者采取的方向。所有安排都需要由组织者确认。

| 字段 | 应当填写的内容 |
| --- | --- |
| `distribution_digest` | 正式分发包生成时另行记录的 `digest`，与命令行 `--digest` 一致 |
| `organizer`、`contact` | 负责的组织或负责人，以及读者实际可用的联络方式 |
| `purpose` | 本次评阅的用途，使用中性语言 |
| `custodian`、`access` | 哪位负责人保管资料，谁能看到哪些资料 |
| `storage` | 保管范围、联络资料和回表如何分开、备份及清理安排。避免填写内部路径、账号或口令 |
| `return_channel` | 读者自愿交回 JSON 的具体渠道 |
| `withdrawal_method` | 通过原发件渠道凭表格代号联系谁、怎样申请撤回 |
| `compensation.participate` | 参加及跳题时的补偿条件、金额、方式和时间。无补偿也须明示 |
| `compensation.decline` | 不参加时的安排 |
| `compensation.stop` | 中途退出或不交回时的安排 |
| `compensation.withdraw` | 已交回后申请撤回时的安排 |

`groups` 下有 `timing-01`、`members-01` 至 `members-04` 和 `world-01` 六项。每组分别填写以下信息。

| 字段 | 格式和含义 |
| --- | --- |
| `minutes` | 预计用时，填写正整数分钟 |
| `return_by` | 将来的交回截止时间，使用 `YYYY-MM-DDTHH:MM+08:00` 这样的格式。偏移量取管理机在截止时刻的当地值 |
| `withdraw_through` | 允许撤回的最后一天，含当天，使用 `YYYY-MM-DD` |
| `delete_on` | 约定的删除日，使用 `YYYY-MM-DD`，与该组两份原表的 `keep_until` 一致 |

## 六组共用一个管理时区

从打包、发放、接收、评分和裁决，到受理撤回及删除资料，所有管理操作都用同一民用时区。原表和分发包只记录删除日期，接收和裁决工具按管理机的本地日期判断。请在打包前记下管理机的时区名称，每次操作前核对，尤其是更换电脑或运行环境时。工具无法从已有批次还原打包时的时区。

Windows 可在 PowerShell 运行 `Get-TimeZone | Select-Object Id, DisplayName`，Linux 可用 `timedatectl show --property=Timezone --value`。同时检查运行 Python 的环境是否设置了 `TZ`，避免进程使用另一时区。用同一环境运行下列命令，将示例换成拟定的当地日期和时间，核对输出的时间和偏移量。

~~~sh
python -B -c "from datetime import datetime; print(datetime.fromisoformat('2030-07-15T18:15').astimezone().isoformat(timespec='minutes'))"
~~~

固定时区仍可能有夏令时。请逐个核对截止时刻，避免沿用今天的偏移量。若时钟跳过了所填时刻，工具会拒绝该配置。遇到重复的当地时间，请明确采用哪一次对应的偏移量，或另选时刻。说明页分别列出交回、撤回截止时的当地偏移量和对应的 UTC 时间，异地读者可以换算到自己的时区。

原问卷承诺删除日之前可以撤回，因此 `withdraw_through` 应填删除日前一天，含当天全日。交回截止时间须晚于当前时间，并且早于管理机当地删除日开始的时刻。若发放前需更改删除日，请重新准备原表和分发包，确保约定一致。

## 一次查出全部缺项

在管理机上用下面的命令核对正式原表、第二版分发包和本地配置。将 `DIGEST` 换成另外保存的分发摘要。可以在填写过程中多次检查，不会写文件。

~~~sh
python -B -m study.briefing_check study-private/forms study-private/dispatch study-private/briefing-settings.json --digest DIGEST
~~~

| 状态 | 退出码 | 下一步 |
| --- | ---: | --- |
| `valid` | 0 | 配置符合格式、分发包和时间约束。请另行确认安排是否真实、可执行 |
| `incomplete` | 1 | 补齐 `missing`，核对 `invalid`。例如 `groups.timing-01.return_by` 指时限组的交回时间 |
| `input_error` | 2 | 核对参数、模板版本和字段、独立保存的分发摘要及原材料。使用新配置时请先另存旧稿 |

输出只列固定字段名，不列已填写的文字。配置检查不会生成读者材料或记录同意。

## 生成并复核

将 `DIGEST` 替换为独立记录的分发摘要。四个路径依次为正式原表集合、完整分发目录、本地配置和独立的新输出目录。`prepare` 和 `verify` 只接受第二版 `human` 批次。配置、原表、分发包、输出目录分开保存。

~~~sh
python -B -m study.briefing prepare study-private/forms study-private/dispatch study-private/briefing-settings.json study-private/briefings --digest DIGEST
python -B -m study.briefing verify study-private/forms study-private/dispatch study-private/briefing-settings.json study-private/briefings --digest DIGEST
~~~

两条命令都会核对原表、分发摘要、问卷数量和日期。请在发放前完成 `verify`。它会在内存中重建说明并逐字节比较，已过交回期限的说明不能继续用于发放。命令行只显示模式和数量。工具能检查填写是否完整、时间是否相符，无法确认联系人是否有效、实际保管条件或措辞是否中立。请由组织者逐份复读。

若已用旧版工具生成尚未发放的说明，请核对管理时区，在新目录重新生成含 UTC 换算的说明并复核。只更新说明无需重打 ZIP。对已发放的材料，如发现时间约定不一致，请与读者确认并保留原先承诺的撤回时间。

## 把说明与单人问卷配对

如需先演练，按[分发指南](distribution.zh-CN.md#先演练)准备演练原表和 ZIP。配对时使用同一批原表、分发包和独立保存的分发摘要 `DIGEST`。另存配对命令输出的 `digest`，替换核对命令中的 `PAIR_DIGEST`。

~~~sh
python -B -m study.dispatch demo study-private/demo-forms study-private/demo-dispatch study-private/demo-pairs --digest DIGEST
python -B -m study.dispatch verify-demo study-private/demo-forms study-private/demo-dispatch study-private/demo-pairs --digest DIGEST --dispatch-digest PAIR_DIGEST
~~~

演练目录带有“仅供演练”标记。里面的说明使用虚构安排和已过去的日期，只供工作人员熟悉步骤。

正式发放前，使用上节已经核验的说明和配置，再选一个新的受限目录。将下方的 `DIGEST` 换为正式分发摘要。将 `PAIR_DIGEST` 换为本次 `prepare` 打印的 `digest`。

~~~sh
python -B -m study.dispatch prepare study-private/forms study-private/dispatch study-private/briefing-settings.json study-private/briefings study-private/paired --digest DIGEST
python -B -m study.dispatch verify study-private/forms study-private/dispatch study-private/briefing-settings.json study-private/briefings study-private/paired --digest DIGEST --dispatch-digest PAIR_DIGEST
~~~

新目录中每个代号只有两份文件。先单独向相应读者提供 `01-先提供/知情说明.html`。确认自愿参加后，再单独给这位读者 `02-同意后提供/<代号>.zip`。**不要直接发送代号目录、整批材料或管理员清单。** 软件只整理和核对文件，实际发放和同意记录由组织者保管。

请在交回期限前核对。同一题材的不同组可以有不同的时长和日期。核验会重建每份说明，逐字节比对原始 ZIP 和说明，并检查是否缺件、多件或调换了文件。修改说明会改变配对摘要。请使用新目录保留新版，停用旧版，把副本计入本轮保管和删除范围。

## 手动配对

也可以按下列步骤从原来的两套目录中选取文件。

1. 在分发目录的 `admin/manifest.json` 中查找单人 ZIP 对应的组别。
2. 在说明目录的 `admin/index.json` 中查找该组的文件路径。交接时机、家人回复、家庭情境分别生成说明。四组家人回复的安排完全相同时共用一份，安排不同则分别生成。
3. 只向相应读者单独提供 `pages/编号/知情说明.html` 和本人那一份原始 ZIP。保留 ZIP 原样。不要发送管理员索引、配置、其他人的问卷或整个说明目录。

说明中含有组织者联系方式，请按访问约定单独保管，不上传或并入公开报告。原始记录的撤回与到期删除由组织者处理。后续回表流程见[整轮核对和裁决](review-round.zh-CN.md)。
