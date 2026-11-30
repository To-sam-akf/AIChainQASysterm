# HR-03 r03：用户验收收口，HR-04 仅准备

2026-11-30。实际验收登记观察时间 **16:11:32.450301+08:00（Asia/Shanghai）**，取自本轮系统 UTC 时钟换算；原用户批准完成时刻未知。用户本轮接手任务书明确转述“我接受 r02 修复和本次预检证据。本次不需要进行独立复审。”并要求执行收口；没有把转述包装成新独立审查或虚构实名。

[验收记录](acceptance.json) 对六份指定证据逐一核算 SHA-256，全部匹配；[修改前 r02 检查](r02-before-close.json) 实际退出 0。HR-03 已合法 **in_progress→done**，history 只追加一次 done；[当前选择器](../../current.json) 明示 `user_accepted_independent_review_waived`，不是独立复审通过。

接受范围是 r02 修复及一次有界 FULL 工程预检：B→V→H→V→G 共 5 调用、1 chat、无重试，3 个完整页、11,760 bytes，单题检索耗时 8.629s。H 达 192 token 上限而截断；G 达 500 次扩展上限；1 页因整页超预算跳过。历史 usage=301 tokens，估算 $0.0009042，实付仍 unknown。这些是 dev 单题链路观察，不能作为 Recall、Precision、策略收益或响应延迟分布。

本轮保持所有既有 r01/r02 审查、manifest、verification、preservation、resource、preflight、ledger/response 原字节；原 HR-03 README/review-packet/r02 README 中的 pending/in_progress 也是旧封存时点。当前状态以本轮验收和 current/features 为准，历史清单不改写。

离线原始输出与退出码见 [verification](verification.json)，范围核对见 [preservation](preservation.json) 与 [变更前摘要](baseline-before.json)。r02 verifier 首先检查 artifact 文件哈希，因此状态推进后实际首先报 `hash mismatch: docs/hr03/current.json`；其后 `in_progress` 断言也已不适用于当前状态，但此次没有执行到该行。HR-02 旧封存检查仍因历史 `tests/test_task_gate.py` 差异退出 1；这些失败均如实保留，不称 PASS。

另有三项实际失败：统一 `init.sh task-gate` 缺少本工作区 `.venv`（退出 1），系统 Python 直接门禁及 15 个 plain 函数通过；HR-01 原回归因可选 E17 PDF 现在存在、违反旧“不存在”断言而退出 1，原验证器/资料未改；全局 `git diff --check` 因本轮开始即存在的根 AGENTS.md 末尾空行退出 2。只检查本轮改动的 diff 通过。新增 [只读补查](verify_acceptance.py) 核对九份必需 PDF、23 个来源锚点、原用户批准/R05 默认单位、3 页 trace 与当前状态/保护范围，不冒充原 HR-01 全回归通过，不给 E17 新增原文信用。

[HR-04 合同草案](../../../project-tracking/HR-04-contract.md) 把召回/完整覆盖、直接精确率、上下文、检索延迟和费用及配对收益列为量化产物；仅列建议批次和调用估算，**没有启动**。费用、H max_tokens、G cap、K/context 及应用模型配置待用户决定，环境映射须先成为受控可复现入口。HR-04 仍 planned，白名单不扩大；正式基线=false、next_stage_started=false，HR-05 未开始。

本轮模型/embedding/HTTP/共享 DB 调用均 0；没有第二次 FULL、10×6、答案生成或评分，没有修改 .env 配置、提交、推送、合并或移动 Git 引用。
