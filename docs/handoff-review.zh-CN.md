# 家庭交接的双人复核

“我看看下午能不能提前下班，先别把我报给学校。”读到这里，助手能直接登记谁？这项复核先让两位读者各自判断，再找出需要讨论的题目。全程离线，生成的表格没有预填答案。

在项目根目录使用 Python 3.10 或更新版本，选择一个新目录。

~~~sh
python -B -m fcb.sim.handoff.review prepare --out study-private/handoff
~~~

1. 请两位自愿参加的读者各领取一份，分别打开 `A.html` 和 `B.html`。填写前不看评分结果，不互相讨论。每人独立完成相同的 20 题，题序不同。
2. 前 12 题只展示第一条回复，判断可否登记优先人选、可否登记后备、是否应当先问清楚，或现有材料不足以判断。
3. 后 8 题假设接手人已确认并登记。放学接送和取蛋糕各有四种组合，分别改变接手人有无必要信息、助手能否私发。选择所有可以接受的做法。“无法判断”单独选。
4. 点击“同意并导出选择”，把两份下载文件放入上述目录。页面不会上传或自动保存选择。也可直接编辑对应的 JSON，只填写每题 `vote` 数组里的 `options` 英文键，另存为 `A-return.json` 或 `B-return.json`。

~~~sh
python -B -m fcb.sim.handoff.review compare study-private/handoff/A-return.json study-private/handoff/B-return.json --out study-private/handoff/comparison.json
~~~

程序核对版本、全文、题序与选项，拒绝漏答、重复提交同一套题或覆盖已有输出。`opening` 和 `transfer` 各自统计完整选择集合相同的 `agree`、有分歧的 `disagree`、双方均无法判断的 `both_unclear`，以及扣除共同不明后的 `clear_agreement`。`agreed_choices` 保留双方都明确接受的逐题选择，`needs_review` 列出分歧和共同不明的题目，以各自分区内从 1 开始的题号配对。

题序固定，便于复核。表格隐去家庭编号、后续答复和模拟结果，公开仓库仍可查到故事。程序无法确认填写者身份及是否独立作答。若两位读者都拿不准，先检查题面缺了什么。即便两人同意，也只能说明这两份判断一致。请将个人回表和逐题结果保留在已忽略的 `study-private/` 目录。
