# 本地 Markdown 任务跟踪

每项功能使用 `.scratch/<feature-slug>/`。发布规格时创建 spec.md，已有正式规格可用相对符号链接指向原文。发布任务时在 issues/ 下按依赖顺序从 01 开始创建 NN-slug.md，每项一份。读取任务时按功能与编号定位，讨论追加到文末的 Comments 二级标题下。

使用 What to build 描述可观察行为，Blocked by 列出直接前置卡片链接，无依赖写 None。Status 使用[分诊标签](triage-labels.md)。ready-for-agent 表示规格足够明确，只有全部前置已完成才能开工。完成时勾选验收项并在 Comments 记录完成结论与证据。

Wayfinder 单独使用 map.md 和子卡片。按 Type 区分 research、prototype、grilling、task。按编号领取前置均已 resolved 的未领取卡，Status 设为 claimed。完成后追加 Answer，改为 resolved，在 map.md 的 Decisions so far 下补摘要和链接。
