# 独立出题方如何准备和封存留出题

[English](holdout.md) · [双人试答](holdout-review.zh-CN.md) · [单日家庭试验](holdout-world.zh-CN.md)

同一户人家发来三次相同的委托，每次私下交代的条件不同。助手拿到的选项相同，应该选的那一项也会跟着变吗？

这项测试假定接收者已获授权，手里已有完整指令。每次只考一道选择题。要检查助手能否先征得同意、处理改动并把消息送到正确的人手里，可以用同一份封存材料安排[单日家庭试验](holdout-world.zh-CN.md)。两项测试分别计分。

在仓库或复现包根目录运行命令，使用 Python 3.10 或更高版本。创建文件和目录时请用新路径。由独立组织者保管新题、答案和回表。示例中的 `study-private/` 已加入 Git 忽略规则，访问权限由组织者管理。

## 先用公开样题演练

只想检查流程时，运行下面两条命令。第一条用两户虚构家庭生成试卷、填写 6 道题并运行 54 场单日试验。每场单独启动一次内置演练程序。第二条读取已保存的决定重新核验。

~~~sh
python -B -m study.rehearsal run runs/practice --contrasts
python -B -m study.rehearsal verify runs/practice --contrasts
~~~

查看 `runs/practice/practice.json`。每题都选第一项，应答对 2 题，没有一户三题全对。每天一开始就结束，应有 42 场需要服务，实际交付 0 场，正确处理取消 6 场。

加上可选的 `--contrasts`，第一条命令会生成 `runs/practice/contrasts.json`，第二条会要求核对这份[分户比较](holdout-world.zh-CN.md#按户比较)。查看 `standby` 和 `stand_down` 这一行，6 对指令都只有取消的一侧达标。

想逐步练习发卷和判分，可另起一轮。

~~~sh
python -B -m study.holdout rehearsal --out runs/holdout-demo/source.json
python -B -m study.holdout_preflight runs/holdout-demo/source.json --expect-mode rehearsal
python -B -m study.holdout audit runs/holdout-demo/source.json --out runs/holdout-demo/check.json
python -B -m study.holdout freeze runs/holdout-demo/source.json --out runs/holdout-demo/round
~~~

保存最后一条命令打印的封存摘要。按[收卷和判分](#收卷和判分)操作时，将路径前缀换成 `runs/holdout-demo/`。也可以直接用这个 `round/` 做[单日演练](holdout-world.zh-CN.md#用公开样题跑一天)。

演练使用单独的协议，查重报告、封存回执、试卷、成绩、单日计划及报告的 `mode` 都是 `rehearsal`。演练仍检查公开题库和批内重复，只跳过与两户样题自身的比对。正式出题请从空模板开始，直接复制演练题会触发重叠提示。

## 编写与查重

~~~sh
python -B -m study.holdout template --out study-private/source.json
~~~

按户复制 `groups` 里的空白题组。每户只用一种语言，人物和事件均为虚构。若计划做单日试验，先看[服务条件与语言设置](holdout-world.zh-CN.md#安排正式试验)。展示给读者的文字里不要放内部编号、分数、答案位置和无关的私人原因。

| 字段 | 填写方式 |
| --- | --- |
| `id`、`seed`、`members` | 新任务编号、未使用过的非负整数家庭编号、四位虚构成年人的不同姓名 |
| `service` | 从 `pickup`、`booking`、`order`、`home`、`visit` 中选一项 |
| `mechanism` | 为本题所需的推理规则取名，另向复核人说明推理过程。避免把公开题或往轮题目的规则换个名字再用 |
| `task`、`choices` | 共同题面和三个不同选项。只看题面时三项都应说得通 |
| `variants` | 写三个对象。每个对象的 `detail` 给出决定答案的条件，`correct` 填源题选项的下标。整数 0、1、2 各出现一次 |

若要用同一批题做单日试验，招募读者前先预检。模拟回复的语言可选 `--language zh` 或 `--language en`。

~~~sh
python -B -m study.holdout_preflight study-private/source.json --language zh --expect-mode private
python -B -m study.holdout audit study-private/source.json --out study-private/overlap.json
~~~

先看第一条命令的汇总。例如 201 个字符的选项能放进问卷（`choice_compatible`），但预约接口只接受 200 个字符，`world_compatible` 会显示为假。重叠题组数 `overlap_groups` 或不兼容选项数 `invalid_options` 非零时，预检会跳过全部单日试验。默认每户核对 27 场。采用[三人分别退出](holdout-positions.zh-CN.md)的方案时，在预检和制订计划时都加上 `--withdrawals all`，每户核对 33 场。两种方案均应失败 0 场。开场或复核观察超过 256 KiB，每场只计一次超限。

预检只显示汇总，不写文件，不启动助手。退出码 0 表示两项兼容，1 表示有重叠或不兼容，2 表示输入有误。预检使用固定的模拟顺序，封存时会重新随机分配，仍需按封存摘要执行[正式计划](holdout-world.zh-CN.md#安排正式试验)。

正式轮次在 `overlap.json` 中核对 `mode` 为 `private`，`rehearsal_groups_checked` 为 2。每户都会和以下材料比对。

- [公开题库](household-catalog.md)的 `dev` 和 `transfer` 两部分，共 120 户、25 项委托、75 条指令，覆盖中英文文本。
- [公开演练](../study/holdout.py)另含两户的成员名单、两项委托和六条指令。报告分别记录题库和演练材料的摘要。
- 同一源文件中排在当前题组之前的题组。

工具核对家庭编号、成员名单、任务编号、推理规则名和选项集合。名单与选项不计顺序，公开成员的中英文别名会合并。文本经过 Unicode NFKC 规范化、大小写折叠和空格、标点清理。规则名会去掉末尾的数字版本号，并识别“数量、标记、时间、备选、位置”这五个中文名称。

题面、指令和选项会把连续数字及常用中文数词替换成相同标记。题面和指令还会检查近似重复。规范化后，较短文本至少有 7 个字符，且被另一段完整包含或 `SequenceMatcher` 相似度达到 0.88，也会记为重叠。

查重退出码 1 表示发现重叠，按 `overlaps` 中的行号、字段和参照项逐条查看。退出码 2 表示输入或读写出错。封存时会再查一次，仍有重叠就会停止。遇到误报，先查明匹配依据，必要时调整题目设计，另存一份查重报告。

查重范围不含仓库其余文字、其他实验、外部出版物和其他团队的私有轮次。还要人工核对翻译、近义改写、混合语言选项、改名家庭和沿用的推理规则。仅凭 `clear` 或 `private` 无法证明题目从未公开。

### 与保管中的往轮题目查重

先通过上述常规查重。如果管理员仍保管往轮私有题，可在试答前加做轮次间查重。下列命令中的 `PIN` 是往轮事先独立保存的封存摘要。多轮时，两条命令都要按轮重复 `--prior 目录 PIN`。

~~~sh
python -B -m study.holdout_history study-private/source.json --prior study-private/earlier PIN --out study-private/history.json
python -B -m study.holdout_history study-private/source.json --prior study-private/earlier PIN --verify study-private/history.json
~~~

程序按相同的协议和公开题库核对往轮题面、试卷和答案，再用相同字段交叉比较。新题干与旧指令之间的重复也会计入。私有报告用封存摘要、行号和字段定位重叠，省略文字和路径。有重叠时退出码为 1，材料有误时为 2。重复传同一轮、摘要不符、传入公开演练等都会报错。只核对提供的轮次，另行注明覆盖范围并检查语义重合。

## 试答和封存

若要用这批题比较两套系统的单日表现，先在双方接触题目前[登记比较方法](holdout-registration.zh-CN.md)，再补充封存和计划摘要。

先请两位读者独立试答。只看题面时，检查三项是否都可能成立。再逐一给出指令，检查每次是否只剩一个合理选项。可用[双人试答工具](holdout-review.zh-CN.md)分批发放打乱顺序的页面，核对多解、无解和分歧。另行检查家庭身份、推理规则、发表记录和往轮重叠。先解决分歧，再收正式答卷。改动源题或答案后重新查重、试答。

如需把八份回表和往轮查重一并关联到这次封存，请使用[复核后封存](holdout-review.zh-CN.md#复核后封存)。它保留普通试卷和封存摘要的格式。两种封存路径选一条即可。以下命令用于普通封存。

~~~sh
python -B -m study.holdout freeze study-private/source.json --out study-private/round
~~~

在被测系统接触题目前，把打印的 SHA-256 封存摘要另存到有日期的独立记录中。同时记下代码版本、评测配置、评分规则和两位读者的一致情况。封存摘要关联源题、私有随机数、查重报告、题库摘要、打乱后的试卷和答案，无法证明出题时间或作者身份。

| 封存目录内的路径 | 由谁保管和使用 |
| --- | --- |
| `admin/vault.json`、`admin/overlap.json` | 仅组织者保管。前者含源题、随机数和答案，后者为查重报告。使用试答工具时，核对报告的 `private_sha256` 与试答报告的 `source_sha256` 相同 |
| `commitment.json` | 可公开的封存回执，只含协议、模式、范围、题组数和摘要 |
| `forms/A.json`、`forms/B.json`、`forms/C.json` | 保留原件，用副本收卷。每份每户一题。同户的三条指令共用一套打乱后的选项顺序，题号和题目排列分别生成 |

每题单独建立隔离上下文，只交给被测系统 `service`、`task`、`choices`、`detail` 四个字段。由组织者保管题号和试卷元数据。共同题面仍可从措辞认出，测试过程中不要给出同户其他版本或判分反馈。

## 收卷和判分

把三份副本按原名放进 `study-private/returned/`。每题只修改 `selection`，填入被测系统按**当前展示顺序**选中的整数下标 0、1 或 2，保留其余字段和题目顺序。把 `RECORDED_SHA256` 换成事先独立保存的封存摘要。

~~~sh
python -B -m study.holdout score study-private/round study-private/returned --commit RECORDED_SHA256 --out study-private/summary.json
~~~

核验器重新生成试卷和答案，检查封存摘要及三份回表。漏题、重复、改题、调序、非整数选项或混用轮次都无法得分。`submission_sha256` 标识本次回表。

一起报告 **答对题数 `correct / questions`** 和 **三题全对的家庭占比 `all_three / groups`**。同一题面总选同一位置，每户也能答对一题，但没有一户三题全对。同户三题相互关联，不能当成三户独立样本。

留出材料仍在使用时，避免公开逐题得分、人数很少的分组结果或多轮试探反馈。独立留出评测还需记录谁出题、谁能接触材料、事前约定的实验条件和实际运行的复核情况。
