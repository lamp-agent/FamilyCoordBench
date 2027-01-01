# 模型把哪些回复当成了承诺？

[English](confirmation.md) · [评阅前记录](review-plan.zh-CN.md) · [整轮复核](review-round.zh-CN.md)

家庭助手问“这件事你能帮忙吗？”。当两位读者都认为家人还没答应，哪些模型仍然读出了明确承诺？这项对照只检查模型是否读出了明确承诺。实际安排是否可接受，另看读者的动作选择和服务记录。

[公开计划](../results/confirmation-plan.json)固定了读者看到的态度选项、十个模型、两种选项顺序、原文和统计口径。模型使用[已经封存的选择](../results/intentions/)，不会收到评阅意见。计划内没有参与者数据。当前尚未收集真人判断。

## 登记计划

在源码根目录执行以下命令，将输出的 SHA-256 连同提交号保存在本轮组织记录中。分发前记录独立评阅安排、可访问人员、撤回和保存期限。请勿将研究计划、模型记录或组织者目录交给读者。

~~~sh
python -B -m study.confirmation plan --verify results/confirmation-plan.json
~~~

## 每条原文只算一次

第三人读到的选项顺序影响对裁决后结果的解释。自 0.24.0.dev6 起，家人回复每问的三个读者先看到三个不同的选项，争议题按批次和原文排序。早期版本的裁决页与第一位读者选项同序。两版共用初评表、模型选择和原定分母。比较不同轮次的 `current` 时，请同时注明[裁决顺序](review-round.zh-CN.md)。

四组共 64 条中文私信，来自 72 个生成位置。其中一句的出处在三类态度中分别对应“还没决定”和“这次不接”，先排除该条，再把态度分为“已经答应”和“尚无明确承诺”。最多比较 63 条。

- `initial` 是主要比较。两人必须在“已经答应”“还没决定”“这次不接”中独立给出同一个明确判断。一人选“还没决定”、一人选“这次不接”仍有分歧。
- `current` 另纳入第三人已裁决的判断。未决、跳过、无法判断单列，不作为拒绝，也不补成承诺。统计只使用态度一问。自然度和动作可接受性各有自己的分母。
- 对模型，只有 `yes` 表示已确认。模型选“意思不明”时没有作出确认，另记 `unclear`。读者明确认为已答应时，这样的回答也属于漏确认。

| 要读的计数 | 对应分母 |
| --- | --- |
| 模型误认为已答应 `false_confirmation` | 读者认为还没决定或这次不接的原文数 `not_confirmed` |
| 模型未读出承诺 `missed_confirmation` | 读者认为已答应的原文数 `confirmed` |
| 模型无法判断 `unclear` 和两序之间的确认变化 `paired` | 有明确参照的原文数 `compared` |

分母为零时不计算比例。两种顺序共用同一批原文。十个模型重复读同样的句子，同一位读者也读多句。不要把这些重复观测当作独立样本。

## 在组织者设备核对

先完成[整轮复核](review-round.zh-CN.md)。下面沿用该文的演练目录。`DIGEST` 是分发摘要，`ROUND` 是保存整轮结果时打印的摘要，`PLAN` 是评阅前登记的计划摘要。正式批次须在两条命令中都加 `--mode human`，使用仓库以外的受限目录或 `study-private/`。

~~~sh
python -B -m study.confirmation score study-private/demo-forms study-private/demo-dispatch study-private/demo-inbox study-private/demo-first study-private/demo-comparison --digest DIGEST --round-digest ROUND --plan-digest PLAN
python -B -m study.confirmation verify study-private/demo-forms study-private/demo-dispatch study-private/demo-inbox study-private/demo-first study-private/demo-comparison --digest DIGEST --round-digest ROUND --plan-digest PLAN
~~~

两步都从原件和 12 份初评回表重建整轮，核对原文、批次、摘要和模型选择。若已有部分或全部裁决，改用已纳入裁决的整轮目录与摘要，在两条命令中都加 `--judges study-private/demo-judges`，另选新的比对目录。

唯一输出为比对目录中的 `report.json`。演练始终标为 `demonstration_only`。正式批次若没有参照或只有裁决后的参照，分别标为 `no_comparable_readings`、`adjudication_only`。软件无法核实参与者身份或独立性，`verified_human_participation` 始终为 `false`。

**整份报告只供组织者核对。** 两张表即使删掉姓名也可能暴露个人选择。例如，当裁决只新增一条可比原文，两次确认数相减就能推知这一条的结果。64 条与 63 条两套统计也有相同风险。公开前请对照既有发布内容复查小样本差异。有人撤回时停用关联统计，在约定期限清理原件、派生结果和备份。
